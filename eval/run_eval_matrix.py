import argparse
import hashlib
import json
import os
import re
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, datetime, timezone
from pathlib import Path
from queue import Queue

from common import PHASE, ROOT, dumps, read_json, read_jsonl, split_tasks, write_json, write_jsonl
from env.runtime_params import KEYS, build_initial_user_message, extract
from env.setup_eval_task import clone, connect, drop_clone, grade, pg, restart_worker, set_anchor, subprocess_env
from eval.openai_client import ChatClient
from eval.prebake_eval_templates import source_hash, template_exists, template_name
from tools.odoo_tools import OdooTools
from tools.schema import SYSTEM_MESSAGE, TOOLS

GROUPS = ("G0", "G1", *(f"G{g}_s{s}" for g in (2, 3, 4) for s in (42, 43, 44)), "G0_Q4", "G4_Q4")
MAX_STEPS = 25


def interaction(client, handler, user_message, max_steps=MAX_STEPS, *, conversation=None, turn_diagnostics=None):
    if conversation is None:
        conversation = []
    conversation.extend([
        {"role": "system", "content": getattr(handler, "system_message", SYSTEM_MESSAGE)},
        {"role": "user", "content": user_message},
    ])
    steps = 0
    seen = set()
    for turn_idx in range(max_steps):
        if hasattr(client, "request_with_meta"):
            reply, meta = client.request_with_meta(conversation, tools=TOOLS, tool_choice="auto", temperature=0.0)
        else:
            reply, meta = client.request(conversation, tools=TOOLS, tool_choice="auto", temperature=0.0), {}
        calls = reply.get("tool_calls") or []
        if turn_diagnostics is not None:
            turn_diagnostics.append({
                "turn": turn_idx,
                "finish_reason": meta.get("finish_reason"),
                "stop_reason": meta.get("stop_reason"),
                "usage": meta.get("usage"),
                "tool_count": len(calls),
                "tools": [c.get("function", {}).get("name") for c in calls if isinstance(c, dict)],
            })
        for call in calls:
            if (
                call["type"] != "function" or not isinstance(call["id"], str)
                or not call["id"] or call["id"] in seen
                or not isinstance(call["function"]["name"], str)
            ):
                raise ValueError("Model returned an invalid or repeated tool call identifier")
            seen.add(call["id"])
        message = {"role": "assistant", "content": reply.get("content") or ""}
        reasoning = reply.get("reasoning_content")
        if not isinstance(reasoning, str) and isinstance(reply.get("reasoning"), str):
            reasoning = reply["reasoning"]
        if isinstance(reasoning, str):
            message["reasoning_content"] = reasoning
        if not calls:
            conversation.append(message)
            return steps, None, conversation
        message["tool_calls"] = calls
        conversation.append(message)
        finished = False
        for call in calls:
            if steps >= max_steps:
                return steps, "tool_step_limit", conversation
            steps += 1
            try:
                function = call["function"]
                arguments = json.loads(function["arguments"])
                result = handler.execute(function["name"], arguments)
                finished |= function["name"] == "finish_task" and result.get("finished") is True
            except (ValueError, TypeError, RuntimeError, KeyError) as exc:
                text = str(exc).splitlines()[0][:1000]
                if re.match(r"Unexpected status code (?:[5]\d\d|40[1348]|425|429)\b", text):
                    raise RuntimeError(text.partition(":")[0]) from None
                if text.startswith(("Unexpected status code", "Invalid request")):
                    text = "Odoo rejected this operation"
                result = {"error": text or type(exc).__name__}
            conversation.append({
                "role": "tool", "tool_call_id": call["id"], "name": call["function"]["name"],
                "content": dumps(result),
            })
            if finished:
                return steps, None, conversation
    return max_steps, "tool_step_limit", conversation


def score_row(task, source, steps, error):
    _, difficulty, archetype = task.name.split("_", 2)
    policy = read_json(task / "tacit_policies.json")["grader_mapping"]
    names = {}
    for group, checks in sorted(policy.items()):
        for name in checks:
            names.setdefault(name, group)
    checks = [
        {"name": item["name"], "status": item["status"],
         "tacit_policy": item["name"] in names, "policy_group": names.get(item["name"])}
        for item in source["checks"]
    ] if source else []
    applicable = [item for item in checks if item["tacit_policy"] and item["status"] != "NA"]
    score = {
        "task_id": task.name, "archetype": archetype, "difficulty": difficulty,
        "strict_pass": bool(source and source["passed"]),
        "rubric_score": source["pass_rate"] if source and source["pass_rate"] is not None else 0.0,
        "tacit_pass_rate": sum(item["status"] == "PASS" for item in applicable) / len(applicable) if applicable else 0.0,
        "steps_used": steps, "error": error, "checks": checks,
    }
    return score


