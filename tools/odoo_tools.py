import hashlib
import re
from datetime import date, datetime, time, timezone
from pathlib import Path

from common import atomic_text
from tools.schema import SCHEMAS, TOOLS, validate

SALE_FIELDS = ["state", "name", "partner_id", "client_order_ref", "commitment_date",
               "payment_term_id", "amount_untaxed", "order_line"]
PO_FIELDS = ["state", "name", "partner_id", "date_planned", "origin", "amount_untaxed", "order_line"]
INVOICE_FIELDS = ["state", "name", "partner_id", "invoice_origin", "invoice_payment_term_id",
                  "amount_untaxed", "amount_total"]
TERM_NAMES = {"immediate": "Immediate Payment", "net_30": "30 Days"}
LIMIT = 100


def relation_name(value):
    return value[1] if value else None


def utc_datetime(value):
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        value = datetime.combine(date.fromisoformat(value), time(17))
    else:
        value = datetime.fromisoformat(value)
    if value.tzinfo is not None:
        value = value.astimezone(timezone.utc).replace(tzinfo=None)
    return value.strftime("%Y-%m-%d %H:%M:%S")


class OdooTools:
    def __init__(self, connection, work_dir):
        self.connection = connection
        self.work_dir = Path(work_dir)
        self.ids = {}

    def execute(self, name, arguments):
        if name not in SCHEMAS:
            raise ValueError(f"Unknown tool: {name}")
        validate(arguments, SCHEMAS[name])
        return getattr(self, name)(**arguments)

    def model(self, name):
        return self.connection.get_model(name)

    def find(self, model, domain, fields, limit=LIMIT):
        return self.model(model).search_read(domain=domain, fields=fields, order="id asc", limit=limit)

    def read(self, model, ids, fields):
        if not ids:
            return []
        rows = self.model(model).read(ids=ids, fields=fields)
        return [rows] if isinstance(rows, dict) else rows

    def lookup_id(self, model, field, value):
        key = model, field, value
        if key not in self.ids:
            rows = self.find(model, [[field, "=", value]], [field], limit=2)
            if len(rows) != 1:
                raise ValueError(f"Expected one {model} with {field}={value!r}, found {len(rows)}")
            self.ids[key] = rows[0]["id"]
        return self.ids[key]

    def inspect_products(self, product_queries, sections=None):
        sections = sections or ("details", "seller_ids")
        fields = ["default_code", "name"]
        if "details" in sections:
            fields += ["list_price", "standard_price", "qty_available", "virtual_available", "description"]
        if "seller_ids" in sections:
            fields.append("seller_ids")
        products = self.find(
            "product.product", ["|", ["default_code", "in", product_queries],
                                       ["name", "in", product_queries]], fields,
        )
        seller_ids = list(dict.fromkeys(sid for row in products for sid in row.get("seller_ids", [])))
        offers = {row["id"]: {
            "vendor_name": relation_name(row["partner_id"]), "price": row["price"],
            "min_qty": row["min_qty"], "delay": row["delay"],
        } for row in self.read("product.supplierinfo", seller_ids, ["partner_id", "price", "min_qty", "delay"])}
        result = []
        for row in products:
            item = {"code": row["default_code"], "name": row["name"]}
            if "details" in sections:
                item.update({field: row[field] for field in
                             ("list_price", "standard_price", "qty_available", "virtual_available")})
                item["internal_notes"] = row["description"] or None
            if "seller_ids" in sections:
                item["seller_ids"] = [offers[sid] for sid in row["seller_ids"] if sid in offers]
            result.append(item)
        return {"products": result}

    def inspect_partners(self, partner_names, sections=None):
        sections = sections or ("details", "notes", "documents")
        fields = ["name"] + (["ref"] if "details" in sections else [])
        if "notes" in sections:
            fields.append("comment")
        partners = self.find("res.partner", [["name", "in", partner_names]], fields)
        documents = (
            self.list_documents(["sale_orders", "purchase_orders", "invoices"], partner_names)
            if "documents" in sections else {}
        )
        result = []
        for row in partners:
            item = {"name": row["name"]}
            if "details" in sections:
                item["ref"] = row["ref"] or None
            if "notes" in sections:
                item["internal_notes"] = row["comment"] or None
            if "documents" in sections:
                item["documents"] = {
                    kind: [{"name": record["name"], "state": record["state"]}
                           for record in records if record["partner_name"] == row["name"]]
                    for kind, records in documents.items()
                }
            result.append(item)
        return {"partners": result}

    def list_documents(self, doc_types, partner_names=None, states=None, identifiers=None):
        result = {}
        for kind in dict.fromkeys(doc_types):
            model, fields = {
                "sale_orders": ("sale.order", SALE_FIELDS),
                "purchase_orders": ("purchase.order", PO_FIELDS),
                "invoices": ("account.move", INVOICE_FIELDS),
            }[kind]
            domain = []
            if partner_names:
                domain.append(["partner_id.name", "in", partner_names])
            if states:
                domain.append(["state", "in", states])
            if identifiers:
                if kind == "sale_orders":
                    domain += ["|", ["name", "in", identifiers], ["client_order_ref", "in", identifiers]]
                else:
                    domain.append(["name", "in", identifiers])
            if kind == "invoices":
                domain.append(["move_type", "in", ["out_invoice", "in_invoice", "out_refund", "in_refund"]])
            rows = self.find(model, domain, fields)
            result[kind] = self.render_documents(kind, rows)
        return result

    def render_documents(self, kind, rows):
        line_rows = {}
        codes = {}
        if kind in {"sale_orders", "purchase_orders"}:
            model, qty_field = (
                ("sale.order.line", "product_uom_qty") if kind == "sale_orders"
                else ("purchase.order.line", "product_qty")
            )
            line_ids = list(dict.fromkeys(line for row in rows for line in row["order_line"]))
            fields = ["product_id", qty_field, "price_unit", "display_type"]
            lines = self.read(model, line_ids, fields)
            line_rows = {line["id"]: line for line in lines if line["product_id"] and not line["display_type"]}
            item_ids = list(dict.fromkeys(line["product_id"][0] for line in line_rows.values()))
            codes = {row["id"]: row["default_code"]
                     for row in self.read("product.product", item_ids, ["default_code"])}
        result = []
        for row in rows:
            item = {key: value for key, value in row.items()
                    if key not in {"id", "partner_id", "order_line", "payment_term_id", "invoice_payment_term_id"}}
            item["partner_name"] = relation_name(row["partner_id"])
            if "order_line" in row:
                item["lines"] = [
                    {"product_code": codes[line_rows[lid]["product_id"][0]],
                     "quantity": line_rows[lid][qty_field], "price_unit": line_rows[lid]["price_unit"]}
                    for lid in row["order_line"] if lid in line_rows
                ]
            term = row.get("payment_term_id", row.get("invoice_payment_term_id"))
            if kind != "purchase_orders":
                item["payment_term"] = relation_name(term)
            result.append(item)
        return result

    def save_worksheet(self, filename, content):
        if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.-]{0,159}", filename):
            raise ValueError("Use a plain worksheet filename")
        data = content.encode("utf-8")
        if len(data) > 262_144:
            raise ValueError("Worksheet exceeds 256 KiB")
        atomic_text(self.work_dir / filename, content)
        return {"filename": filename, "bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()}

    def lookup_sale(self, identifier):
        rows = self.find("sale.order", ["|", ["name", "=", identifier],
                                            ["client_order_ref", "=", identifier]],
                         ["state", "name", "partner_id", "commitment_date", "invoice_ids"], limit=2)
        if len(rows) != 1:
            raise ValueError(f"Expected one sales order for {identifier!r}, found {len(rows)}")
        return rows[0]

    def lookup_term(self, name):
        return self.lookup_id("account.payment.term", "name", TERM_NAMES.get(name, name))

    def line_values(self, line, quantity_field):
        if line["quantity"] <= 0:
            raise ValueError("Line quantity must be positive")
        return {"product_id": self.lookup_id("product.product", "default_code", line["product_code"]),
                quantity_field: line["quantity"], "price_unit": line["price_unit"]}

    def upsert_sales_orders(self, orders):
        ids = [self.upsert_sale(order) for order in orders]
        return {"sale_orders": self.render_documents("sale_orders", self.read("sale.order", ids, SALE_FIELDS))}

    def upsert_sale(self, order):
        model = self.model("sale.order")
        row = None
        if order.get("order_name"):
            row = self.lookup_sale(order["order_name"])
        elif order.get("client_order_ref"):
            rows = self.find("sale.order", [["client_order_ref", "=", order["client_order_ref"]]],
                             ["name", "state", "commitment_date", "partner_id"], limit=2)
            if len(rows) > 1:
                raise ValueError("Customer reference matches multiple sales orders")
            if rows:
                row = rows[0]
        values = {}
        if "partner_name" in order:
            values["partner_id"] = self.lookup_id("res.partner", "name", order["partner_name"])
        if "client_order_ref" in order:
            values["client_order_ref"] = order["client_order_ref"]
        if "commitment_date" in order:
            values["commitment_date"] = utc_datetime(order["commitment_date"])
        if "payment_term" in order:
            values["payment_term_id"] = self.lookup_term(order["payment_term"])
        if "lines" in order:
            values["order_line"] = [[5, 0, 0]] + [
                [0, 0, self.line_values(line, "product_uom_qty")] for line in order["lines"]
            ]
        if row is None:
            if not {"partner_id", "order_line"} <= values.keys():
                raise ValueError("New quotation requires a partner and lines")
            rid, = model.create(vals_list=[values])
        else:
            rid = row["id"]
            if row["state"] not in {"draft", "sent"}:
                if row["state"] == "sale" and not values and order.get("confirm"):
                    return rid
                raise ValueError(f"{row['name']} cannot be edited in state {row['state']}")
            if values.get("partner_id", row["partner_id"][0]) != row["partner_id"][0]:
                raise ValueError("Existing quotation belongs to a different partner")
            if values:
                model.write(ids=[rid], vals=values)
        if order.get("confirm"):
            model.action_confirm(ids=[rid])
            commitment = values.get("commitment_date") or (row and row["commitment_date"])
            if commitment:
                stored, = self.read("sale.order", [rid], ["commitment_date"])
                if stored["commitment_date"] != commitment:
                    model.write(ids=[rid], vals={"commitment_date": commitment})
        return rid

    def cancel_sales_orders(self, order_identifiers):
        rows = [self.lookup_sale(identifier) for identifier in dict.fromkeys(order_identifiers)]
        if any(row["state"] not in {"draft", "sent", "cancel"} for row in rows):
            raise ValueError("Only draft quotations can be cancelled by this tool")
        ids = [row["id"] for row in rows if row["state"] != "cancel"]
        if ids:
            self.model("sale.order").action_cancel(ids=ids, context={"disable_cancel_warning": True})
        records = self.read("sale.order", [row["id"] for row in rows], SALE_FIELDS)
        if any(row["state"] != "cancel" for row in records):
            raise RuntimeError("Odoo did not cancel every selected quotation")
        return {"sale_orders": self.render_documents("sale_orders", records)}

    def create_purchase_orders(self, orders):
        ids = [self.upsert_purchase(order) for order in orders]
        return {"purchase_orders": self.render_documents("purchase_orders", self.read("purchase.order", ids, PO_FIELDS))}

    def upsert_purchase(self, order):
        model = self.model("purchase.order")
        row = None
        if order.get("order_name"):
            rows = self.find("purchase.order", [["name", "=", order["order_name"]]],
                             ["name", "state", "partner_id"], limit=2)
            if len(rows) != 1:
                raise ValueError("Purchase document name does not identify one record")
            row, = rows
        values = {}
        if "vendor_name" in order:
            values["partner_id"] = self.lookup_id("res.partner", "name", order["vendor_name"])
        if "origin" in order:
            values["origin"] = order["origin"]
        planned = utc_datetime(order["date_planned"]) if order.get("date_planned") else None
        if "lines" in order:
            values["order_line"] = [[5, 0, 0]] + [[0, 0, self.line_values(line, "product_qty")]
                                                 for line in order["lines"]]
        if row is None:
            if not {"partner_id", "order_line"} <= values.keys():
                raise ValueError("New RFQ requires a vendor and lines")
            rid, = model.create(vals_list=[values])
        else:
            rid = row["id"]
            if row["state"] not in {"draft", "sent", "to approve"}:
                if row["state"] == "purchase" and not values and not planned and order.get("confirm"):
                    return rid
                raise ValueError(f"{row['name']} cannot be edited in state {row['state']}")
            if values.get("partner_id", row["partner_id"][0]) != row["partner_id"][0]:
                raise ValueError("Existing RFQ belongs to a different vendor")
            if values:
                model.write(ids=[rid], vals=values)
        if planned:
            stored, = self.read("purchase.order", [rid], ["order_line"])
            self.model("purchase.order.line").write(ids=stored["order_line"], vals={"date_planned": planned})
        if order.get("confirm"):
            model.button_confirm(ids=[rid])
            state, = self.read("purchase.order", [rid], ["state"])
            if state["state"] == "to approve":
                model.button_approve(ids=[rid])
        return rid

    def create_customer_invoices(self, invoices):
        ids = [self.create_invoice(invoice) for invoice in invoices]
        return {"invoices": self.render_documents("invoices", self.read("account.move", ids, INVOICE_FIELDS))}

    def create_invoice(self, invoice):
        sale = self.lookup_sale(invoice["order_identifier"])
        if sale["state"] != "sale":
            raise ValueError("Customer invoice requires a confirmed sales order")
        invoice_type = invoice["invoice_type"]
        method = {"regular": "delivered", "downpayment_fixed": "fixed",
                  "downpayment_percent": "percentage"}[invoice_type]
        values = {"sale_order_ids": [[6, 0, [sale["id"]]]], "advance_payment_method": method}
        if method == "delivered":
            values["deduct_down_payments"] = True
        else:
            amount = invoice.get("amount")
            if amount is None or amount <= 0 or (method == "percentage" and amount > 100):
                raise ValueError("Invalid down payment amount")
            values["fixed_amount" if method == "fixed" else "amount"] = amount
        move = self.model("account.move")
        term = self.lookup_term(invoice["payment_term"]) if invoice.get("payment_term") else None
        if invoice.get("use_existing_draft"):
            rows = self.read("account.move", sale["invoice_ids"], ["state", "move_type"])
            candidates = [row["id"] for row in rows
                          if row["state"] == "draft" and row["move_type"] == "out_invoice"]
            if len(candidates) != 1:
                raise ValueError("Expected exactly one existing customer invoice draft")
            rid, = candidates
        else:
            wizard = self.model("sale.advance.payment.inv")
            context = {"active_model": "sale.order", "active_ids": [sale["id"]], "active_id": sale["id"]}
            wid, = wizard.create(vals_list=[values], context=context)
            action = wizard.create_invoices(ids=[wid], context=context)
            rid = action.get("res_id") if isinstance(action, dict) else None
            if not rid:
                reloaded = self.lookup_sale(sale["name"])
                rid, = set(reloaded["invoice_ids"]) - set(sale["invoice_ids"])
        fields = {"invoice_origin": sale["name"]}
        if term:
            fields["invoice_payment_term_id"] = term
        if invoice.get("clear_taxes"):
            current, = self.read("account.move", [rid], ["invoice_line_ids"])
            lines = self.read("account.move.line", current["invoice_line_ids"], ["tax_ids"])
            fields["invoice_line_ids"] = [[1, line["id"], {"tax_ids": [[5, 0, 0]]}]
                                          for line in lines if line["tax_ids"]]
        move.write(ids=[rid], vals=fields)
        if invoice.get("post"):
            move.action_post(ids=[rid])
        return rid

    def finish_task(self, summary):
        return {"summary": summary, "finished": True}
