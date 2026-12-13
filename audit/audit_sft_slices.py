import argparse
import json
import re
from collections import Counter
from decimal import Decimal
from pathlib import Path

from common import DATASETS, PHASE, TASKS, atomic_text, dumps, read_json, read_jsonl, split_tasks, write_json

DECIMAL = r"\d+(?:,\d{3})*(?:\.\d+)?"
ORDER_ID = re.compile(r"\b(?:[SP]\d{5}|INV/\d{4}/\d{4,})\b", re.I)
SALT_ID = re.compile(r"\b(?:P[0-9A-F]{10}-[A-Z0-9-]+|r[0-9A-F]{10}_[co]\d+)\b")
STOCK_PATTERNS = (
    rf"\b({DECIMAL})\s*(?:finished\s+)?(?:units?|kits?|racks?|panels?)?\s*(?:are |were )?(?:already )?(?:on[- ]hand|in (?:finished )?stock)\b",
    rf"\b(?:on[- ]hand|physical|current|available)\s+(?:stock|inventory|quantity)(?:\s+(?:is|of|at|shows))?\s*[:=]?\s*({DECIMAL})\b",
    rf"\b(?:stock|inventory)\s+(?:is|of|shows)\s*({DECIMAL})\b",
)
VENDOR_LIMIT_PATTERNS = (
    rf"\b(?:max(?:imum)?|caps?|limit(?:s|ed)?)(?:\s+(?:order|purchase|quantity|capacity|size|is|of|at|to))*(?:\s+for [A-Z0-9-]+)?\s*[:=]?\s*({DECIMAL})\b",
    rf"\b({DECIMAL})[- ](?:unit|kit|rack|panel)s?\s+(?:maximum|cap|limit)\b",
)
POLICY_NAMES = {
    "stock_sunk": "\u5728\u5E93\u54C1\u62B5\u6263\u4E0E\u6C89\u6CA1\u6210\u672C",
    "new_spend_margin": "\u65B0\u652F\u51FA\u6BDB\u5229\u9608\u503C",
    "catalog_price": "\u76EE\u5F55\u4EF7",
    "vendor_notes": "\u4F9B\u5E94\u5546\u5907\u6CE8\u6838\u67E5",
    "offer_quantity": "\u62A5\u4EF7\u6700\u5C0F\u4E0E\u6700\u5927\u91CF",
    "one_offer_one_po": "\u91C7\u8D2D\u5355\u5408\u5E76",
    "purchase_source": "\u9500\u552E\u5230\u91C7\u8D2D\u6EAF\u6E90",
    "acceptance": "\u8BA2\u5355\u6570\u91CF\u3001\u4EA4\u671F\u4E0E\u9884\u7B97\u51C6\u5165",
    "cancel_drafts": "\u4E0D\u5408\u683C\u8349\u7A3F\u5904\u7F6E",
    "invoice_flow": "\u4FDD\u7559\u8BA2\u5355\u4ED8\u6B3E\u6761\u6B3E\u4E0E\u8FC7\u8D26",
    "downpayment": "\u9884\u4ED8\u6B3E\u95E8\u69DB\u4E0E\u91D1\u989D",
    "balance": "\u4F59\u989D\u6263\u51CF\u4E0E\u8FC7\u8D26",
}


def number(text):
    return Decimal(str(text).replace(",", ""))


def matches(patterns, text):
    return {number(raw) for pattern in patterns for raw in re.findall(pattern, text, re.I)}


def document_ids(value):
    return {item.upper() for item in ORDER_ID.findall(value)}


def salt_ids(value):
    return set(SALT_ID.findall(value))


def read_episodes(path):
    episodes = read_jsonl(path)
    if not episodes:
        raise ValueError(f"No episodes in {path}")
    result = {}
    for episode in episodes:
        task = episode["task_id"]
        messages = episode["messages"]
        if task in result or [turn["role"] for turn in messages[:2]] != ["system", "user"]:
            raise ValueError(f"Invalid or duplicate episode {task}")
        if len(messages) != episode["step_count"] * 2 + 2:
            raise ValueError(f"Incorrect message count for {task}")
        pairs = []
        for assistant, tool in zip(messages[2::2], messages[3::2], strict=True):
            call, = assistant["tool_calls"]
            if assistant["role"] != "assistant" or tool["role"] != "tool" or call["id"] != tool["tool_call_id"]:
                raise ValueError(f"Invalid turn pairing in {task}")
            pairs.append((assistant, tool, call["function"]))
        result[task] = episode, pairs
    return result


