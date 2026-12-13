"""CPU-only regression suite for training inputs and closed-book eval statistics."""

from collections import Counter
from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy
import io
import json
import os
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "training"), str(ROOT / "eval")]

import compute_stats
import masking
import train_qwen35_lora


SPECIALS = {tag: index for index, tag in enumerate(
    ("<|im_start|>", "<|im_end|>", "<think>", "</think>", "<tool_call>", "</tool_call>"), 1
)}
SPECIAL_PATTERN = re.compile("(" + "|".join(map(re.escape, SPECIALS)) + ")")


class ChatMLTokenizer:
    pad_token_id = 0

    def encode(self, text, *, add_special_tokens):
        assert not add_special_tokens
        ids = []
        for part in SPECIAL_PATTERN.split(text):
            if part in SPECIALS:
                ids.append(SPECIALS[part])
            else:
                ids.extend(ord(character) + 100 for character in part)
        return ids

    @staticmethod
    def decode(ids):
        controls = {value: tag for tag, value in SPECIALS.items()}
        return "".join(controls[token] if token in controls else chr(token - 100) for token in ids)

    def assistant_thought(self, message):
        reasoning = message.get("reasoning_content")
        return f"<think>\n{reasoning}\n</think>\n" if reasoning else ""

    def apply_chat_template(self, messages, *, tools, tokenize, add_generation_prompt, **options):
        assert tokenize and not add_generation_prompt
        return self.encode(self.render(messages, tools), add_special_tokens=False)

    def render(self, messages, tools):
        output = ""
        for message in messages:
            role = message["role"]
            output += f"<|im_start|>{role}\n"
            if tools and role == "system":
                output += json.dumps(tools, separators=(",", ":")) + "\n"
            if role == "assistant":
                output += self.assistant_thought(message)
            output += message.get("content") or ""
            for call in message.get("tool_calls", []):
                function = call["function"]
                assert isinstance(function["arguments"], dict)
                output += "<tool_call>" + json.dumps(function, separators=(",", ":")) + "</tool_call>"
            output += "<|im_end|>"
            if role != "assistant" or self.__class__.__name__ != "Qwen4Tokenizer":
                output += "\n"
        return output


class ContentOnlyTokenizer(ChatMLTokenizer):
    def assistant_thought(self, message):
        return ""


class Qwen4Tokenizer(ChatMLTokenizer):
    def tokenize_segment(self, text, *, allow_special):
        return self.encode(text, add_special_tokens=False)

    def assistant_thought(self, message):
        return f"<think>{message.get('reasoning_content', '')}</think>"

    def apply_chat_template(self, messages, *, tools, tokenize, add_generation_prompt, preserve_thinking):
        assert preserve_thinking is True
        return super().apply_chat_template(messages, tools=tools, tokenize=tokenize,
                                           add_generation_prompt=add_generation_prompt)


class Qwen35SimulatedTokenizer(ChatMLTokenizer):
    chat_template = "{%- if loop.index0 > ns.last_query_index %}"

    def encode(self, text, *, add_special_tokens):
        assert not add_special_tokens
        ids = []
        for part in SPECIAL_PATTERN.split(text):
            if part in SPECIALS:
                ids.append(SPECIALS[part])
            else:
                # Merge "\n\n" into one token (999) just like Qwen3.5 BPE merges "\n\n" -> 271 vs "\n" -> 198
                pos = 0
                while pos < len(part):
                    if part[pos:pos + 2] == "\n\n":
                        ids.append(999)
                        pos += 2
                    else:
                        ids.append(ord(part[pos]) + 100)
                        pos += 1
        return ids

    @staticmethod
    def decode(ids):
        controls = {value: tag for tag, value in SPECIALS.items()}
        out = []
        for token in ids:
            if token in controls:
                out.append(controls[token])
            elif token == 999:
                out.append("\n\n")
            else:
                out.append(chr(token - 100))
        return "".join(out)

    def apply_chat_template(self, messages, *, tools, tokenize, add_generation_prompt=False, chat_template=None):
        assert tokenize
        assert chat_template == masking.qwen35_chat_template()
        output = ""
        for message in messages:
            role = message["role"]
            if role == "system":
                output += "<|im_start|>system\n" + json.dumps(tools or [], separators=(",", ":")) + "\n"
                output += (message.get("content") or "") + "<|im_end|>\n"
            elif role == "user":
                output += "<|im_start|>user\n" + (message.get("content") or "") + "<|im_end|>\n"
            elif role == "tool":
                output += "<|im_start|>user\n<tool_response>\n" + (message.get("content") or "") + "\n</tool_response><|im_end|>\n"
            elif role == "assistant":
                reasoning = (message.get("reasoning_content") or "").strip()
                if reasoning:
                    output += f"<|im_start|>assistant\n<think>\n{reasoning}\n</think>\n\n"
                else:
                    output += "<|im_start|>assistant\n<think>\n</think>\n\n"
                output += message.get("content") or ""
                for call in message.get("tool_calls") or []:
                    fn = call["function"]
                    output += "<tool_call>" + json.dumps(fn, separators=(",", ":")) + "</tool_call>"
                output += "<|im_end|>\n"
        if add_generation_prompt:
            output += "<|im_start|>assistant\n<think>\n"
        return self.encode(output, add_special_tokens=False)

