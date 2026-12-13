"""Seed the Odoo database selected by the host environment."""

import argparse
import os
from pathlib import Path
import subprocess
import sys
import tempfile

from host_odoo import PYTHON, RUNS, client_env, task_path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("task_dir")
    args = parser.parse_args()
    try:
        task = task_path(args.task_dir)
        setup = (task / "environment/setup_scenario.py").resolve(strict=True)
        scenario = (task / "environment/scenario_data.json").resolve(strict=True)
        env = client_env()
        RUNS.mkdir(mode=0o700, exist_ok=True)
        with tempfile.NamedTemporaryFile(
            prefix=f"{task.name}-setup-", suffix=".log", dir=RUNS, delete=False
        ) as log:
            env["SETUP_LOG_FILE"] = os.devnull
            env["SCENARIO_FILE"] = os.fspath(scenario)
            result = subprocess.run(
                [PYTHON, "-B", setup],
                env=env,
                cwd=task,
                stdout=log,
                stderr=subprocess.STDOUT,
                timeout=300,
                check=False,
            )
        contents = Path(log.name).read_text(encoding="utf-8")
        audit_errors = ("TOTAL ERROR(S)", "AUDIT ERROR:", "AUDIT FAILURES DETECTED")
        if result.returncode or any(marker in contents for marker in audit_errors):
            print(f"Setup failed, see {log.name}", file=sys.stderr)
            return 1
        print(f"setup_complete task={task.name} log={log.name}")
        return 0
    except (OSError, ValueError, subprocess.TimeoutExpired) as exc:
        print(f"Setup failed: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