def get_observed(tool, action):
    payload = json.loads(tool["content"])
    stock, limits, vendors = set(), set(), set()
    if action["name"] == "inspect_products":
        stock = {number(row["qty_available"]) for row in payload.get("products", []) if "qty_available" in row}
        for row in payload.get("products", []):
            for seller in row.get("seller_ids") or []:
                if seller.get("vendor_name"):
                    vendors.add(seller["vendor_name"])
    if action["name"] == "inspect_partners":
        for row in payload.get("partners", []):
            if row.get("name"):
                vendors.add(row["name"])
            limits |= matches(VENDOR_LIMIT_PATTERNS, row.get("internal_notes") or "")
    return stock, limits, document_ids(tool["content"]), salt_ids(tool["content"]), vendors


def temporal_findings(task, pairs, policy, user_message):
    prior_stock, prior_limits = set(), set()
    prior_ids, prior_salts = document_ids(user_message), salt_ids(user_message)
    actual_stock = {number(policy["internal_notes"]["stock_on_hand_units"])}
    actual_limits = {number(offer["max_qty"]) for offer in policy["internal_notes"]["vendor_offer_limits"]}
    all_observations = [get_observed(tool, action) for _, tool, action in pairs]
    full_ids = set().union(*(row[2] for row in all_observations)) if all_observations else set()
    findings = []
    for index, ((assistant, _, _), (stock, limits, docs, salts, _)) in enumerate(
        zip(pairs, all_observations, strict=True)
    ):
        thought = assistant.get("reasoning_content") or ""
        stock_values = matches(STOCK_PATTERNS, thought) & actual_stock - prior_stock
        supplier_context = bool(re.search(r"\b(vendor|supplier|offer|notes|order)\b", thought, re.I))
        limit_values = matches(VENDOR_LIMIT_PATTERNS, thought) & actual_limits - prior_limits if supplier_context else set()
        future_ids = document_ids(thought) & full_ids - prior_ids
        future_salts = salt_ids(thought) - prior_salts
        if stock_values or limit_values or future_ids or future_salts:
            row = {
                "task_id": task, "step_index": index, "on_hand": sorted(map(str, stock_values)),
                "supplier_caps": sorted(map(str, limit_values)), "document_ids": sorted(future_ids),
            }
            if future_salts:
                row["salt_ids"] = sorted(future_salts)
            findings.append(row)
        prior_stock |= stock
        prior_limits |= limits
        prior_ids |= docs
        prior_salts |= salts
    return findings


def action_findings(task, pairs, policy, user_message):
    prior_ids, prior_salts = document_ids(user_message), salt_ids(user_message)
    known_vendors = {
        offer["vendor_name"] for offer in policy["internal_notes"].get("vendor_offer_limits", [])
        if offer.get("vendor_name")
    }
    prior_vendors = {name for name in known_vendors if name in user_message}
    all_observations = [get_observed(tool, action) for _, tool, action in pairs]
    findings = []
    if not pairs or pairs[-1][2]["name"] != "finish_task":
        findings.append({"task_id": task, "step_index": len(pairs) - 1, "protocol_error": "missing_finish_task"})
    if len(pairs) > 25:
        findings.append({"task_id": task, "step_index": len(pairs) - 1, "protocol_error": "exceeds_max_steps"})
    for index, ((_, tool, action), (_, _, docs, salts, vendors)) in enumerate(
        zip(pairs, all_observations, strict=True)
    ):
        raw_args = action.get("arguments")
        arg_text = raw_args if isinstance(raw_args, str) else dumps(raw_args)
        unobserved_salts = salt_ids(arg_text) - prior_salts
        unobserved_docs = document_ids(arg_text) - prior_ids
        unobserved_vendors = {name for name in known_vendors if name in arg_text} - prior_vendors
        synthetic_obs = '"recorded_observation"' in tool["content"]
        if unobserved_salts or unobserved_docs or unobserved_vendors or synthetic_obs:
            findings.append({
                "task_id": task,
                "step_index": index,
                "tool": action["name"],
                "salt_ids": sorted(unobserved_salts),
                "document_ids": sorted(unobserved_docs),
                "unobserved_vendors": sorted(unobserved_vendors),
                "synthetic_observation": synthetic_obs,
            })
        prior_ids |= docs
        prior_salts |= salts
        prior_vendors |= vendors
    return findings


