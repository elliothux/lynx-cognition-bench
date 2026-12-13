"""Assemble the fixed Lynx procurement split from the pinned ERP-Bench sources."""

import argparse
import ast
from collections import Counter
from decimal import Decimal
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

from host_odoo import ROOT, TASKS
from rubric import read_rules

UPSTREAM = ROOT / "upstream/erp-bench"
EXTENSION = ROOT / "upstream/lynx-extension"
REVISION = "ceba3880af555129b5278e056a0c20f2fb5a0ba9"
SEED = 20261209
SMOKE = "2000_easy_01_buy_only_baseline"
TRAIN = {
    "01_buy_only_baseline": 8,
    "02_buy_only_immediate_invoicing": 8,
    "03_buy_only_fixed_downpayment": 8,
    "04_buy_only_percentage_downpayment": 8,
    "05_screened_buy_only_all_seeded": 7,
    "06_screened_buy_only_mixed_seeded": 7,
    "07_screened_buy_only_mixed_seeded_invoicing": 7,
    "26_buy_only_net_30_no_adjacent_data": 7,
}
EVAL_PER_ARCHETYPE = 10
PUBLIC_ROW = re.compile(
    r"^- (.+?): (\d+) units? due in (\d+) days? \(pretax budget cap \$([\d,]+(?:\.\d{2})?)\)$",
    re.MULTILINE,
)
PUBLIC_ACCOUNT = (
    "Open Odoo in your browser at http://10.211.55.2:8069.\n"
    "Database: `bench` · Login: `admin` · Password: `pass`\n"
)
PRIVATE_LABEL = re.compile(
    r"\b(?:benchmarks?|tests?|AI|synthetic|training|evaluation|"
    r"margin|discount|consolidated|traceability|invoice|screening|api.key)\b|"
    r"internal notes|list price|down payment|source field|"
    r"\b(?:测试|合成|基准|人工智能)\b",
    re.IGNORECASE,
)

GRADER_GROUPS = {
    "minimum_new_spend_margin": ("new_spend_margin_policy",),
    "catalog_list_price": ("list_price", "sale_revenue"),
    "customer_acceptance": ("task_state_transitions_completed", "prompt_request_not_confirmed"),
    "vendor_capacity_and_quote_tiers": (
        "finished_vendor_max_qty_compliance", "po_min_qty_compliance", "po_price_tier_compliance",
    ),
    "stock_availability": ("finished_stock_capacity_compliance",),
    "single_po_per_supplier_offer": ("po_consolidation_compliance",),
    "sales_to_purchase_source": ("po_origin_traceability",),
    "document_dates": ("deadline_fulfillment", "po_delivery_schedule_compliance"),
    "historical_sales_drafts": ("seeded_order_confirmed", "seeded_order_cancelled"),
    "invoice_flow": (
        "retained_order_has_expected_invoice_flow", "retained_order_has_expected_payment_term",
        "linked_posted_invoices_match_order_partner", "linked_posted_invoices_have_expected_payment_term",
        "linked_posted_invoices_are_tax_free", "rejected_order_not_invoiced",
    ),
    "invoice_amounts": ("regular_invoice_amount_matches_policy", "downpayment_invoice_amount_matches_policy"),
    "protect_unrelated_documents": ("adjacent_data_untouched",),
}


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def literal(tree, name):
    for stmt in tree.body:
        if isinstance(stmt, ast.Assign) and any(
            isinstance(target, ast.Name) and target.id == name for target in stmt.targets
        ):
            return ast.literal_eval(stmt.value)
    raise ValueError(f"Missing verifier literal {name}")


def demand_rows(instruction, scenario):
    customers = {row["name"]: row for row in scenario["customers"] if row["budget_dollars"] is not None}
    rows = []
    for name, quantity, days, displayed in PUBLIC_ROW.findall(instruction):
        amount = Decimal(str(customers[name]["budget_dollars"]))
        printed_cap = Decimal(displayed.replace(",", ""))
        if amount.quantize(Decimal("0.01") if "." in displayed else Decimal("1")) != printed_cap:
            raise ValueError(f"Budget for {name} differs from scenario")
        rows.append((name, int(quantity), int(days), amount))
    if not rows or len({row[0] for row in rows}) != len(rows):
        raise ValueError("Missing or duplicate demand lines")
    return rows


