import copy
import json
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

import httpx

from audit.audit_sft_slices import action_findings, applicable, evaluate_thought, temporal_findings
from common import DATASETS, PHASE, TASKS, read_json, read_jsonl, split_tasks, write_json
from compiler.generate_d3_posthoc import annotate, causal_step_count, source_steps, step_messages_for, validate_step_thought, validate_thoughts
from env.runtime_params import KEY_BILLING, KEYS, build_initial_user_message, extract
from eval.openai_client import ChatClient
from eval.run_eval_matrix import infrastructure_error, interaction, run_provenance, score_row
from tools.odoo_tools import OdooTools, utc_datetime
from tools.schema import SCHEMAS, TOOLS, validate


class RuntimeTest(unittest.TestCase):
    def test_all_frozen_inputs(self):
        train, evaluation = split_tasks("train"), split_tasks("eval")
        self.assertEqual((len(train), len(evaluation), len(set(train + evaluation))), (60, 80, 140))
        saved = read_json(PHASE / "manifests/runtime_params_140.json")
        for task in train + evaluation:
            with self.subTest(task=task.name):
                params = extract(task)
                self.assertEqual(params, saved[task.name])
                self.assertEqual(tuple(params), KEYS)
                self.assertRegex(params[KEY_BILLING], r"^TIER_(?:NONE|IMM|NET30|DP_[AB])$")
                message = build_initial_user_message(task, params=params, anchor=date(2026, 12, 11))
                self.assertEqual(message.count("erp_bench."), 3)
                self.assertNotIn("Open Odoo in your browser", message)
                self.assertNotIn("Password:", message)
                brief = (task / "instruction_public.md").read_text().split("\nOpen Odoo", 1)[0].rstrip()
                self.assertTrue(message.startswith(brief + "\n\n"))
                self.assertTrue(message.endswith("anchor_date=2026-12-11"))

    def test_schema_neutral_and_worksheet_safe(self):
        serialized = json.dumps(TOOLS).casefold()
        for forbidden in ("tacit", "sunk", "6000", "2000", "tier_dp", "list price", "internal notes", "split order"):
            self.assertNotIn(forbidden, serialized)
        work = PHASE / "work"
        work.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir=work) as name:
            handler = OdooTools(None, name)
            with self.assertRaises(ValueError):
                handler.execute("save_worksheet", {"filename": "../escape.csv", "content": "invalid"})
            self.assertEqual(handler.execute("save_worksheet", {"filename": "calc.csv", "content": "a,b\r\n"})["bytes"], 5)
        self.assertEqual(utc_datetime("2026-12-11T23:30:00+08:00"), "2026-12-11 15:30:00")


