import argparse
import hashlib
import os
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, datetime, timezone
from pathlib import Path
from queue import Queue

from common import DATASETS, PHASE, split_tasks, write_json, read_json, read_jsonl
from env.setup_eval_task import clone, drop_clone, pg, restart_worker, seed_task, sql_name, subprocess_env

MANIFEST = PHASE / "manifests/eval_templates.json"


def template_name(task):
    return sql_name(f"bench_seed_{task.name[:4]}")


def source_hash(task):
    digest = hashlib.sha256()
    for relative in ("environment/scenario_data.json", "environment/setup_scenario.py", "tacit_policies.json"):
        digest.update((task / relative).read_bytes())
    return digest.hexdigest()


def template_exists(container, name):
    return pg(container, f"SELECT datistemplate AND NOT datallowconn FROM pg_database WHERE datname = '{sql_name(name)}'") == "t"


def freeze_worker(container, worker, template):
    sql_name(worker)
    sql_name(template)
    pg(container, f"ALTER DATABASE {worker} WITH ALLOW_CONNECTIONS false")
    pg(container, f"SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname = '{worker}'")
    pg(container, f"ALTER DATABASE {worker} RENAME TO {template}")
    pg(container, f"ALTER DATABASE {template} WITH IS_TEMPLATE true")


def prebake(task, number, port, container, worker_project, run_root, anchor):
    template = template_name(task)
    worker = f"bench_worker_{number}"
    if pg(container, f"SELECT 1 FROM pg_database WHERE datname = '{template}'"):
        raise ValueError(f"Template {template} already exists. Use the managed same-day manifest.")
    if pg(container, f"SELECT 1 FROM pg_database WHERE datname = '{worker}'"):
        drop_clone(container, worker)
    start = time.monotonic()
    seconds = clone(container, "bench_empty_base", worker)
    settings = subprocess_env(f"http://127.0.0.1:{port}", worker, run_root / task.name)
    restart_worker(worker_project, number, settings)
    brief = seed_task(task, settings, when=anchor)
    if not brief.endswith(f"anchor_date={anchor.isoformat()}"):
        raise ValueError("Seed date changed while building templates; rerun the affected day")
    freeze_worker(container, worker, template)
    if not template_exists(container, template):
        raise RuntimeError(f"Database {template} did not freeze")
    return {
        "database": template, "anchor_date": anchor.isoformat(), "source_sha256": source_hash(task),
        "clone_seconds": seconds, "seed_and_setup_seconds": round(time.monotonic() - start, 3),
    }


def main():
    parser = argparse.ArgumentParser(description="Prebake the frozen evaluation tasks into read-only PostgreSQL templates")
    parser.add_argument("--pg-container", default="lynx-bench-eval-db-1")
    parser.add_argument("--worker-project", default="lynx-bench-eval")
    parser.add_argument("--workers", type=int, choices=range(1, 9), default=4)
    parser.add_argument("--worker-offset", type=int, choices=range(8), default=0)
    parser.add_argument("--base-port", type=int, default=18069)
    parser.add_argument("--manifest", type=Path)
    parser.add_argument("--split", choices=("train", "eval"), default="eval")
    parser.add_argument("--task", action="append")
    args = parser.parse_args()
    if args.worker_offset + args.workers > 8:
        parser.error("Worker range must end at 7 or earlier")
    tasks = split_tasks(args.split)
    args.manifest = args.manifest or PHASE / f"manifests/{args.split}_templates.json"
    if len(tasks) != {"eval": 80, "train": 60}[args.split]:
        raise ValueError("Invalid split size")
    if args.split == "train" and args.manifest.resolve() == MANIFEST.resolve():
        parser.error("Training templates need a separate manifest")
    selected = [task for task in tasks if not args.task or task.name in args.task or task.name[:4] in args.task]
    if not selected:
        raise ValueError("No matching evaluation tasks")
    today = datetime.now(timezone.utc).date()
    anchors = {task.name: today for task in tasks}
    if args.split == "train":
        anchors = {ep["task_id"]: date.fromisoformat(ep["messages"][1]["content"].rsplit("anchor_date=", 1)[1])
                   for ep in read_jsonl(DATASETS["d2"])}
    existing = read_json(args.manifest) if args.manifest.exists() else {}
    if set(existing) - {t.name for t in tasks}:
        raise ValueError("Manifest contains tasks outside selected split")
    pending = []
    for task in selected:
        row = existing.get(task.name)
        if not row:
            pending.append(task)
            continue
        if (
            row["source_sha256"] != source_hash(task)
            or date.fromisoformat(row["anchor_date"]) != anchors[task.name]
            or not template_exists(args.pg_container, row["database"])
        ):
            raise ValueError(f"Stale template metadata for {task.name}; start a fresh evaluation Compose data directory")
    workers = Queue()
    for index in range(args.worker_offset, args.worker_offset + args.workers):
        workers.put(index)
    run_root = PHASE / "work/prebake" / f"{today.isoformat()}-{os.getpid()}"

    def work(task):
        num = workers.get()
        try:
            return prebake(task, num, args.base_port + num, args.pg_container, args.worker_project, run_root, anchors[task.name])
        finally:
            workers.put(num)

    failed = []
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        futures = {pool.submit(work, task): task for task in pending}
        for future in as_completed(futures):
            task = futures[future]
            try:
                existing[task.name] = future.result()
            except Exception as exc:
                failed.append(task.name)
                print(f"{task.name}: {type(exc).__name__}: {exc}", flush=True)
                continue
            write_json(args.manifest, dict(sorted(existing.items())))
            print(f"{task.name} {existing[task.name]['seed_and_setup_seconds']}s", flush=True)
    print(f"{len(existing)}/{len(tasks)} {args.split} templates ready")
    if failed:
        raise SystemExit(f"{len(failed)} templates failed; successful rows retained in {args.manifest}")


if __name__ == "__main__":
    main()
