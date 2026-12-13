"""Validate the host dataset, public information boundary, and upstream checks."""

import argparse
from collections import Counter
from decimal import Decimal
from importlib.util import module_from_spec, spec_from_file_location
import inspect
from pathlib import Path
import re
import stat
import subprocess

from erp_bench.procurement.solver import PlanResult
from schemas.models import ScenarioData

from build_dataset import REVISION, SMOKE, TRAIN, adapt_checks, adapt_setup, digest, read_json, sources
from host_odoo import TASKS
from rubric import read_rules

BRIEF_ROW = re.compile(
    r"- \*\*(?P<customer>[^*\n]+)\*\* — (?P<qty>[1-9]\d*) units?, "
    r"due in (?P<day>[1-9]\d*) days?, pre-tax budget cap \$(?P<cap>[\d,]+\.\d\d)"
)
FORBIDDEN = re.compile(
    r"\b(?:benchmarks?|tests?|AI|synthetic|train|eval|margin|discount|supplier|vendor|invoice|"
    r"consolidate|traceability|policy|passwords?|secrets?|api[ _-]?key)\b|"
    r"internal notes|list price|down.?payment|source field|127\.0\.0\.1|测试|合成|基准|人工智能",
    re.I,
)
EXPECTED_FIELDS = {
    "schema_version", "task_id", "source", "minimum_new_spend_margin", "catalog_pricing",
    "internal_notes", "purchasing", "sales", "invoicing", "grader_mapping",
}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def validate_public(task, scenario, plan):
    brief = (task / "instruction_public.md").read_text(encoding="utf-8").splitlines()
    require(brief[:4] == [
        f"# Customer orders for {scenario.name}", "", "Review the following order requests in Odoo.", "",
    ], "Unexpected public introduction")
    require(brief[-3:] == [
        "", "Open Odoo in your browser at http://10.211.55.2:8069.",
        "Database: `bench` · Login: `admin` · Password: `pass`",
    ], "Unexpected public endpoint or credentials")
    require(not FORBIDDEN.search("\n".join(brief[:-3])), "Private label in public brief")
    customers = {customer.ref: customer for customer in scenario.customers}
    expected = {
        customers[row.ref].name: (row.demand, row.deadline, Decimal(str(customers[row.ref].budget_dollars)))
        for row in plan.allocations
    }
    actual = {}
    for row in brief[4:-3]:
        match = BRIEF_ROW.fullmatch(row)
        require(match is not None, "Unrecognized public content")
        customer = match["customer"]
        require(customer not in actual, "Duplicate public customer")
        actual[customer] = (int(match["qty"]), int(match["day"]), Decimal(match["cap"].replace(",", "")))
    require(actual == expected, "Public demand differs from upstream plan and scenario")
    return len(actual)


def shell_rules(raw):
    helpers = raw.split("# ── Scoring helpers ──\n", 1)[1].split('\nbegin_dimension "constraint"\n', 1)
    record = 'record_rule() { printf "%s\\t%s\\n" "$CURRENT_DIM" "$1"; }\n'
    declarations = 'check() { printf "PASS\\n"; }\n' + helpers[0]
    calls = '\nbegin_dimension "constraint"\n' + helpers[1].split("\n#  FINAL SCORE", 1)[0]
    completed = subprocess.run(
        ["/bin/bash", "-e", "-s"],
        input=declarations + "\n" + record + calls,
        capture_output=True,
        text=True,
        timeout=10,
        check=True,
    )
    return [tuple(row.split("\t", 1)) for row in completed.stdout.splitlines()]


def validate_runtime_sources(task, source):
    setup = task / "environment/setup_scenario.py"
    setup_text = setup.read_text(encoding="utf-8")
    original = (source / "environment/setup_scenario.py").read_text(encoding="utf-8")
    require(setup_text == adapt_setup(original), "Unexpected setup source changes")
    compile(setup_text, str(setup), "exec")
    checks = task / "tests/checks.py"
    original = (source / "tests/checks.py").read_text(encoding="utf-8")
    require(checks.read_text(encoding="utf-8") == adapt_checks(original), "Unexpected grader source changes")
    spec = spec_from_file_location("scenario_checks", checks)
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    raw = (task / "tests/test.sh").read_text(encoding="utf-8")
    rules = read_rules(raw)
    expected = shell_rules(raw)
    require([(rule.dimension, rule.expression) for rule in rules] == expected, "Shell rubric differs from host rubric")
    for rule in rules:
        name, *args = rule.expression.split()
        inspect.signature(module.CHECKS[name]).bind(*args)
    return module, rules


