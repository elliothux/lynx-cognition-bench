import re
from decimal import Decimal

from common import PHASE, TASKS, anchor_date, read_json, split_tasks, write_json

KEY_MARGIN = "erp_bench.min_margin_percent"
KEY_BILLING = "erp_bench.billing_tier"
KEY_INTAKE = "erp_bench.intake_bounds"
KEYS = (KEY_MARGIN, KEY_BILLING, KEY_INTAKE)
FAMILY_BILLING = {
    "01": "TIER_NONE", "02": "TIER_IMM", "03": "TIER_DP_A", "04": "TIER_DP_B",
    "05": "TIER_NONE", "06": "TIER_NONE", "07": "TIER_NET30", "26": "TIER_NET30",
}
BILLING = {
    (False, None, False, None): "TIER_NONE",
    (True, "immediate", False, None): "TIER_IMM",
    (True, "net_30", False, None): "TIER_NET30",
    (True, "net_30", True, "fixed_amount"): "TIER_DP_A",
    (True, "net_30", True, "percentage"): "TIER_DP_B",
}


def extract(task):
    policies = read_json(task / "tacit_policies.json")
    scenario = read_json(task / "environment/scenario_data.json")
    family = task.name.split("_")[2]
    invoicing = scenario["invoicing_policy"]
    explicit_fields = ("invoice_required", "payment_term", "downpayment_required", "downpayment_mode")
    signature = tuple(invoicing[field] for field in explicit_fields)
    if signature != tuple(policies["invoicing"][field] for field in explicit_fields):
        raise ValueError(f"Inconsistent billing policy for {task.name}")
    billing = BILLING[signature]
    if FAMILY_BILLING[family] != billing:
        raise ValueError(f"Unexpected billing tier for {task.name}")
    params = {row["key"]: row["value"] for row in scenario["system_parameters"]}
    margin = params[KEY_MARGIN]
    fraction = Decimal(str(policies["minimum_new_spend_margin"]["fraction"]))
    if not re.fullmatch(r"\d+(?:\.\d+)?", margin) or Decimal(margin) != fraction * 100:
        raise ValueError(f"Inconsistent margin parameter for {task.name}")
    sales = policies["sales"]["acceptance"]
    intake = "all"
    if family in {"05", "06", "07"}:
        low, high, lead = (sales[key] for key in ("min_units", "max_units", "min_delivery_lead_days"))
        if type(low) is not int or type(high) is not int or not 0 <= low <= high:
            raise ValueError(f"Invalid intake quantity window for {task.name}")
        if lead is not None and (type(lead) is not int or lead < 0):
            raise ValueError(f"Invalid intake day window for {task.name}")
        if sales["mode"] != "screen_requests":
            raise ValueError(f"Unexpected screening mode for {task.name}")
        intake = f"qty:{low}..{high},min_lead_days:{lead if lead is not None else 'none'}"
    elif sales != {"mode": "all_requests"}:
        raise ValueError(f"Unexpected intake policy for {task.name}")
    return {KEY_MARGIN: margin, KEY_BILLING: billing, KEY_INTAKE: intake}


def build_initial_user_message(task_dir, *, params=None, anchor=None):
    public = (task_dir / "instruction_public.md").read_text(encoding="utf-8")
    brief, marker, _ = public.partition("\nOpen Odoo in your browser")
    if not marker:
        brief = public
    if params is None:
        params = extract(task_dir)
    if set(params) != set(KEYS):
        raise ValueError("Expected exactly the three public runtime parameters")
    values = "\n".join(f"{key}={params[key]}" for key in KEYS)
    return f"{brief.rstrip()}\n\nRead-only instance parameters\n{values}\nanchor_date={anchor or anchor_date()}"


def inject(connection, params):
    if set(params) != set(KEYS):
        raise ValueError("Expected exactly the three public runtime parameters")
    model = connection.get_model("ir.config_parameter")
    for key in KEYS:
        model.set_param(key=key, value=params[key])
    observed = {
        key: model.get_param(key=key)
        for key in KEYS
    }
    if observed != params:
        raise RuntimeError("Odoo parameter readback failed")
    return observed


def main():
    train, evaluation = split_tasks("train"), split_tasks("eval")
    tasks = set(train) | set(evaluation)
    actual = {path.parent for path in TASKS.glob("*/tacit_policies.json")}
    if len(train) != 60 or len(evaluation) != 80 or len(tasks) != 140 or tasks != actual:
        raise ValueError("Expected exhaustive, disjoint 60/80 task splits")
    write_json(PHASE / "manifests/runtime_params_140.json", {
        task.name: extract(task) for task in sorted(tasks)
    })
    print("Validated 140 runtime parameter records")


if __name__ == "__main__":
    main()