class RewritingTokenizer(ChatMLTokenizer):
    def render(self, messages, tools):
        if messages[-1]["role"] == "tool":
            messages = deepcopy(messages)
            messages[-2]["content"] = "history was rewritten"
        return super().render(messages, tools)


def assistant_call(number, reasoning, arguments=None):
    return {
        "role": "assistant", "content": "", "reasoning_content": reasoning,
        "tool_calls": [{"id": f"call_{number}", "type": "function", "function": {
            "name": "inspect", "arguments": arguments if arguments is not None else json.dumps({"step": number}),
        }}],
    }


def conversation(slice_name="d1"):
    return {
        "task_id": "2000_easy_initial", "split": "train", "slice": slice_name,
        "tools": [{"type": "function", "function": {"name": "inspect", "description": "</think>"}}],
        "messages": [
            {"role": "system", "content": "role instructions"},
            {"role": "user", "content": "<think>not a thought</think>"},
            assistant_call(1, "use observed stock" if slice_name != "d2" else None),
            {"role": "tool", "tool_call_id": "call_1", "content": "<tool_call>not a call</tool_call>"},
            assistant_call(2, "" if slice_name == "d2" else "confirm observed step", {"step": 2}),
            {"role": "tool", "tool_call_id": "call_2", "content": "finished"},
        ],
    }


def supervised_text(sample, tokenizer):
    return tokenizer.decode([label for label in sample["labels"] if label != masking.IGNORE_INDEX])


