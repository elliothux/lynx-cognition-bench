SYSTEM_MESSAGE = (
    "Use the available Odoo tools to inspect records and execute any required "
    "sales order actions, procurement, and customer invoicing directly in Odoo, "
    "then call finish_task with a summary."
)

TEXT = {"type": "string", "minLength": 1}
NUMBER = {"type": "number"}
BOOLEAN = {"type": "boolean"}
DATE = {"type": "string", "description": "ISO date or UTC date and time."}


def choices(*values):
    return {"type": "string", "enum": list(values)}


def array(item):
    return {"type": "array", "items": item, "minItems": 1}


def obj(properties, *required):
    return {
        "type": "object", "properties": properties, "required": list(required),
        "additionalProperties": False,
    }


def tool(name, description, fields, *required):
    return {
        "type": "function",
        "function": {"name": name, "description": description, "parameters": obj(fields, *required)},
    }


LINE = obj({"product_code": TEXT, "quantity": NUMBER, "price_unit": NUMBER},
           "product_code", "quantity", "price_unit")
SALE = obj({
    "order_name": TEXT, "partner_name": TEXT, "client_order_ref": TEXT,
    "commitment_date": DATE, "payment_term": TEXT, "lines": array(LINE), "confirm": BOOLEAN,
})
PURCHASE = obj({
    "order_name": TEXT, "vendor_name": TEXT, "date_planned": DATE, "origin": TEXT,
    "lines": array(LINE), "confirm": BOOLEAN,
})
INVOICE = obj({
    "order_identifier": TEXT,
    "invoice_type": choices("regular", "downpayment_fixed", "downpayment_percent"),
    "amount": NUMBER, "payment_term": TEXT, "clear_taxes": BOOLEAN, "post": BOOLEAN,
    "use_existing_draft": BOOLEAN | {"description": "Use the sales order's existing draft invoice."},
}, "order_identifier", "invoice_type")
DOCUMENT_TYPES = choices("sale_orders", "purchase_orders", "invoices")

TOOLS = [
    tool("inspect_products", "Read product records for exact names or internal references.",
         {"product_queries": array(TEXT), "sections": array(choices("details", "seller_ids"))},
         "product_queries"),
    tool("inspect_partners", "Read partner records for exact names.",
         {"partner_names": array(TEXT), "sections": array(choices("details", "notes", "documents"))},
         "partner_names"),
    tool("list_documents", "Read sales quotations, purchase orders, or invoices. Filters are optional.",
         {"doc_types": array(DOCUMENT_TYPES), "partner_names": array(TEXT), "states": array(TEXT),
          "identifiers": array(TEXT)}, "doc_types"),
    tool("save_worksheet", "Write text to a named worksheet in this session's work directory.",
         {"filename": TEXT, "content": {"type": "string"}}, "filename", "content"),
    tool("upsert_sales_orders", "Create, update or confirm sales quotations. Specify a document name or customer reference to select an existing record.",
         {"orders": array(SALE)}, "orders"),
    tool("cancel_sales_orders", "Cancel the specified draft sales quotations by name or customer reference.",
         {"order_identifiers": array(TEXT)}, "order_identifiers"),
    tool("create_purchase_orders", "Create, update or confirm requests for quotation. Specify a document name to select an existing record.",
         {"orders": array(PURCHASE)}, "orders"),
    tool("create_customer_invoices", "Create customer invoices from sales orders. The amount is a currency amount for a fixed down payment and a percentage for a percentage down payment.",
         {"invoices": array(INVOICE)}, "invoices"),
    tool("finish_task", "Finish the task and return a summary.", {"summary": TEXT}, "summary"),
]
SCHEMAS = {item["function"]["name"]: item["function"]["parameters"] for item in TOOLS}


def validate(value, schema, path="$"):
    expected = schema["type"]
    types = {"object": dict, "array": list, "boolean": bool, "string": str, "number": (int, float)}
    if type(value) not in (types[expected] if isinstance(types[expected], tuple) else (types[expected],)):
        raise ValueError(f"{path} must be {expected}")
    if "enum" in schema and value not in schema["enum"]:
        raise ValueError(f"{path} must be one of {schema['enum']}")
    if expected == "number":
        import math
        if not math.isfinite(value):
            raise ValueError(f"{path} must be finite")
    elif expected == "string" and len(value) < schema.get("minLength", 0):
        raise ValueError(f"{path} is empty")
    elif expected == "array":
        if len(value) < schema.get("minItems", 0):
            raise ValueError(f"{path} is empty")
        for index, item in enumerate(value):
            validate(item, schema["items"], f"{path}[{index}]")
    elif expected == "object":
        fields = schema["properties"]
        if set(value) - fields.keys() or set(schema["required"]) - value.keys():
            raise ValueError(f"{path} has missing or unexpected fields")
        for key, item in value.items():
            validate(item, fields[key], f"{path}.{key}")
