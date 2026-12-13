"""Strictly causal fact ledger, public-cue rule bank, and 8192-window projection for D1-v2."""

import csv
from datetime import date, timedelta
from decimal import Decimal, ROUND_HALF_UP
import hashlib
import io
import json
from pathlib import Path
import re
import sys

from common import PHASE, dumps

CENT = Decimal("0.01")
DECIMAL_STR = r"\d+(?:,\d{3})*(?:\.\d+)?"
ORDER_ID_RE = re.compile(r"\b(?:[SP]\d{5}|INV/\d{4}/\d{4,})\b", re.I)
SALT_ID_RE = re.compile(r"\b(?:P[0-9A-F]{10}-[A-Z0-9-]+|r[0-9A-F]{10}_[co]\d+)\b")
REQ_RE = re.compile(
    r"^-\s+\*\*(.+?)\*\*\s+—\s+(\d+)\s+units?,\s+due in\s+(\d+)\s+days?,\s+pre-tax budget cap\s+\$([\d,]+(?:\.\d+)?)\s*$",
    re.M,
)
PARAM_RE = re.compile(r"^(erp_bench\.[a-z_]+|anchor_date)=(.+)$", re.M)
BOUNDS_RE = re.compile(r"^qty:(\d+)\.\.(\d+),min_lead_days:(none|\d+)$")
VENDOR_LIMIT_PATTERNS = (
    rf"\b(?:max(?:imum)?|caps?|limit(?:s|ed)?)(?:\s+(?:order|purchase|quantity|capacity|size|is|of|at|to))*(?:\s+for [A-Z0-9-]+)?\s*[:=]?\s*({DECIMAL_STR})\b",
    rf"\b({DECIMAL_STR})[- ](?:unit|kit|rack|panel)s?\s+(?:maximum|cap|limit)\b",
    rf"\b(?:internal\s+notes?|vendor\s+notes?|notes?|supplier|vendor)\b[^.;\n]{{0,50}}?\b(?:up to|at most|no more than)\s+({DECIMAL_STR})\b",
)
STOCK_PATTERNS = (
    rf"\b({DECIMAL_STR})\s*(?:finished\s+)?(?:units?|kits?|racks?|panels?)?\s*(?:are |were )?(?:already )?(?:on[- ]hand|in (?:finished )?stock)\b",
    rf"\b(?:on[- ]hand|physical|current|available)\s+(?:stock|inventory|quantity)(?:\s+(?:is|of|at|shows))?\s*[:=]?\s*({DECIMAL_STR})\b",
    rf"\b(?:stock|inventory)\s+(?:is|of|shows)\s*({DECIMAL_STR})\b",
)
MAX_HEADER_RE = re.compile(
    r"\b(?:max(?:imum)?(?:[_\s]+(?:qty|quantity|units?|order|cap|size))?|offer_max\w*|vendor_max\w*)\b",
    re.I,
)
CAP_SENTENCE_RE = re.compile(
    r"[^.;\r\n]*\b(?:vendor note|internal note|max(?:imum)?|caps?|limit(?:s|ed)?)\b[^.;\r\n]*[.;]?",
    re.I,
)
RANGE_CAP_RE = re.compile(
    r"\b(\d+(?:\.\d+)?)\s*[–—-]\s*(\d+(?:\.\d+)?)\s*(?:unit|kit|rack|panel)s?(?:\s+range)?\b",
    re.I,
)
DP_RULE_RE = re.compile(
    r"untaxed total of at least \$(\d+(?:\.\d+)?),\s*post the (\$?\d+(?:\.\d+)?%?) down payment first",
    re.I,
)


def dec(value):
    return Decimal(str(value).replace(",", ""))


def money(value):
    return dec(value).quantize(CENT, rounding=ROUND_HALF_UP)


def fmt_money(value):
    return f"{money(value):.2f}"


def pattern_numbers(patterns, text):
    return {dec(raw) for pat in patterns for raw in re.findall(pat, text or "", re.I)}


