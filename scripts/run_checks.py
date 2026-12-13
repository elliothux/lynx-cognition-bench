"""Run the upstream per-rule Odoo verifier and enforce the strict pass gate."""

import argparse
from collections import Counter
from dataclasses import asdict
import json
from pathlib import Path
import subprocess
import sys
import tempfile

from host_odoo import PYTHON, RUNS, client_env, task_path
from rubric import read_rules


def score(task_id, rules, statuses, policies):
    names_to_policies = {}
    for policy, rule_names in policies.items():
        for name in rule_names:
            names_to_policies.setdefault(name, []).append(policy)
    rows = [
        asdict(rule) | {"name": rule.name, "status": status,
                        "tacit_policies": names_to_policies.get(rule.name, [])}
        for rule, status in zip(rules, statuses, strict=True)
    ]
    return {
        "task_id": task_id,
        **summarize(statuses),
        "checks": rows,
        "tacit_policies": {
            policy: summarize([row["status"] for row in rows if policy in row["tacit_policies"]])
            for policy in policies
        },
    }


def summarize(statuses):
    counts = Counter(statuses)
    passed = counts["PASS"]
    failed = counts["FAIL"]
    applicable = passed + failed
    return {
        "passed": bool(applicable) and not failed,
        "pass_count": passed,
        "fail_count": failed,
        "na_count": counts["NA"],
        "applicable_count": applicable,
        "pass_rate": passed / applicable if applicable else None,
    }


def run(task, timeout):
    env = client_env()
    rules = read_rules((task / "tests/test.sh").read_text(encoding="utf-8"))
    policies = json.loads((task / "tacit_policies.json").read_text(encoding="utf-8"))["grader_mapping"]
    sentinel = Path(env.get("ODOO_SETUP_SENTINEL", "/tmp/saas_setup_complete")).resolve(strict=True)
    RUNS.mkdir(mode=0o700, exist_ok=True)
    output = Path(tempfile.mkdtemp(prefix=f"{task.name}-checks-", dir=RUNS))
    env["ODOO_SETUP_SENTINEL"] = str(sentinel)
    env["ODOO_VERIFIER_OUTPUT_DIR"] = str(output)
    requests = [rule.expression for rule in rules] + ["optimality_snapshot_ready", "QUIT"]
    with (output / "checks.log").open("w", encoding="utf-8") as log:
        result = subprocess.run(
            [PYTHON, "-B", task / "tests/checks.py"],
            input="\n".join(requests) + "\n",
            stdout=subprocess.PIPE,
            stderr=log,
            text=True,
            timeout=timeout,
            env=env,
            cwd=task,
            check=False,
        )
    statuses = result.stdout.splitlines()
    if (
        result.returncode
        or len(statuses) != len(rules) + 1
        or any(value not in {"PASS", "FAIL", "NA"} for value in statuses)
    ):
        raise RuntimeError(f"Incomplete checker response, see {output / 'checks.log'}")
    payload = score(task.name, rules, statuses[:-1], policies)
    payload["optimality_snapshot_status"] = statuses[-1]
    payload["host_run_dir"] = str(output)
    return payload


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("task_dir")
    parser.add_argument("--timeout", type=float, default=300)
    args = parser.parse_args()
    try:
        payload = run(task_path(args.task_dir), args.timeout)
    except (OSError, RuntimeError, ValueError, subprocess.TimeoutExpired) as exc:
        print(json.dumps({"passed": False, "error": str(exc)}, ensure_ascii=False))
        return 2
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0 if payload["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