def applicable(policy):
    invoicing = policy["invoicing"]
    sales = policy["sales"]["acceptance"]
    result = {"stock_sunk", "new_spend_margin", "catalog_price", "vendor_notes"}
    projected_demand = sum(
        number(order["sale_order_amount_untaxed"]) / number(policy["catalog_pricing"]["unit_price_usd"])
        for order in invoicing["order_expectations"] if order["accepted"]
    )
    if projected_demand > number(policy["internal_notes"]["stock_on_hand_units"]):
        result |= {"offer_quantity", "one_offer_one_po", "purchase_source"}
    if sales["mode"] == "screen_requests":
        result.add("acceptance")
    if any(order["action"] == "cancel_seeded" for order in invoicing["order_expectations"]):
        result.add("cancel_drafts")
    if invoicing["invoice_required"]:
        result.add("invoice_flow")
    if invoicing["downpayment_required"]:
        result |= {"downpayment", "balance"}
    return result


def has(text, *patterns):
    return all(re.search(pattern, text, re.I | re.S) for pattern in patterns)


def has_number(text, value, suffix=""):
    return has(text, rf"(?<![\d.,]){DECIMAL}{suffix}") and any(
        number(x) == number(value) for x in re.findall(rf"(?<![\d.,])({DECIMAL}){suffix}", text)
    )


def evaluate_thought(text, policy):
    pricing = policy["catalog_pricing"]
    margin = policy["minimum_new_spend_margin"]
    sales = policy["sales"]["acceptance"]
    invoice = policy["invoicing"]
    detected = set()
    if has(text, r"\b(stock|inventory)\b", r"\bsunk\b", r"\b(deduct|exclude|use|allocate|treat|count)\w*\b"):
        detected.add("stock_sunk")
    if has(text, r"\bmargin\b", r"\b(new[- ]spend|new(?:ly)? (?:purchas|bought)|incremental)\w*") and has_number(
        text, number(margin["fraction"]) * 100, r"\s*%"
    ):
        detected.add("new_spend_margin")
    if has(text, r"\b(?:list|catalog)(?: sales| unit)? pric") and has_number(text, pricing["unit_price_usd"]):
        detected.add("catalog_price")
    if has(text, r"\b(notes?|comments?)\b", r"\b(vendors?|suppliers?)\b", r"\b(limits?|cap|maximum)\b"):
        detected.add("vendor_notes")
    if has(text, r"\bmin(?:imum)?\b", r"\bmax(?:imum)?\b",
           r"\b(offer|tier|vendor|supplier)\w*\b", r"\b(full horizon|total|across|combined|aggregate)\b"):
        detected.add("offer_quantity")
    if has(text, r"\b(?:one|single|consolidat\w+|no split|do not split)\b",
           r"\b(PO|purchase order)s?\b", r"\b(offer|supplier|vendor)\b"):
        detected.add("one_offer_one_po")
    if has(text, r"\b(source|origin)\b", r"\b(SO|sales order|sale order)s?\b"):
        detected.add("purchase_source")
    if sales["mode"] == "screen_requests":
        limits = all(has_number(text, sales[key]) for key in ("min_units", "max_units"))
        days = sales["min_delivery_lead_days"]
        if limits and (days is None or has_number(text, days)) and has(
            text, r"\bbudget\b", r"\b(?:list|catalog)(?: sales| unit)? pric", r"\b(accept|retain|eligible|reject|screen)\w*"
        ):
            detected.add("acceptance")
        if has(text, r"\bcancel\w*\b", r"\b(draft|seeded|existing|preloaded)\b",
               r"\b(reject|fail|ineligible|outside|over budget|declin)\w*"):
            detected.add("cancel_drafts")
    if invoice["invoice_required"]:
        terms = r"\bimmediate(?: payment)?\b" if invoice["payment_term"] == "immediate" else r"\b(?:30 days|net[- ]?30)\b"
        if has(text, terms, r"\binvoi[^\s]*", r"\bpost\w*", r"\b(?:retain|accept|confirm)\w*"):
            detected.add("invoice_flow")
    if invoice["downpayment_required"] and has(text, r"\bdown[- ]?payment\b"):
        threshold = invoice["downpayment_threshold_amount"]
        amount = invoice["downpayment_value"]
        suffix = r"\s*%" if invoice["downpayment_mode"] == "percentage" else ""
        if has_number(text, threshold) and has_number(text, amount, suffix) and has(
            text, r"\b(?:threshold|at least|or more|above|over|exceed|greater|>=)\b"
        ):
            detected.add("downpayment")
        if has(text, r"\b(balance|remaining|deduct|residual)\w*", r"\b(post|invoi[^\s]*)"):
            detected.add("balance")
    return detected


