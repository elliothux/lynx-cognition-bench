"""Generate policy-grounded, step-wise causal Lynx SFT dataset (D1-v2) with zero-leakage validation."""

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
import copy
import hashlib
import json
from pathlib import Path
import re

from common import DATASETS, PHASE, dumps, read_json, read_jsonl, write_json, write_jsonl
from compiler.d1_v2_projection import (
    ORDER_ID_RE,
    SALT_ID_RE,
    STOCK_PATTERNS,
    VENDOR_LIMIT_PATTERNS,
    build_step_projection,
    compile_rule_bank,
    compute_window_start_step,
    dec,
    load_local_qwen35_tokenizer,
    pattern_numbers,
)
from compiler.generate_d3_posthoc import causal_step_count, causal_tokens, source_steps

PROMPT_VERSION = 3
PROJECTION_VERSION = 2
VALIDATION_VERSION = 2
READ_ONLY_TOOLS = frozenset({"inspect_products", "inspect_partners", "list_documents"})

CHAR_LIMITS = {
    "save_worksheet_easy": 480,
    "save_worksheet_medium": 760,
    "cancel_single": 310,
    "cancel_batch": 520,
    "upsert_sales_orders": 340,
    "po_field_update": 250,
    "po_create_or_confirm": 400,
    "invoice_regular": 300,
    "invoice_dp_or_draft": 360,
    "read_tool": 240,
}

ANTI_DEFENSIVE_PATTERNS = (
    r"\bobserved_facts\b",
    r"\bapplicable_rules\b",
    r"\bcurrent_action\b",
    r"\baction_subkind\b",
    r"\bsanitized_worksheet_csv\b",
    r"\bbased on the provided\b",
    r"\bper the confirmed\b",
    r"\baccording to (?:the )?(?:confirmed |applicable )?(?:policy|policies|rules)\b",
    r"\bto ensure compliance\b",
    r"\bstrictly following\b",
    r"\bwithout assuming\b",
    r"\bwithout inferring\b",
    r"\bas instructed\b",
    r"\bit should be noted\b",
    r"\bno payment term (?:is )?set\b",
)