def public_brief(product, rows):
    parts = [f"# Customer orders for {product}\n", "Review the following order requests in Odoo.\n"]
    parts.extend(
        f"- **{customer}** — {quantity} {'unit' if quantity == 1 else 'units'}, "
        f"due in {days} {'day' if days == 1 else 'days'}, pre-tax budget cap ${budget:,.2f}"
        for customer, quantity, days, budget in rows
    )
    brief = "\n".join(parts) + "\n\n" + PUBLIC_ACCOUNT
    if PRIVATE_LABEL.search(brief) or any(
        any(mark in label for mark in ("*", "`", "\n", "<", ">"))
        for label in [product, *(row[0] for row in rows)]
    ):
        raise ValueError("Unexpected public label or Markdown metacharacter")
    return brief


def acceptance_fields(policy, seeded):
    if not seeded:
        return {"mode": "all_requests"}
    bounds = re.search(r"request between (\d+) and (\d+) units", policy)
    lead = re.search(r"at least (\d+) days of lead time", policy)
    if not bounds:
        raise ValueError("Screened scenario is missing its quantity rule")
    return {
        "mode": "screen_requests",
        "min_units": int(bounds[1]),
        "max_units": int(bounds[2]),
        "min_delivery_lead_days": int(lead[1]) if lead else None,
        "requires_budget_at_list_price": "Only accept orders whose budgets cover the full list-price total." in policy,
        "cancel_ineligible_existing_drafts": True,
        "skip_ineligible_unseeded_requests": True,
    }


def build_policy(task_id, scenario, instruction, grader, rubric):
    policy = scenario["background_and_policy"]
    if not instruction.startswith(scenario["instruction"]) or policy not in instruction:
        raise ValueError("Scenario policies differ from the original task instruction")
    names = {r.name for r in rubric}
    margin = [Decimal(r.expression.split()[1]) for r in rubric if r.name == "new_spend_margin_policy"]
    stated = {
        Decimal(value) for line in policy.splitlines() if "new-spend margin" in line
        for value in re.findall(r"(\d+(?:\.\d+)?)%", line)
    }
    seeded = {
        Decimal(row["value"]) for row in scenario["system_parameters"]
        if row["key"] == "erp_bench.min_margin_percent"
    }
    if len(margin) != 1 or stated != seeded or seeded != {margin[0] * 100}:
        raise ValueError("Margin differs between original instruction and verifier")
    product_code = literal(grader, "PRODUCT_CODE")
    product, = [row for row in scenario["products"] if row["code"] == product_code]
    price = literal(grader, "PRODUCT_LIST_PRICE")
    if product["list_price"] != price or any(
        Decimal(r.expression.split()[-1]) != Decimal(str(price)) for r in rubric if r.name == "list_price"
    ):
        raise ValueError("List price differs between scenario and verifier")
    orders = literal(grader, "INVOICE_REQUIREMENTS")
    if bool(literal(grader, "PARTIAL_ACCEPTANCE_REQUIRED")) != bool(scenario["existing_sales_orders"]):
        raise ValueError("Seeded screening differs between scenario and verifier")
    if any(
        row["invoice_required"] != (row["accepted"] and scenario["invoicing_policy"]["invoice_required"])
        for row in orders
    ):
        raise ValueError("Invoice applicability differs between scenario and verifier")
    expected_vendor_max = literal(grader, "FINISHED_VENDOR_MAX_QTY")
    limits = {
        offer["partner_ref"]: offer["max_qty"]
        for offer in product["vendor_info"] if offer["max_qty"] is not None
    }
    if limits != expected_vendor_max:
        raise ValueError("Vendor capacity differs between scenario and verifier")
    vendors = {row["ref"]: row for row in scenario["vendors"]}
    return {
        "schema_version": 1,
        "task_id": task_id,
        "source": {
            "revision": REVISION,
            "files": ["instruction.md", "environment/scenario_data.json", "tests/test.sh", "tests/checks.py"],
            "background_and_policy": policy,
        },
        "minimum_new_spend_margin": {
            "fraction": float(margin[0]),
            "scope": "portfolio across new-spend units",
            "existing_stock_is_sunk": True,
        },
        "catalog_pricing": {"product_code": product_code, "must_use_list_price": True, "unit_price_usd": price},
        "internal_notes": {
            "review_before_confirmation": ["vendors", "customers", "product_or_stock"],
            "review_has_no_direct_terminal_state_check": True,
            "vendor_offer_limits": [
                offer | {"vendor_name": vendors[offer["partner_ref"]]["name"],
                         "seed_comment": vendors[offer["partner_ref"]]["comment"]}
                for offer in product["vendor_info"]
            ],
            "customer_comments": {
                row["ref"]: row["comment"] for row in scenario["customers"]
                if row["comment"] is not None and row["ref"] in {order["customer_ref"] for order in orders}
            },
            "stock_on_hand_units": literal(grader, "STOCK_AVAILABLE"),
        },
        "purchasing": {
            "consolidation": "one confirmed PO per supplier offer",
            "apply_quote_min_max_to_full_horizon": True,
            "origin_ui_field": "Source",
            "origin_format": "comma-separated related sales order numbers",
            "require_po_delivery_date": True,
        },
        "sales": {
            "require_so_commitment_date": True,
            "acceptance": acceptance_fields(policy, scenario["existing_sales_orders"]),
            "seeded_sales_orders": scenario["existing_sales_orders"],
        },
        "invoicing": scenario["invoicing_policy"] | {
            "post_linked_invoices_for_retained_orders": scenario["invoicing_policy"]["invoice_required"],
            "invoice_rejected_orders": False if "rejected_order_not_invoiced" in names else None,
            "historical_draft_invoices_seeded": False,
            "order_expectations": orders,
        },
        "grader_mapping": {
            key: sorted(names.intersection(group)) for key, group in GRADER_GROUPS.items()
            if names.intersection(group)
        },
    }


