"""Compute paired seed=42 closed-book statistics, policy-group breakdowns, and pre-registered D1-v2 gate checks."""

from __future__ import annotations

import argparse
from collections import defaultdict
import json
from math import comb
from pathlib import Path
import random
from statistics import fmean
import sys

PHASE = Path(__file__).resolve().parents[1]
if str(PHASE) not in sys.path:
    sys.path.insert(0, str(PHASE))

BOOTSTRAP_REPLICATES = 10_000
BOOTSTRAP_SEED = 42
FROZEN_CONTRACT_SHA = "e1b5f1e92a0b28423e1dcafad9e6480ce2930cd4c2963731f6bb9874e3e78c02"
EXPECTED_V2_ADAPTER_SHA = "c1f1d5a0c6b8593faea2f49defe98eca9528b075578130b1b628e8f054b3d491"


def exact_mcnemar_p(b: int, c: int) -> float:
    n = b + c
    if n == 0:
        return 1.0
    return min(1.0, 2.0 * sum(comb(n, k) for k in range(min(b, c) + 1)) / (2 ** n))


def percentile(sorted_vals: list[float], p: float) -> float:
    pos = p * (len(sorted_vals) - 1)
    lo = int(pos)
    hi = min(lo + 1, len(sorted_vals) - 1)
    return sorted_vals[lo] + (pos - lo) * (sorted_vals[hi] - sorted_vals[lo])


def frozen_eval_ids() -> set[str]:
    split_file = PHASE / "tasks/splits/eval.txt"
    ids = {line.strip() for line in split_file.read_text(encoding="utf-8").splitlines() if line.strip()}
    if len(ids) != 80:
        raise ValueError(f"Expected 80 frozen eval tasks in {split_file}, got {len(ids)}")
    return ids