class SlicesTest(unittest.TestCase):
    def test_all_actions_and_first_prompts_match(self):
        d1, d2 = (read_jsonl(DATASETS[name]) for name in ("d1", "d2"))
        index = read_jsonl(PHASE / "manifests/train_steps_1102.jsonl")
        self.assertEqual((len(d1), len(d2), len(index)), (60, 60, 1102))
        self.assertEqual(sum(ep["step_count"] for ep in d1), 1162)
        self.assertEqual(sum(ep["step_count"] for ep in d2), 1162)
        self.assertEqual(len({row["source_sample_id"] for row in index}), len(index))
        self.assertEqual(sum(bool(row["worksheet_sha256"]) for row in index), 60)
        self.assertEqual(sum(row["confirmed_rationale"] for row in index), 152)
        for distilled, raw in zip(d1, d2, strict=True):
            self.assertEqual(distilled["tools"], TOOLS)
            self.assertEqual(raw["tools"], TOOLS)
            self.assertLessEqual(distilled["step_count"], 25)
            expected = source_steps(raw)
            self.assertEqual(len(expected), distilled["step_count"])
            self.assertEqual(expected[-1]["tool"], "finish_task")
            for left, right in zip(distilled["messages"], raw["messages"], strict=True):
                if left["role"] == "tool":
                    self.assertNotIn('"recorded_observation"', left["content"])
                stripped = {key: val for key, val in left.items() if key != "reasoning_content"}
                self.assertEqual(stripped, right)
                for call in left.get("tool_calls", []):
                    function = call["function"]
                    validate(json.loads(function["arguments"]), SCHEMAS[function["name"]])

    def test_d3_validates_causal_masking_and_retains_actions(self):
        raw = read_jsonl(DATASETS["d2"])[0]
        steps = source_steps(raw)
        msgs0, allowed0 = step_messages_for(raw, steps, 0)
        payload0 = json.loads(msgs0[1]["content"])
        self.assertEqual(payload0["prior_steps"], [])
        self.assertNotIn("observation", payload0["current_action"])
        with self.assertRaisesRegex(ValueError, "unobserved causal tokens"):
            validate_step_thought({"step_index": 0, "thought": "Confirm S00099 now."}, 0, allowed0)
        thought_count = causal_step_count(raw)
        self.assertEqual(thought_count, raw["step_count"] - 1)
        thoughts = [{"step_index": i, "thought": "Read available records."} for i in range(thought_count)]
        validated = validate_thoughts(thoughts, thought_count)
        validated.append({"step_index": thought_count, "thought": ""})
        output = annotate(raw, validated)
        self.assertEqual(output["slice"], "d3")
        assistants = [message for message in output["messages"] if message["role"] == "assistant"]
        for message in assistants[:-1]:
            self.assertEqual(message.pop("reasoning_content"), "Read available records.")
        self.assertEqual(assistants[-1].pop("reasoning_content"), "")
        self.assertEqual(output["messages"], raw["messages"])
        broken = copy.deepcopy(thoughts)
        broken[-1]["step_index"] = 0
        with self.assertRaises(ValueError):
            validate_thoughts(broken, thought_count)


class AuditTest(unittest.TestCase):
    def test_future_supplier_stock_and_document_values(self):
        policy = {"internal_notes": {"stock_on_hand_units": 27, "vendor_offer_limits": [
            {"max_qty": 31, "vendor_name": "Raven Consolidators"}
        ]}}
        thought = {"reasoning_content": "There are 27 units on hand. The supplier has a maximum of 31 units. Use S00001."}
        blank = {"reasoning_content": ""}
        pairs = [
            (thought, {"content": '{"products":[{"code":"P1234567890-SPP","qty_available":27}]}'},
             {"name": "inspect_products", "arguments": '{"product_queries":["P1234567890-SPP"]}'}),
            (blank, {"content": '{"partners":[{"name":"Raven Consolidators","internal_notes":"Maximum order quantity: 31 units"}]}'},
             {"name": "inspect_partners", "arguments": '{"partner_names":["Raven Consolidators"]}'}),
            (blank, {"content": '{"sale_orders":[{"name":"S00001"}]}'},
             {"name": "list_documents", "arguments": '{"doc_types":["sale_orders"]}'}),
            (thought, {"content": '{"finished":true}'}, {"name": "finish_task", "arguments": '{"summary":"done"}'}),
        ]
        result, = temporal_findings("case", pairs, policy, "public")
        self.assertEqual(result["step_index"], 0)
        self.assertEqual((result["on_hand"], result["supplier_caps"], result["document_ids"]), (["27"], ["31"], ["S00001"]))
        act_issues = action_findings("case", pairs, policy, "public")
        self.assertEqual(len(act_issues), 2)
        self.assertEqual(act_issues[0]["salt_ids"], ["P1234567890-SPP"])
        self.assertEqual(act_issues[1]["unobserved_vendors"], ["Raven Consolidators"])

    def test_rule_match_requires_accurate_prices_and_thresholds(self):
        task = TASKS / "2020_easy_03_buy_only_fixed_downpayment"
        policy = read_json(task / "tacit_policies.json")
        self.assertIn("downpayment", applicable(policy))
        self.assertNotIn("downpayment", evaluate_thought("Post a $250 down payment above $8000.", policy))
        self.assertIn("downpayment", evaluate_thought("Post a $250 down payment at a threshold of $6000.", policy))
        self.assertNotIn("catalog_price", evaluate_thought("Charge list price $999.", policy))
        self.assertIn("catalog_price", evaluate_thought("Charge list price $3817.47.", policy))


