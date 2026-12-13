import argparse
import hashlib
import json
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, datetime, timezone
from pathlib import Path
from queue import Queue

from common import DATASETS, PHASE, TASKS, dumps, read_json, read_jsonl, write_json, write_jsonl
from env.setup_eval_task import clone, connect, drop_clone, grade, pg, seed_task, subprocess_env
from tools.odoo_tools import OdooTools

REPORT = PHASE / "reports/replay_train60_verified.json"


def turn_pairs(episode):
    messages = episode["messages"]
    return list(zip(messages[2::2], messages[3::2], strict=True))


def fingerprint(episode):
    tools_sha = hashlib.sha256((PHASE / "tools/odoo_tools.py").read_bytes()).hexdigest()
    calls_and_obs = [(a["tool_calls"], t["content"]) for a, t in turn_pairs(episode)]
    return hashlib.sha256(dumps([tools_sha, episode["messages"][1], calls_and_obs]).encode()).hexdigest()


def replay(episode, settings, reset):
    start = time.monotonic()
    task = TASKS / episode["task_id"]
    work = Path(settings["LYNX_ERP_RUN_DIR"])
    row = {"task_id": task.name, "fingerprint": fingerprint(episode), "work_dir": str(work)}
    trace = []
    try:
        row["clone_seconds"] = reset()
        first_user = episode["messages"][1]["content"]
        recorded_anchor = date.fromisoformat(first_user.rsplit("anchor_date=", 1)[1])
        live_user = seed_task(task, settings, when=recorded_anchor)
        if live_user != first_user:
            raise ValueError("Live initial prompt differs from compiled initial prompt")
        connection = connect(settings)
        handler = OdooTools(connection, work / "worksheets")
        pairs = turn_pairs(episode)
        if not pairs or pairs[-1][0]["tool_calls"][0]["function"]["name"] != "finish_task":
            raise ValueError("Episode does not end with a finish_task call")
        if len(pairs) > 25:
            raise ValueError(f"Episode exceeds 25-step budget: {len(pairs)}")
        for step, (assistant, expected_tool) in enumerate(pairs, 1):
            calls = assistant["tool_calls"]
            if len(calls) != 1:
                raise ValueError(f"Expected exactly 1 tool call at step {step}")
            call = calls[0]
            function = call["function"]
            name = function["name"]
            row["last_step"] = step
            row["last_tool"] = name
            result = handler.execute(name, json.loads(function["arguments"]))
            if dumps(result) != expected_tool["content"]:
                raise ValueError(f"Step {step} ({name}) tool output diverges from live OdooTools")
            trace.append({"step": step, "call_id": call["id"], "tool": name, "result": result})
        score = grade(task, settings)
        row["exit_code"] = score["exit_code"]
        row["failed_checks"] = [item["expression"] for item in score["checks"] if item["status"] == "FAIL"]
        row["checks"] = score["applicable_count"]
        row["passed"] = score["passed"]
    except Exception as exc:
        row.update(passed=False, error=f"{type(exc).__name__}: {exc}"[:7000])
    finally:
        write_jsonl(work / "tools.jsonl", trace)
    row["seconds"] = round(time.monotonic() - start, 3)
    return row


def report(path, episodes, rows, total, dataset_path):
    current = [rows[episode["task_id"]] for episode in episodes
               if episode["task_id"] in rows and rows[episode["task_id"]]["fingerprint"] == fingerprint(episode)]
    passed = sum(row["passed"] for row in current)
    write_json(path, {"dataset_sha256": hashlib.sha256(dataset_path.read_bytes()).hexdigest(),
                      "odoo_tools_sha256": hashlib.sha256((PHASE / "tools/odoo_tools.py").read_bytes()).hexdigest(),
                      "expected": total, "attempted": len(current), "passed": passed,
                      "complete": passed == total, "tasks": current})


def main():
    parser = argparse.ArgumentParser(description="Replay compiled calls against Odoo, verify exact tool observations, and run the frozen grader")
    parser.add_argument("--dataset", type=Path, default=DATASETS["d1"])
    parser.add_argument("--report", type=Path, default=REPORT)
    parser.add_argument("--pg-container", default="lynx-bench-eval-db-1")
    parser.add_argument("--workers", type=int, choices=range(1, 9), default=4)
    parser.add_argument("--base-port", type=int, default=18069)
    parser.add_argument("--task", action="append", help="Select tasks by numeric prefix or full task directory name")
    parser.add_argument("--resume", action="store_true", help="Skip passing tasks with identical replay fingerprint")
    args = parser.parse_args()
    from odoolib import json2
    import httpx

    if args.report.resolve() == REPORT.resolve() and REPORT.exists():
        parser.error("Frozen report exists. Supply a separate --report path")
    episodes = read_jsonl(args.dataset)
    selected = [
        episode for episode in episodes if not args.task
        or episode["task_id"] in args.task or episode["task_id"][:4] in args.task
    ]
    if not selected:
        raise ValueError("No matching episodes")
    rows = {row["task_id"]: row for row in read_json(args.report)["tasks"]} if args.resume and args.report.exists() else {}
    run_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S") + f"-{os.getpid()}"
    pending = [episode for episode in selected if not (
        episode["task_id"] in rows and rows[episode["task_id"]]["passed"]
        and rows[episode["task_id"]]["fingerprint"] == fingerprint(episode)
    )]

    def finish(result):
        rows[result["task_id"]] = result
        outcome = "PASS" if result["passed"] else str(result.get("error") or result.get("failed_checks")).splitlines()[0][:260]
        print(f"{result['task_id']} {result['seconds']:g}s {outcome}", flush=True)
        report(args.report, episodes, rows, len(episodes), args.dataset)

    def settings(episode, port, database):
        work = PHASE / "work/replay" / run_id / episode["task_id"]
        return subprocess_env(f"http://127.0.0.1:{port}", database, work)

    workers = Queue()
    for number in range(args.workers):
        workers.put(number)

    def worker(episode):
        number = workers.get()
        database = f"bench_worker_{number}"

        def reset():
            if pg(args.pg_container, f"SELECT 1 FROM pg_database WHERE datname = '{database}'"):
                drop_clone(args.pg_container, database)
            return clone(args.pg_container, "bench_empty_base", database)

        try:
            return replay(episode, settings(episode, args.base_port + number, database), reset)
        finally:
            workers.put(number)

    with httpx.Client(limits=httpx.Limits(max_keepalive_connections=16)) as client:
        json2.httpx = client
        with ThreadPoolExecutor(max_workers=args.workers) as pool:
            for future in as_completed([pool.submit(worker, episode) for episode in pending]):
                finish(future.result())
    report(args.report, episodes, rows, len(episodes), args.dataset)
    failures = [episode["task_id"] for episode in selected if not rows[episode["task_id"]]["passed"]]
    print(f"{len(selected) - len(failures)}/{len(selected)} selected tasks passed", flush=True)
    return bool(failures)


if __name__ == "__main__":
    sys.exit(main())