def play(task, client, container, worker_project, number, base_port, template, work):
    database = f"bench_worker_{number}"
    settings = subprocess_env(f"http://127.0.0.1:{base_port + number}", database, work)
    anchor = date.fromisoformat(template["anchor_date"])
    if pg(container, f"SELECT 1 FROM pg_database WHERE datname = '{database}'"):
        drop_clone(container, database)
    duration = clone(container, template["database"], database)
    restart_worker(worker_project, number, settings)
    set_anchor(settings, anchor)
    conn = connect(settings)
    model = conn.get_model("ir.config_parameter")
    params = {key: model.get_param(key=key) for key in KEYS}
    if params != extract(task):
        raise RuntimeError("Cloned Odoo instance returned parameters that differ from the frozen task")
    first_user = build_initial_user_message(task, params=params, anchor=anchor)
    steps, error, conversation, diagnostics = 0, None, [], []
    try:
        handler = OdooTools(conn, work / "worksheets")
        steps, error, conversation = interaction(
            client, handler, first_user,
            conversation=conversation, turn_diagnostics=diagnostics,
        )
    except Exception as exc:
        steps = sum(message["role"] == "tool" for message in conversation)
        error = error_text(exc)
    write_json(work / "interaction.json", {
        "clone_seconds": duration,
        "turn_diagnostics": diagnostics,
        "messages": conversation,
        "error": error,
    })
    if error and error != "tool_step_limit":
        return score_row(task, None, steps, error)
    score = grade(task, settings)
    return score_row(task, score, steps, error)


def summarize(rows):
    groups = {"all": rows}
    for row in rows:
        groups.setdefault(row["difficulty"], []).append(row)
    result = {}
    for name, items in groups.items():
        valid = [row for row in items if not infrastructure_error(row)]
        tacit = [check for row in valid for check in row["checks"]
                 if check["tacit_policy"] and check["status"] != "NA"]
        result[name] = {
            "count": len(items),
            "infrastructure_errors": len(items) - len(valid),
            "tacit_pass_rate": sum(check["status"] == "PASS" for check in tacit) / len(tacit) if tacit else None,
            **{metric: sum(row[metric] for row in valid) / len(valid) if valid else None
               for metric in ("strict_pass", "rubric_score", "steps_used")},
        }
    return result


def infrastructure_error(row):
    return not row["checks"] or row["error"] not in (None, "tool_step_limit")


def error_text(exc):
    return f"{type(exc).__name__}: {str(exc).partition(chr(10))[0][:300]}"


def adapter_digest(group):
    weights = PHASE / "work/checkpoints" / group / "adapter_model.safetensors"
    if not weights.is_file():
        return None
    with weights.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def implementation(split):
    files = [PHASE / f for f in (
        "tools/odoo_tools.py", "tools/schema.py", "common.py", "env/runtime_params.py",
        "env/setup_eval_task.py", "eval/run_eval_matrix.py", "eval/openai_client.py",
        "eval/prebake_eval_templates.py",
    )]
    files.extend(ROOT / "scripts" / f for f in ("run_checks.py", "setup_task.py"))
    files.append(ROOT / f"tasks/splits/{split}.txt")
    for task in split_tasks(split):
        files.extend(task / f for f in ("tests/checks.py", "tests/test.sh", "instruction_public.md"))
    return {str(f.relative_to(ROOT) if f.is_relative_to(ROOT) else f.relative_to(PHASE)):
            hashlib.sha256(f.read_bytes()).hexdigest() for f in files}


def run_provenance(group, config, templates, path, previous, *, adapter_sha=None, split="eval"):
    contract = [SYSTEM_MESSAGE, TOOLS, MAX_STEPS, 0.0]
    full = {"split": split, "track": "neutral", "files": implementation(split)}
    digest = hashlib.sha256(dumps([*contract, full]).encode()).hexdigest()
    metadata = {
        "group": group,
        "config": config,
        "contract_sha256": hashlib.sha256(dumps(contract).encode()).hexdigest(),
        "full_contract_sha256": digest,
        "implementation": full,
        "split": split,
    }
    resolved_adapter = adapter_sha if adapter_sha is not None else adapter_digest(group)
    if resolved_adapter is not None:
        metadata["adapter_sha256"] = resolved_adapter
    if previous:
        saved = read_json(path)
        if saved.get("adapter_sha256") != resolved_adapter or any(saved.get(key) != value for key, value in metadata.items()) or any(
            saved.get("templates", {}).get(name) != templates.get(name) for name in previous
        ):
            raise ValueError(f"{group}: existing results use different model, adapter, protocol, or task template settings")
    return metadata | {"templates": templates}


