import json
import os
import re
import tempfile
from datetime import UTC, datetime
from pathlib import Path

PHASE = Path(__file__).resolve().parent
ROOT = Path(os.environ.get("LYNX_BENCH_ROOT", PHASE)).resolve()
TASKS = ROOT / "tasks"
DATASETS = {
    "d1": PHASE / "datasets/d1_lynx_distilled.jsonl",
    "d2": PHASE / "datasets/d2_raw_action.jsonl",
    "d3": PHASE / "datasets/d3_posthoc_cot.jsonl",
}
TASK_NAME = re.compile(r"[0-9]{4}_(easy|medium|hard)_[0-9]{2}_[a-z0-9_]+")


def dumps(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def read_jsonl(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]


def atomic_text(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        mode="w", encoding="utf-8", newline="", dir=path.parent, delete=False
    ) as handle:
        scratch = Path(handle.name)
        try:
            handle.write(value)
            handle.flush()
            scratch.replace(path)
        finally:
            scratch.unlink(missing_ok=True)


def write_json(path, value):
    atomic_text(path, json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n")


def write_jsonl(path, records):
    atomic_text(path, "".join(dumps(record) + "\n" for record in records))


def split_tasks(name, tasks=TASKS):
    ids = (tasks / f"splits/{name}.txt").read_text(encoding="utf-8").splitlines()
    if len(ids) != len(set(ids)) or any(not TASK_NAME.fullmatch(task) for task in ids):
        raise ValueError(f"Invalid {name} split")
    return [tasks / task for task in ids]


def anchor_date(sentinel=None):
    if sentinel is None:
        sentinel = os.environ.get("ODOO_SETUP_SENTINEL")
    if sentinel:
        return datetime.fromtimestamp(Path(sentinel).stat().st_mtime, UTC).date()
    return datetime.now(UTC).date()
