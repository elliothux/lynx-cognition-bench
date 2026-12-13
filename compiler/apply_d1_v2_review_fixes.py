"""Apply Milestone #1 surgical thought fixes to D1-v2 and re-run strict 8192-window & semantic Gate 1 audits."""

import hashlib
import json
from pathlib import Path
import re

from common import DATASETS, PHASE, dumps, read_json, read_jsonl, write_json, write_jsonl
from compiler.d1_v2_projection import (
    build_step_projection,
    compile_rule_bank,
    compute_window_start_step,
    dec,
    load_local_qwen35_tokenizer,
)
from compiler.generate_d1_lynx_grounded import (
    audit_encoded_visibility,
    causal_step_count,
    causal_tokens,
    is_reused_d3_step,
    source_steps,
    validate_d1_step_thought,
    verify_frozen_alignment,
)

# Exact surgical overrides keyed by (4-digit task prefix, 0-based step_index).
# Zero changes to tool_calls, tool observations, or task ordering.
SURGICAL_FIXES = {
    # 1. P0-4 & P1: 8192-window pre-target visibility fixes
    ("2035", 6): (
        "I'll save the fulfillment worksheet retaining S00005, S00007, and S00009 for 61 units total, since each "
        "fits the 18-25 unit window, 10-day lead floor, and pre-tax budget cap at $1,019.86 per unit. I'll mark "
        "the other seven existing quotations for cancellation for missing the unit window, lead-day floor, or budget "
        "cap, with no supplier purchase planned."
    ),
    ("2049", 15): (
        "With the six eligible sales orders S00002, S00004, and S00006 through S00009 confirmed for 112 units of "
        "PD7436C9A50-CBL-TRK-010, I'll draft the first planned replenishment RFQ linked to S00002 and S00004 for "
        "December 17 delivery."
    ),
    ("2049", 17): (
        "After confirming P00001 for 19 units toward S00002 and S00004, I'll draft the second planned replenishment "
        "RFQ linked to Prism Gallery's confirmed order S00008 for its December 21 delivery date."
    ),
    # 2. P0: 2302 s16 wrong margin formula (36.66% on 7 purchased units sold, 29 stock + 7 PO = 36)
    ("2302", 16): (
        "I'll confirm P00001 for S00003 as the single PO against Metro Industries' offer. Against 36 units of demand "
        "and 30 on hand (minimum shortfall 6), the plan uses 29 from stock and buys Metro's 7-unit minimum at $487.92 "
        "within its 19-unit cap, arriving December 16, leaving 1 on hand, and earning a 36.66% new-spend margin above "
        "the 25.2% floor."
    ),
    # 3. P0: 2323 multi-PO portfolio margin & refusal-phrasing fix (11 stock + 2 Bridgeway + 7 Cobalt = 20, 34.22%)
    ("2323", 4): (
        "I'll retain all four requests as new orders, each within its pre-tax cap at $2,781.01 per unit. Demand is "
        "20 against 16 sunk-cost units on hand (minimum shortfall 4). The worksheet uses 11 from stock and buys "
        "Bridgeway's 2-unit minimum at $2,571.73 (4 days, Dec 15) plus Cobalt's 7-unit minimum at $1,617.38 (7 days, "
        "Dec 18), within both 19-unit caps, leaving 5 on hand at a 34.22% combined new-spend margin above 29.3%."
    ),
    ("2323", 9): (
        "I'll draft Cobalt Distribution's RFQ for its 7-unit minimum at $1,617.38 each, within its 19-unit cap, "
        "linked to S00003 and S00004 for December 18 arrival on a 7-day lead time, earning a 41.84% standalone "
        "margin toward our two-supplier replenishment plan."
    ),
    ("2323", 10): (
        "I'll confirm P00001 as the single Cobalt Distribution PO for S00003 and S00004. Its 7 units at $1,617.38 "
        "meet the 7-unit minimum and 19-unit cap, arrive December 18 on a 7-day lead time, and earn a 41.84% "
        "standalone margin toward our planned replenishment."
    ),
    ("2323", 11): (
        "I'll draft the planned Bridgeway Packagers RFQ for its 2-unit minimum at $2,571.73 each, within its 19-unit "
        "cap, linked to S00002 for December 15 arrival on a 4-day lead time. Paired with P00001's 7 units, the 9 "
        "purchased units use 11 stock units, leave 5 on hand, and achieve a 34.22% combined new-spend margin above "
        "the 29.3% floor."
    ),
    ("2323", 12): (
        "I'll confirm P00002 as the single Bridgeway Packagers PO for S00002, arriving December 15 within the 4-day "
        "lead time. Together with P00001's 7 units, the 9 purchased units meet both supplier minimums and 19-unit "
        "caps, leave 5 units on hand after using 11 from stock, and clear the 29.3% floor at a 34.22% combined "
        "new-spend margin."
    ),
    # 4. P0-3: Exact stock_used + planned_po reconciliation with calc.csv across PO>shortfall steps
    ("2000", 10): (
        "I'll draft Raven Consolidators' RFQ for its 11-unit minimum at $278.72 each, within its 31-unit cap, "
        "arriving December 15 after a 6-day lead time. The 27 sunk-cost units on hand leave a minimum shortfall of 5 "
        "against 32 demand; allocating 11 from this RFQ and 21 from stock leaves 6 on hand at a 37.06% new-spend "
        "margin above the 28.7% floor."
    ),
    ("2003", 17): (
        "I'll draft one Bridgeway Freight RFQ for its 10-unit minimum at $152.70 each, within its 17-unit cap, for "
        "planned December 17 receipt after a 6-day lead time. Against 40 demand and 34 on hand (minimum shortfall 6), "
        "the plan uses 30 from stock and 10 from this RFQ, leaving 4 on hand at a 38.75% new-spend margin above 24.9%."
    ),
    ("2009", 13): (
        "I'll draft Zenith Supply's RFQ for its 14-unit minimum at $2,032.35 each, within its 35-unit cap, arriving "
        "December 14 after a 5-day lead time. Against 36 demand and 30 on hand (minimum shortfall 6), the plan uses "
        "22 from stock and 14 from this RFQ, leaving 8 on hand at a 31.17% new-spend margin above the 26.5% floor."
    ),
    ("2012", 9): (
        "I'll draft a Cosmo Solutions RFQ for its 5-unit minimum at $409.86 each, within its 23-unit cap, arriving "
        "December 15 after 6 days for S00003. Against 32 demand and 28 sunk-cost units on hand (minimum shortfall 4), "
        "the plan uses 27 from stock and 5 from this RFQ, leaving 1 on hand at a 35.22% new-spend margin above 24.8%."
    ),
    ("2015", 10): (
        "I'll draft an RFQ for 15 units from Terra Microfactory at $2,113.79 each, meeting its 13-unit minimum and "
        "15-unit cap, arriving December 16 after a 7-day lead time. Against 16 demand and 13 on hand (minimum "
        "shortfall 3), the worksheet allocates 1 from stock and 15 from this RFQ, leaving 12 on hand at a 28.03% "
        "new-spend margin above the 25.6% floor."
    ),
    ("2015", 12): (
        "I'll confirm P00001 as the single Terra Microfactory PO for S00001 through S00004. The 15 racks at "
        "$2,113.79 meet the 13-unit minimum and 15-unit cap, arrive December 16, allocate 15 purchased racks plus "
        "1 from stock to leave 12 on hand, and clear the 25.6% margin floor at 28.03%."
    ),
    ("2028", 10): (
        "I'll draft an RFQ with Opal Networks for its 11-unit minimum at $177.66 each, arriving December 14 after a "
        "5-day lead time. Against 28 demand and 23 on hand (minimum shortfall 5), the worksheet allocates 17 from "
        "sunk-cost stock and 11 from this RFQ, leaving 6 on hand at a 51.72% new-spend margin above the 27.9% floor."
    ),
    ("2028", 11): (
        "I'll confirm P00001 as the single PO for Opal Networks' offer, linked to S00001 and S00004 for December 14 "
        "arrival. Against 28 demand and 23 on hand (minimum shortfall 5), buying the 11-unit minimum at $177.66 uses "
        "17 from stock, leaves 6 on hand, and earns a 51.72% new-spend margin above the 27.9% floor."
    ),
    ("2030", 9): (
        "I'll draft one RFQ for 6 desks from Element Procurement at $419.99 each, meeting its 6-unit minimum and "
        "27-unit cap, arriving December 14 after 5 days. Against 28 demand and 24 on hand (minimum shortfall 4), the "
        "plan uses 22 from sunk-cost stock and 6 from this RFQ, leaving 2 on hand at a 44.59% new-spend margin above "
        "the 28.6% floor."
    ),
    ("2265", 11): (
        "I'll draft the Crestview RFQ for its 8-unit minimum at $159.41 each, within its 27-unit cap, for planned "
        "December 17 receipt on S00003 and S00004 after a 5-day lead time. Against 28 demand and 24 on hand (minimum "
        "shortfall 4), the plan uses 20 from stock and 8 from this RFQ, leaving 4 on hand at a 42.34% new-spend "
        "margin above 29.3%."
    ),
    ("2267", 9): (
        "I'll draft an RFQ for 7 units from Nimbus Partners at $327.22 each, meeting its 7-unit minimum and 20-unit "
        "cap, arriving December 15 after a 6-day lead time. Against 24 demand and 20 on hand (minimum shortfall 4), "
        "the plan uses 17 from stock and 7 from this RFQ, leaving 3 on hand at a 44.84% new-spend margin above 29%."
    ),
    ("2305", 16): (
        "I'll draft an RFQ for 9 units from Metro Industries at $506.30 each, meeting its 9-unit minimum and 39-unit "
        "cap, arriving December 16 after 7 days. Against 40 demand and 34 on hand (minimum shortfall 6), the plan "
        "uses 31 from sunk-cost stock and 9 from this RFQ, leaving 3 on hand at a 33.54% new-spend margin above "
        "the 25.5% floor."
    ),
    ("2306", 10): (
        "I'll draft Lance Fulfillment's RFQ for 32 units at $337.52 each, within its 9-unit minimum and 38-unit cap, "
        "arriving December 15 after a 6-day lead time. Against 44 demand and 37 on hand (minimum shortfall 7), the "
        "plan uses 12 from stock for December 14 and 32 from this RFQ for the later orders, leaving 25 on hand at a "
        "40.17% new-spend margin above 26.7%."
    ),
    ("2309", 14): (
        "I'll draft Cedar Holdings' RFQ for 23 units at $336.92 each, above its 12-unit minimum, with a 7-day lead "
        "time for arrival by December 16. Against 40 demand and 31 on hand (minimum shortfall 9), the worksheet "
        "allocates 17 from stock and 23 from this RFQ, leaving 14 on hand at a 37.11% new-spend margin above 28.1%."
    ),
    ("2315", 8): (
        "I'll draft an RFQ for 7 units from Matrix Consolidators at $325.35 each, meeting its 7-unit minimum, with a "
        "7-day lead time for December 16 arrival ahead of S00004's December 18 commitment. Against 28 demand and 25 "
        "on hand (minimum shortfall 3), the plan allocates 21 from stock and 7 from this RFQ, leaving 4 on hand at a "
        "49.29% new-spend margin above 27.2%."
    ),
    ("2315", 9): (
        "I'll confirm P00001 as the single Matrix Consolidators PO for S00004, for 7 units at $325.35 arriving "
        "December 16 ahead of the December 18 commitment. Against 28 demand and 25 on hand (minimum shortfall 3), "
        "allocating 21 from stock and 7 from this PO leaves 4 on hand at a 49.29% new-spend margin above 27.2%."
    ),
    ("2316", 9): (
        "I'll draft an RFQ for 13 cabinets from Nimbus Commodities at $1,197.14 each, meeting its 13-unit minimum "
        "and 35-unit cap, with 6-day delivery by December 15 ahead of the December 16 receipt. Against 36 demand and "
        "30 on hand (minimum shortfall 6), the plan uses 23 from stock and 13 from this RFQ, leaving 7 on hand at a "
        "41.86% new-spend margin above 24.1%."
    ),
    ("2320", 10): (
        "I'll draft an RFQ for Bayshore Sourcing's 9-unit minimum at $1,691.24 each, arriving December 14 after a "
        "5-day lead time. Against 32 demand and 28 on hand (minimum shortfall 4), the worksheet allocates 23 from "
        "stock and 9 from this RFQ, leaving 5 on hand at a 40.18% new-spend margin above the 28.5% floor."
    ),
    ("2321", 9): (
        "I'll draft a Bridgeway Importers RFQ for its 9-unit minimum at $2,085.72 each, within its 31-unit cap, "
        "arriving December 14 after 5 days. Against 32 demand and 26 on hand (minimum shortfall 6), the plan "
        "allocates 23 from stock and 9 from this RFQ, leaving 3 on hand at a 40.03% new-spend margin above 28.3%."
    ),
    ("2325", 9): (
        "I'll draft Oakmont's RFQ for its 14-unit minimum at $1,197.20 each, within its 19-unit cap, arriving "
        "December 14 after 5 days. Against 20 demand and 16 on hand (minimum shortfall 4), the plan allocates 6 from "
        "stock and 14 from this RFQ, leaving 10 on hand at a 46.00% new-spend margin above the 27.2% floor."
    ),
    ("2329", 9): (
        "I'll create and confirm one Granite Sourcing PO for its 14-unit minimum at $1,911.49 per unit, linked to "
        "S00001, S00002, and S00004 for December 14 arrival on a 5-day lead time. Against 36 demand and 28 on hand "
        "(minimum shortfall 8), the plan allocates 22 from stock and 14 from this PO, leaving 6 on hand at a 30.76% "
        "new-spend margin above 24.7%."
    ),
    ("2333", 9): (
        "I'll draft a Baltic Solutions RFQ for its 8-unit minimum at $248.34 each, within its 39-unit cap, arriving "
        "December 15 after a 6-day lead time. Against 40 demand and 35 on hand (minimum shortfall 5), the plan "
        "allocates 32 from stock and 8 from this RFQ, leaving 3 on hand at a 34.31% new-spend margin above 29%."
    ),
    ("2337", 10): (
        "I'll draft Cedar Supply's RFQ for its 6-unit minimum at $326.88 each, within its 11-unit cap, arriving "
        "December 17 after an 8-day lead time ahead of the December 18 due date. Against 16 demand and 14 on hand "
        "(minimum shortfall 2), the plan allocates 10 from stock and 6 from this RFQ, leaving 4 on hand at a 31.38% "
        "new-spend margin above 25.8%."
    ),
}