def client_options(group_cfg):
    return {k: group_cfg[k] for k in ("base_url", "model", "key_env") if k in group_cfg}


def main():
    parser = argparse.ArgumentParser(description="Run the closed-book Odoo evaluation matrix")
    parser.add_argument("--groups", type=Path, required=True, help="JSON object keyed by matrix group ID")
    parser.add_argument("--group", action="append", choices=GROUPS)
    parser.add_argument("--split", choices=("train", "eval"), default="eval")
    parser.add_argument("--templates", type=Path)
    parser.add_argument("--results-dir", type=Path)
    parser.add_argument("--pg-container", default="lynx-bench-eval-db-1")
    parser.add_argument("--worker-project", default="lynx-bench-eval")
    parser.add_argument("--base-port", type=int, default=18069)
    parser.add_argument("--workers", type=int, choices=range(1, 9), default=4)
    parser.add_argument("--worker-offset", type=int, choices=range(8), default=0)
    parser.add_argument("--task", action="append")
    parser.add_argument("--resume", action="store_true")
    args = parser.parse_args()
    if args.worker_offset + args.workers > 8:
        parser.error("Worker range must end at 7 or earlier")
    config = read_json(args.groups)
    groups = args.group or [name for name in GROUPS if name in config]
    unexpected = set(config) - set(GROUPS)
    if unexpected or not groups:
        raise ValueError(f"No valid evaluation groups, unexpected groups: {sorted(unexpected)}")
    args.results_dir = args.results_dir or PHASE / f"work/results-{args.split}"
    if args.results_dir.resolve() in {(PHASE / "reports" / d).resolve() for d in
                                      ("eval", "eval-causal-s42", "eval-causal-d1v2-s42")}:
        parser.error("Use a fresh directory outside the frozen reports")
    templates = read_json(args.templates or PHASE / f"manifests/{args.split}_templates.json")
    tasks = split_tasks(args.split)
    if len(tasks) != {"eval": 80, "train": 60}[args.split] or set(templates) - {t.name for t in tasks}:
        raise ValueError("Wrong split or template set")
    tasks = [task for task in tasks if not args.task or task.name in args.task or task.name[:4] in args.task]
    if not tasks:
        raise ValueError("No matching eval tasks")
    for task in tasks:
        row = templates[task.name]
        if row["database"] != template_name(task) or row["source_sha256"] != source_hash(task):
            raise ValueError(f"Wrong frozen template metadata for {task.name}")
        if not template_exists(args.pg_container, row["database"]):
            raise ValueError(f"Template unavailable for {task.name}")
    run = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S") + f"-{os.getpid()}"
    workers = Queue()
    for num in range(args.worker_offset, args.worker_offset + args.workers):
        workers.put(num)

    def execute(group, client, task):
        number = workers.get()
        work = PHASE / "work/eval" / run / group / task.name
        try:
            return play(task, client, args.pg_container, args.worker_project, number, args.base_port,
                        templates[task.name], work)
        except Exception as exc:
            return score_row(task, None, 0, error_text(exc))
        finally:
            workers.put(number)

    incomplete = False
    for group in groups:
        path = args.results_dir / f"{group}.jsonl"
        run_path = args.results_dir / f"{group}.run.json"
        if not args.resume and (path.exists() or run_path.exists()):
            parser.error("Results exist. Use --resume or a new directory")
        previous = read_jsonl(path) if args.resume and path.exists() else []
        rows = {row["task_id"]: row for row in previous}
        if len(rows) != len(previous) or any(
            not re.match(r"^\d{4}_(easy|medium|hard)_", name) for name in rows
        ):
            raise ValueError(f"Invalid existing matrix results for {group}")
        if set(rows) - templates.keys():
            raise ValueError("Missing previous task templates")
        write_json(run_path, run_provenance(group, config[group], templates, run_path, rows, split=args.split))
        pending = [task for task in tasks if task.name not in rows or infrastructure_error(rows[task.name])]
        if pending:
            client = ChatClient(**client_options(config[group]))
            try:
                with ThreadPoolExecutor(max_workers=args.workers) as pool:
                    futures = [pool.submit(execute, group, client, task) for task in pending]
                    for future in as_completed(futures):
                        row = future.result()
                        rows[row["task_id"]] = row
                        write_jsonl(path, [rows[name] for name in sorted(rows)])
                        print(group, row["task_id"], row["strict_pass"], row["error"] or "", flush=True)
            finally:
                client.close()
        write_json(args.results_dir / f"{group}.summary.json", summarize(list(rows.values())))
        incomplete |= any(infrastructure_error(rows[task.name]) for task in tasks)
    return incomplete


if __name__ == "__main__":
    raise SystemExit(main())