class MaskingTests(unittest.TestCase):
    def test_labels_match_every_token_in_expected_chatml_roles(self):
        tokenizer = ChatMLTokenizer()
        example = conversation()
        original = deepcopy(example)
        sample, = masking.encode_sample(masking.ChatEncoder(tokenizer), example)[0]
        expected = [
            ('<|im_start|>system\n[{"type":"function","function":{"name":"inspect","description":"</think>"}}]\n'
             'role instructions<|im_end|>\n<|im_start|>user\n<think>not a thought</think><|im_end|>\n'
             '<|im_start|>assistant\n', False),
            ('<think>\nuse observed stock\n</think>\n'
             '<tool_call>{"name":"inspect","arguments":{"step":1}}</tool_call><|im_end|>', True),
            ('\n<|im_start|>tool\n<tool_call>not a call</tool_call><|im_end|>\n<|im_start|>assistant\n', False),
            ('<think>\nconfirm observed step\n</think>\n'
             '<tool_call>{"name":"inspect","arguments":{"step":2}}</tool_call><|im_end|>', True),
            ('\n<|im_start|>tool\nfinished<|im_end|>\n', False),
        ]
        expected_ids, expected_labels = [], []
        for text, trainable in expected:
            ids = tokenizer.encode(text, add_special_tokens=False)
            expected_ids.extend(ids)
            expected_labels.extend(ids if trainable else [-100] * len(ids))
        self.assertEqual(sample["input_ids"], expected_ids)
        self.assertEqual(sample["labels"], expected_labels)
        self.assertEqual(sample["attention_mask"], [1] * len(expected_ids))
        self.assertEqual(example, original)

    def test_qwen35_bpe_prefix_masks_prefilled_think_header_on_silent_and_reasoning_turns(self):
        tokenizer = Qwen35SimulatedTokenizer()
        encoder = masking.ChatEncoder(tokenizer)
        self.assertTrue(encoder.is_qwen35)
        self.assertEqual(train_qwen35_lora.EXPECTED_TURNS, 1162)
        d2_sample, = masking.encode_sample(encoder, conversation("d2"))[0]
        d2_body = supervised_text(d2_sample, tokenizer)
        self.assertNotIn("<think>", d2_body)
        self.assertTrue(d2_body.startswith("</think>\n\n<tool_call>"))
        self.assertEqual(d2_body.count("</think>\n\n<tool_call>"), 2)
        d1_sample, = masking.encode_sample(encoder, conversation("d1"))[0]
        d1_body = supervised_text(d1_sample, tokenizer)
        self.assertNotIn("<think>", d1_body)
        self.assertTrue(d1_body.startswith("use observed stock\n</think>\n\n<tool_call>"))
        self.assertIn("confirm observed step\n</think>\n\n<tool_call>", d1_body)

    def test_missing_reasoning_has_no_empty_thought_in_either_tokenizer(self):
        for tokenizer in (ChatMLTokenizer(), Qwen4Tokenizer()):
            with self.subTest(tokenizer=type(tokenizer).__name__):
                sample, = masking.encode_sample(masking.ChatEncoder(tokenizer), conversation("d2"))[0]
                body = supervised_text(sample, tokenizer)
                self.assertNotIn("<think>", body)
                self.assertNotIn("<think></think>", tokenizer.decode(sample["input_ids"]))
                self.assertEqual(body.count("<tool_call>"), 2)
                self.assertEqual(body.count("<|im_end|>"), 2)

    def test_content_fallback_and_native_qwen4_keep_nonempty_thoughts(self):
        for tokenizer in (ContentOnlyTokenizer(), Qwen4Tokenizer()):
            for slice_name in ("d1", "d3"):
                with self.subTest(tokenizer=type(tokenizer).__name__, slice=slice_name):
                    sample, = masking.encode_sample(masking.ChatEncoder(tokenizer), conversation(slice_name))[0]
                    body = supervised_text(sample, tokenizer)
                    self.assertEqual(body.count("<think>"), 2)
                    self.assertEqual(body.count("</think>"), 2)
                    self.assertIn("use observed stock", body)
                    self.assertIn("confirm observed step", body)

    def test_rejects_prefix_rewrite_and_non_object_arguments(self):
        with self.assertRaisesRegex(ValueError, "rewrote (the prefix|assistant message)"):
            masking.encode_sample(masking.ChatEncoder(RewritingTokenizer()), conversation())
        for invalid in ("[1]", "null", "{", 0):
            example = conversation()
            example["messages"][2]["tool_calls"][0]["function"]["arguments"] = invalid
            with self.subTest(arguments=invalid), self.assertRaisesRegex(ValueError, "JSON"):
                masking.encode_sample(masking.ChatEncoder(ChatMLTokenizer()), example)

    def test_8192_limit_preserves_complete_calls_and_overflow_split_loses_no_turn(self):
        tokenizer = ChatMLTokenizer()
        example = conversation()
        example["messages"] = example["messages"][:2]
        for number in range(20):
            example["messages"].extend([
                assistant_call(number, f"observed stage {number}", {"step": number, "details": "A" * 550}),
                {"role": "tool", "tool_call_id": f"call_{number}", "content": "masked observation " + "B" * 429},
            ])
        encoder = masking.ChatEncoder(tokenizer)
        all_samples, retained, omitted, overflow = masking.encode_sample(encoder, example, max_seq_len=65536)
        self.assertEqual((retained, omitted, overflow), (20, 0, False))
        all_body = supervised_text(all_samples[0], tokenizer)
        prefix_samples, retained, omitted, overflow = masking.encode_sample(encoder, example)
        self.assertTrue(overflow)
        self.assertGreater(omitted, 0)
        self.assertLess(retained, 20)
        prefix_body = supervised_text(prefix_samples[0], tokenizer)
        self.assertEqual(prefix_body.count("</tool_call>"), retained)
        self.assertTrue(prefix_body.endswith("</tool_call><|im_end|>"))
        split, retained, omitted, overflow = masking.encode_sample(encoder, example, split_overflow_turns=True)
        self.assertEqual((retained, omitted, overflow), (20, 0, True))
        self.assertGreater(len(split), 1)
        bodies = []
        for sample in split:
            self.assertLessEqual(len(sample["input_ids"]), 8192)
            body = supervised_text(sample, tokenizer)
            self.assertNotIn("masked observation", body)
            self.assertTrue(body.endswith("</tool_call><|im_end|>"))
            bodies.append(body)
        self.assertEqual("".join(bodies), all_body)
        self.assertEqual(Counter(re.findall(r'"step":(\d+)', "".join(bodies))),
                         Counter(str(number) for number in range(20)))

    def test_split_fails_explicitly_if_single_full_target_exceeds_limit(self):
        example = conversation()
        example["messages"][2] = assistant_call(1, "oversize", {"details": "A" * 8192})
        with self.assertRaisesRegex(ValueError, "alone with the opening prompt exceeds 8192"):
            masking.encode_sample(masking.ChatEncoder(ChatMLTokenizer()), example, split_overflow_turns=True)