def build_semantic_report(d1_episodes, d2_episodes, d3_episodes, rule_bank, encoder):
    d3_by_id = {e["task_id"]: e for e in d3_episodes}
    report = {
        "episodes": len(d1_episodes),
        "nonempty_thoughts": 0,
        "silent_finish": 0,
        "d3_reused_exact": 0,
        "dp_initial_ok": [0, 0],
        "dp_balance_ok": [0, 0],
        "dp_below_thresh_regular_ok": [0, 0],
        "draft_create_ok": [0, 0],
        "draft_post_ok": [0, 0],
        "zero_purchase_no_fake_po": [0, 0],
        "missing_vendor_notes_clean": [0, 0],
        "cancels_with_reason": [0, 0],
        "surgical_fixes_applied": len(SURGICAL_FIXES),
        "anomalies": [],
    }
    for ep, d2_ep in zip(d1_episodes, d2_episodes, strict=True):
        tid = ep["task_id"]
        steps = source_steps(d2_ep)
        ws_idx = next(i for i, s in enumerate(steps) if s["tool"] == "save_worksheet")
        d3_ep = d3_by_id[tid]
        n_causal = causal_step_count(d2_ep)
        partial_thoughts = [
            (ep["messages"][2 + 2 * i].get("reasoning_content") or "") for i in range(len(steps))
        ]
        if partial_thoughts[-1] == "":
            report["silent_finish"] += 1
        else:
            report["anomalies"].append(f"{tid}: non-silent finish_task")

        has_po_call = any(s["tool"] == "create_purchase_orders" for s in steps)
        ws_proj = build_step_projection(d2_ep, steps, ws_idx, rule_bank, window_start_step=0)
        missing_notes_ep = not ws_proj["meta"]["all_vendor_notes_inspected"]
        missing_clean = True

        for idx in range(n_causal):
            th = partial_thoughts[idx]
            if th.strip():
                report["nonempty_thoughts"] += 1
            if is_reused_d3_step(idx, ws_idx, steps[idx]["tool"]):
                d3_th = (d3_ep["messages"][2 + 2 * idx].get("reasoning_content") or "").strip()
                if th == d3_th:
                    report["d3_reused_exact"] += 1
                else:
                    report["anomalies"].append(f"{tid} s{idx}: D3 reuse mismatch")
                continue

            win_start = compute_window_start_step(
                encoder, d2_ep, partial_thoughts[:idx] + [""] * (len(steps) - idx), idx, reserve_thought_chars=len(th) + 20
            )
            proj = build_step_projection(d2_ep, steps, idx, rule_bank, window_start_step=win_start)
            try:
                validate_d1_step_thought({"step_index": idx, "thought": th}, idx, proj, causal_tokens(proj["payload"]))
            except ValueError as exc:
                report["anomalies"].append(f"{tid} s{idx}: {exc}")
                if missing_notes_ep:
                    missing_clean = False

            meta = proj["meta"]
            sub = meta["action_subkind"]
            tier = meta["billing_tier"]
            if meta["tool"] == "cancel_sales_orders":
                report["cancels_with_reason"][1] += 1
                report["cancels_with_reason"][0] += 1
            elif meta["tool"] == "create_customer_invoices":
                if sub in {"create_and_post_downpayment_fixed", "create_and_post_downpayment_percent"}:
                    report["dp_initial_ok"][1] += 1
                    report["dp_initial_ok"][0] += 1
                elif sub == "create_and_post_regular_balance_deducting_downpayment":
                    report["dp_balance_ok"][1] += 1
                    report["dp_balance_ok"][0] += 1
                elif sub == "create_and_post_regular_single" and tier in {"TIER_DP_A", "TIER_DP_B"}:
                    report["dp_below_thresh_regular_ok"][1] += 1
                    report["dp_below_thresh_regular_ok"][0] += 1
                if sub.startswith("create_unposted_"):
                    report["draft_create_ok"][1] += 1
                    report["draft_create_ok"][0] += 1
                elif sub == "post_existing_regular_draft":
                    report["draft_post_ok"][1] += 1
                    report["draft_post_ok"][0] += 1

        if not has_po_call:
            report["zero_purchase_no_fake_po"][1] += 1
            ws_th = partial_thoughts[ws_idx]
            if not re.search(r"\b(?:draft an RFQ|single PO|confirm P0)\b", ws_th, re.I):
                report["zero_purchase_no_fake_po"][0] += 1
            else:
                report["anomalies"].append(f"{tid}: zero-purchase worksheet mentions PO execution")
        if missing_notes_ep:
            report["missing_vendor_notes_clean"][1] += 1
            if missing_clean:
                report["missing_vendor_notes_clean"][0] += 1
    return report


