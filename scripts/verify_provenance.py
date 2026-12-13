"""Verify cryptographic provenance across all 140 tasks, SFT datasets, rule bank, eval contract, and v1 reports."""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from common import DATASETS, dumps, read_json, read_jsonl, split_tasks
from compiler.d1_v2_projection import compile_rule_bank
from tools.schema import SYSTEM_MESSAGE, TOOLS

MAX_STEPS = 25


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def strip_reasoning(episodes: list[dict]) -> list[dict]:
    cleaned = []
    for ep in episodes:
        msgs = []
        for msg in ep["messages"]:
            m = {k: v for k, v in msg.items() if k != "reasoning_content"}
            msgs.append(m)
        cleaned.append({"task_id": ep["task_id"], "messages": msgs})
    return cleaned


def main() -> int:
    prov = read_json(ROOT / "manifests/provenance.json")

    # 1. Verify all 140 task files against tasks/dataset_manifest.json
    manifest = read_json(ROOT / "tasks/dataset_manifest.json")
    train_ids = {t.name for t in split_tasks("train")}
    eval_ids = {t.name for t in split_tasks("eval")}
    assert len(train_ids) == 60 and len(eval_ids) == 80 and train_ids.isdisjoint(eval_ids)
    checked_task_files = 0
    for entry in manifest["tasks"]:
        tid = entry["task_id"]
        assert entry["split"] == ("train" if tid in train_ids else "eval")
        task_dir = ROOT / "tasks" / tid
        for rel, expected_sha in entry["sha256"].items():
            actual = sha256_file(task_dir / rel)
            if actual != expected_sha:
                raise SystemExit(f"Task hash mismatch: {tid}/{rel} ({actual} != {expected_sha})")
            checked_task_files += 1
    print(f"[PASS] 140 tasks verified ({checked_task_files} files match tasks/dataset_manifest.json, 60/80 disjoint)")

    # 2. Verify eval contract SHA-256
    contract_sha = hashlib.sha256(dumps([SYSTEM_MESSAGE, TOOLS, MAX_STEPS, 0.0]).encode("utf-8")).hexdigest()
    assert contract_sha == prov["eval_contract"]["sha256"], f"eval_contract mismatch: {contract_sha}"
    print(f"[PASS] Eval contract SHA-256 matches: {contract_sha}")

    # 3. Verify rule bank SHA-256
    d1_v1 = read_jsonl(ROOT / "datasets/archive/d1_v1_sparse_silent.jsonl")
    rb = compile_rule_bank(d1_v1)
    assert rb["sha256"] == prov["rule_bank"]["sha256"], f"rule_bank mismatch: {rb['sha256']}"
    print(f"[PASS] Rule bank SHA-256 matches: {rb['sha256']}")

    # 4. Verify D1 / D2 / D3 dataset SHA-256 and byte-identical action/observation invariant
    loaded = {}
    for key, ds_key in (("d1", "d1_lynx_distilled"), ("d2", "d2_raw_action"), ("d3", "d3_posthoc_cot")):
        path = DATASETS[key]
        actual = sha256_file(path)
        expected = prov["datasets"][ds_key]["sha256"]
        assert actual == expected, f"{ds_key} hash mismatch: {actual} != {expected}"
        loaded[key] = read_jsonl(path)
    assert strip_reasoning(loaded["d1"]) == strip_reasoning(loaded["d2"]) == strip_reasoning(loaded["d3"])
    print("[PASS] D1 / D2 / D3 SHA-256 verified and strip_reasoning(D1) == D2 == strip_reasoning(D3)")

    # 5. Verify official 5-group eval reports & provenance metadata
    eval_paths = {
        "G0": ROOT / "reports/eval/G0.jsonl",
        "G1": ROOT / "reports/eval/G1.jsonl",
        "G2_s42": ROOT / "reports/eval-causal-s42/G2_s42.jsonl",
        "G3_s42": ROOT / "reports/eval-causal-s42/G3_s42.jsonl",
        "G4_s42": ROOT / "reports/eval-causal-d1v2-s42/G4_s42.jsonl",
    }
    for group, path in eval_paths.items():
        rows = read_jsonl(path)
        assert len(rows) == 80 and {r["task_id"] for r in rows} == eval_ids
        assert all(r["checks"] and r["error"] in (None, "tool_step_limit") for r in rows)
        run_meta = read_json(path.with_suffix(".run.json"))
        assert run_meta["contract_sha256"] == prov["eval_contract"]["sha256"]
        if group in prov["checkpoints_seed42"]:
            expected_adapter = prov["checkpoints_seed42"][group]["adapter_sha256"]
            assert run_meta["adapter_sha256"] == expected_adapter, f"{group} adapter mismatch"
    print("[PASS] All 5 official leaderboard groups (400 eval episodes, 0 infra errors) verified")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