INSTRUCTION_D1_V2 = f"""Write one brief, natural first-person English working note ("I'll...", "Under TIER_DP_A...") for the operator immediately before the specified Odoo action.

You receive four strictly causal inputs:
- `task`: public customer requests, anchor date, and read-only instance parameters (`erp_bench.min_margin_percent`, `erp_bench.billing_tier`, `erp_bench.intake_bounds`).
- `observed_facts`: verified records from earlier Odoo calls (`< step_index`) visible in the active context window, plus exact Decimal arithmetic derived from those records and `task`. Any omitted value (such as an uninspected supplier's Internal Notes cap) is unknown.
- `applicable_rules`: company business rules keyed to this workflow's public parameters. They state general rules, not proof that a document exists or a limit was checked.
- `current_action`: `step_index`, `tool`, `action_subkind`, and intended arguments (`save_worksheet` provides `sanitized_worksheet_csv` with uninspected vendor caps stripped). Intended arguments are not proof of existing state.

Explain only the immediate business decision in direct operator prose using concrete quantities, dollar amounts, dates, or record IDs from `task` and `observed_facts`:
- `save_worksheet` (2-4 short sentences, <={CHAR_LIMITS['save_worksheet_easy']} chars Easy / <={CHAR_LIMITS['save_worksheet_medium']} chars Medium): When `intake_bounds` is `all`, note that all requests within their pre-tax budget caps at catalog list price are retained; otherwise apply the unit window, any active minimum lead days (`none` means no lead-day floor), and `qty * list_price <= budget_cap` (preferring observed quotation `amount_untaxed`), distinguishing retained existing quotations, new eligible orders, rejected existing quotations to cancel, and rejected unseeded requests to skip without creating drafts. State retained demand, available stock as sunk cost (when present in `observed_facts`), `minimum_uncovered_demand`, and—only if purchasing is planned in `sanitized_worksheet_csv`—how the planned supplier order(s) satisfy observed offer minimums/prices, lead times, any observed vendor Internal Notes caps, and the `min_margin_percent` new-spend margin floor (noting when an offer minimum or deadline split leaves stock on hand). If stock covers all retained demand, state that no purchase is needed and skip supplier rules.
- `cancel_sales_orders` (1-2 short sentences, <={CHAR_LIMITS['cancel_single']} chars single / <={CHAR_LIMITS['cancel_batch']} chars batch): Give each existing quotation's concrete failed eligibility condition (unit window, lead days, or pre-tax budget cap).
- `upsert_sales_orders` (1-2 short sentences, <={CHAR_LIMITS['upsert_sales_orders']} chars): Match `action_subkind`—distinguish creating, updating commitment dates, or confirming existing quotations; cite catalog list price, commitment date, or payment term only when relevant to fields being written or confirmed.
- `create_purchase_orders` (1-2 short sentences, <={CHAR_LIMITS['po_create_or_confirm']} chars create/confirm / <={CHAR_LIMITS['po_field_update']} chars field update): Match `action_subkind`—for a new RFQ, relate quantity to uncovered demand, stock split, and observed offer minimum/price/lead time (and new-spend margin vs `min_margin_percent`); for an `origin` update, name the linked confirmed sales orders; for a `date_planned` update, state the arrival schedule; for confirmation, state why this single PO per supplier offer is ready. Never claim to have checked a supplier's Internal Notes unless present in `observed_facts`.
- `create_customer_invoices` (1-2 short sentences, <={CHAR_LIMITS['invoice_dp_or_draft']} chars): Name `billing_tier` and the confirmed sales order's observed `amount_untaxed`. On down-payment tiers (`TIER_DP_A`: `>= $6,000.00` -> `$250.00` fixed; `TIER_DP_B`: `>= $2,000.00` -> `40%`), explicitly compare dollar `amount_untaxed` against the threshold (never unit count) to justify posting the down payment first, posting the follow-up regular balance invoice (which automatically deducts the posted down payment), or posting one regular invoice below threshold. Match `action_subkind` by distinguishing an unposted draft (`post=false`), posting an existing draft (`use_existing_draft=true, post=true`), and creating+posting in one call, plus payment term and `clear_taxes`. Never mention down-payment thresholds on non-down-payment tiers.
- `list_documents` / `inspect_products` / `inspect_partners` (1 short sentence, <={CHAR_LIMITS['read_tool']} chars): State plainly what record or state you are checking and why, without predicting results.

Style & safety:
- Sound like a sharp human operations specialist, never an AI disclaimer or policy recital. Do not mention schema field names or defensive filler ("based on the provided", "per the confirmed", "according to policy", "to ensure compliance", "strictly following", "without assuming", "as instructed", "it should be noted").
- Never invent or cite unobserved IDs, supplier limits, dropped stock counts, or absent fields. Single paragraph only: no newlines, markdown, XML tags, or bullet lists.
Return ONLY valid JSON: {{"step_index": <int>, "thought": "..."}}"""


def max_chars_for(meta):
    tool = meta["tool"]
    sub = meta["action_subkind"]
    if tool == "save_worksheet":
        return CHAR_LIMITS["save_worksheet_medium"] if meta["is_medium"] else CHAR_LIMITS["save_worksheet_easy"]
    if tool == "cancel_sales_orders":
        return CHAR_LIMITS["cancel_single"] if sub == "cancel_single_quotation" else CHAR_LIMITS["cancel_batch"]
    if tool == "upsert_sales_orders":
        return CHAR_LIMITS["upsert_sales_orders"]
    if tool == "create_purchase_orders":
        if sub in {"update_po_origin_only", "update_po_date_planned_only"}:
            return CHAR_LIMITS["po_field_update"]
        return CHAR_LIMITS["po_create_or_confirm"]
    if tool == "create_customer_invoices":
        if sub == "create_and_post_regular_single" and meta["billing_tier"] not in {"TIER_DP_A", "TIER_DP_B"}:
            return CHAR_LIMITS["invoice_regular"]
        return CHAR_LIMITS["invoice_dp_or_draft"]
    return CHAR_LIMITS["read_tool"]