def parse_public_task(user_content):
    params = dict(PARAM_RE.findall(user_content))
    required = {"erp_bench.min_margin_percent", "erp_bench.billing_tier", "erp_bench.intake_bounds", "anchor_date"}
    if set(params) != required:
        raise ValueError(f"Unexpected public runtime parameters: {params}")
    anchor = date.fromisoformat(params["anchor_date"])
    raw_bounds = params["erp_bench.intake_bounds"]
    if raw_bounds == "all":
        intake = {"mode": "all", "min_units": None, "max_units": None, "min_lead_days": None}
    else:
        match = BOUNDS_RE.match(raw_bounds)
        if not match:
            raise ValueError(f"Unrecognized intake_bounds: {raw_bounds}")
        intake = {
            "mode": "screen_requests",
            "min_units": int(match[1]),
            "max_units": int(match[2]),
            "min_lead_days": None if match[3] == "none" else int(match[3]),
        }
    requests = []
    for cust, qty_s, due_s, cap_s in REQ_RE.findall(user_content):
        due_days = int(due_s)
        requests.append({
            "customer": cust,
            "quantity": int(qty_s),
            "due_days": due_days,
            "commitment_date": (anchor + timedelta(days=due_days)).isoformat(),
            "budget_cap": fmt_money(cap_s),
        })
    if not requests:
        raise ValueError("No customer requests parsed from public task prompt")
    return {
        "anchor_date": params["anchor_date"],
        "min_margin_percent": str(dec(params["erp_bench.min_margin_percent"])),
        "billing_tier": params["erp_bench.billing_tier"],
        "intake_bounds_raw": raw_bounds,
        "intake": intake,
        "requests": requests,
    }


def compile_rule_bank(d1_v1_episodes):
    """Extract billing and operational rules solely from frozen D1-v1 rationales keyed by public tier."""
    tier_lines = {}
    for ep in d1_v1_episodes:
        parsed = parse_public_task(ep["messages"][1]["content"])
        tier = parsed["billing_tier"]
        bucket = tier_lines.setdefault(tier, set())
        for msg in ep["messages"]:
            if msg["role"] == "assistant" and msg.get("reasoning_content"):
                for line in msg["reasoning_content"].splitlines():
                    if line.strip():
                        bucket.add(line.strip())

    billing_rules = {}
    for tier in ("TIER_NONE", "TIER_IMM", "TIER_NET30", "TIER_DP_A", "TIER_DP_B"):
        lines = tier_lines.get(tier, set())
        if tier == "TIER_NONE":
            billing_rules[tier] = {
                "billing_tier": tier,
                "invoice_required": False,
                "payment_term": None,
                "clear_taxes": False,
                "downpayment": None,
                "rule": "No customer invoices are required under TIER_NONE.",
            }
            continue
        term = "Immediate Payment" if any("Immediate Payment" in l for l in lines) else "30 Days"
        dp_spec = None
        for line in lines:
            m = DP_RULE_RE.search(line)
            if m:
                thresh = fmt_money(m[1])
                raw_val = m[2]
                if raw_val.endswith("%"):
                    dp_spec = {"mode": "percentage", "threshold": thresh, "value": str(int(dec(raw_val[:-1])))}
                else:
                    dp_spec = {"mode": "fixed", "threshold": thresh, "value": fmt_money(raw_val.lstrip("$"))}
                break
        if tier in {"TIER_DP_A", "TIER_DP_B"} and dp_spec is None:
            raise ValueError(f"Failed to extract down-payment rule from D1-v1 for {tier}")
        if dp_spec:
            amt_label = f"{dp_spec['value']}%" if dp_spec["mode"] == "percentage" else f"${dp_spec['value']}"
            summary = (
                f"Use {term} terms on retained orders and their invoices with invoice taxes cleared. "
                f"Compare each confirmed order's untaxed dollar total against ${dp_spec['threshold']}: "
                f"if untaxed total >= ${dp_spec['threshold']}, post the {amt_label} down payment first and then post "
                f"the regular balance invoice (which automatically deducts the posted down payment); "
                f"if untaxed total < ${dp_spec['threshold']}, post one single regular invoice."
            )
        else:
            summary = (
                f"Use {term} terms on retained orders and their invoices with invoice taxes cleared. "
                f"After confirmation, create and post one linked regular invoice per retained sales order; "
                f"leave rejected orders uninvoiced."
            )
        billing_rules[tier] = {
            "billing_tier": tier,
            "invoice_required": True,
            "payment_term": term,
            "clear_taxes": True,
            "downpayment": dp_spec,
            "rule": summary,
        }

    bank = {
        "billing_by_tier": billing_rules,
        "general_operations": {
            "catalog_pricing": "Price retained sales orders at the observed catalog list_price and set commitment_date.",
            "inventory_sunk_cost": (
                "Treat observed on-hand finished stock as sunk cost ($0 new spend) and compute "
                "minimum_uncovered_demand = max(retained_demand - available_stock, 0)."
            ),
            "procurement_when_needed": (
                "Only when purchasing is planned, use one confirmed PO per supplier offer across the full horizon, "
                "satisfy observed offer min_qty, quote tier, lead time, and any observed vendor Internal Notes cap, "
                "set Source (origin) to comma-separated related sales order numbers, set date_planned, and keep "
                "new-spend margin >= erp_bench.min_margin_percent on units covered by the purchase."
            ),
        },
    }
    bank["sha256"] = hashlib.sha256(dumps(bank).encode("utf-8")).hexdigest()
    return bank


