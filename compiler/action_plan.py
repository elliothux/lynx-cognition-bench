import csv
import re
from collections import defaultdict
from datetime import date, timedelta

from common import PHASE

SALE_NUMBER = re.compile(r"\bS0*(\d+)\b")
PO_NUMBER = re.compile(r"\bP0*(\d+)\b")
REQUEST = re.compile(r"^- \*\*(.*?)\*\* \u2014 ([\d,]+) units?, due in (\d+) days?,", re.M)
CJK = re.compile(r"[\u3400-\u9fff]")
PAYMENT = {"net_30": "30 Days", "immediate": "Immediate Payment"}
EN_2000 = [
    "Search Inventory Products for Sound Privacy Panels.",
    "Open Sound Privacy Panels and review inventory, pricing, and vendor pricelists.",
    "Look up the four vendors and four customers in Contacts.",
    "Search quotations for Spire Studios East.",
    "Clear filters and review the quotation list.",
    "Save the Sound Privacy Panels fulfillment worksheet.",
    "Create and confirm quotations for Coral Clinics and Ironside Exchange, and draft Element Productions and Spire Studios East.",
    "Click Confirm on S00003.",
    "Click Confirm on S00004.",
    "Review purchase orders before creating the supplier RFQ.",
    "Create an RFQ for Raven Consolidators, 11 units, and Source S00001, S00002.",
    "Set Expected Arrival to December 15, 2026 at 5:00 PM on P00001.",
    "Click Confirm Order on P00001.",
]
PARTIAL_SALES = {
    "2054": (9, 10, 11, 12), "2055": (13, 13, 14, 14),
    "2058": (9, 10, 11, 11), "2348": (13, 14, 15, 16), "2354": (13, 14, 15, 16),
}


def numbers(pattern, text):
    result = list(dict.fromkeys(int(raw) for raw in pattern.findall(text)))
    if len(result) == 2 and re.search(r"\b(?:through|to)\b", text, re.I):
        return list(range(result[0], result[-1] + 1))
    return result