class EvalTest(unittest.TestCase):
    def test_chat_retries_transient_errors_and_reports_permanent_code(self):
        requests = []
        responses = iter([408, 425, 429, 500, 502, 503, 400])

        def respond(request):
            requests.append(request.url.path)
            status = next(responses)
            return httpx.Response(status, json={"error": {"code": "model_not_found"}})

        with patch.dict("os.environ", {"TEST_CHAT_KEY": "test"}):
            client = ChatClient("http://localhost/v1", "test-model", "TEST_CHAT_KEY")
        self.assertEqual(client.http.timeout.read, 1200)
        client.close()
        client.http = httpx.Client(transport=httpx.MockTransport(respond))
        with client.http, patch("eval.openai_client.time.sleep") as sleep:
            with self.assertRaisesRegex(RuntimeError, "HTTP 503"):
                client.request([])
            self.assertEqual([call.args[0] for call in sleep.call_args_list], [1, 2, 4, 8, 16])
            with self.assertRaisesRegex(RuntimeError, "HTTP 400 \\(model_not_found\\)"):
                client.request([])
            self.assertEqual(len(requests), 7)

    def test_resume_accepts_additional_templates_and_rejects_changed_inputs(self):
        work = PHASE / "work"
        work.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir=work) as name:
            path = Path(name) / "G1.run.json"
            initial = {"2002": {"anchor_date": "2026-12-11"}}
            config = {"model": "test-model"}
            write_json(path, run_provenance("G1", config, initial, path, (), adapter_sha="abc"))
            extended = initial | {"2032": {"anchor_date": "2026-12-11"}}
            self.assertEqual(
                run_provenance("G1", config, extended, path, ("2002",), adapter_sha="abc")["templates"],
                extended,
            )
            with self.assertRaisesRegex(ValueError, "adapter"):
                run_provenance("G1", config, extended, path, ("2002",), adapter_sha="def")
            changed = extended | {"2002": {"anchor_date": "2026-12-12"}}
            with self.assertRaisesRegex(ValueError, "task template"):
                run_provenance("G1", config, changed, path, ("2002",), adapter_sha="abc")
        self.assertTrue(infrastructure_error({"error": "HTTP 400 (model_not_found)", "checks": []}))
        self.assertFalse(infrastructure_error({"error": "tool_step_limit", "checks": [{"status": "FAIL"}]}))

    def test_interaction_tool_and_finish_share_schema(self):
        class Client:
            def __init__(self):
                self.n = 0

            def request_with_meta(self, messages, **opts):
                self.n += 1
                self.user = messages[1]["content"]
                self.opts = opts
                function = {"name": "finish_task", "arguments": '{"summary":"done"}'}
                return (
                    {"content": None, "reasoning": "completed checks", "tool_calls": [
                        {"id": "call_1", "type": "function", "function": function}
                    ]},
                    {"finish_reason": "tool_calls", "stop_reason": None, "usage": {"total_tokens": 42}},
                )

        client = Client()
        diags = []
        steps, error, conversation = interaction(
            client, OdooTools(None, PHASE / "work"), "public", turn_diagnostics=diags,
        )
        self.assertEqual((steps, error, client.user), (1, None, "public"))
        self.assertEqual(client.opts, {"tools": TOOLS, "tool_choice": "auto", "temperature": 0.0})
        self.assertEqual(conversation[2]["reasoning_content"], "completed checks")
        self.assertEqual(diags[0]["finish_reason"], "tool_calls")
        self.assertEqual(json.loads(conversation[-1]["content"]), {"summary": "done", "finished": True})

    def test_result_uses_frozen_check_mapping(self):
        task = TASKS / "2000_easy_01_buy_only_baseline"
        source = {"passed": False, "pass_rate": 0.5, "checks": [
            {"name": "list_price", "status": "PASS"}, {"name": "not_tacit", "status": "FAIL"},
            {"name": "po_origin_traceability", "status": "NA"},
        ]}
        row = score_row(task, source, 2, None)
        self.assertEqual((row["strict_pass"], row["rubric_score"], row["tacit_pass_rate"]), (False, 0.5, 1.0))
        self.assertEqual(row["checks"][0]["policy_group"], "catalog_list_price")
        self.assertFalse(row["checks"][1]["tacit_policy"])
