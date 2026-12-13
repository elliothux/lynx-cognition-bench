import argparse
import copy
import hashlib
import json
import os
import re
import tarfile
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path
from queue import Queue

from common import DATASETS, PHASE, ROOT, dumps, read_json, split_tasks, write_json, write_jsonl
from compiler.action_plan import ActionPlan, CJK, purchase_rows
from compiler.observations import clean_text
from compiler.verify_replay_60 import REPORT as REPLAY_REPORT, fingerprint as replay_fingerprint
from env.runtime_params import build_initial_user_message
from env.setup_eval_task import clone, connect, drop_clone, grade, pg, restart_worker, seed_task, subprocess_env
from tools.odoo_tools import OdooTools
from tools.schema import SCHEMAS, SYSTEM_MESSAGE, TOOLS, validate

GATE = ROOT / "logs/gate1/gate2-train60-verified.json"
ARCHIVES = ROOT / "lynx-artifacts/training"
SUPERVISION_MANIFEST = PHASE / "manifests/train_supervision_manifest.json"
CACHE_DIR = PHASE / "work/compile-cache"
CAUSAL_TOKEN = re.compile(r"\b(?:P[0-9A-F]{10}-[A-Z0-9-]+|r[0-9A-F]{10}_[co]\d+|[SP]\d{5}|INV/\d{4}/\d+)\b")


def member(archive, name):
    with archive.extractfile(name) as handle:
        return handle.read()


def member_jsonl(archive, name):
    return [json.loads(line) for line in member(archive, name).splitlines() if line]


def verified_source(entry, archives):
    sha = entry["tar_sha256"]
    path = archives / f"{sha}.tar"
    if path.stat().st_size != entry["tar_bytes"] or hashlib.sha256(path.read_bytes()).hexdigest() != sha:
        raise ValueError(f"Archive does not match phase one verification for {entry['task']}")
    with tarfile.open(path) as archive:
        steps = member_jsonl(archive, "next_step.jsonl")
        traces = member_jsonl(archive, "traces.jsonl")
        materials = member_jsonl(archive, "materials.jsonl")
        case = json.loads(member(archive, "case.json"))
        declared = json.loads(member(archive, "manifest.json"))
        attachment, = [item for item in materials if item["path"].endswith("_calc.csv")]
        content = member(archive, attachment["path_in_bundle"])
    if hashlib.sha256(content).hexdigest() != attachment["hash"].removeprefix("sha256:"):
        raise ValueError(f"Invalid worksheet SHA for {entry['task']}")
    if (case["case_id"], case["case_version_id"]) != (entry["case_id"], entry["case_version_id"]):
        raise ValueError(f"Wrong case in {path.name}")
    if entry["recording"] not in str(case["recordings"]) or not isinstance(declared, dict):
        raise ValueError(f"Missing case recording in {path.name}")
    trace, = [trace for trace in traces if trace["trace_id"] == steps[0]["source"]["trace_id"]
              and trace["revision"] == steps[0]["source"]["revision"]]
    by_id = {step["id"]: step for step in trace["steps"]}
    if len(steps) != entry["next_step"] or len({item["id"] for item in steps}) != len(steps):
        raise ValueError(f"Unexpected source step count in {path.name}")
    if sum(bool(step["target"].get("rationale")) for step in steps) != entry["rationales"]:
        raise ValueError(f"Unexpected rationale count in {path.name}")
    trace_steps = [by_id[step["source"]["step_id"]] for step in steps]
    if any(step["action"] != row["target"]["action"] for step, row in zip(trace_steps, steps, strict=True)):
        raise ValueError(f"Trace action mismatch in {path.name}")
    return steps, trace_steps, attachment, content.decode("utf-8")


def worksheet_step(task, steps, trace, attachment):
    if task.name.startswith("2000_"):
        return 6
    matches = [index for index, step in enumerate(trace, 1) if attachment["event_id"] in step["evidence_refs"]]
    if not matches:
        matches = [index for index, row in enumerate(steps, 1)
                   if re.search(r"\bsave\b.*(?:worksheet|\.csv|\bcsv\b)", row["target"]["action"], re.I)]
    if len(matches) != 1:
        raise ValueError(f"Expected one worksheet save for {task.name}: {matches}")
    return matches[0]