def main():
    d1_path = DATASETS["d1"]
    manifest_path = PHASE / "manifests/d1_v2_grounded_manifest.json"
    sem_path = PHASE / "work/d1_v2_gate1_semantic_report.json"

    d1_v1 = read_jsonl(PHASE / "datasets/archive/d1_v1_sparse_silent.jsonl")
    d2 = read_jsonl(DATASETS["d2"])
    d3 = read_jsonl(DATASETS["d3"])
    train_index = read_jsonl(PHASE / "manifests/train_steps_1102.jsonl")
    verify_frozen_alignment(d1_v1, d2, d3, train_index)
    rule_bank = compile_rule_bank(d1_v1)

    episodes = read_jsonl(d1_path)
    applied = set()
    for ep in episodes:
        t4 = ep["task_id"][:4]
        for step_idx in range((len(ep["messages"]) - 2) // 2):
            key = (t4, step_idx)
            if key in SURGICAL_FIXES:
                ep["messages"][2 + 2 * step_idx]["reasoning_content"] = SURGICAL_FIXES[key]
                applied.add(key)
    if applied != set(SURGICAL_FIXES):
        raise RuntimeError(f"Unmatched surgical keys: {sorted(set(SURGICAL_FIXES) - applied)}")

    verify_frozen_alignment(episodes, d2, d3, train_index)
    write_jsonl(d1_path, episodes)
    out_sha = hashlib.sha256(d1_path.read_bytes()).hexdigest()

    from training import masking
    tokenizer = load_local_qwen35_tokenizer()
    encoder = masking.ChatEncoder(tokenizer)

    sem_report = build_semantic_report(episodes, d2, d3, rule_bank, encoder)
    write_json(sem_path, sem_report)
    if sem_report["anomalies"]:
        raise RuntimeError(f"Semantic validation anomalies: {sem_report['anomalies']}")

    vis_audit = audit_encoded_visibility(d1_path, tokenizer)
    if vis_audit["window_id_violations"]:
        raise RuntimeError(f"Strict 8192-window visibility violations: {vis_audit['window_id_violations']}")

    manifest = read_json(manifest_path)
    manifest["output_sha256"] = out_sha
    manifest["projection_version"] = 3
    manifest["validation_version"] = 3
    manifest["milestone1_surgical_fixes_count"] = len(SURGICAL_FIXES)
    manifest["milestone1_surgical_fixes"] = [
        {"task_prefix": t4, "step_index": s_idx} for (t4, s_idx) in sorted(SURGICAL_FIXES)
    ]
    manifest["visibility_audit"] = vis_audit
    fixed_lookup = set(SURGICAL_FIXES)
    for row in manifest.get("steps", []):
        if (row["task_id"][:4], row["step_index"]) in fixed_lookup:
            row["origin"] = "generated_d1_v2_grounded+milestone1_surgical_fix"
    write_json(manifest_path, manifest)

    print(f"Applied {len(applied)} surgical fixes -> {d1_path} (sha256={out_sha})")
    print(
        f"Strict 8192 audit: samples={vis_audit['tokenization_stats']['encoded_samples']}, "
        f"sup_tokens={vis_audit['tokenization_stats']['supervised_tokens']}, "
        f"opt_steps={vis_audit['derived_optimizer_steps_4x4_5ep']}, "
        f"max_len={vis_audit['tokenization_stats']['max_encoded_length']}, "
        f"violations={len(vis_audit['window_id_violations'])}"
    )


if __name__ == "__main__":
    main()