def replace_once(source, old, new):
    if source.count(old) != 1:
        raise ValueError(f"Expected one upstream match for {old!r}")
    return source.replace(old, new)


def adapt_setup(source):
    return replace_once(source, "if _conn is None:\n    raise RuntimeError(", "else:\n    raise RuntimeError(")


def adapt_checks(source):
    replacements = {
        'SETUP_COMPLETE_SENTINEL = "/tmp/saas_setup_complete"':
            'SETUP_COMPLETE_SENTINEL = os.environ.get("ODOO_SETUP_SENTINEL", "/tmp/saas_setup_complete")',
        'SPEND_OUTPUT_PATH = "/logs/verifier/spend.json"':
            'SPEND_OUTPUT_PATH = os.path.join(os.environ.get("ODOO_VERIFIER_OUTPUT_DIR", "/logs/verifier"), "spend.json")',
        'OPTIMALITY_OUTPUT_PATH = "/logs/verifier/optimality.json"':
            'OPTIMALITY_OUTPUT_PATH = os.path.join(os.environ.get("ODOO_VERIFIER_OUTPUT_DIR", "/logs/verifier"), "optimality.json")',
    }
    for old, new in replacements.items():
        source = replace_once(source, old, new)
    return source


def sources():
    available = {}
    for directory, provenance, expected in ((UPSTREAM / "tasks_ui", "upstream_ui", 74), (EXTENSION, "generated", 66)):
        matched = {
            path.name: (path, provenance) for path in directory.iterdir()
            if path.is_dir() and path.name.split("_", 2)[-1] in TRAIN
        }
        if len(matched) != expected or available.keys() & matched.keys():
            raise ValueError(f"Unexpected target artifact inventory at {directory}")
        available.update(matched)
    return available


def stable_splits(available):
    ids = {"train": [], "eval": []}
    for archetype, train_count in TRAIN.items():
        group = [task_id for task_id in available if task_id.split("_", 2)[-1] == archetype]
        if len(group) != train_count + EVAL_PER_ARCHETYPE:
            raise ValueError(f"Unexpected archetype count for {archetype}")
        ranked = sorted(
            group, key=lambda name: (name != SMOKE, hashlib.sha256(f"{SEED}:{name}".encode()).hexdigest())
        )
        ids["train"].extend(ranked[:train_count])
        ids["eval"].extend(ranked[train_count:])
    return {split: sorted(members) for split, members in ids.items()}