def load_local_qwen35_tokenizer(tok_dir=None):
    """Load official pinned Qwen3.5 tokenizer.json + Jinja template without network access."""
    if tok_dir is None:
        import os

        env_dir = os.environ.get("LYNX_QWEN35_TOKENIZER")
        candidates = ([Path(env_dir)] if env_dir else []) + [
            PHASE / "work/models/Qwen3.5-9B",
            PHASE / "work/checkpoints/G4_s42",
            PHASE / "work/checkpoints/G3_s42",
        ]
        for cand in candidates:
            if (cand / "tokenizer.json").exists():
                tok_dir = cand
                break
    if tok_dir is None:
        raise FileNotFoundError("Cannot find pinned Qwen3.5 tokenizer.json")
    try:
        from tokenizers import Tokenizer
    except ImportError:
        uv_archives = sorted(Path.home().glob(".cache/uv/archive-v0/*/tokenizers"))
        if not uv_archives:
            raise
        sys.path.insert(0, str(uv_archives[-1].parent))
        from tokenizers import Tokenizer
    from jinja2 import Environment
    from training import masking

    class LocalQwen35Tokenizer:
        def __init__(self, directory):
            self._tok = Tokenizer.from_file(str(Path(directory) / "tokenizer.json"))
            cfg = json.loads((Path(directory) / "tokenizer_config.json").read_text(encoding="utf-8"))
            self.chat_template = cfg.get("chat_template", masking.QWEN35_HISTORY_CONDITION)
            self._env = Environment(
                trim_blocks=True,
                lstrip_blocks=True,
                keep_trailing_newline=True,
                extensions=["jinja2.ext.loopcontrols"],
            )
            self._env.filters["tojson"] = lambda v, **kw: json.dumps(v, ensure_ascii=False, **kw)
            self._compiled = {}

        def encode(self, text, *, add_special_tokens=False):
            return self._tok.encode(text, add_special_tokens=add_special_tokens).ids

        def apply_chat_template(
            self, messages, *, tools=None, tokenize=True, add_generation_prompt=False, chat_template=None, **kwargs
        ):
            tpl_str = chat_template or self.chat_template
            tpl = self._compiled.get(tpl_str)
            if tpl is None:
                tpl = self._env.from_string(tpl_str)
                self._compiled[tpl_str] = tpl
            rendered = tpl.render(messages=messages, tools=tools, add_generation_prompt=add_generation_prompt)
            return self.encode(rendered, add_special_tokens=False) if tokenize else rendered

    return LocalQwen35Tokenizer(tok_dir)


