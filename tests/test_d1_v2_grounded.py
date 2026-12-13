"""Unit tests for D1-v2 causal projection, Decimal boundaries, subkind validators, and zero-oracle isolation."""

import builtins
from decimal import Decimal
import json
from pathlib import Path
import unittest
from unittest.mock import patch

from common import DATASETS, PHASE, read_jsonl
from compiler.d1_v2_projection import (
    build_step_projection,
    classify_action_subkind,
    compile_rule_bank,
    load_local_qwen35_tokenizer,
    money,
    parse_public_task,
    sanitize_csv_for_ws,
)
from compiler.generate_d1_lynx_grounded import (
    causal_step_count,
    causal_tokens,
    is_reused_d3_step,
    source_steps,
    validate_d1_step_thought,
    verify_frozen_alignment,
)


class D1V2GroundedTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.d1_v1 = read_jsonl(PHASE / "datasets/archive/d1_v1_sparse_silent.jsonl")
        cls.d2 = read_jsonl(DATASETS["d2"])
        cls.d3 = read_jsonl(DATASETS["d3"])
        cls.train_index = read_jsonl(PHASE / "manifests/train_steps_1102.jsonl")
        cls.rule_bank = compile_rule_bank(cls.d1_v1)

    def test_zero_oracle_file_access_during_projection(self):
        real_open = builtins.open

        def guarded_open(file, *args, **kwargs):
            p = str(file)
            if any(bad in p for bad in ("tacit_policies.json", "scenario_data.json", "optimal_plan.json", "eval-causal")):
                raise AssertionError(f"Forbidden oracle/eval file accessed: {p}")
            return real_open(file, *args, **kwargs)

        with patch("builtins.open", side_effect=guarded_open):
            verify_frozen_alignment(self.d1_v1, self.d2, self.d3, self.train_index)
            ep = next(e for e in self.d2 if e["task_id"].startswith("2014"))
            steps = source_steps(ep)
            proj = build_step_projection(ep, steps, 4, self.rule_bank, window_start_step=0)
            self.assertEqual(proj["meta"]["all_vendor_notes_inspected"], False)

    def test_exact_step_partition_287_815_60(self):
        reuse_n, gen_n, finish_n = 0, 0, 0
        pre_ws_cancels = []
        for ep in self.d2:
            steps = source_steps(ep)
            ws_idx = next(i for i, s in enumerate(steps) if s["tool"] == "save_worksheet")
            for idx in range(causal_step_count(ep)):
                if is_reused_d3_step(idx, ws_idx, steps[idx]["tool"]):
                    reuse_n += 1
                else:
                    gen_n += 1
                    if idx < ws_idx:
                        pre_ws_cancels.append((ep["task_id"][:4], idx, steps[idx]["tool"]))
            finish_n += 1
        self.assertEqual((reuse_n, gen_n, finish_n), (287, 815, 60))
        self.assertEqual(pre_ws_cancels, [("2060", 5, "cancel_sales_orders"), ("2353", 4, "cancel_sales_orders")])

    def test_rule_bank_extracts_exact_downpayment_thresholds_from_d1_v1(self):
        dp_a = self.rule_bank["billing_by_tier"]["TIER_DP_A"]
        dp_b = self.rule_bank["billing_by_tier"]["TIER_DP_B"]
        self.assertEqual(dp_a["downpayment"], {"mode": "fixed", "threshold": "6000.00", "value": "250.00"})
        self.assertEqual(dp_b["downpayment"], {"mode": "percentage", "threshold": "2000.00", "value": "40"})
        self.assertFalse(self.rule_bank["billing_by_tier"]["TIER_NONE"]["invoice_required"])
        self.assertEqual(self.rule_bank["billing_by_tier"]["TIER_IMM"]["payment_term"], "Immediate Payment")

    def test_decimal_boundary_cases_rule5(self):
        # 5999.99 / 6000.00 / 6000.01 and 1999.99 / 2000.00 / 2000.01
        self.assertFalse(money("5999.99") >= Decimal("6000.00"))
        self.assertTrue(money("6000.00") >= Decimal("6000.00"))
        self.assertTrue(money("6000.01") >= Decimal("6000.00"))
        self.assertFalse(money("1999.99") >= Decimal("2000.00"))
        self.assertTrue(money("2000.00") >= Decimal("2000.00"))
        self.assertTrue(money("2000.01") >= Decimal("2000.00"))

        # min_lead_days=none + exact unit/budget boundary
        sample_prompt = (
            "- **Alpha Corp** — 15 units, due in 3 days, pre-tax budget cap $1,500.00\n"
            "- **Beta Corp** — 18 units, due in 2 days, pre-tax budget cap $1,799.99\n\n"
            "erp_bench.min_margin_percent=25.0\n"
            "erp_bench.billing_tier=TIER_NET30\n"
            "erp_bench.intake_bounds=qty:15..18,min_lead_days:none\n"
            "anchor_date=2026-12-09"
        )
        parsed = parse_public_task(sample_prompt)
        self.assertIsNone(parsed["intake"]["min_lead_days"])
        self.assertEqual((parsed["intake"]["min_units"], parsed["intake"]["max_units"]), (15, 18))

    def test_validators_catch_cap_leaks_inverted_dp_and_draft_invoice_bugs(self):
        # 1) 2014 missing vendor notes: "notes allow up to 35 units" MUST fail (P0-1 + P1-3)
        ep2014 = next(e for e in self.d2 if e["task_id"].startswith("2014"))
        s2014 = source_steps(ep2014)
        proj2014 = build_step_projection(ep2014, s2014, 9, self.rule_bank, 0)
        allowed2014 = causal_tokens(proj2014["payload"])
        with self.assertRaisesRegex(ValueError, "cap|note"):
            validate_d1_step_thought(
                {"step_index": 9, "thought": "I'll create the Pivot Forwarders RFQ for 30 units since notes allow up to 35 units."},
                9,
                proj2014,
                allowed2014,
            )

        # 2) 2020 TIER_DP_A: inverted threshold "$250 down payment below $6,000" MUST fail
        ep2020 = next(e for e in self.d2 if e["task_id"].startswith("2020"))
        s2020 = source_steps(ep2020)
        proj2020_dp = build_step_projection(ep2020, s2020, 11, self.rule_bank, 0)
        allowed2020 = causal_tokens(proj2020_dp["payload"])
        with self.assertRaisesRegex(ValueError, "meets/exceeds"):
            validate_d1_step_thought(
                {"step_index": 11, "thought": "Under TIER_DP_A, S00001 stays below $6,000, so I'll post the $250 down payment now."},
                11,
                proj2020_dp,
                allowed2020,
            )

        # 3) 2054 t=15 post=false vs t=16 use_existing_draft=true,post=true
        ep2054 = next(e for e in self.d2 if e["task_id"].startswith("2054"))
        s2054 = source_steps(ep2054)
        proj_draft = build_step_projection(ep2054, s2054, 15, self.rule_bank, 0)
        self.assertEqual(proj_draft["meta"]["action_subkind"], "create_unposted_regular_draft")
        with self.assertRaisesRegex(ValueError, "unposted|post"):
            validate_d1_step_thought(
                {"step_index": 15, "thought": "Under TIER_NET30, I'll create and post the regular invoice for S00005 now."},
                15,
                proj_draft,
                causal_tokens(proj_draft["payload"]),
            )
        proj_post = build_step_projection(ep2054, s2054, 16, self.rule_bank, 0)
        self.assertEqual(proj_post["meta"]["action_subkind"], "post_existing_regular_draft")

        # 4) 2035 t=6 8192-window stock drop guard (both explicit integer AND ungrounded "from stock" claim)
        ep2035 = next(e for e in self.d2 if e["task_id"].startswith("2035"))
        s2035 = source_steps(ep2035)
        proj2035 = build_step_projection(ep2035, s2035, 6, self.rule_bank, window_start_step=2)
        self.assertTrue(proj2035["meta"]["stock_dropped"])
        with self.assertRaisesRegex(ValueError, "scrolled outside 8192"):
            validate_d1_step_thought(
                {"step_index": 6, "thought": "With 89 units on hand in finished stock, no purchase is needed for the retained orders."},
                6,
                proj2035,
                causal_tokens(proj2035["payload"]),
            )
        with self.assertRaisesRegex(ValueError, "scrolled outside 8192"):
            validate_d1_step_thought(
                {"step_index": 6, "thought": "I'll retain S00005, S00007, and S00009, covering all 61 units from stock at $0 new spend."},
                6,
                proj2035,
                causal_tokens(proj2035["payload"]),
            )

        # 5) 2323 PO refusal phrasing guard + portfolio margin + 2302 confirm_existing_po margin
        ep2323 = next(e for e in self.d2 if e["task_id"].startswith("2323"))
        s2323 = source_steps(ep2323)
        proj2323 = build_step_projection(ep2323, s2323, 11, self.rule_bank, 0)
        self.assertEqual(
            proj2323["payload"]["observed_facts"]["demand_and_procurement_math"]["portfolio_new_spend_margin_pct"],
            "34.22%",
        )
        with self.assertRaisesRegex(ValueError, "contradicts executed action"):
            validate_d1_step_thought(
                {"step_index": 11, "thought": "I'll skip the Bridgeway Packagers RFQ since its 7.53% margin falls below the 29.3% floor."},
                11,
                proj2323,
                causal_tokens(proj2323["payload"]),
            )

        ep2302 = next(e for e in self.d2 if e["task_id"].startswith("2302"))
        s2302 = source_steps(ep2302)
        proj2302 = build_step_projection(ep2302, s2302, 16, self.rule_bank, 0)
        self.assertEqual(
            proj2302["payload"]["observed_facts"]["demand_and_procurement_math"]["current_po_new_spend_margin_pct"],
            "36.66%",
        )

    def test_strict_pre_target_8192_visibility_audit_has_zero_violations(self):
        from compiler.generate_d1_lynx_grounded import audit_encoded_visibility
        import tempfile
        from common import write_jsonl

        try:
            tok = load_local_qwen35_tokenizer()
        except FileNotFoundError:
            self.skipTest("Local Qwen3.5 tokenizer.json not present (set LYNX_QWEN35_TOKENIZER or download base model)")
        vis = audit_encoded_visibility(DATASETS["d1"], tok)
        self.assertEqual(vis["window_id_violations"], [])
        self.assertEqual(vis["tokenization_stats"]["retained_assistant_turns"], 1162)
        self.assertEqual(vis["tokenization_stats"]["truncated_assistant_turns"], 0)

        # Synthetic negative check: injecting scrolled-out vendor/price on 2049 s15 MUST be caught
        d1_eps = read_jsonl(DATASETS["d1"])
        tampered = json.loads(json.dumps(d1_eps))
        ep2049 = next(e for e in tampered if e["task_id"].startswith("2049"))
        ep2049["messages"][2 + 2 * 15]["reasoning_content"] = (
            "I'll draft the Terra Assemblies RFQ for 19 units at $249.04 each for December 17."
        )
        with tempfile.TemporaryDirectory() as tmp:
            bad_path = Path(tmp) / "tampered.jsonl"
            write_jsonl(bad_path, tampered)
            bad_vis = audit_encoded_visibility(bad_path, tok)
            self.assertTrue(
                any(
                    v["task_id"].startswith("2049")
                    and v["step_index"] == 15
                    and "Terra Assemblies" in v["cited_unvisible_vendors"]
                    and "249.04" in v["cited_unvisible_prices"]
                    for v in bad_vis["window_id_violations"]
                ),
                f"Expected strict pre-target audit to catch 2049 s15 leak, got {bad_vis['window_id_violations']}",
            )


if __name__ == "__main__":
    unittest.main()