def validate_d1_step_thought(item, expected_index, projection, allowed_tokens):
    if not isinstance(item, dict) or set(item) != {"step_index", "thought"}:
        raise ValueError(f"Expected exact keys {{step_index, thought}} at step {expected_index}")
    if type(item["step_index"]) is not int or item["step_index"] != expected_index:
        raise ValueError(f"step_index mismatch: expected {expected_index}, got {item.get('step_index')!r}")
    thought = item["thought"]
    if not isinstance(thought, str) or not thought.strip():
        raise ValueError(f"Empty thought at step {expected_index}")
    thought = thought.strip()
    if "\n" in thought or "\r" in thought:
        raise ValueError("Thought must be a single paragraph without line breaks")
    if re.search(r"</?think>|<\|im_(?:start|end)\|>|```", thought, re.I):
        raise ValueError("Forbidden markup/ChatML token in thought")
    if re.search(r"[\u4e00-\u9fff]", thought):
        raise ValueError("CJK characters are forbidden in English operator thoughts")

    meta = projection["meta"]
    limit = max_chars_for(meta)
    if len(thought) < 25 or len(thought) > limit:
        raise ValueError(f"Thought length {len(thought)} outside [25, {limit}] for {meta['action_subkind']}")

    for pat in ANTI_DEFENSIVE_PATTERNS:
        if re.search(pat, thought, re.I):
            raise ValueError(f"Forbidden defensive/meta phrase matched: {pat}")

    unobserved_tokens = causal_tokens(thought) - allowed_tokens
    if unobserved_tokens:
        raise ValueError(f"Unobserved causal tokens cited: {sorted(unobserved_tokens)}")

    # Missing vendor Internal Notes guard (P0-1 + P1-3)
    claimed_caps = pattern_numbers(VENDOR_LIMIT_PATTERNS, thought)
    unobserved_caps = claimed_caps - meta["observed_cap_numbers"] - meta.get("public_cap_numbers", set())
    if unobserved_caps:
        raise ValueError(f"Unobserved vendor cap numbers cited: {sorted(map(str, unobserved_caps))}")
    if not meta["all_vendor_notes_inspected"]:
        if not meta["observed_cap_numbers"] and re.search(
            r"\b(?:internal notes?|vendor notes?)\b.*\b(?:checked|verified|confirm|allow|limit|cap|up to)\b",
            thought,
            re.I,
        ):
            raise ValueError("Claimed vendor Internal Notes were checked/verified when none were inspected")
        for uninspected_v in meta.get("uninspected_vendor_names", set()):
            if uninspected_v in thought and re.search(
                rf"{re.escape(uninspected_v)}[^.;]{{0,60}}\b(?:notes?|cap|limit|maximum|up to)\b",
                thought,
                re.I,
            ):
                raise ValueError(f"Claimed note/cap for uninspected vendor {uninspected_v}")

    # Dropped 8192-window stock guard (P0-4)
    if meta["stock_dropped"] and meta["dropped_stock_val"] is not None:
        cited_stocks = pattern_numbers(STOCK_PATTERNS, thought)
        if meta["dropped_stock_val"] in cited_stocks:
            raise ValueError(f"Cited stock count {meta['dropped_stock_val']} that scrolled outside 8192 window")
        if re.search(r"\b(?:from stock|on[- ]hand|in stock)\b", thought, re.I):
            raise ValueError("Claimed stock availability when initial stock scrolled outside 8192 window")

    # Tool & subkind semantic polarity guards (P1-2 / P1-3)
    tool = meta["tool"]
    sub = meta["action_subkind"]
    tier = meta["billing_tier"]

    if tool in {"create_purchase_orders", "upsert_sales_orders", "create_customer_invoices"}:
        if re.search(r"\b(?:I'd|I\u2019d|I would|I'll skip|I\u2019ll skip|I'll hold|I\u2019ll hold|do not confirm|falls below the .* floor)\b", thought, re.I):
            raise ValueError(f"{tool} thought contradicts executed action with skip/hold/below-floor phrasing")

    if tool == "cancel_sales_orders":
        if not re.search(r"\b(?:below|above|exceed\w*|outside|short|ineligible|over|fail\w*|under|less than|more than)\b", thought, re.I):
            raise ValueError("cancel_sales_orders thought must state a concrete rejection condition")

    if tool == "create_customer_invoices":
        if tier in {"TIER_NONE", "TIER_IMM", "TIER_NET30"}:
            if re.search(r"\bdown[- ]?payment\b|\$6,?000|\$2,?000", thought, re.I):
                raise ValueError(f"Non-downpayment tier {tier} must not mention down-payment rules")
        elif tier in {"TIER_DP_A", "TIER_DP_B"}:
            thresh_num = dec("6000") if tier == "TIER_DP_A" else dec("2000")
            nums_in_thought = {dec(x) for x in re.findall(r"\d+(?:,\d{3})*(?:\.\d+)?", thought)}
            if sub == "create_and_post_regular_balance_deducting_downpayment":
                if not re.search(r"\b(?:balance|remaining|deduct\w*|after)\b", thought, re.I):
                    raise ValueError("Balance invoice thought must explain deducting the posted down payment")
            elif sub in {"create_and_post_downpayment_fixed", "create_and_post_downpayment_percent", "create_and_post_regular_single"}:
                if thresh_num not in nums_in_thought:
                    raise ValueError(f"{tier} initial invoice thought must explicitly compare against ${thresh_num}")
                if sub == "create_and_post_regular_single":
                    if not re.search(r"\b(?:below|under|less than|stays below|falls below|short of)\b", thought, re.I):
                        raise ValueError("Below-threshold regular invoice must state untaxed total is below threshold")
                else:
                    if not re.search(r"\b(?:at least|clears|exceeds|above|over|meets|reaches|>=)\b", thought, re.I):
                        raise ValueError("Down-payment invoice must state untaxed total meets/exceeds threshold")

        if sub.startswith("create_unposted_"):
            if not re.search(r"\b(?:draft|unposted|leave it unposted|without posting)\b", thought, re.I):
                raise ValueError("post=false invoice thought must clearly state creating an unposted draft")
            if re.search(r"\bI(?:'ll|\u2019ll| will)\s+(?:create and )?post\b", thought, re.I):
                raise ValueError("post=false invoice thought must not claim to post the invoice now")
        elif sub == "post_existing_regular_draft":
            if not (re.search(r"\b(?:existing|draft)\b", thought, re.I) and re.search(r"\bpost\w*\b", thought, re.I)):
                raise ValueError("use_existing_draft=true,post=true thought must explain posting the existing draft")

    return {"step_index": expected_index, "thought": thought}