def sanitize_worksheet(csv_content, observed_tokens):
    def replace_token(match):
        token = match.group(0)
        return token if token in observed_tokens else ""

    return CAUSAL_TOKEN.sub(replace_token, csv_content)


def compiler_code_digest():
    files = (
        PHASE / "compiler/action_plan.py",
        PHASE / "compiler/compile_sft_slices.py",
        PHASE / "compiler/recorded_purchases.csv",
        PHASE / "tools/odoo_tools.py",
        PHASE / "tools/schema.py",
    )
    h = hashlib.sha256()
    for path in files:
        h.update(path.read_bytes())
    return h.hexdigest()


def compile_episode_live(task, entry, archives, purchases, settings, reset):
    t0 = time.monotonic()
    source, trace, attachment, raw_csv = verified_source(entry, archives)
    anchor = datetime.fromisoformat(trace[0]["at"]).astimezone(timezone.utc).date()
    material = worksheet_step(task, source, trace, attachment)
    scenario = read_json(task / "environment/scenario_data.json")
    policy = read_json(task / "tacit_policies.json")
    plan = ActionPlan(task, policy, scenario, anchor, purchases)

    clone_sec = reset()
    first_user = build_initial_user_message(task, anchor=anchor)
    live_user = seed_task(task, settings, when=anchor)
    if live_user != first_user:
        raise ValueError(f"{task.name}: live initial prompt differs from compiled initial prompt")
    work = Path(settings["LYNX_ERP_RUN_DIR"])
    handler = OdooTools(connect(settings), work / "worksheets")

    messages = [
        {"role": "system", "content": SYSTEM_MESSAGE},
        {"role": "user", "content": first_user},
    ]
    observed_tokens = set(CAUSAL_TOKEN.findall(first_user))
    positions = []

    for index, (raw, step) in enumerate(zip(source, trace, strict=True), 1):
        sanitized_csv = sanitize_worksheet(raw_csv, observed_tokens) if index == material else raw_csv
        action, (name, arguments) = plan.action(
            index, raw, material, {"filename": "calc.csv", "content": sanitized_csv},
        )
        validate(arguments, SCHEMAS[name])
        unobserved_arg_tokens = set(CAUSAL_TOKEN.findall(dumps(arguments))) - observed_tokens
        if unobserved_arg_tokens:
            raise ValueError(f"{task.name} step {index} ({name}) leaked unobserved tokens: {sorted(unobserved_arg_tokens)}")
        rationale = clean_text(raw["target"].get("rationale", {}).get("text", ""))
        if CJK.search(action) or CJK.search(rationale):
            raise ValueError(f"{task.name} {index}: expected normalized English supervision")
        unobserved_rat_tokens = set(CAUSAL_TOKEN.findall(rationale)) - observed_tokens
        if unobserved_rat_tokens:
            raise ValueError(f"{task.name} step {index} rationale leaked unobserved tokens: {sorted(unobserved_rat_tokens)}")

        call_id = f"call_{task.name[:4]}_{index:03}"
        assistant = {
            "role": "assistant", "content": "", "reasoning_content": rationale,
            "tool_calls": [{"id": call_id, "type": "function", "function": {
                "name": name, "arguments": dumps(arguments),
            }}],
        }
        feedback = handler.execute(name, arguments)
        plan.ingest_observation(name, arguments, feedback)
        serialized_feedback = dumps(feedback)
        observed_tokens.update(CAUSAL_TOKEN.findall(serialized_feedback))

        positions.append({
            "task_id": task.name, "step_index": index - 1, "message_index": len(messages),
            "source_sample_id": raw["id"], "source_step_id": step["id"], "source_at": step["at"],
            "tar_sha256": entry["tar_sha256"], "call_id": call_id, "tool_name": name,
            "action_en": action, "target_evidence_refs": raw["target"]["evidence_refs"],
            "observation_evidence_refs": list(dict.fromkeys(
                ref for observed in raw["feedback"] for ref in observed["evidence_refs"]
            )),
            "pre_step_evidence_refs": list(dict.fromkeys(
                ref for observed in raw["input"]["known_before"] for ref in observed["evidence_refs"]
            )),
            "worksheet_sha256": attachment["hash"] if index == material else None,
            "compiled_worksheet_sha256": ("sha256:" + feedback["sha256"]) if index == material else None,
            "worksheet_event_id": attachment["event_id"] if index == material else None,
            "confirmed_rationale": bool(rationale),
        })
        messages.extend((assistant, {
            "role": "tool", "name": name, "tool_call_id": call_id, "content": serialized_feedback,
        }))

    plan.validate_complete()

    finish_index = len(source) + 1
    if finish_index > 25:
        raise ValueError(f"{task.name}: episode exceeds 25-step evaluation budget ({finish_index})")
    finish_args = {"summary": plan.finish_summary()}
    validate(finish_args, SCHEMAS["finish_task"])
    unobserved_fin = set(CAUSAL_TOKEN.findall(dumps(finish_args))) - observed_tokens
    if unobserved_fin:
        raise ValueError(f"{task.name} finish_task leaked unobserved tokens: {sorted(unobserved_fin)}")
    finish_call_id = f"call_{task.name[:4]}_{finish_index:03}"
    finish_feedback = handler.execute("finish_task", finish_args)
    messages.extend((
        {
            "role": "assistant", "content": "", "reasoning_content": "",
            "tool_calls": [{"id": finish_call_id, "type": "function", "function": {
                "name": "finish_task", "arguments": dumps(finish_args),
            }}],
        },
        {
            "role": "tool", "name": "finish_task", "tool_call_id": finish_call_id,
            "content": dumps(finish_feedback),
        },
    ))

    score = grade(task, settings)
    if not score["passed"]:
        failed = [item["expression"] for item in score["checks"] if item["status"] == "FAIL"]
        raise ValueError(f"{task.name}: live Odoo grader failed: {failed}")

    result = {
        "id": f"{task.name}:{entry['recording']}", "task_id": task.name, "recording_id": entry["recording"],
        "split": "train", "slice": "d1", "source_step_count": len(source), "step_count": finish_index,
        "tools": TOOLS, "messages": messages,
    }
    raw_action = copy.deepcopy(result) | {"slice": "d2"}
    for turn in raw_action["messages"]:
        if turn["role"] == "assistant":
            turn.pop("reasoning_content", None)
    replay_row = {
        "task_id": task.name,
        "fingerprint": replay_fingerprint(result),
        "work_dir": str(work),
        "clone_seconds": clone_sec,
        "last_step": finish_index,
        "last_tool": "finish_task",
        "exit_code": score["exit_code"],
        "failed_checks": [],
        "checks": score["applicable_count"],
        "passed": True,
        "seconds": round(time.monotonic() - t0, 3),
    }
    return result, raw_action, positions, replay_row