def compute_window_start_step(encoder, episode, partial_thoughts, target_step_index, reserve_thought_chars=650):
    """Compute the earliest step_index retained in masking.split_conversation's 8192 window for target_step_index."""
    from training import masking

    msgs = json.loads(json.dumps(episode["messages"][: 2 + 2 * target_step_index + 1]))
    for s_idx in range(target_step_index):
        msgs[2 + 2 * s_idx]["reasoning_content"] = partial_thoughts[s_idx] or ""
    msgs[2 + 2 * target_step_index]["reasoning_content"] = "x " * (reserve_thought_chars // 2)
    norm = masking.normalize_messages(msgs)
    prefix_end = len(encoder.render(norm[:2], episode["tools"]))
    full_ids = encoder.render(norm, episode["tools"])
    if len(full_ids) <= masking.MAX_SEQ_LEN:
        return 0
    for cand_step in range(target_step_index + 1):
        cand_msg_idx = 2 + 2 * cand_step
        prefix_before_cand = len(encoder.render(norm[:cand_msg_idx], episode["tools"]))
        if prefix_end + len(full_ids) - prefix_before_cand <= masking.MAX_SEQ_LEN:
            return cand_step
    return target_step_index


def sanitize_csv_for_ws(csv_text, inspected_vendors_with_notes, allowed_doc_ids, allowed_salt_ids, drop_stock_val=None):
    rows = list(csv.reader(io.StringIO(csv_text)))
    if not rows:
        return ""
    out_rows = []
    active_max_cols = set()
    for row in rows:
        header_hits = {
            idx for idx, cell in enumerate(row)
            if MAX_HEADER_RE.search(cell or "") and not re.search(r"\d", cell or "")
        }
        if header_hits and len([c for c in row if c.strip()]) >= 3:
            active_max_cols = header_hits
        row_text = " ".join(row)
        has_inspected_vendor = any(v in row_text for v in inspected_vendors_with_notes)
        new_row = []
        for idx, cell in enumerate(row):
            c = cell or ""
            if not has_inspected_vendor:
                if idx in active_max_cols and re.search(r"\d", c):
                    c = ""
                else:
                    c = CAP_SENTENCE_RE.sub("", c)
                    c = RANGE_CAP_RE.sub(r"min \1 units", c)
            c = ORDER_ID_RE.sub(lambda m: m.group(0) if m.group(0).upper() in allowed_doc_ids else "", c)
            c = SALT_ID_RE.sub(lambda m: m.group(0) if m.group(0) in allowed_salt_ids else "", c)
            if drop_stock_val is not None:
                c = re.sub(rf"\b{re.escape(str(int(drop_stock_val)))}(?:\.0+)?\b", "[earlier_turn_dropped]", c)
            new_row.append(c.strip())
        if any(new_row):
            out_rows.append(new_row)
    buf = io.StringIO()
    csv.writer(buf, lineterminator="\n").writerows(out_rows)
    return buf.getvalue()


def classify_action_subkind(tool, arguments, sales_orders, purchase_orders):
    if tool == "save_worksheet":
        return "save_worksheet_plan"
    if tool == "cancel_sales_orders":
        ids = arguments.get("order_identifiers") or []
        return "cancel_single_quotation" if len(ids) == 1 else f"cancel_batch_{len(ids)}_quotations"
    if tool == "upsert_sales_orders":
        orders = arguments.get("orders") or []
        tags = []
        for o in orders:
            keys = set(o.keys())
            if keys <= {"order_name", "confirm"} and o.get("confirm"):
                tags.append("confirm_existing_quotation")
            elif "order_name" in o and "lines" not in o and "commitment_date" in o:
                tags.append("update_commitment_date" + ("_and_confirm" if o.get("confirm") else ""))
            elif "order_name" in o:
                tags.append("update_existing_quotation" + ("_and_confirm" if o.get("confirm") else ""))
            else:
                tags.append("create_new_quotation" + ("_and_confirm" if o.get("confirm") else "_draft"))
        return tags[0] if len(tags) == 1 else "batch_upsert:" + ",".join(tags)
    if tool == "create_purchase_orders":
        orders = arguments.get("orders") or []
        o = orders[0] if orders else {}
        keys = set(o.keys())
        if keys <= {"order_name", "confirm"} and o.get("confirm"):
            return "confirm_existing_po"
        if "order_name" in o and "lines" not in o:
            if "origin" in o and "date_planned" not in o:
                return "update_po_origin_only"
            if "date_planned" in o and "origin" not in o:
                return "update_po_date_planned_only"
            return "update_existing_po"
        if o.get("confirm"):
            return "create_and_confirm_po"
        return "create_rfq_draft"
    if tool == "create_customer_invoices":
        invs = arguments.get("invoices") or []
        inv = invs[0] if invs else {}
        itype = inv.get("invoice_type", "regular")
        post = bool(inv.get("post", False))
        use_existing = bool(inv.get("use_existing_draft", False))
        oid = inv.get("order_identifier")
        so_info = sales_orders.get(oid) or {}
        has_posted_dp = bool(so_info.get("posted_downpayment_untaxed"))
        if use_existing and post:
            return "post_existing_regular_draft"
        if not post:
            return f"create_unposted_{itype}_draft"
        if itype == "downpayment_fixed":
            return "create_and_post_downpayment_fixed"
        if itype == "downpayment_percent":
            return "create_and_post_downpayment_percent"
        if has_posted_dp:
            return "create_and_post_regular_balance_deducting_downpayment"
        return "create_and_post_regular_single"
    return f"read_{tool}"


def build_step_projection(episode, steps, step_index, rule_bank, window_start_step=0):
    user_text = episode["messages"][1]["content"]
    task_info = parse_public_task(user_text)
    tier = task_info["billing_tier"]
    billing_rule = rule_bank["billing_by_tier"][tier]
    anchor = date.fromisoformat(task_info["anchor_date"])

    product = {}
    product_stock_step = None
    full_stock_val = None
    all_seller_offers = {}
    seller_offers = {}
    inspected_vendor_notes = {}
    observed_cap_numbers = set()
    sales_orders = {}
    customer_to_orders = {}
    purchase_orders = {}
    prior_doc_ids = {m.upper() for m in ORDER_ID_RE.findall(user_text)}
    prior_salt_ids = set(SALT_ID_RE.findall(user_text))
    window_doc_ids = set(prior_doc_ids)
    window_salt_ids = set(prior_salt_ids)

    for s in steps[:step_index]:
        s_idx = s["step_index"]
        in_win = s_idx >= window_start_step
        obs = s["observation"]
        obs_str = dumps(obs)
        docs = {m.upper() for m in ORDER_ID_RE.findall(obs_str)}
        salts = set(SALT_ID_RE.findall(obs_str))
        prior_doc_ids |= docs
        prior_salt_ids |= salts
        if in_win:
            window_doc_ids |= docs
            window_salt_ids |= salts

        if s["tool"] == "inspect_products":
            for p in obs.get("products") or []:
                if "list_price" in p and in_win:
                    product["list_price"] = fmt_money(p["list_price"])
                if "code" in p and in_win:
                    product["code"] = p["code"]
                if "name" in p:
                    product["name"] = p["name"]
                if "qty_available" in p:
                    full_stock_val = dec(p["qty_available"])
                    product_stock_step = s_idx
                    if in_win:
                        product["qty_available_units"] = int(full_stock_val)
                for seller in p.get("seller_ids") or []:
                    vname = seller["vendor_name"]
                    delay = int(seller["delay"])
                    offer_rec = {
                        "vendor_name": vname,
                        "unit_price": fmt_money(seller["price"]),
                        "min_qty": int(dec(seller["min_qty"])),
                        "lead_time_days": delay,
                        "arrival_date": (anchor + timedelta(days=delay)).isoformat(),
                    }
                    all_entry = all_seller_offers.setdefault(vname, [])
                    if offer_rec not in all_entry:
                        all_entry.append(offer_rec)
                    if in_win:
                        entry = seller_offers.setdefault(vname, [])
                        if offer_rec not in entry:
                            entry.append(offer_rec)

        elif s["tool"] == "inspect_partners":
            for part in obs.get("partners") or []:
                pname = part.get("name")
                note = part.get("internal_notes") or ""
                caps = sorted(pattern_numbers(VENDOR_LIMIT_PATTERNS, note))
                if pname in all_seller_offers and (note or "internal_notes" in part):
                    if in_win:
                        inspected_vendor_notes[pname] = {
                            "max_qty": int(caps[0]) if caps else None,
                            "raw_note": note,
                            "source_step": s_idx,
                        }
                        observed_cap_numbers |= set(caps)
                if in_win:
                    docs_block = part.get("documents") or {}
                    for so in docs_block.get("sale_orders") or []:
                        _record_so(sales_orders, customer_to_orders, so, s_idx, default_customer=pname)
                    for inv in docs_block.get("invoices") or []:
                        _record_inv(sales_orders, inv, s_idx)

        elif s["tool"] in {"list_documents", "upsert_sales_orders", "cancel_sales_orders"}:
            if in_win:
                for so in obs.get("sale_orders") or obs.get("orders") or obs.get("cancelled_orders") or []:
                    if isinstance(so, dict) and so.get("name"):
                        _record_so(sales_orders, customer_to_orders, so, s_idx)
                for po in obs.get("purchase_orders") or []:
                    if isinstance(po, dict) and po.get("name"):
                        purchase_orders[po["name"]] = po
                for inv in obs.get("invoices") or []:
                    if isinstance(inv, dict):
                        _record_inv(sales_orders, inv, s_idx)

        elif s["tool"] == "create_purchase_orders":
            if in_win:
                for po in obs.get("orders") or obs.get("purchase_orders") or []:
                    if isinstance(po, dict) and po.get("name"):
                        purchase_orders[po["name"]] = po

        elif s["tool"] == "create_customer_invoices":
            for inv in obs.get("invoices") or []:
                if isinstance(inv, dict):
                    _record_inv(sales_orders, inv, s_idx)

    # Fallback list_price derivation from observed sale order line/subtotal if t=0 dropped out of 8192 window
    if "list_price" not in product:
        req_by_cust = {r["customer"]: r["quantity"] for r in task_info["requests"]}
        for cust, onames in customer_to_orders.items():
            if cust in req_by_cust and onames:
                so = sales_orders[onames[-1]]
                if so.get("amount_untaxed") and req_by_cust[cust] > 0:
                    product["list_price"] = fmt_money(dec(so["amount_untaxed"]) / dec(req_by_cust[cust]))
                    break

    stock_dropped = full_stock_val is not None and (product_stock_step is not None and product_stock_step < window_start_step)

    # Evaluate customer requests with exact Decimal math
    intake = task_info["intake"]
    list_price_dec = dec(product["list_price"]) if "list_price" in product else None
    req_evals = []
    retained_demand = 0
    for req in task_info["requests"]:
        cust = req["customer"]
        qty = req["quantity"]
        due = req["due_days"]
        cap = money(req["budget_cap"])
        existing_names = [
            n for n in customer_to_orders.get(cust, [])
            if sales_orders[n].get("state") != "cancel"
        ]
        obs_so = sales_orders[existing_names[-1]] if existing_names else None
        obs_untaxed = money(obs_so["amount_untaxed"]) if (obs_so and obs_so.get("amount_untaxed") is not None) else None
        calc_untaxed = money(qty * list_price_dec) if list_price_dec is not None else obs_untaxed

        reasons = []
        if intake["mode"] == "screen_requests":
            if qty < intake["min_units"]:
                reasons.append(f"qty {qty} < min_units {intake['min_units']}")
            elif qty > intake["max_units"]:
                reasons.append(f"qty {qty} > max_units {intake['max_units']}")
            if intake["min_lead_days"] is not None and due < intake["min_lead_days"]:
                reasons.append(f"due_days {due} < min_lead_days {intake['min_lead_days']}")
        if calc_untaxed is not None and calc_untaxed > cap:
            reasons.append(f"untaxed ${fmt_money(calc_untaxed)} > budget_cap ${fmt_money(cap)}")

        eligible = len(reasons) == 0
        if eligible:
            retained_demand += qty
            disp = "retain_existing_quotation" if obs_so else "create_new_order"
        else:
            disp = "cancel_existing_quotation" if obs_so else "skip_unseeded_request"

        req_evals.append({
            "customer": cust,
            "quantity": qty,
            "due_days": due,
            "commitment_date": req["commitment_date"],
            "budget_cap": fmt_money(cap),
            "observed_quotation": obs_so["order_name"] if obs_so else None,
            "observed_quotation_state": obs_so.get("state") if obs_so else None,
            "untaxed_total": fmt_money(obs_untaxed if obs_untaxed is not None else calc_untaxed) if (obs_untaxed is not None or calc_untaxed is not None) else None,
            "eligible": eligible,
            "failed_conditions": reasons,
            "disposition": disp,
        })

    # Per-SO down-payment / balance state for confirmed/known orders
    dp_spec = billing_rule.get("downpayment")
    for oname, so in sales_orders.items():
        if so.get("amount_untaxed") is not None and dp_spec:
            untaxed = money(so["amount_untaxed"])
            thresh = money(dp_spec["threshold"])
            if untaxed >= thresh:
                dp_amt = (
                    money(untaxed * dec(dp_spec["value"]) / Decimal("100"))
                    if dp_spec["mode"] == "percentage"
                    else money(dp_spec["value"])
                )
                so["billing_branch"] = f"untaxed ${fmt_money(untaxed)} >= ${fmt_money(thresh)} -> downpayment ${fmt_money(dp_amt)} then regular balance ${fmt_money(untaxed - dp_amt)}"
                if so.get("posted_downpayment_untaxed"):
                    rem = money(untaxed - money(so["posted_downpayment_untaxed"]))
                    so["expected_remaining_balance"] = fmt_money(rem)
            else:
                so["billing_branch"] = f"untaxed ${fmt_money(untaxed)} < ${fmt_money(thresh)} -> single regular invoice ${fmt_money(untaxed)}"

    demand_summary = {"retained_demand_units": retained_demand}
    if "qty_available_units" in product:
        avail = product["qty_available_units"]
        demand_summary["available_stock_units"] = avail
        demand_summary["minimum_uncovered_demand_units"] = max(retained_demand - avail, 0)
    elif stock_dropped:
        demand_summary["note"] = (
            "Initial stock observation scrolled outside 8192 window; do NOT state an on-hand stock integer "
            "or assert that stock covers demand."
        )

    curr = steps[step_index]
    subkind = classify_action_subkind(curr["tool"], curr["arguments"], sales_orders, purchase_orders)
    curr_args = json.loads(dumps(curr["arguments"]))
    if curr["tool"] == "save_worksheet" and isinstance(curr_args, dict) and "content" in curr_args:
        raw_csv = curr_args.pop("content")
        curr_args["sanitized_worksheet_csv"] = sanitize_csv_for_ws(
            raw_csv,
            set(inspected_vendor_notes.keys()),
            window_doc_ids,
            window_salt_ids,
            drop_stock_val=full_stock_val if stock_dropped else None,
        )

    # Pre-compute new-spend margin strictly from window-visible offers/POs (including confirm_existing_po & multi-PO portfolio)
    if curr["tool"] == "create_purchase_orders" and list_price_dec is not None:
        orders = curr_args.get("orders") or []
        p_qty, matched_price, target_po_name = 0, None, None
        if orders and orders[0].get("lines"):
            vname = orders[0].get("vendor_name")
            p_qty = sum(int(dec(l["quantity"])) for l in orders[0]["lines"])
            for off in seller_offers.get(vname, []):
                if p_qty >= off["min_qty"]:
                    matched_price = dec(off["unit_price"])
        elif orders and orders[0].get("order_name") and orders[0].get("confirm"):
            target_po_name = orders[0]["order_name"]
            po_obs = purchase_orders.get(target_po_name) or {}
            if po_obs.get("lines"):
                p_qty = sum(int(dec(l["quantity"])) for l in po_obs["lines"])
                if po_obs.get("amount_untaxed") is not None and p_qty > 0:
                    matched_price = dec(po_obs["amount_untaxed"]) / dec(p_qty)
        if matched_price is not None and p_qty > 0:
            covered_units = min(retained_demand, p_qty) if retained_demand > 0 else p_qty
            rev = money(covered_units * list_price_dec)
            cost = money(p_qty * matched_price)
            if rev > 0:
                margin_pct = ((rev - cost) / rev * Decimal("100")).quantize(CENT, rounding=ROUND_HALF_UP)
                demand_summary["current_po_new_spend_margin_pct"] = f"{margin_pct:.2f}%"
            other_pos = [
                po for name, po in purchase_orders.items()
                if name != target_po_name and po.get("lines") and po.get("amount_untaxed") is not None
            ]
            if other_pos:
                tot_qty = p_qty + sum(sum(int(dec(l["quantity"])) for l in po["lines"]) for po in other_pos)
                tot_cost = cost + sum(money(po["amount_untaxed"]) for po in other_pos)
                tot_cov = min(retained_demand, tot_qty) if retained_demand > 0 else tot_qty
                tot_rev = money(tot_cov * list_price_dec)
                if tot_rev > 0:
                    port_pct = ((tot_rev - tot_cost) / tot_rev * Decimal("100")).quantize(CENT, rounding=ROUND_HALF_UP)
                    demand_summary["portfolio_new_spend_margin_pct"] = f"{port_pct:.2f}%"

    all_vendors = set(all_seller_offers.keys())
    all_vendor_notes_inspected = bool(all_vendors) and all_vendors <= set(inspected_vendor_notes.keys())

    intake_rule = (
        "intake_bounds=all: retain all customer requests within their pre-tax budget_cap at catalog list_price."
        if intake["mode"] == "all"
        else (
            f"Retain only requests with {intake['min_units']}..{intake['max_units']} units"
            + (f", due_days >= {intake['min_lead_days']}," if intake["min_lead_days"] is not None else " (no minimum lead-day floor),")
            + " and qty * list_price <= pre-tax budget_cap. Cancel ineligible existing quotations and skip ineligible unseeded requests without creating drafts."
        )
    )

    observed_facts = {
        "window_start_step": window_start_step,
        "product": product,
        "supplier_offers": [off for offs in seller_offers.values() for off in offs] if window_start_step <= 1 else [],
        "inspected_vendor_internal_notes": inspected_vendor_notes,
        "all_candidate_vendor_notes_inspected": all_vendor_notes_inspected,
        "request_evaluations": req_evals,
        "demand_and_procurement_math": demand_summary,
        "observed_sales_orders": sales_orders,
        "observed_purchase_orders": purchase_orders,
    }
    applicable_rules = {
        "intake_screening": intake_rule,
        "billing": billing_rule,
        "min_margin_percent": f"{task_info['min_margin_percent']}%",
        "general_operations": rule_bank["general_operations"],
    }
    current_action = {
        "step_index": step_index,
        "tool": curr["tool"],
        "action_subkind": subkind,
        "arguments": curr_args,
    }
    return {
        "payload": {
            "task": user_text,
            "observed_facts": observed_facts,
            "applicable_rules": applicable_rules,
            "current_action": current_action,
        },
        "meta": {
            "billing_tier": tier,
            "intake_mode": intake["mode"],
            "public_cap_numbers": (
                ({dec(intake["max_units"])} if intake["max_units"] is not None else set())
                | {dec(r["budget_cap"]) for r in task_info["requests"]}
            ),
            "planned_purchase_positive": (
                bool(curr["tool"] == "save_worksheet" and any(
                    v in curr_args.get("sanitized_worksheet_csv", "") for v in all_seller_offers
                ))
            ),
            "action_subkind": subkind,
            "tool": curr["tool"],
            "is_medium": "_medium_" in episode["task_id"],
            "all_vendor_notes_inspected": all_vendor_notes_inspected,
            "inspected_vendor_names": set(inspected_vendor_notes.keys()),
            "uninspected_vendor_names": set(all_seller_offers.keys()) - set(inspected_vendor_notes.keys()),
            "observed_cap_numbers": observed_cap_numbers,
            "stock_dropped": stock_dropped,
            "dropped_stock_val": full_stock_val if stock_dropped else None,
            "window_doc_ids": window_doc_ids,
            "window_salt_ids": window_salt_ids,
        },
    }


def _record_so(sales_orders, customer_to_orders, so, s_idx, default_customer=None):
    oname = so["name"]
    cust = so.get("partner_name") or so.get("customer") or default_customer or (sales_orders.get(oname) or {}).get("customer")
    entry = sales_orders.setdefault(oname, {"order_name": oname, "invoices": []})
    if cust:
        entry["customer"] = cust
        lst = customer_to_orders.setdefault(cust, [])
        if oname not in lst:
            lst.append(oname)
    for k in ("state", "payment_term", "commitment_date"):
        if so.get(k) is not None:
            entry[k] = so[k]
    if so.get("amount_untaxed") is not None:
        entry["amount_untaxed"] = fmt_money(so["amount_untaxed"])
    entry["last_observed_step"] = s_idx


def _record_inv(sales_orders, inv, s_idx):
    origin = inv.get("invoice_origin") or inv.get("origin") or ""
    state = inv.get("state")
    amt = fmt_money(inv["amount_untaxed"]) if inv.get("amount_untaxed") is not None else None
    rec = {
        "name": inv.get("name"),
        "state": state,
        "amount_untaxed": amt,
        "invoice_type": inv.get("invoice_type"),
        "source_step": s_idx,
    }
    for oid in ORDER_ID_RE.findall(origin):
        oid_u = oid.upper()
        if oid_u.startswith("S"):
            entry = sales_orders.setdefault(oid_u, {"order_name": oid_u, "invoices": []})
            entry["invoices"] = [x for x in entry["invoices"] if x.get("name") != rec["name"] or rec["name"] is None]
            entry["invoices"].append(rec)
            if state == "posted" and amt is not None:
                so_amt = dec(entry["amount_untaxed"]) if entry.get("amount_untaxed") else None
                if inv.get("invoice_type", "").startswith("downpayment") or (so_amt and dec(amt) < so_amt):
                    entry["posted_downpayment_untaxed"] = amt
            elif state == "draft":
                entry["has_unposted_draft_invoice"] = True
