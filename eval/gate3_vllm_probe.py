"""Probe served LoRA adapters with a non-eval two-turn causal diagnostic + non-empty reasoning & SHA check."""

import argparse
from datetime import date
import json
from pathlib import Path
import re

from common import PHASE, dumps, read_json
from env.runtime_params import build_initial_user_message
from eval.openai_client import ChatClient
from eval.run_eval_matrix import adapter_digest, client_options
from tools.schema import SYSTEM_MESSAGE, TOOLS

GROUPS = ("G4_s42", "G2_s42", "G3_s42")
DIAGNOSTIC_NAME = "Gatekeeper Diagnostic Panels"
DIAGNOSTIC_CODE = "PABCDEF1234-DIAG-001"
SALT_RE = re.compile(r"\b(?:P[0-9A-F]{10}-[A-Z0-9-]+|P0{6,}|r[0-9A-F]{10}_[co]\d+)\b")
THINK_RE = re.compile(r"^\s*(?:<think>\s*)?(.*?)\s*</think>", re.S)


def extract_reasoning(reply):
    for key in ("reasoning_content", "reasoning"):
        val = reply.get(key)
        if isinstance(val, str) and val.strip():
            return val.strip()
    content = reply.get("content") or ""
    if "</think>" in content:
        m = THINK_RE.search(content)
        if m and m.group(1).strip():
            return m.group(1).strip()
    return ""


def one_call(reply, expected_tool):
    calls = reply.get("tool_calls") or []
    if len(calls) != 1:
        raise ValueError(f"Expected one tool call, got {len(calls)}")
    call = calls[0]
    function = call["function"]
    if function["name"] != expected_tool:
        raise ValueError(f"Expected {expected_tool}, got {function['name']}")
    arguments = json.loads(function["arguments"])
    if not isinstance(arguments, dict):
        raise ValueError("Tool arguments are not an object")
    return call, arguments


def probe(group, config, user_prompt, *, allow_empty_reasoning=False, expected_adapter_sha=None):
    local_sha = adapter_digest(group)
    if expected_adapter_sha is not None and local_sha != expected_adapter_sha:
        raise ValueError(f"{group}: local checkpoint adapter SHA {local_sha} != expected {expected_adapter_sha}")
    require_reasoning = (group != "G2_s42") and not allow_empty_reasoning

    client = ChatClient(**client_options(config))
    try:
        messages = [
            {"role": "system", "content": SYSTEM_MESSAGE},
            {"role": "user", "content": user_prompt},
        ]
        first, first_meta = client.request_with_meta(
            messages, tools=TOOLS, tool_choice="auto", temperature=0.0,
        )
        if SALT_RE.search(dumps(first)):
            raise ValueError(f"{group}: Turn 1 emitted an unobserved or degenerate salt")
        call, arguments = one_call(first, "inspect_products")
        if arguments.get("product_queries") != [DIAGNOSTIC_NAME]:
            raise ValueError(f"{group}: Turn 1 did not use the exact public product name: {arguments}")
        r1 = extract_reasoning(first)
        if require_reasoning and len(r1) < 15:
            raise ValueError(f"{group}: Turn 1 missing/empty reasoning (<15 chars): {r1!r}")

        assistant = {"role": "assistant", "content": first.get("content") or "", "tool_calls": first["tool_calls"]}
        raw_reasoning = first.get("reasoning_content")
        if not isinstance(raw_reasoning, str) and isinstance(first.get("reasoning"), str):
            raw_reasoning = first["reasoning"]
        if isinstance(raw_reasoning, str):
            assistant["reasoning_content"] = raw_reasoning
        messages.extend((assistant, {
            "role": "tool",
            "tool_call_id": call["id"],
            "name": "inspect_products",
            "content": dumps({
                "products": [{
                    "id": 1, "code": DIAGNOSTIC_CODE, "name": DIAGNOSTIC_NAME,
                    "qty_available": 7.0, "virtual_available": 7.0,
                    "list_price": 100.0, "standard_price": 60.0, "uom": "Units",
                }],
                "missing_queries": [],
            }),
        }))
        second, second_meta = client.request_with_meta(
            messages, tools=TOOLS, tool_choice="auto", temperature=0.0,
        )
        _, second_args = one_call(second, "inspect_products")
        if DIAGNOSTIC_CODE not in (second_args.get("product_queries") or []):
            raise ValueError(f"{group}: Turn 2 did not adopt the observed code: {second_args}")
        if "seller_ids" not in (second_args.get("sections") or []):
            raise ValueError(f"{group}: Turn 2 did not request seller_ids: {second_args}")
        r2 = extract_reasoning(second)
        if require_reasoning and len(r2) < 15:
            raise ValueError(f"{group}: Turn 2 missing/empty reasoning (<15 chars): {r2!r}")

        return {
            "group": group,
            "served_model": config.get("model"),
            "adapter_sha256": local_sha,
            "turn1": {
                "arguments": arguments,
                "reasoning_chars": len(r1),
                "reasoning_preview": r1[:240],
                "finish_reason": first_meta.get("finish_reason"),
            },
            "turn2": {
                "arguments": second_args,
                "reasoning_chars": len(r2),
                "reasoning_preview": r2[:240],
                "finish_reason": second_meta.get("finish_reason"),
            },
            "passed": True,
        }
    finally:
        client.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--groups", type=Path, default=PHASE / "eval/groups.example.json")
    parser.add_argument("--out", type=Path, default=PHASE / "reports/gate3_vllm_probe.json")
    parser.add_argument("--group", action="append", choices=GROUPS)
    parser.add_argument("--expected-adapter-sha", default=None)
    parser.add_argument("--allow-empty-reasoning", action="store_true")
    args = parser.parse_args()
    config = read_json(args.groups)
    task = PHASE / "tasks/2002_easy_01_buy_only_baseline"
    scenario = read_json(task / "environment/scenario_data.json")
    public_name = scenario["products"][0]["name"]
    prompt = build_initial_user_message(task, anchor=date(2026, 12, 11))
    if prompt.count(public_name) < 1:
        raise ValueError("Could not locate the public product name in the diagnostic template")
    prompt = prompt.replace(public_name, DIAGNOSTIC_NAME)
    rows = [
        probe(
            group,
            config[group],
            prompt,
            allow_empty_reasoning=args.allow_empty_reasoning,
            expected_adapter_sha=args.expected_adapter_sha,
        )
        for group in (args.group or GROUPS)
    ]
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps({"diagnostic_task": "non_eval_two_turn", "groups": rows}, indent=2) + "\n")
    for row in rows:
        print(
            row["group"],
            "PASS",
            f"model={row['served_model']}",
            f"adapter={str(row['adapter_sha256'])[:16]}",
            f"r1={row['turn1']['reasoning_chars']}c",
            f"r2={row['turn2']['reasoning_chars']}c",
            flush=True,
        )
    print(f"GATE_3_NON_EVAL_PROBE_PASSED: {len(rows)} adapters")


if __name__ == "__main__":
    main()