class DryRunTests(unittest.TestCase):
    def setUp(self):
        self.directory = self.enterContext(TemporaryDirectory(dir=ROOT / "tests"))
        self.directory = Path(self.directory)
        self.dataset = self.directory / "d1.jsonl"
        self.dataset.write_text(json.dumps(conversation()) + "\n", encoding="utf-8")
        self.enterContext(redirect_stdout(io.StringIO()))
        self.enterContext(patch.dict(os.environ, {"WORLD_SIZE": "1"}))

    def test_qwen35_dry_run_locks_manifest_and_accumulation_without_weights(self):
        output = self.directory / "q35"
        with patch.object(train_qwen35_lora, "load_tokenizer", return_value=ChatMLTokenizer()) as load, \
                patch.object(train_qwen35_lora, "train") as train:
            result = train_qwen35_lora.main([
                "--group", "G4", "--dataset", str(self.dataset), "--output-dir", str(output),
                "--model-revision", "a" * 40, "--per-device-batch-size", "4", "--seed", "44", "--dry-run",
            ])
        self.assertEqual(result, 0)
        load.assert_called_once_with("Qwen/Qwen3.5-9B", revision="a" * 40)
        train.assert_not_called()
        manifest = json.loads((output / "run_manifest.json").read_text())
        self.assertEqual(manifest["model_revision"], "a" * 40)
        self.assertEqual(manifest["dataset_sha256"], masking.sha256_file(self.dataset))
        settings = manifest["hyperparameters"]
        self.assertEqual(settings, {
            "load_in_4bit": False, "bf16": True, "optim": "adamw_torch", "learning_rate": 1e-4,
            "lr_scheduler_type": "cosine", "warmup_ratio": 0.05, "batch_size": 16,
            "num_train_epochs": 5, "max_seq_len": 8192, "packing": False, "lora_rank": 32,
            "lora_alpha": 64, "lora_dropout": 0.05, "target_modules": "all-linear",
            "per_device_train_batch_size": 4, "gradient_accumulation_steps": 4, "seed": 44,
        })
        self.assertEqual(manifest["tokenization"]["retained_assistant_turns"], 2)
        self.assertGreater(manifest["tokenization"]["supervised_tokens"], 0)

    def test_qwen35_reuses_completed_adapter_and_latest_complete_resume_point(self):
        output = self.directory / "q35"
        output.mkdir()
        manifest = {"status": "running", "dataset_sha256": "first"}
        masking.write_json(output / "run_manifest.json", manifest)
        good = output / "checkpoint-5"
        good.mkdir()
        (output / "checkpoint-10").mkdir()
        for name in ("adapter_config.json", "adapter_model.safetensors", "optimizer.pt",
                     "scheduler.pt", "rng_state.pth", "trainer_state.json"):
            (good / name).write_text("fixture")
        self.assertEqual(train_qwen35_lora.existing_run(output, manifest), (False, str(good)))
        with self.assertRaisesRegex(ValueError, "different inputs"):
            train_qwen35_lora.existing_run(output, manifest | {"dataset_sha256": "different"})
        for name in ("adapter_config.json", "adapter_model.safetensors"):
            (output / name).write_text("fixture")
        masking.write_json(output / "run_manifest.json", manifest | {"status": "complete"})
        self.assertEqual(train_qwen35_lora.existing_run(output, manifest), (True, None))

    def test_qwen35_schedule_matches_partial_accumulation_each_epoch(self):
        settings = train_qwen35_lora.training_settings(1, 42)
        for samples, micro_steps, optimizer_steps in ((99, 495, 35), (95, 475, 30), (145, 725, 50)):
            self.assertEqual(train_qwen35_lora.training_schedule(samples, settings, None),
                             {"micro_steps": micro_steps, "optimizer_steps": optimizer_steps})
        self.assertEqual(train_qwen35_lora.training_schedule(99, settings, 1),
                         {"micro_steps": 1, "optimizer_steps": 1})

    def test_qwen35_rejects_invalid_batch_size_before_loading_tokenizer(self):
        with patch.object(train_qwen35_lora, "load_tokenizer") as load, redirect_stderr(io.StringIO()) as error:
            with self.assertRaises(SystemExit) as raised:
                train_qwen35_lora.main([
                    "--group", "G4", "--dataset", str(self.dataset), "--output-dir", str(self.directory),
                    "--per-device-batch-size", "3", "--dry-run",
                ])
        load.assert_not_called()
        self.assertEqual(raised.exception.code, 2)
        self.assertIn("positive divisor of 16", error.getvalue())

    def test_qwen35_rejects_eval_split_and_wrong_ablation_slice(self):
        example = conversation("d2")
        example["split"] = "eval"
        for group, error in (("G4", "Expected slice d1"), ("G2", "Only train split")):
            with self.subTest(group=group), redirect_stderr(io.StringIO()) as stderr:
                self.dataset.write_text(json.dumps(example) + "\n", encoding="utf-8")
                with patch.object(train_qwen35_lora, "load_tokenizer", return_value=ChatMLTokenizer()):
                    with self.assertRaises(SystemExit):
                        train_qwen35_lora.main([
                            "--group", group, "--dataset", str(self.dataset), "--output-dir", str(self.directory),
                            "--dry-run",
                        ])
                self.assertIn(error, stderr.getvalue())