def load_jsonl_map(path: Path, expected_ids: set[str]) -> dict[str, dict]:
    raw_lines = [line for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    if len(raw_lines) != 80:
        raise ValueError(f"Expected exactly 80 non-empty lines in {path}, got {len(raw_lines)}")
    rows = {}
    for line in raw_lines:
        r = json.loads(line)
        tid = r["task_id"]
        if tid in rows:
            raise ValueError(f"Duplicate task_id {tid} in {path}")
        rows[tid] = r
    if set(rows.keys()) != expected_ids:
        missing = sorted(expected_ids - set(rows.keys()))
        extra = sorted(set(rows.keys()) - expected_ids)
        raise ValueError(f"Task set mismatch in {path}: missing={missing}, extra={extra}")
    return rows


def verify_v2_run_provenance(g4_v2_jsonl: Path) -> dict:
    run_path = g4_v2_jsonl.with_suffix(".run.json")
    if not run_path.is_file():
        raise ValueError(f"Missing provenance file: {run_path}")
    meta = json.loads(run_path.read_text(encoding="utf-8"))
    if meta.get("contract_sha256") != FROZEN_CONTRACT_SHA:
        raise ValueError(f"Contract SHA mismatch: {meta.get('contract_sha256')} != {FROZEN_CONTRACT_SHA}")
    if meta.get("adapter_sha256") != EXPECTED_V2_ADAPTER_SHA:
        raise ValueError(f"Adapter SHA mismatch: {meta.get('adapter_sha256')} != {EXPECTED_V2_ADAPTER_SHA}")
    served_model = (meta.get("config") or {}).get("model")
    if served_model != "d1-v2-s42":
        raise ValueError(f"Expected served model 'd1-v2-s42', got {served_model!r}")
    return {
        "run_json": str(run_path),
        "contract_sha256": meta["contract_sha256"],
        "adapter_sha256": meta["adapter_sha256"],
        "served_model": served_model,
    }


def task_metrics(row: dict) -> dict:
    infra_err = (not row["checks"]) or (row.get("error") not in (None, "tool_step_limit"))
    if infra_err:
        raise ValueError(f"Infrastructure error present in {row['task_id']}: error={row.get('error')!r}")
    app_all = []
    tacit_pass = 0
    tacit_app = 0
    by_group = defaultdict(lambda: [0, 0])
    by_check = defaultdict(lambda: [0, 0])
    for chk in row["checks"]:
        st = chk["status"]
        if st == "NA":
            continue
        if st not in ("PASS", "FAIL"):
            raise ValueError(f"Unexpected status {st!r} in {row['task_id']}")
        ok = int(st == "PASS")
        app_all.append(ok)
        by_check[chk["name"]][0] += ok
        by_check[chk["name"]][1] += 1
        if chk.get("tacit_policy"):
            tacit_pass += ok
            tacit_app += 1
            grp = chk.get("policy_group") or "other"
            by_group[grp][0] += ok
            by_group[grp][1] += 1
    return {
        "task_id": row["task_id"],
        "difficulty": row["difficulty"],
        "archetype": row["archetype"],
        "strict": int(bool(row["strict_pass"])),
        "rubric": fmean(app_all) if app_all else 0.0,
        "tacit_pass": tacit_pass,
        "tacit_app": tacit_app,
        "tacit_task_rate": (tacit_pass / tacit_app) if tacit_app else 0.0,
        "steps_used": row["steps_used"],
        "step_limit": int(row.get("error") == "tool_step_limit"),
        "infra_err": 0,
        "by_group": dict(by_group),
        "by_check": dict(by_check),
    }


def summarize_single(rows_map: dict[str, dict]) -> dict:
    items = [task_metrics(rows_map[tid]) for tid in sorted(rows_map)]
    tp = sum(x["tacit_pass"] for x in items)
    ta = sum(x["tacit_app"] for x in items)
    easy = [x for x in items if x["difficulty"] == "easy"]
    med = [x for x in items if x["difficulty"] == "medium"]

    group_totals = defaultdict(lambda: [0, 0])
    check_totals = defaultdict(lambda: [0, 0])
    dp_a = [0, 0]
    dp_b = [0, 0]
    for x in items:
        for g, (p, a) in x["by_group"].items():
            group_totals[g][0] += p
            group_totals[g][1] += a
        for cname, (cp, ca) in x["by_check"].items():
            check_totals[cname][0] += cp
            check_totals[cname][1] += ca
        if "downpayment_invoice_amount_matches_policy" in x["by_check"]:
            cp, ca = x["by_check"]["downpayment_invoice_amount_matches_policy"]
            if "fixed_downpayment" in x["archetype"]:
                dp_a[0] += cp
                dp_a[1] += ca
            elif "percentage_downpayment" in x["archetype"]:
                dp_b[0] += cp
                dp_b[1] += ca

    dp_p, dp_total = check_totals.get("downpayment_invoice_amount_matches_policy", [0, 0])
    return {
        "tasks": len(items),
        "tacit_policy_pass_rate": tp / ta if ta else 0.0,
        "tacit_passes": tp,
        "tacit_checks": ta,
        "rubric_score": {
            "overall": fmean(x["rubric"] for x in items),
            "easy": fmean(x["rubric"] for x in easy),
            "medium": fmean(x["rubric"] for x in med),
        },
        "by_difficulty": {
            "easy": {
                "count": len(easy),
                "tacit_policy_pass_rate": sum(x["tacit_pass"] for x in easy) / sum(x["tacit_app"] for x in easy),
                "rubric_score": fmean(x["rubric"] for x in easy),
                "strict_pass_count": sum(x["strict"] for x in easy),
                "strict_pass_at_1": fmean(x["strict"] for x in easy),
            },
            "medium": {
                "count": len(med),
                "tacit_policy_pass_rate": sum(x["tacit_pass"] for x in med) / sum(x["tacit_app"] for x in med),
                "rubric_score": fmean(x["rubric"] for x in med),
                "strict_pass_count": sum(x["strict"] for x in med),
                "strict_pass_at_1": fmean(x["strict"] for x in med),
            },
        },
        "strict_pass_count": sum(x["strict"] for x in items),
        "strict_pass_at_1": fmean(x["strict"] for x in items),
        "avg_steps": fmean(x["steps_used"] for x in items),
        "step_limit_count": sum(x["step_limit"] for x in items),
        "infrastructure_errors": 0,
        "downpayment_invoice_amount_matches_policy": {
            "passed": dp_p,
            "applicable": dp_total,
            "rate": (dp_p / dp_total) if dp_total else 0.0,
            "tier_dp_a_fixed": {"passed": dp_a[0], "applicable": dp_a[1], "rate": dp_a[0] / dp_a[1] if dp_a[1] else 0.0},
            "tier_dp_b_percent": {"passed": dp_b[0], "applicable": dp_b[1], "rate": dp_b[0] / dp_b[1] if dp_b[1] else 0.0},
        },
        "policy_groups": {
            g: {"passed": p, "applicable": a, "rate": p / a if a else 0.0}
            for g, (p, a) in sorted(group_totals.items())
        },
        "key_checks": {
            c: {"passed": p, "applicable": a, "rate": p / a if a else 0.0}
            for c, (p, a) in sorted(check_totals.items())
        },
    }


def paired_compare(first_name: str, first_map: dict[str, dict], second_name: str, second_map: dict[str, dict]) -> dict:
    tids = sorted(first_map)
    a_items = [task_metrics(first_map[t]) for t in tids]
    b_items = [task_metrics(second_map[t]) for t in tids]

    b_strict = sum(a["strict"] == 1 and b["strict"] == 0 for a, b in zip(a_items, b_items))
    c_strict = sum(b["strict"] == 1 and a["strict"] == 0 for a, b in zip(a_items, b_items))
    both_strict = sum(a["strict"] == 1 and b["strict"] == 1 for a, b in zip(a_items, b_items))

    b_tacit_chk = 0
    c_tacit_chk = 0
    both_tacit_chk = 0
    shared_tacit_total = 0
    for t in tids:
        chks_a = first_map[t]["checks"]
        chks_b = second_map[t]["checks"]
        if len(chks_a) != len(chks_b) or [c["name"] for c in chks_a] != [c["name"] for c in chks_b]:
            raise ValueError(f"Verifier check schema/order mismatch on {t} between {first_name} and {second_name}")
        for ca_i, cb_i in zip(chks_a, chks_b):
            if ca_i.get("tacit_policy") and ca_i["status"] != "NA" and cb_i["status"] != "NA":
                shared_tacit_total += 1
                pa = ca_i["status"] == "PASS"
                pb = cb_i["status"] == "PASS"
                if pa and pb:
                    both_tacit_chk += 1
                elif pa and not pb:
                    b_tacit_chk += 1
                elif pb and not pa:
                    c_tacit_chk += 1

    rng = random.Random(BOOTSTRAP_SEED)
    idx_all = list(range(len(tids)))
    tacit_pooled_diffs = []
    tacit_task_diffs = []
    rubric_diffs = []
    strict_diffs = []
    for _ in range(BOOTSTRAP_REPLICATES):
        samp = rng.choices(idx_all, k=len(idx_all))
        tp_a = sum(a_items[i]["tacit_pass"] for i in samp)
        ta_a = sum(a_items[i]["tacit_app"] for i in samp)
        tp_b = sum(b_items[i]["tacit_pass"] for i in samp)
        ta_b = sum(b_items[i]["tacit_app"] for i in samp)
        tacit_pooled_diffs.append((tp_a / ta_a) - (tp_b / ta_b))
        tacit_task_diffs.append(fmean(a_items[i]["tacit_task_rate"] - b_items[i]["tacit_task_rate"] for i in samp))
        rubric_diffs.append(fmean(a_items[i]["rubric"] - b_items[i]["rubric"] for i in samp))
        strict_diffs.append(fmean(a_items[i]["strict"] - b_items[i]["strict"] for i in samp))

    tacit_pooled_diffs.sort()
    tacit_task_diffs.sort()
    rubric_diffs.sort()
    strict_diffs.sort()

    obs_tacit_a = sum(x["tacit_pass"] for x in a_items) / sum(x["tacit_app"] for x in a_items)
    obs_tacit_b = sum(x["tacit_pass"] for x in b_items) / sum(x["tacit_app"] for x in b_items)
    obs_tacit_task_diff = fmean(a["tacit_task_rate"] - b["tacit_task_rate"] for a, b in zip(a_items, b_items))
    obs_rub_diff = fmean(a["rubric"] - b["rubric"] for a, b in zip(a_items, b_items))
    obs_str_diff = fmean(a["strict"] - b["strict"] for a, b in zip(a_items, b_items))

    t_hi = sum(a["tacit_task_rate"] > b["tacit_task_rate"] for a, b in zip(a_items, b_items))
    t_lo = sum(b["tacit_task_rate"] > a["tacit_task_rate"] for a, b in zip(a_items, b_items))

    return {
        "first": first_name,
        "second": second_name,
        "task_pairs": len(tids),
        "mcnemar_strict": {
            "both_pass": both_strict,
            "first_only_pass": b_strict,
            "second_only_pass": c_strict,
            "neither_pass": len(tids) - both_strict - b_strict - c_strict,
            "p_value": exact_mcnemar_p(b_strict, c_strict),
        },
        "task_sign_test_tacit_rate": {
            "first_higher_tasks": t_hi,
            "second_higher_tasks": t_lo,
            "tied_tasks": len(tids) - t_hi - t_lo,
            "p_value": exact_mcnemar_p(t_hi, t_lo),
        },
        "shared_tacit_check_discordant": {
            "shared_checks": shared_tacit_total,
            "both_pass": both_tacit_chk,
            "first_only_pass": b_tacit_chk,
            "second_only_pass": c_tacit_chk,
        },
        "tacit_pooled_delta": {
            "difference": obs_tacit_a - obs_tacit_b,
            "ci_95": [percentile(tacit_pooled_diffs, 0.025), percentile(tacit_pooled_diffs, 0.975)],
        },
        "tacit_task_mean_delta": {
            "difference": obs_tacit_task_diff,
            "ci_95": [percentile(tacit_task_diffs, 0.025), percentile(tacit_task_diffs, 0.975)],
        },
        "rubric_score_delta": {
            "difference": obs_rub_diff,
            "ci_95": [percentile(rubric_diffs, 0.025), percentile(rubric_diffs, 0.975)],
        },
        "strict_pass_at_1_delta": {
            "difference": obs_str_diff,
            "ci_95": [percentile(strict_diffs, 0.025), percentile(strict_diffs, 0.975)],
        },
    }


def evaluate_preregistered_gates(g4_v2_summary: dict, g3_summary: dict) -> dict:
    tacit_v2 = g4_v2_summary["tacit_policy_pass_rate"]
    tacit_g3 = g3_summary["tacit_policy_pass_rate"]
    rubric_v2 = g4_v2_summary["rubric_score"]["overall"]
    rubric_g3 = g3_summary["rubric_score"]["overall"]
    dp_info = g4_v2_summary["downpayment_invoice_amount_matches_policy"]
    step_lim = g4_v2_summary["step_limit_count"]
    infra = g4_v2_summary["infrastructure_errors"]

    gates = {
        "tacit_at_least_80pct": {
            "passed": tacit_v2 >= 0.80,
            "observed": tacit_v2,
            "target": ">= 0.8000",
        },
        "tacit_beats_g3_by_3pp": {
            "passed": (tacit_v2 - tacit_g3) >= 0.03,
            "observed_delta": tacit_v2 - tacit_g3,
            "target": ">= +0.0300",
        },
        "rubric_at_least_82pct": {
            "passed": rubric_v2 >= 0.82,
            "observed": rubric_v2,
            "target": ">= 0.8200",
        },
        "rubric_beats_g3_by_2pp": {
            "passed": (rubric_v2 - rubric_g3) >= 0.02,
            "observed_delta": rubric_v2 - rubric_g3,
            "target": ">= +0.0200",
        },
        "downpayment_policy_at_least_28_of_56": {
            "passed": dp_info["applicable"] == 56 and dp_info["passed"] >= 28,
            "observed": f"{dp_info['passed']}/{dp_info['applicable']} (DP_A={dp_info['tier_dp_a_fixed']['passed']}/{dp_info['tier_dp_a_fixed']['applicable']}, DP_B={dp_info['tier_dp_b_percent']['passed']}/{dp_info['tier_dp_b_percent']['applicable']})",
            "target": ">= 28/56 (exact 56 applicable)",
        },
        "step_limit_at_most_15_of_80": {
            "passed": step_lim <= 15,
            "observed": step_lim,
            "target": "<= 15",
        },
        "zero_infrastructure_errors": {
            "passed": infra == 0,
            "observed": infra,
            "target": "== 0",
        },
    }
    gates["all_passed"] = all(v["passed"] for v in gates.values())
    return gates


def format_markdown(report: dict) -> str:
    def pct(x: float) -> str:
        return f"{x * 100:.2f}%"

    def fmt_delta(d: dict) -> str:
        lo, hi = d["ci_95"]
        return f"{d['difference'] * 100:+.2f} [{lo * 100:+.2f}, {high_or(hi)}]"

    def high_or(hi: float) -> str:
        return f"{hi * 100:+.2f}"

    lines = [
        "# ERP-Bench Phase 2 (`seed=42`) Closed-Book Evaluation Report — `G4_s42 (D1-v2)`",
        "",
        "## 1. Main Metrics (`80` Paired Closed-Book Tasks: `50` Easy + `30` Medium)",
        "",
        "| Group | Supervision Slice | Tacit Policy Pass Rate | Rubric (Overall) | Easy (n=50) | Medium (n=30) | Strict Pass@1 | DP Total (`DP_A` / `DP_B`) | Avg Steps | Step-Limit (`25`) |",
        "| :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    labels = {
        "G0": "`Qwen3.5-9B` Zero-Shot",
        "G1": "`codex/gpt-6.2-sol` Zero-Shot",
        "G2_s42": "**D2** (`0/1,162` thoughts)",
        "G4_v1_s42": "**D1-v1** (`152` sparse + `1,010` silent)",
        "G3_s42": "**D3** (`1,102` causal post-hoc CoT)",
        "G4_v2_s42": "**D1-v2** (`1,102` Lynx grounded policy CoT)",
    }
    for key in ("G0", "G1", "G2_s42", "G4_v1_s42", "G3_s42", "G4_v2_s42"):
        if key not in report["runs"]:
            continue
        r = report["runs"][key]
        dp = r["downpayment_invoice_amount_matches_policy"]
        dpa = dp["tier_dp_a_fixed"]
        dpb = dp["tier_dp_b_percent"]
        lines.append(
            f"| **{key}** | {labels.get(key, key)} | "
            f"{pct(r['tacit_policy_pass_rate'])} ({r['tacit_passes']}/{r['tacit_checks']}) | "
            f"{pct(r['rubric_score']['overall'])} | {pct(r['rubric_score']['easy'])} | {pct(r['rubric_score']['medium'])} | "
            f"{pct(r['strict_pass_at_1'])} ({r['strict_pass_count']}/80) | "
            f"{dp['passed']}/{dp['applicable']} (`{dpa['passed']}/{dpa['applicable']}` / `{dpb['passed']}/{dpb['applicable']}`) | "
            f"{r['avg_steps']:.2f} | {r['step_limit_count']} |"
        )
    lines.extend([
        "",
        "## 2. Paired Head-to-Head Comparisons (`10,000` Task-Cluster Bootstrap Replicates, `seed=42`)",
        "",
        "| Comparison | Tacit Pooled Δ, pp (95% CI) | Tacit Task Sign (+ / - / p) | Rubric Δ, pp (95% CI) | Strict Pass@1 Δ, pp (95% CI) | Strict McNemar (+ / - / p) |",
        "| :--- | ---: | ---: | ---: | ---: | ---: |",
    ])
    for c in report["comparisons"]:
        ts = c["task_sign_test_tacit_rate"]
        ms = c["mcnemar_strict"]
        lines.append(
            f"| **{c['first']} vs {c['second']}** | {fmt_delta(c['tacit_pooled_delta'])} | "
            f"+{ts['first_higher_tasks']} / -{ts['second_higher_tasks']} (p={ts['p_value']:.4g}) | "
            f"{fmt_delta(c['rubric_score_delta'])} | {fmt_delta(c['strict_pass_at_1_delta'])} | "
            f"+{ms['first_only_pass']} / -{ms['second_only_pass']} (p={ms['p_value']:.4g}) |"
        )
    if "preregistered_gates" in report:
        lines.extend(["", "## 3. Pre-Registered Engineering Targets (`d1_v2_plan.md`)", ""])
        for gname, gval in report["preregistered_gates"].items():
            if gname == "all_passed":
                continue
            status = "PASS" if gval["passed"] else "FAIL"
            obs = gval.get("observed", gval.get("observed_delta"))
            if isinstance(obs, float):
                obs = f"{obs * 100:.2f}%"
            lines.append(f"- **{gname}**: `{status}` (observed `{obs}`, target `{gval['target']}`)")
    lines.append("")
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--g4-v2-jsonl",
        type=Path,
        default=PHASE / "reports/eval-causal-d1v2-s42/G4_s42.jsonl",
        help="Path to G4_s42.jsonl from D1-v2 eval",
    )
    parser.add_argument("--out-json", type=Path, required=True)
    parser.add_argument("--out-md", type=Path, required=True)
    args = parser.parse_args()

    expected_ids = frozen_eval_ids()
    sources = {
        "G0": PHASE / "reports/eval/G0.jsonl",
        "G1": PHASE / "reports/eval/G1.jsonl",
        "G2_s42": PHASE / "reports/eval-causal-s42/G2_s42.jsonl",
        "G3_s42": PHASE / "reports/eval-causal-s42/G3_s42.jsonl",
    }
    g4_v1_path = PHASE / "reports/eval-causal-s42/G4_s42.jsonl"
    if g4_v1_path.is_file():
        sources["G4_v1_s42"] = g4_v1_path
    provenance = None
    if args.g4_v2_jsonl:
        provenance = verify_v2_run_provenance(args.g4_v2_jsonl)
        sources["G4_v2_s42"] = args.g4_v2_jsonl

    loaded = {k: load_jsonl_map(p, expected_ids) for k, p in sources.items()}
    summaries = {k: summarize_single(m) for k, m in loaded.items()}

    pairs = [
        ("G3_s42", "G2_s42"),
        ("G3_s42", "G0"),
    ]
    if "G4_v2_s42" in loaded:
        pairs = [
            ("G4_v2_s42", "G3_s42"),
            ("G4_v2_s42", "G2_s42"),
            ("G4_v2_s42", "G0"),
            ("G4_v2_s42", "G1"),
            ("G3_s42", "G2_s42"),
        ]
        if "G4_v1_s42" in loaded:
            pairs.insert(3, ("G4_v2_s42", "G4_v1_s42"))
    elif "G4_v1_s42" in loaded:
        pairs.insert(0, ("G3_s42", "G4_v1_s42"))

    comparisons = [paired_compare(a, loaded[a], b, loaded[b]) for a, b in pairs]
    report = {
        "tasks": 80,
        "bootstrap": {"replicates": BOOTSTRAP_REPLICATES, "seed": BOOTSTRAP_SEED, "confidence_level": 0.95},
        "v2_provenance": provenance,
        "runs": summaries,
        "comparisons": comparisons,
    }
    if "G4_v2_s42" in summaries:
        report["preregistered_gates"] = evaluate_preregistered_gates(summaries["G4_v2_s42"], summaries["G3_s42"])

    args.out_json.parent.mkdir(parents=True, exist_ok=True)
    args.out_md.parent.mkdir(parents=True, exist_ok=True)
    args.out_json.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    args.out_md.write_text(format_markdown(report), encoding="utf-8")
    print(f"Wrote {args.out_json} and {args.out_md}")


if __name__ == "__main__":
    main()