def parse_d1_response(content, expected_index, projection, allowed_tokens):
    text = (content or "").strip()
    fence = re.fullmatch(r"(?s)```(?:json)?\s*(.*?)\s*```", text)
    parsed = json.loads(fence[1] if fence else text)
    if isinstance(parsed, list) and len(parsed) == 1:
        parsed = parsed[0]
    return validate_d1_step_thought(parsed, expected_index, projection, allowed_tokens)


def is_reused_d3_step(step_index, ws_idx, tool):
    return step_index < ws_idx and tool in READ_ONLY_TOOLS


def verify_frozen_alignment(d1_v1, d2, d3, train_index):
    if not (len(d1_v1) == len(d2) == len(d3) == 60):
        raise ValueError("Expected 60 episodes across D1-v1, D2, and D3")
    if len(train_index) != 1102 or sum(r["confirmed_rationale"] for r in train_index) != 152:
        raise ValueError("Stage 1 train_steps_1102.jsonl provenance invariant violated")
    for e1, e2, e3 in zip(d1_v1, d2, d3, strict=True):
        if not (e1["task_id"] == e2["task_id"] == e3["task_id"]):
            raise ValueError("Episode task_id ordering mismatch")
        if not (e1["tools"] == e2["tools"] == e3["tools"]):
            raise ValueError(f"Tool schema mismatch on {e2['task_id']}")
        for label, other in (("d1_v1", e1), ("d3", e3)):
            for m_other, m_raw in zip(other["messages"], e2["messages"], strict=True):
                stripped = {k: v for k, v in m_other.items() if k != "reasoning_content"}
                if stripped != m_raw:
                    raise ValueError(f"{label} action/observation diverged from D2 on {e2['task_id']}")


def cache_digest(messages, model, base_url, rule_bank_sha):
    blob = dumps({
        "prompt_version": PROMPT_VERSION,
        "projection_version": PROJECTION_VERSION,
        "validation_version": VALIDATION_VERSION,
        "model": model,
        "temperature": 0.0,
        "base_url": base_url,
        "rule_bank_sha256": rule_bank_sha,
        "messages": messages,
    })
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def annotate_d1(d2_episode, step_thoughts):
    out = copy.deepcopy(d2_episode)
    out["slice"] = "d1"
    assistants = [m for m in out["messages"] if m["role"] == "assistant"]
    if len(assistants) != len(step_thoughts):
        raise ValueError(f"{d2_episode['task_id']}: expected {len(assistants)} thoughts, got {len(step_thoughts)}")
    for turn, thought in zip(assistants, step_thoughts, strict=True):
        turn["reasoning_content"] = thought
    return out