def main():
    parser = argparse.ArgumentParser(description="Compile frozen train archives into live-Odoo verified ChatML episodes")
    parser.add_argument("--verified", type=Path, default=GATE)
    parser.add_argument("--archives", type=Path, default=ARCHIVES)
    parser.add_argument("--pg-container", default="lynx-erp-db")
    parser.add_argument("--worker-project", default="lynx-phase2-local")
    parser.add_argument("--workers", type=int, choices=range(1, 9), default=5)
    parser.add_argument("--base-port", type=int, default=18069)
    parser.add_argument("--no-cache", action="store_true")
    parser.add_argument("--diagnose", action="store_true", help="Validate live compilation without overwriting datasets")
    args = parser.parse_args()

    from odoolib import json2
    import httpx

    gate = read_json(args.verified)
    tasks = split_tasks("train")
    rows = {entry["task"]: entry for entry in gate["tasks"]}
    if len(tasks) != 60 or set(rows) != {task.name for task in tasks}:
        raise ValueError("Frozen gate does not match the 60 train tasks")
    if len({row["tar_sha256"] for row in rows.values()}) != len(tasks):
        raise ValueError("Duplicate source archive digest")
    purchases = purchase_rows()
    code_digest = compiler_code_digest()
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    run_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S") + f"-{os.getpid()}"

    workers = Queue()
    for number in range(args.workers):
        workers.put(number)

    def compile_one(task):
        entry = rows[task.name]
        cache_key = hashlib.sha256(f"{entry['tar_sha256']}:{code_digest}".encode()).hexdigest()[:24]
        cache_path = CACHE_DIR / f"{task.name}-{cache_key}.json"
        if not args.no_cache and cache_path.exists():
            saved = read_json(cache_path)
            return task.name, (saved["d1"], saved["d2"], saved["positions"], saved["replay_row"]), True

        number = workers.get()
        database = f"bench_worker_{number}"
        work = PHASE / "work/compile" / run_id / task.name
        settings = subprocess_env(f"http://127.0.0.1:{args.base_port + number}", database, work)

        def reset():
            if pg(args.pg_container, f"SELECT 1 FROM pg_database WHERE datname = '{database}'"):
                drop_clone(args.pg_container, database)
            dur = clone(args.pg_container, "bench_empty_base", database)
            restart_worker(args.worker_project, number, settings)
            return dur

        try:
            payload = compile_episode_live(task, entry, args.archives, purchases[task.name[:4]], settings, reset)
            write_json(cache_path, {
                "d1": payload[0], "d2": payload[1], "positions": payload[2], "replay_row": payload[3],
            })
            return task.name, payload, False
        finally:
            workers.put(number)

    compiled = {}
    errors = []
    with httpx.Client(limits=httpx.Limits(max_keepalive_connections=16)) as client:
        json2.httpx = client
        with ThreadPoolExecutor(max_workers=args.workers) as pool:
            futures = {pool.submit(compile_one, task): task for task in tasks}
            for idx_done, future in enumerate(as_completed(futures), 1):
                task = futures[future]
                try:
                    name, payload, cached = future.result()
                    compiled[name] = payload
                    tag = "CACHED" if cached else f"{payload[3]['seconds']:g}s"
                    print(f"[{idx_done:2d}/60] {name} ({payload[0]['step_count']} steps, {tag}) PASS", flush=True)
                except Exception as exc:
                    errors.append(f"{task.name}: {type(exc).__name__}: {exc}")
                    print(f"[{idx_done:2d}/60] FAILED {task.name}: {exc}", flush=True)
    if errors:
        raise SystemExit("\n".join(sorted(errors)))

    d1, d2, index, replay_rows = [], [], [], []
    for task in tasks:
        distilled, action, steps, r_row = compiled[task.name]
        d1.append(distilled)
        d2.append(action)
        index.extend(steps)
        replay_rows.append(r_row)
    if len(index) != 1102 or sum(row["confirmed_rationale"] for row in index) != 152:
        raise ValueError("Expected 1,102 source steps and 152 rationale turns")
    supervised_turns = sum(ep["step_count"] for ep in d1)
    if supervised_turns != 1162:
        raise ValueError(f"Expected 1,162 supervised turns (1,102 source + 60 finish_task), got {supervised_turns}")

    if not args.diagnose:
        write_jsonl(DATASETS["d1"], d1)
        write_jsonl(DATASETS["d2"], d2)
        write_jsonl(PHASE / "manifests/train_steps_1102.jsonl", index)
        tools_sha = hashlib.sha256((PHASE / "tools/odoo_tools.py").read_bytes()).hexdigest()
        write_json(SUPERVISION_MANIFEST, {
            "episodes": len(d1),
            "source_steps": len(index),
            "protocol_finish_steps": len(d1),
            "supervised_turns": supervised_turns,
            "confirmed_rationales": 152,
            "max_episode_steps": max(ep["step_count"] for ep in d1),
            "odoo_tools_sha256": tools_sha,
        })
        write_json(REPLAY_REPORT, {
            "dataset_sha256": hashlib.sha256(DATASETS["d1"].read_bytes()).hexdigest(),
            "odoo_tools_sha256": tools_sha,
            "expected": len(d1),
            "attempted": len(replay_rows),
            "passed": sum(r["passed"] for r in replay_rows),
            "complete": all(r["passed"] for r in replay_rows) and len(replay_rows) == len(d1),
            "tasks": replay_rows,
        })
    print(f"{len(d1)} episodes, {len(index)} source steps + {len(d1)} finish_task = {supervised_turns} live-verified turns, 152 confirmed rationales")


if __name__ == "__main__":
    main()