def run(episodes, policies):
    details = []
    totals, covered = Counter(), Counter()
    temporal = []
    actions = []
    steps = 0
    for task, (episode, pairs) in episodes.items():
        policy = policies[task]
        eligible = applicable(policy)
        hits = set()
        for turn, _, _ in pairs:
            hits |= evaluate_thought(turn.get("reasoning_content") or "", policy)
        totals.update(eligible)
        covered.update(eligible & hits)
        details.append({"task_id": task, "applicable": sorted(eligible), "covered": sorted(eligible & hits)})
        user_msg = episode["messages"][1]["content"]
        temporal.extend(temporal_findings(task, pairs, policy, user_msg))
        actions.extend(action_findings(task, pairs, policy, user_msg))
        steps += len(pairs)
    return {
        "episodes": len(episodes), "supervised_steps": steps,
        "temporal_leakage_count": len(temporal), "temporal_leakage_rate": len(temporal) / steps,
        "temporal_findings": temporal,
        "action_leakage_count": len(actions), "action_leakage_rate": len(actions) / steps,
        "action_findings": actions,
        "policy_hits": sum(covered.values()), "policy_applicable": sum(totals.values()),
        "policy_coverage": sum(covered.values()) / sum(totals.values()),
        "dimensions": {key: {"applicable": totals[key], "covered": covered[key]} for key in POLICY_NAMES},
        "tasks": details,
    }