def purchase_rows():
    records = defaultdict(list)
    with (PHASE / "compiler/recorded_purchases.csv").open(encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            records[row["task"]].append(row)
    return records


def matching_names(text, names):
    found = []
    for name in sorted(names, key=len, reverse=True):
        if re.search(rf"(?<!\w){re.escape(name.casefold())}(?!\w)", text):
            found.append(name)
            text = text.replace(name.casefold(), " ")
    return found


class ActionPlan:
    def __init__(self, task_dir, policies, scenario, anchor, purchases):
        self.task_id = task_dir.name
        self.short = self.task_id[:4]
        self.anchor = anchor
        self.policies = policies
        pricing = policies["catalog_pricing"]
        self.code = pricing["product_code"]
        self.price = pricing["unit_price_usd"]
        self.product = next(row for row in scenario["products"] if row["code"] == self.code)
        self.public_name = self.product["name"]
        self.payment = PAYMENT.get(scenario["invoicing_policy"]["payment_term"])
        self.downpayment_value = scenario["invoicing_policy"]["downpayment_value"]
        self.rows = {row["order_client_ref"]: row for row in policies["invoicing"]["order_expectations"]}
        self.refs = {row["customer_name"]: ref for ref, row in self.rows.items()}
        self.request = {
            name: (int(quantity.replace(",", "")), int(days))
            for name, quantity, days in REQUEST.findall((task_dir / "instruction_public.md").read_text())
        }
        if set(self.request) != set(self.refs):
            raise ValueError(f"Public brief / customer mismatch: {self.task_id}")
        self.seeded = {
            row["ref"]: row for row in scenario["existing_sales_orders"] if row["ref"] in self.rows
        }
        self.seeded_ref_by_customer = {self.rows[ref]["customer_name"]: ref for ref in self.seeded}
        if len(self.seeded_ref_by_customer) != len(self.seeded):
            raise ValueError(f"Duplicate seeded customer order in {self.task_id}")
        self.by_number = dict(enumerate(self.seeded, start=1))
        self.drafts = set(self.seeded)
        self.confirmed = set()
        self.cancelled = set()
        self.sale_dates = {}
        self.pending_invoice = None
        self.posted = []
        self.vendors = {row["partner_ref"]: row["vendor_name"]
                        for row in policies["internal_notes"]["vendor_offer_limits"]}
        self.offer_rows = defaultdict(list)
        for offer in self.product["vendor_info"]:
            self.offer_rows[self.vendors[offer["partner_ref"]]].append(offer)
        self.raw_purchases = purchases

        # Causal runtime state populated solely from live OdooTools responses
        self.observed_code = None
        self.observed_price = None
        self.observed_vendors = []
        self.observed_sale_names = {}
        self.observed_po_names = []
        self.confirmed_po_names = []
        self.posted_invoice_names = []
        self.purchase = self.normalize_purchases(purchases)

    def line(self, qty, price):
        if not self.observed_code:
            raise ValueError(f"{self.task_id}: product code has not been observed yet")
        return {"product_code": self.observed_code, "quantity": qty, "price_unit": price}

    def normalize_purchases(self, purchases):
        actions = {}
        for sequence, row in enumerate(purchases, start=1):
            vendor = row["vendor"]
            qty = int(row["quantity"])
            offer = max((offer for offer in self.offer_rows[vendor] if offer["min_qty"] <= qty),
                        key=lambda offer: offer["min_qty"])
            if qty > offer["max_qty"]:
                raise ValueError(f"{self.task_id}: archived purchase is outside the offer quantity window")
            arrival = date.fromisoformat(row["arrival"])
            origin = ", ".join(f"S{int(number):05}" for number in row["sale_numbers"].split())
            create = int(row["create_step"])
            confirm = int(row["confirm_step"])
            order = {"vendor_name": vendor, "_qty": qty, "_price": offer["price"]}
            key = {"order_name": f"P{sequence:05}"}
            actions[create] = order
            actions.setdefault(int(row["origin_step"] or create), key.copy())["origin"] = origin
            actions.setdefault(int(row["date_step"] or create), key.copy())["date_planned"] = arrival.isoformat()
            actions.setdefault(confirm, key.copy())["confirm"] = True
        return actions

    def build_purchase_call(self, index):
        spec = dict(self.purchase[index])
        if "_qty" in spec:
            qty = spec.pop("_qty")
            price = spec.pop("_price")
            vendor = spec["vendor_name"]
            if vendor not in self.observed_vendors:
                raise ValueError(f"{self.task_id} step {index}: vendor {vendor!r} not observed yet")
            spec["lines"] = [self.line(qty, price)]
        if "order_name" in spec and spec["order_name"] not in self.observed_po_names:
            raise ValueError(f"{self.task_id} step {index}: PO {spec['order_name']} not observed yet")
        if "origin" in spec:
            known_sales = set(self.observed_sale_names.values())
            for sale_name in [part.strip() for part in spec["origin"].split(",") if part.strip()]:
                if sale_name not in known_sales:
                    raise ValueError(f"{self.task_id} step {index}: PO origin {sale_name} not observed yet")
        return "create_purchase_orders", {"orders": [spec]}

    def sale_args(self, ref, *, confirm=False, change=True):
        if not self.observed_code or self.observed_price is None:
            raise ValueError(f"{self.task_id}: product details must be observed before sales mutation")
        row = self.rows[ref]
        customer = row["customer_name"]
        qty, days = self.request[customer]
        if ref in self.observed_sale_names:
            sale = {"order_name": self.observed_sale_names[ref]}
        else:
            if row["task_order_source"] != "prompt_only":
                raise ValueError(f"{self.task_id}: seeded quotation for {customer!r} has not been observed yet")
            self.by_number[len(self.by_number) + 1] = ref
            self.drafts.add(ref)
            sale = {"partner_name": customer, "lines": [self.line(qty, self.observed_price)]}
            change = True
        if change or (confirm and ref not in self.sale_dates):
            delivery = self.anchor + timedelta(days=days)
            sale["commitment_date"] = delivery.isoformat()
            self.sale_dates[ref] = delivery
            if self.payment:
                sale["payment_term"] = self.payment
        if confirm:
            sale["confirm"] = True
            self.confirmed.add(ref)
        return sale

    def identify_sales(self, action, lower):
        sale_ids = [self.by_number[number] for number in numbers(SALE_NUMBER, action) if number in self.by_number]
        refs = [ref for ref in self.rows if ref.casefold() in lower]
        refs += [self.refs[name] for name in matching_names(lower, self.refs)]
        return list(dict.fromkeys(refs + sale_ids))

    def invoice(self, action, lower, sale_ids):
        if self.pending_invoice and (
            re.search(r"\b(confirm|post)\b", lower) and "create invoice" not in lower
        ):
            ref = self.pending_invoice
            self.pending_invoice = None
            self.posted.append((ref, "regular"))
            return "create_customer_invoices", {"invoices": [self.invoice_args(ref, "regular", True, True)]}
        if len(sale_ids) != 1:
            raise ValueError(f"{self.task_id}: ambiguous invoice action: {action}")
        ref, = sale_ids
        kind = "regular"
        if re.search(r"down[- ]?payment", lower) and not re.search(r"\b(balance|regular|deducted)\b", lower):
            kind = "downpayment_percent" if "%" in lower or "percent" in lower else "downpayment_fixed"
        post = bool(re.search(r"\b(confirm|post)\b", lower))
        if post:
            self.posted.append((ref, kind))
        else:
            self.pending_invoice = ref
        return "create_customer_invoices", {"invoices": [self.invoice_args(ref, kind, post)]}

    def invoice_args(self, ref, kind, post, existing=False):
        if ref not in self.observed_sale_names:
            raise ValueError(f"{self.task_id}: cannot invoice unobserved order for {ref}")
        invoice = {
            "order_identifier": self.observed_sale_names[ref], "invoice_type": kind, "clear_taxes": True,
            "post": post, "payment_term": self.payment,
        }
        if kind.startswith("downpayment_"):
            invoice["amount"] = self.downpayment_value
        if existing:
            invoice["use_existing_draft"] = True
        return invoice

    def handle_2000(self, index):
        if index == 7:
            refs = list(self.rows)
            orders = [self.sale_args(refs[0], confirm=True)]
            orders += [self.sale_args(ref, confirm=position == 0) for position, ref in enumerate(refs[1:])]
            return "upsert_sales_orders", {"orders": orders}
        return None

    def read_action(self, index, original, action, lower, sale_ids):
        vendor_names = matching_names(lower, self.observed_vendors)
        customer_names = matching_names(lower, self.refs)
        if index <= 2 or ("vendor pricelists" in lower and "notes" not in lower):
            details = "purchase" not in lower or index == 1
            sellers = "purchase" in lower or "supplier" in lower or "vendor" in lower or index == 2
            sections = (["details"] if details else []) + (["seller_ids"] if sellers else [])
            query = self.observed_code if self.observed_code else self.public_name
            return "inspect_products", {"product_queries": [query], "sections": sections or ["details"]}
        if (
            "contact" in lower or ("notes" in lower and "order" not in lower)
            or "sales & purchase" in lower or "partner" in lower
        ) and not ("quotation" in lower and ("search" in lower or "filter" in lower)):
            if self.short == "2000" and index == 3:
                if not self.observed_vendors:
                    raise ValueError("2000 step 3 requires vendors observed from inspect_products")
                names = list(dict.fromkeys(list(self.observed_vendors) + list(self.refs)))
            else:
                names = vendor_names + customer_names
                if (
                    (re.search(r"\b(each|all|vendors|suppliers)\b", lower) and not customer_names)
                    or ("supplier" in lower and not names) or ("vendor" in lower and not names)
                ):
                    if not self.observed_vendors:
                        raise ValueError(f"{self.task_id} step {index}: vendors not observed yet")
                    names = list(self.observed_vendors)
                if "customer" in lower and (not names or re.search(r"\b(each|all|nine|eight|ten|through)\b", lower)):
                    names = list(dict.fromkeys(names + list(self.refs)))
                if not names:
                    names = list(self.refs)
            has_customers = any(name in self.refs for name in names)
            if has_customers:
                sections = ["details", "notes", "documents"]
            else:
                sections = []
                if "notes" in lower or "vendor" in lower or "supplier" in lower:
                    sections.append("notes")
                if "sales & purchase" in lower or "reference" in lower:
                    sections.append("details")
                sections = sections or ["details", "notes"]
            return "inspect_partners", {"partner_names": names, "sections": sections}
        if "products" in lower and "p000" not in lower and ("product record" in lower or "inventory" in lower):
            query = self.observed_code if self.observed_code else self.public_name
            return "inspect_products", {"product_queries": [query], "sections": ["details"]}
        kind = "sale_orders"
        if "invoice" in lower and "sales orders" not in lower and "invoice status" not in lower:
            kind = "invoices"
        elif PO_NUMBER.search(action) or re.search(r"\b(rfq|purchase order|expected arrival|purchase app|requests? for quotation)\b", lower):
            kind = "purchase_orders"
        args = {"doc_types": [kind]}
        if kind == "sale_orders":
            args["partner_names"] = customer_names or list(self.refs)
            if sale_ids and not ("list" in lower and len(sale_ids) > 1):
                known_ids = [self.observed_sale_names[ref] for ref in sale_ids if ref in self.observed_sale_names]
                if known_ids and len(known_ids) == len(sale_ids):
                    args["identifiers"] = known_ids
        elif kind == "purchase_orders":
            pos = [f"P{num:05}" for num in numbers(PO_NUMBER, action)]
            known_pos = [po for po in pos if po in self.observed_po_names]
            if known_pos and len(known_pos) == len(pos):
                args["identifiers"] = known_pos
            elif self.observed_vendors:
                args["partner_names"] = list(self.observed_vendors)
        return "list_documents", args

    def action(self, index, raw, material, attachment):
        original = raw["target"]["action"]
        action = EN_2000[index - 1] if self.short == "2000" else original
        lower = action.casefold()
        sale_ids = self.identify_sales(action, lower)
        if index in self.purchase:
            tool = self.build_purchase_call(index)
        elif index == material:
            tool = "save_worksheet", attachment
        elif self.short == "2000" and (special := self.handle_2000(index)):
            tool = special
        elif re.search(r"\b(cancel|cancell?ing)\b", lower) and sale_ids and not lower.startswith(("open", "review")):
            missing = [ref for ref in sale_ids if ref not in self.observed_sale_names]
            if missing:
                raise ValueError(f"{self.task_id} step {index}: cannot cancel unobserved quotations {missing}")
            self.cancelled.update(sale_ids)
            tool = "cancel_sales_orders", {"order_identifiers": [self.observed_sale_names[ref] for ref in sale_ids]}
        elif "invoice" in lower and (
            ("create invoice" in lower and "status" not in lower)
            or re.search(r"\b(create|enter|confirm|post)\b", lower)
        ) and not lower.startswith(("review ", "return to sales orders")):
            tool = self.invoice(action, lower, sale_ids)
        else:
            observed_confirm = any("quotation confirmed" in row["text"].casefold() for row in raw["feedback"])
            tool = self.sale_or_read(index, original, action, lower, sale_ids, observed_confirm)
        return action, tool

    def sale_or_read(self, index, original, action, lower, sale_ids, observed_confirm):
        partial = PARTIAL_SALES.get(self.short)
        is_confirm = observed_confirm or bool(re.search(r"\bconfirm\b", lower))
        if partial and index in partial:
            ref, = [ref for ref, row in self.rows.items() if row["action"] == "create_confirm_prompt"]
            if index in {partial[0], partial[1], partial[2]}:
                return "upsert_sales_orders", {"orders": [self.sale_args(ref)]}
            if ref not in self.observed_sale_names:
                raise ValueError(f"{self.task_id} step {index}: partial order for {ref} not observed yet")
            return "list_documents", {"doc_types": ["sale_orders"], "identifiers": [self.observed_sale_names[ref]]}
        sale_text = re.search(r"\b(quotation|delivery date|customer reference|order lines)\b", lower)
        mutates = re.search(r"\b(enter|update|save|prepare|create|set|type|confirm)\b", lower)
        navigates = lower.startswith(("review", "open ", "reopen", "return", "search", "select", "switch"))
        if sale_ids and (is_confirm or (sale_text and mutates and not navigates)):
            candidates = [ref for ref in sale_ids if self.rows[ref]["accepted"] and ref not in self.confirmed]
            if candidates:
                change = not lower.startswith(("click confirm", "confirm quotation", "confirm the quotation"))
                return "upsert_sales_orders", {
                    "orders": [self.sale_args(ref, confirm=is_confirm, change=change) for ref in candidates]
                }
        return self.read_action(index, original, action, lower, sale_ids)

    def ingest_observation(self, name, arguments, result):
        if name == "inspect_products":
            for item in result.get("products", []):
                self.observed_code = item["code"]
                if "list_price" in item:
                    self.observed_price = item["list_price"]
                for offer in item.get("seller_ids", []):
                    vendor = offer.get("vendor_name")
                    if vendor and vendor not in self.observed_vendors:
                        self.observed_vendors.append(vendor)
        elif name == "inspect_partners":
            for item in result.get("partners", []):
                cname = item["name"]
                docs = item.get("documents") or {}
                if cname in self.seeded_ref_by_customer:
                    for so in docs.get("sale_orders", []):
                        self.observed_sale_names.setdefault(self.seeded_ref_by_customer[cname], so["name"])
        if name in {"list_documents", "upsert_sales_orders", "cancel_sales_orders"}:
            for so in result.get("sale_orders", []):
                cref = so.get("client_order_ref")
                cname = so.get("partner_name")
                if cref in self.rows:
                    self.observed_sale_names[cref] = so["name"]
                elif cname in self.refs:
                    self.observed_sale_names[self.refs[cname]] = so["name"]
        if name in {"list_documents", "create_purchase_orders"}:
            for po in result.get("purchase_orders", []):
                if po["name"] not in self.observed_po_names:
                    self.observed_po_names.append(po["name"])
                if po.get("state") == "purchase" and po["name"] not in self.confirmed_po_names:
                    self.confirmed_po_names.append(po["name"])
        if name in {"list_documents", "create_customer_invoices"}:
            for inv in result.get("invoices", []):
                inv_name = inv.get("name")
                if inv.get("state") == "posted" and inv_name and inv_name not in self.posted_invoice_names:
                    self.posted_invoice_names.append(inv_name)

    def finish_summary(self):
        confirmed_names = sorted(self.observed_sale_names[ref] for ref in self.confirmed)
        cancelled_names = sorted(self.observed_sale_names[ref] for ref in self.cancelled)
        parts = [f"Completed {self.public_name} ({self.observed_code}) fulfillment"]
        details = []
        if confirmed_names:
            details.append(f"confirmed sales orders {', '.join(confirmed_names)}")
        if cancelled_names:
            details.append(f"cancelled quotations {', '.join(cancelled_names)}")
        if self.confirmed_po_names:
            details.append(f"confirmed purchase orders {', '.join(self.confirmed_po_names)}")
        if self.posted_invoice_names:
            details.append(f"posted customer invoices {', '.join(self.posted_invoice_names)}")
        return f"{parts[0]}: {'; '.join(details)}." if details else f"{parts[0]}."

    def validate_complete(self):
        expected_sales = {ref for ref, row in self.rows.items() if row["accepted"]}
        expected_cancelled = {ref for ref, row in self.rows.items() if row["action"] == "cancel_seeded"}
        expected_invoices = []
        for ref, row in self.rows.items():
            if row["invoice_flow"] in {"regular", "downpayment_then_regular"}:
                expected_invoices.append((ref, "regular"))
            if row["invoice_flow"] == "downpayment_then_regular":
                kind = "downpayment_percent" if row["downpayment_mode"] == "percentage" else "downpayment_fixed"
                expected_invoices.append((ref, kind))
        if self.confirmed != expected_sales or self.cancelled != expected_cancelled or (
            sorted(self.posted) != sorted(expected_invoices) or self.pending_invoice
        ):
            raise ValueError(
                f"{self.task_id}: sale missing {sorted(expected_sales - self.confirmed)}, "
                f"sale extra {sorted(self.confirmed - expected_sales)}, "
                f"cancellations expected {sorted(expected_cancelled)} got {sorted(self.cancelled)}, "
                f"expected invoices {expected_invoices}, posted {self.posted}, pending {self.pending_invoice}"
            )