def audit_encoded_visibility(dataset_path, tokenizer):
    """Verify every encoded 8192-token sample retains strict pre-target prefix support for supervised thoughts."""
    from compiler.d1_v2_projection import fmt_money
    from training import masking

    encoder = masking.ChatEncoder(tokenizer)
    episodes = read_jsonl(dataset_path)
    samples_all, stats = masking.encode_dataset(dataset_path, tokenizer, split_overflow_turns=True, expected_slice="d1")
    report_rows = []
    id_violations = []

    for ep in episodes:
        ep_vendors = set()
        ep_offer_prices = set()
        ep_stock_vals = set()
        for a_msg, t_msg in zip(ep["messages"][2::2], ep["messages"][3::2], strict=True):
            fn = a_msg["tool_calls"][0]["function"]
            t_obs = json.loads(t_msg["content"])
            if fn["name"] == "inspect_products":
                for p in t_obs.get("products") or []:
                    if "qty_available" in p:
                        ep_stock_vals.add(dec(p["qty_available"]))
                    for sel in p.get("seller_ids") or []:
                        ep_vendors.add(sel["vendor_name"])
                        ep_offer_prices.add(dec(fmt_money(sel["price"])))
            elif fn["name"] == "create_purchase_orders":
                raw_args = fn["arguments"]
                arg_obj = json.loads(raw_args) if isinstance(raw_args, str) else raw_args
                for o in arg_obj.get("orders") or []:
                    if o.get("vendor_name"):
                        ep_vendors.add(o["vendor_name"])

        msgs = masking.normalize_messages(ep["messages"])
        ids, spans, prefix_end = encoder.conversation(msgs, ep.get("tools"))
        first_target = 0
        history = 0
        while first_target < len(spans):
            target = spans[first_target]
            while history < first_target and prefix_end + target.end - spans[history].header > masking.MAX_SEQ_LEN:
                history += 1
            if target.end <= masking.MAX_SEQ_LEN:
                head, history_start_idx, hist_step = 0, 0, 0
            else:
                head, history_start_idx, hist_step = prefix_end, spans[history].header, history
            next_target = first_target + 1
            while next_target < len(spans) and head + spans[next_target].end - history_start_idx <= masking.MAX_SEQ_LEN:
                next_target += 1

            for sp_pos in range(first_target, next_target):
                sp = spans[sp_pos]
                msg_idx = sp.message_index
                step_idx = (msg_idx - 2) // 2
                thought = msgs[msg_idx].get("reasoning_content") or ""
                if not thought:
                    continue
                # Strict pre-target prefix ONLY: never include msgs[msg_idx]["tool_calls"]
                visible_msgs = msgs[:2] + msgs[2 + 2 * hist_step : msg_idx]
                visible_blob = dumps(visible_msgs)
                vis_docs = {m.upper() for m in ORDER_ID_RE.findall(visible_blob)}
                vis_salts = set(SALT_ID_RE.findall(visible_blob))
                vis_numbers = {dec(x) for x in re.findall(r"\d+(?:,\d{3})*(?:\.\d+)?", visible_blob)}
                cited_docs = {m.upper() for m in ORDER_ID_RE.findall(thought)} - vis_docs
                cited_salts = set(SALT_ID_RE.findall(thought)) - vis_salts
                cited_dropped_stock = (pattern_numbers(STOCK_PATTERNS, thought) & ep_stock_vals) - vis_numbers
                cited_dropped_caps = pattern_numbers(VENDOR_LIMIT_PATTERNS, thought) - vis_numbers
                cited_unvisible_vendors = {v for v in ep_vendors if v in thought and v not in visible_blob}
                thought_nums = {dec(x) for x in re.findall(r"\d+(?:,\d{3})*(?:\.\d+)?", thought)}
                cited_unvisible_prices = (thought_nums & ep_offer_prices) - vis_numbers
                stock_claim_without_obs = bool(
                    hist_step > 0
                    and '"qty_available"' not in visible_blob
                    and re.search(r"\b(?:from stock|on[- ]hand|in stock)\b", thought, re.I)
                )
                if hist_step > 0:
                    report_rows.append({
                        "task_id": ep["task_id"],
                        "step_index": step_idx,
                        "encoded_history_start_step": hist_step,
                        "missing_unobserved_docs": sorted(cited_docs),
                        "missing_unobserved_salts": sorted(cited_salts),
                        "missing_dropped_stock": sorted(map(str, cited_dropped_stock)),
                        "missing_dropped_caps": sorted(map(str, cited_dropped_caps)),
                        "missing_unvisible_vendors": sorted(cited_unvisible_vendors),
                        "missing_unvisible_prices": sorted(map(str, cited_unvisible_prices)),
                        "stock_claim_without_obs": stock_claim_without_obs,
                    })
                if any((
                    cited_docs,
                    cited_salts,
                    cited_dropped_stock,
                    cited_dropped_caps,
                    cited_unvisible_vendors,
                    cited_unvisible_prices,
                    stock_claim_without_obs,
                )):
                    id_violations.append({
                        "task_id": ep["task_id"],
                        "step_index": step_idx,
                        "history_start_step": hist_step,
                        "cited_docs": sorted(cited_docs),
                        "cited_salts": sorted(cited_salts),
                        "cited_dropped_stock": sorted(map(str, cited_dropped_stock)),
                        "cited_dropped_caps": sorted(map(str, cited_dropped_caps)),
                        "cited_unvisible_vendors": sorted(cited_unvisible_vendors),
                        "cited_unvisible_prices": sorted(map(str, cited_unvisible_prices)),
                        "stock_claim_without_obs": stock_claim_without_obs,
                    })
            first_target = next_target

    optimizer_steps = ((stats["encoded_samples"] + 15) // 16) * 5
    return {
        "tokenization_stats": stats,
        "derived_optimizer_steps_4x4_5ep": optimizer_steps,
        "split_window_supervised_turns": len(report_rows),
        "split_window_details": report_rows,
        "window_id_violations": id_violations,
    }


def main():
    parser = argparse.ArgumentParser(description="Generate policy-grounded step-wise causal D1-v2 dataset")
    parser.add_argument("--d1-v1", type=Path, default=PHASE / "datasets/archive/d1_v1_sparse_silent.jsonl")
    parser.add_argument("--d2", type=Path, default=DATASETS["d2"])
    parser.add_argument("--d3", type=Path, default=DATASETS["d3"])
    parser.add_argument("--out", type=Path, default=DATASETS["d1"])
    parser.add_argument("--cache", type=Path, default=PHASE / "work/d1-v2-grounded-cache")
    parser.add_argument("--manifest-out", type=Path, default=PHASE / "manifests/d1_v2_grounded_manifest.json")
    parser.add_argument("--base-url", default="http://127.0.0.1:3425/v1")
    parser.add_argument("--model", default="codex/gpt-6.2-sol")
    parser.add_argument("--key-env", default="MAGPIE_API_KEY")
    parser.add_argument("--concurrency", type=int, choices=range(1, 13), default=8)
    parser.add_argument("--pilot-tasks", nargs="*", help="4-digit task prefixes for isolated pilot run")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--cache-only", action="store_true")
    args = parser.parse_args()

    if args.pilot_tasks and not args.dry_run and args.out.resolve() == DATASETS["d1"].resolve():
        parser.error("--pilot-tasks requires a separate --out path so datasets/d1_lynx_distilled.jsonl is untouched")

    d1_v1 = read_jsonl(args.d1_v1)
    d2 = read_jsonl(args.d2)
    d3 = read_jsonl(args.d3)
    train_index = read_jsonl(PHASE / "manifests/train_steps_1102.jsonl")
    verify_frozen_alignment(d1_v1, d2, d3, train_index)
    rule_bank = compile_rule_bank(d1_v1)

    from training import masking
    tokenizer = load_local_qwen35_tokenizer()
    encoder = masking.ChatEncoder(tokenizer)

    d3_by_task = {ep["task_id"]: ep for ep in d3}
    selected = d2
    if args.pilot_tasks:
        prefixes = tuple(args.pilot_tasks)
        selected = [ep for ep in d2 if ep["task_id"].startswith(prefixes)]
        if len(selected) != len(prefixes):
            raise ValueError(f"Matched {len(selected)} episodes for prefixes {prefixes}")

    if args.dry_run:
        reuse_n, gen_n = 0, 0
        for ep in selected:
            steps = source_steps(ep)
            ws_idx = next(i for i, s in enumerate(steps) if s["tool"] == "save_worksheet")
            for idx in range(causal_step_count(ep)):
                if is_reused_d3_step(idx, ws_idx, steps[idx]["tool"]):
                    reuse_n += 1
                else:
                    build_step_projection(ep, steps, idx, rule_bank, window_start_step=0)
                    gen_n += 1
        print(f"Dry-run OK: episodes={len(selected)}, reuse_d3={reuse_n}, generate={gen_n}, rule_bank_sha={rule_bank['sha256'][:16]}")
        return

    args.cache.mkdir(parents=True, exist_ok=True)
    from eval.openai_client import ChatClient
    client = None if args.cache_only else ChatClient(args.base_url, args.model, args.key_env)

    results_by_task = {}
    provenance_steps = []

    def process_episode(ep):
        tid = ep["task_id"]
        steps = source_steps(ep)
        ws_idx = next(i for i, s in enumerate(steps) if s["tool"] == "save_worksheet")
        d3_ep = d3_by_task[tid]
        n_causal = causal_step_count(ep)
        partial_thoughts = [""] * len(steps)
        ep_prov = []

        for idx in range(n_causal):
            if is_reused_d3_step(idx, ws_idx, steps[idx]["tool"]):
                reused = (d3_ep["messages"][2 + 2 * idx].get("reasoning_content") or "").strip()
                if not reused:
                    raise ValueError(f"Empty D3 thought at {tid} step {idx}")
                partial_thoughts[idx] = reused
                ep_prov.append({
                    "task_id": tid,
                    "step_index": idx,
                    "tool": steps[idx]["tool"],
                    "origin": "reused_d3_readonly_pre_worksheet",
                    "window_start_step": 0,
                    "cached": True,
                    "retries": 0,
                })
                continue

            win_start = compute_window_start_step(encoder, ep, partial_thoughts, idx)
            proj = build_step_projection(ep, steps, idx, rule_bank, window_start_step=win_start)
            allowed = causal_tokens(proj["payload"])
            messages = [
                {"role": "system", "content": INSTRUCTION_D1_V2},
                {"role": "user", "content": dumps(proj["payload"])},
            ]
            key = cache_digest(messages, args.model, args.base_url, rule_bank["sha256"])
            cpath = args.cache / f"{tid}-s{idx:02d}-{key[:20]}.json"

            if cpath.exists():
                wrapped = read_json(cpath)
                if wrapped.get("input_sha256") == key and wrapped.get("model") == args.model:
                    validated = validate_d1_step_thought(wrapped["item"], idx, proj, allowed)
                    partial_thoughts[idx] = validated["thought"]
                    ep_prov.append({
                        "task_id": tid,
                        "step_index": idx,
                        "tool": steps[idx]["tool"],
                        "action_subkind": proj["meta"]["action_subkind"],
                        "origin": "generated_d1_v2_grounded",
                        "window_start_step": win_start,
                        "input_sha256": key,
                        "cached": True,
                        "retries": wrapped.get("retries", 0),
                    })
                    continue

            if client is None:
                raise ValueError(f"Cache miss in --cache-only mode: {tid} step {idx}")

            req_msgs = list(messages)
            last_exc = None
            for attempt in range(4):
                try:
                    resp = client.request(req_msgs, temperature=0.0)
                    validated = parse_d1_response(resp.get("content") or "", idx, proj, allowed)
                    # Re-check if actual thought length pushed 8192 window further forward
                    actual_win = compute_window_start_step(
                        encoder, ep, partial_thoughts, idx, reserve_thought_chars=len(validated["thought"]) + 20
                    )
                    if actual_win > win_start:
                        proj2 = build_step_projection(ep, steps, idx, rule_bank, window_start_step=actual_win)
                        validated = validate_d1_step_thought(validated, idx, proj2, causal_tokens(proj2["payload"]))
                        win_start = actual_win
                    write_json(cpath, {
                        "prompt_version": PROMPT_VERSION,
                        "projection_version": PROJECTION_VERSION,
                        "validation_version": VALIDATION_VERSION,
                        "model": args.model,
                        "input_sha256": key,
                        "retries": attempt,
                        "item": validated,
                    })
                    partial_thoughts[idx] = validated["thought"]
                    ep_prov.append({
                        "task_id": tid,
                        "step_index": idx,
                        "tool": steps[idx]["tool"],
                        "action_subkind": proj["meta"]["action_subkind"],
                        "origin": "generated_d1_v2_grounded",
                        "window_start_step": win_start,
                        "input_sha256": key,
                        "cached": False,
                        "retries": attempt,
                    })
                    break
                except (ValueError, KeyError, json.JSONDecodeError) as exc:
                    last_exc = exc
                    req_msgs = list(messages) + [{
                        "role": "user",
                        "content": (
                            f"Validation failed: {exc}. Rewrite concisely as one single-paragraph JSON object "
                            f'{{"step_index": {idx}, "thought": "..."}} obeying length, exact threshold/subkind semantics, '
                            f"and citing only facts present in observed_facts and task."
                        ),
                    }]
            else:
                raise RuntimeError(f"Failed validation after 4 attempts on {tid} step {idx}: {last_exc}")

        partial_thoughts[-1] = ""
        return tid, annotate_d1(ep, partial_thoughts), ep_prov

    try:
        with ThreadPoolExecutor(max_workers=args.concurrency) as pool:
            futs = {pool.submit(process_episode, ep): ep["task_id"] for ep in selected}
            done = 0
            for fut in as_completed(futs):
                tid = futs[fut]
                tid_out, ann_ep, ep_prov = fut.result()
                results_by_task[tid_out] = ann_ep
                provenance_steps.extend(ep_prov)
                done += 1
                print(f"[{done}/{len(selected)}] Completed {tid_out} ({len(ep_prov)} causal steps)", flush=True)
    finally:
        if client is not None:
            client.close()

    ordered = [results_by_task[ep["task_id"]] for ep in selected]
    write_jsonl(args.out, ordered)
    out_sha = hashlib.sha256(args.out.read_bytes()).hexdigest()

    vis_audit = None
    if len(ordered) == 60:
        vis_audit = audit_encoded_visibility(args.out, tokenizer)
        if vis_audit["window_id_violations"]:
            raise RuntimeError(f"8192-window visibility violations: {vis_audit['window_id_violations']}")

    manifest = {
        "slice": "d1_v2_grounded",
        "prompt_version": PROMPT_VERSION,
        "projection_version": PROJECTION_VERSION,
        "validation_version": VALIDATION_VERSION,
        "teacher_model": args.model,
        "base_url": args.base_url,
        "temperature": 0.0,
        "episodes": len(ordered),
        "output_path": str(args.out),
        "output_sha256": out_sha,
        "d1_v1_archive_sha256": hashlib.sha256(args.d1_v1.read_bytes()).hexdigest(),
        "d2_sha256": hashlib.sha256(args.d2.read_bytes()).hexdigest(),
        "d3_sha256": hashlib.sha256(args.d3.read_bytes()).hexdigest(),
        "rule_bank_sha256": rule_bank["sha256"],
        "reused_d3_steps": sum(1 for r in provenance_steps if r["origin"] == "reused_d3_readonly_pre_worksheet"),
        "generated_d1_v2_steps": sum(1 for r in provenance_steps if r["origin"] == "generated_d1_v2_grounded"),
        "silent_finish_steps": len(ordered),
        "total_retries": sum(r["retries"] for r in provenance_steps),
        "visibility_audit": vis_audit,
        "steps": sorted(provenance_steps, key=lambda r: (r["task_id"], r["step_index"])),
    }
    write_json(args.manifest_out, manifest)
    print(f"Wrote {len(ordered)} episodes to {args.out} (sha256={out_sha[:16]}...)")
    if vis_audit:
        print(
            f"8192-window audit: encoded_samples={vis_audit['tokenization_stats']['encoded_samples']}, "
            f"optimizer_steps={vis_audit['derived_optimizer_steps_4x4_5ep']}, "
            f"max_len={vis_audit['tokenization_stats']['max_encoded_length']}, "
            f"id_violations={len(vis_audit['window_id_violations'])}"
        )


if __name__ == "__main__":
    main()