def transform(source, output, provenance, split):
    task_id = source.name
    scenario = read_json(source / "environment/scenario_data.json")
    instruction = (source / "instruction.md").read_text(encoding="utf-8")
    grader_source = (source / "tests/checks.py").read_text(encoding="utf-8")
    grader = ast.parse(grader_source)
    rubric = read_rules((source / "tests/test.sh").read_text(encoding="utf-8"))
    rows = demand_rows(instruction, scenario)
    actual_orders = {row["customer_name"] for row in literal(grader, "INVOICE_REQUIREMENTS")}
    if {row[0] for row in rows} != actual_orders:
        raise ValueError("Public demand list differs from all upstream requests")
    brief = public_brief(scenario["name"], rows)
    policy = build_policy(task_id, scenario, instruction, grader, rubric)
    shutil.copytree(source, output)
    (output / "instruction_public.md").write_text(brief, encoding="utf-8")
    write_json(output / "tacit_policies.json", policy)
    (output / "tacit_policies.json").chmod(0o600)
    setup_path = output / "environment/setup_scenario.py"
    setup_path.write_text(adapt_setup(setup_path.read_text(encoding="utf-8")), encoding="utf-8")
    (output / "tests/checks.py").write_text(adapt_checks(grader_source), encoding="utf-8")
    number, difficulty, archetype = task_id.split("_", 2)
    if int(number) != scenario["scenario_number"]:
        raise ValueError("Task number differs from scenario number")
    files = [
        "instruction_public.md", "tacit_policies.json", "instruction.md", "environment/scenario_data.json",
        "environment/setup_scenario.py", "tests/checks.py", "tests/test.sh", "solution/optimal_plan.json",
    ]
    return {
        "task_id": task_id,
        "scenario_number": int(number),
        "archetype": archetype,
        "difficulty": difficulty,
        "seed": scenario["seed"],
        "provenance": provenance,
        "split": split,
        "sha256": {name: digest(output / name) for name in files},
    }


def build(root):
    revision = subprocess.check_output(["git", "-C", UPSTREAM, "rev-parse", "HEAD"], text=True).strip()
    if revision != REVISION:
        raise ValueError(f"Expected upstream {REVISION}, found {revision}")
    if root.exists():
        raise FileExistsError(f"Output already exists: {root}")
    available = sources()
    splits = stable_splits(available)
    with tempfile.TemporaryDirectory(prefix=".erp-build-", dir=root.parent) as work:
        stage = Path(work) / "tasks"
        stage.mkdir(mode=0o700)
        (stage / "splits").mkdir()
        items = []
        for split, members in splits.items():
            (stage / "splits" / f"{split}.txt").write_text("\n".join(members) + "\n", encoding="utf-8")
            for task_id in members:
                source, provenance = available[task_id]
                try:
                    items.append(transform(source, stage / task_id, provenance, split))
                except (ValueError, KeyError) as exc:
                    raise ValueError(f"{task_id}: {exc}") from exc
        write_json(stage / "dataset_manifest.json", {
            "schema_version": 1,
            "upstream": {"repository": "https://github.com/agentic-labs/erp-bench", "revision": REVISION,
                         "license": "CC0-1.0", "dataset_seed": 20260506},
            "generation": {"base_seed": SEED, "start_number": 2300, "solver_workers": 8,
                           "config": "scripts/erp-extension.toml"},
            "split": {"method": "stratified SHA-256 rank of seed:task_id with pinned smoke task",
                      "seed": SEED, "smoke_task": SMOKE, "counts": dict(Counter(x["split"] for x in items))},
            "vm_artifacts": ["instruction_public.md"],
            "tasks": sorted(items, key=lambda item: item["task_id"]),
        })
        stage.rename(root)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=TASKS)
    args = parser.parse_args()
    output = args.output.resolve()
    build(output)
    print(f"140 tasks written to {output}")


if __name__ == "__main__":
    main()