def scored_row(task_id, checks, **fields):
    return {"task_id": task_id, "checks": [
        {"name": f"check_{index}", "status": status, "tacit_policy": index == 0}
        for index, status in enumerate(checks)
    ], **fields}


class StatisticsTests(unittest.TestCase):
    def test_scores_use_applicable_checks_and_ignore_summary_fields(self):
        score = compute_stats.score_task(scored_row("one_easy_01", ["FAIL", "PASS", "NA"],
                                                    strict_pass=True, rubric_score=1, tacit_pass_rate=1))
        self.assertEqual(score, compute_stats.TaskScore("easy", 0, 1, 0.5, False))
        self.assertEqual(compute_stats.score_task(scored_row("two_medium_01", ["NA", "PASS"])),
                         compute_stats.TaskScore("medium", 0, 0, 1.0, True))
        for checks in (["NA"], []):
            self.assertEqual(compute_stats.score_task(scored_row("three_easy_01", checks)),
                             compute_stats.TaskScore("easy", 0, 0, 0.0, False))
        with self.assertRaisesRegex(ValueError, "Unknown verifier status"):
            compute_stats.score_task(scored_row("four_easy_01", ["unknown"]))

    def test_exact_mcnemar_table_edges_and_asymmetric_gain(self):
        for b, c, expected in ((0, 0, 1), (1, 0, 1), (2, 0, 0.5), (3, 1, 0.625),
                               (10, 0, 1 / 512), (12, 2, 212 / 16384), (2, 12, 212 / 16384)):
            with self.subTest(b=b, c=c):
                self.assertAlmostEqual(compute_stats.exact_mcnemar_p(b, c), expected)
        self.assertEqual(compute_stats.mcnemar([True, True, False, False], [True, False, False, False]), {
            "both_pass": 1, "first_only_pass": 1, "second_only_pass": 0, "neither_pass": 2, "p_value": 1.0,
        })

    def test_paired_bootstrap_matches_known_distributions_and_seed_reproducibility(self):
        self.assertEqual(compute_stats.BOOTSTRAP_REPLICATES, 10_000)
        constant = compute_stats.paired_bootstrap([0.5, 0.75, 1], [0.25, 0.5, 0.75])
        self.assertEqual(constant, {"difference": 0.25, "ci_95": [0.25, 0.25]})
        # Resampling two pairs with deltas (-0.5, 1) yields -0.5, 0.25 or 1
        # with probabilities 1/4, 1/2 and 1/4, respectively.
        expected = {"difference": 0.25, "ci_95": [-0.5, 1.0]}
        self.assertEqual(compute_stats.paired_bootstrap([0.25, 1], [0.75, 0]), expected)
        self.assertEqual(compute_stats.paired_bootstrap([0.25, 1], [0.75, 0]), expected)

    def test_three_seed_sample_mean_and_standard_deviation(self):
        summary = compute_stats.mean_std([0.25, 0.5, 0.75])
        self.assertEqual(summary, {"mean": 0.5, "std": 0.25, "n_runs": 3})

    def test_cli_reads_complete_matrix_pairs_by_id_and_reports_both_output_formats(self):
        with TemporaryDirectory(dir=ROOT / "tests") as directory:
            root = Path(directory)
            for run_ids in compute_stats.RUNS.values():
                for run in run_ids:
                    rows = []
                    for number in range(80):
                        difficulty = "easy" if number < 40 else "medium"
                        passed = number < {"G4_s42": 40, "G4_s43": 60, "G4_s44": 80, "G4_Q4": 40}.get(run, 0)
                        rows.append(scored_row(f"{number}_{difficulty}_01", ["PASS" if passed else "FAIL", "PASS", "NA"]))
                    if run == "G0":
                        (root / "G0.json").write_text(json.dumps({"results": rows}), encoding="utf-8")
                    else:
                        (root / f"{run}.jsonl").write_text(
                            "".join(json.dumps(row) + "\n" for row in reversed(rows)), encoding="utf-8",
                        )
            json_out, md_out = root / "report.json", root / "report.md"
            self.assertEqual(compute_stats.main([
                "--results-dir", str(root), "--output-json", str(json_out), "--output-markdown", str(md_out),
            ]), 0)
            report = json.loads(json_out.read_text())
            self.assertEqual(report["tasks"], 80)
            self.assertEqual(len(report["runs"]), 13)
            self.assertEqual(report["groups"]["G4"]["strict_pass_at_1"], {"mean": 0.75, "std": 0.25, "n_runs": 3})
            self.assertAlmostEqual(report["groups"]["G4"]["rubric_score"]["overall"]["mean"], 0.875)
            self.assertAlmostEqual(report["groups"]["G4"]["rubric_score"]["medium"]["mean"], 0.75)
            self.assertAlmostEqual(report["groups"]["G4"]["tacit_policy_pass_rate"]["mean"], 0.75)
            test = report["comparisons"][0]["mcnemar_strict_majority_vote"]
            self.assertEqual(test["first_only_pass"], 60)
            self.assertEqual(test["second_only_pass"], 0)
            self.assertEqual(test["p_value"], 2 / 2**60)
            self.assertAlmostEqual(report["comparisons"][0]["strict_pass_at_1_delta"]["difference"], 0.75)
            self.assertAlmostEqual(report["comparisons"][0]["rubric_score_delta"]["difference"], 0.375)
            self.assertIn("75.00% ± 25.00%", md_out.read_text())
            self.assertIn("G4-Q4 vs G0-Q4", md_out.read_text())
            corrupt = root / "G1.jsonl"
            corrupt.write_text(corrupt.read_text().replace("79_medium_01", "99_medium_01"), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "G1 task IDs differ"):
                compute_stats.compute_report(root)


if __name__ == "__main__":
    unittest.main()