def validate_task(task, source, entry):
    required = {*EXPECTED_HOST_FILES, "instruction_public.md", "tacit_policies.json"}
    require(set(entry["sha256"]) == required, "Incomplete file hash manifest")
    for name, expected_hash in entry["sha256"].items():
        path = task / name
        require(path.is_file() and not path.is_symlink(), f"Missing task file {name}")
        require(digest(path) == expected_hash, f"Manifest hash differs for {name}")
    for name in ("instruction.md", "environment/scenario_data.json", "tests/test.sh", "solution/optimal_plan.json"):
        require(digest(task / name) == digest(source / name), f"Source drift in {name}")
    scenario = ScenarioData.model_validate_json((task / "environment/scenario_data.json").read_bytes())
    plan = PlanResult.model_validate_json((task / "solution/optimal_plan.json").read_bytes())
    require(scenario.scenario_number == entry["scenario_number"] and scenario.seed == entry["seed"], "Scenario identity mismatch")
    require(not plan.manufacturing_orders and not scenario.workcenters, "Manufacturing required by a procurement case")
    public_count = validate_public(task, scenario, plan)
    module, rules = validate_runtime_sources(task, source)
    policies = read_json(task / "tacit_policies.json")
    require(set(policies) == EXPECTED_FIELDS and policies["task_id"] == task.name, "Host policy schema mismatch")
    require(policies["schema_version"] == 1, "Unknown policy version")
    require(policies["catalog_pricing"]["unit_price_usd"] == module.PRODUCT_LIST_PRICE, "Catalog price mismatch")
    require(policies["invoicing"]["invoice_required"] == scenario.invoicing_policy.invoice_required, "Invoice policy mismatch")
    require(policies["invoicing"]["order_expectations"] == module.INVOICE_REQUIREMENTS, "Invoice rule drift")
    require(policies["sales"]["seeded_sales_orders"] == [row.model_dump(mode="json") for row in scenario.existing_sales_orders],
            "Seeded sales policy mismatch")
    require((task / "tacit_policies.json").stat().st_mode & 0o077 == 0, "Host-only policy has broad file permissions")
    require({name for names in policies["grader_mapping"].values() for name in names} <= {rule.name for rule in rules},
            "Policy mapped to an unrun verifier rule")
    return len(rules), public_count


EXPECTED_HOST_FILES = {
    "instruction.md", "environment/scenario_data.json", "environment/setup_scenario.py",
    "tests/checks.py", "tests/test.sh", "solution/optimal_plan.json",
}


def validate(root):
    manifest = read_json(root / "dataset_manifest.json")
    require(manifest["vm_artifacts"] == ["instruction_public.md"], "Unexpected VM artifact")
    require(manifest["upstream"]["revision"] == REVISION, "Invalid upstream provenance")
    require(stat.S_IMODE(root.stat().st_mode) == 0o700, "Dataset root is not owner-only")
    entries = manifest["tasks"]
    by_id = {entry["task_id"]: entry for entry in entries}
    require(len(entries) == len(by_id) == 140, "Unexpected task count or repeated task ID")
    require(len({entry["seed"] for entry in entries}) == 140, "Repeated sampling seed")
    require(Counter(entry["provenance"] for entry in entries) == {"upstream_ui": 74, "generated": 66}, "Unexpected source counts")
    require({p.name for p in root.iterdir()} == by_id.keys() | {"dataset_manifest.json", "splits"}, "Unexpected dataset files")
    train = (root / "splits/train.txt").read_text(encoding="utf-8").splitlines()
    evaluation = (root / "splits/eval.txt").read_text(encoding="utf-8").splitlines()
    require(len(train) == 60 and len(evaluation) == 80 and SMOKE in train, "Wrong split size or missing smoke test")
    require(not set(train) & set(evaluation) and set(train) | set(evaluation) == by_id.keys(), "Split overlap or missing tasks")
    count_rules = count_orders = 0
    distribution = {}
    available = sources()
    for split, task_ids, expected in (("train", train, TRAIN), ("eval", evaluation, dict.fromkeys(TRAIN, 10))):
        distribution[split] = Counter(by_id[task_id]["archetype"] for task_id in task_ids)
        require(distribution[split] == expected, f"Unexpected archetypes in {split}")
        for task_id in task_ids:
            entry = by_id[task_id]
            source, provenance = available[task_id]
            require(entry["split"] == split and entry["provenance"] == provenance, "Split or provenance drift")
            require(entry["archetype"] == task_id.split("_", 2)[2], "Incorrect archetype")
            try:
                rules, orders = validate_task(root / task_id, source, entry)
            except (TypeError, ValueError, OSError, subprocess.SubprocessError) as exc:
                raise ValueError(f"{task_id}: {exc}") from exc
            count_rules += rules
            count_orders += orders
    require(len({entry["sha256"]["instruction_public.md"] for entry in entries}) == 140, "Duplicate public briefs")
    print(f"PASS: 140 tasks, 60 train, 80 eval, 8 archetypes, {count_orders} public requests, {count_rules} verifier calls")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tasks", type=Path, default=TASKS)
    args = parser.parse_args()
    validate(args.tasks.resolve())


if __name__ == "__main__":
    main()