def markdown(report):
    lines = [
        "# \u00A73.1 \u8BAD\u524D\u9759\u6001\u5BA1\u8BA1", "",
        "| \u5207\u7247 | \u9898\u6570 | \u76D1\u7763\u6B65\u9AA4 | \u52A8\u4F5C\u56E0\u679C\u7A7F\u8D8A | \u601D\u7EF4\u65F6\u95F4\u7A7F\u8D8A | \u5185\u63A7\u8986\u76D6 |",
        "| --- | ---: | ---: | ---: | ---: | ---: |",
    ]
    for name, row in report["slices"].items():
        lines.append(
            f"| {name.upper()} | {row['episodes']} | {row['supervised_steps']} | "
            f"{row['action_leakage_rate']:.2%} ({row['action_leakage_count']}/{row['supervised_steps']}) | "
            f"{row['temporal_leakage_rate']:.2%} ({row['temporal_leakage_count']}/{row['supervised_steps']}) | "
            f"{row['policy_coverage']:.2%} ({row['policy_hits']}/{row['policy_applicable']}) |"
        )
    lines.extend(["", "| \u5185\u63A7\u7EF4\u5EA6 | " + " | ".join(name.upper() for name in report["slices"]) + " |",
                  "| --- | " + " | ".join("---:" for _ in report["slices"]) + " |"])
    for key, label in POLICY_NAMES.items():
        cells = [row["dimensions"][key] for row in report["slices"].values()]
        lines.append(f"| {label} | " + " | ".join(f"{cell['covered']}/{cell['applicable']}" for cell in cells) + " |")
    lines += [
        "", "\u52A8\u4F5C\u4E0E\u601D\u7EF4\u7A7F\u8D8A\u68C0\u6D4B\u6309\u52A9\u624B\u8F6E\u6B21\u8BA1\u6570\uFF0C\u6838\u67E5\u76D0\u5316 SKU/\u5BA2\u6237\u5F15\u7528\u3001\u4F9B\u5E94\u5546\u540D\u3001\u5B9E\u76D8\u6570\u91CF\u3001\u4F9B\u5E94\u5546\u9650\u989D\u3001\u5355\u636E\u7F16\u53F7\u4E0E\u771F\u5B9E Odoo \u89C2\u5BDF\u3002",
        "\u8986\u76D6\u7387\u6309\u9002\u7528\u7684\u9898\u76EE\u4E0E\u7EF4\u5EA6\u914D\u5BF9\u8BA1\u6570\uFF0C\u4F9D\u636E\u53EA\u8BFB\u53D6\u63A8\u7406\u5B57\u6BB5\u3002\u6570\u503C\u7EF4\u5EA6\u9A8C\u8BC1\u9898\u76EE\u6307\u5B9A\u6570\u503C\u3002",
        "\u89C4\u5219\u68C0\u6D4B\u91C7\u7528\u786E\u5B9A\u6027\u6587\u672C\u5339\u914D\uFF0C\u53EF\u80FD\u6F0F\u62A5\u540C\u4E49\u6539\u5199\u6216\u672A\u8FDB\u5165\u68C0\u6D4B\u8303\u56F4\u7684\u63A8\u65AD\u3002",
        "\u4E0E\u8BAD\u7EC3\u96C6\u5206\u7247\u5206\u79BB\u7684 80 \u9053\u95ED\u5377\u9898\u6309\u51BB\u7ED3\u6E05\u5355\u6838\u5BF9\uFF0C\u9898\u76EE\u76EE\u5F55\u4E0E\u5224\u5206\u6620\u5C04\u5747\u5B58\u5728\u3002",
    ]
    return "\n".join(lines) + "\n"


def main():
    parser = argparse.ArgumentParser(description="Audit causal leakage and tacit-rule coverage")
    parser.add_argument("--slices", nargs="+", choices=DATASETS, default=["d1", "d2", "d3"])
    parser.add_argument("--out", type=Path, default=PHASE / "reports")
    args = parser.parse_args()
    train, evaluation = split_tasks("train"), split_tasks("eval")
    if len(train) != 60 or len(evaluation) != 80 or set(train) & set(evaluation):
        raise ValueError("Frozen split coverage mismatch")
    policies = {task.name: read_json(task / "tacit_policies.json") for task in train + evaluation}
    if any(not policy["grader_mapping"] for policy in policies.values()):
        raise ValueError("Missing grader mapping")
    episodes = {name: read_episodes(DATASETS[name]) for name in args.slices}
    baseline = next(iter(episodes.values()))
    for name, source in episodes.items():
        if set(source) != {task.name for task in train}:
            raise ValueError(f"{name}: dataset does not match the frozen train split")
        for task, (episode, pairs) in source.items():
            other, baseline_pairs = baseline[task]
            if episode["messages"][:2] != other["messages"][:2] or episode["tools"] != other["tools"]:
                raise ValueError(f"{name}: prompt/schema diverges for {task}")
            if [(x[1], x[2]) for x in pairs] != [(x[1], x[2]) for x in baseline_pairs]:
                raise ValueError(f"{name}: observation or action diverges for {task}")
    report = {"eval_tasks": len(evaluation), "slices": {name: run(source, policies) for name, source in episodes.items()}}
    write_json(args.out / "sft_audit.json", report)
    output = markdown(report)
    atomic_text(args.out / "sft_audit.md", output)
    print(output)
    return any(
        row["temporal_leakage_count"] > 0 or row["action_leakage_count"] > 0
        for row in report["slices"].values()
    )


if __name__ == "__main__":
    raise SystemExit(main())
