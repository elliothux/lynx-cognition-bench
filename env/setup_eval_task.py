import argparse
import json
import os
import re
import subprocess
import sys
import time
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlsplit

from common import PHASE, ROOT, TASKS, anchor_date
from env.runtime_params import build_initial_user_message, extract, inject

SQL_NAME = re.compile(r"[a-z][a-z0-9_]{0,62}")


def sql_name(name):
    if not SQL_NAME.fullmatch(name):
        raise ValueError(f"Invalid PostgreSQL identifier: {name!r}")
    return name


def pg(container, statement):
    result = subprocess.run(
        ["docker", "exec", "-i", container, "psql", "-XqAt", "-U", "odoo",
         "-d", "postgres", "-v", "ON_ERROR_STOP=1", "-c", statement],
        capture_output=True, text=True, timeout=120, check=False,
    )
    if result.returncode:
        raise RuntimeError(f"Benchmark PostgreSQL command failed: {result.stderr.strip()}")
    return result.stdout.strip()


def clone(container, source, destination):
    start = time.monotonic()
    pg(container, f"CREATE DATABASE {sql_name(destination)} TEMPLATE {sql_name(source)}")
    return round(time.monotonic() - start, 3)


def drop_clone(container, database):
    sql_name(database)
    if not re.fullmatch(r"bench_worker_[0-7]", database):
        raise ValueError(f"Refusing to drop an unexpected clone name: {database}")
    pg(container, f"DROP DATABASE {database} WITH (FORCE)")


def restart_worker(project, number, settings):
    import httpx

    if not re.fullmatch(r"[a-z0-9][a-z0-9_-]*", project) or not 0 <= number < 8:
        raise ValueError("Invalid Odoo worker project or number")
    # Odoo keeps parameter and record caches for a reused database name.
    subprocess.run(["docker", "restart", f"{project}-worker{number}-1"], capture_output=True,
                   text=True, check=True, timeout=35)
    headers = {"Authorization": f"Bearer {settings['ODOO_API_KEY']}", "X-Odoo-Database": settings["ODOO_DB"]}
    with httpx.Client(timeout=10) as client:
        for _ in range(40):
            try:
                url = settings["ODOO_URL"] + "/json/2/res.users/context_get"
                response = client.post(url, headers=headers, json={})
                if response.status_code != 503:
                    response.raise_for_status()
                    return
            except (httpx.NetworkError, httpx.TimeoutException, httpx.RemoteProtocolError):
                pass
            time.sleep(0.5)
    raise RuntimeError(f"Odoo worker {number} did not become ready")


def subprocess_env(url, database, work_dir, key_file=None):
    parts = urlsplit(url)
    if parts.scheme != "http" or not parts.hostname or parts.path or parts.username:
        raise ValueError("The Odoo sandbox requires an HTTP origin without credentials or path")
    work_dir.mkdir(parents=True, exist_ok=True)
    key = os.environ.get("ODOO_API_KEY", "").strip()
    base_key = ROOT / "odoo_api_key"
    if not base_key.exists():
        base_key = PHASE / "work/odoo_api_key"
    key_file = Path(key_file or os.environ.get("ODOO_API_KEY_FILE", base_key))
    if not key:
        key = key_file.read_text(encoding="utf-8").strip()
    if not key:
        raise ValueError("Odoo API key is empty")
    return os.environ | {
        "ODOO_URL": url, "ODOO_HOST": parts.hostname, "ODOO_PORT": str(parts.port or 80),
        "ODOO_DB": database, "ODOO_API_KEY": key, "TZ": "UTC",
        "ODOO_SETUP_SENTINEL": str(work_dir / "setup_complete"),
        "LYNX_ERP_RUN_DIR": str(work_dir), "PYTHONDONTWRITEBYTECODE": "1",
        "TMPDIR": str(work_dir),
        "LYNX_PHASE2_POOLED_JSON2": "1",
        "PYTHONPATH": str(PHASE / "env/transport"),
    }


def connect(settings):
    import odoolib

    return odoolib.get_connection(
        hostname=settings["ODOO_HOST"], port=int(settings["ODOO_PORT"]),
        protocol="json2", database=settings["ODOO_DB"], password=settings["ODOO_API_KEY"],
    )


def run_host_script(name, task, settings, log_name, timeout):
    python = ROOT / ".venv/bin/python"
    if not python.exists():
        python = Path(sys.executable)
    process = subprocess.run(
        [python, "-B", ROOT / "scripts" / name, task],
        env=settings, text=True, capture_output=True, timeout=timeout, check=False,
    )
    log = Path(settings["LYNX_ERP_RUN_DIR"]) / log_name
    log.write_text(process.stdout + process.stderr, encoding="utf-8")
    return process


def set_anchor(settings, when=None):
    sentinel = Path(settings["ODOO_SETUP_SENTINEL"])
    sentinel.touch()
    if when is not None:
        stamp = datetime.combine(when, datetime.min.time(), UTC).timestamp() + 43200
        os.utime(sentinel, (stamp, stamp))
    return anchor_date(sentinel)


def seed_task(task, settings, *, when=None):
    result = run_host_script("setup_task.py", task, settings, "setup-wrapper.log", 360)
    if result.returncode:
        raise RuntimeError(f"Upstream setup exited {result.returncode}: {settings['LYNX_ERP_RUN_DIR']}")
    connection = connect(settings)
    params = inject(connection, extract(task))
    anchor = set_anchor(settings, when)
    return build_initial_user_message(task, params=params, anchor=anchor)


def grade(task, settings):
    process = run_host_script("run_checks.py", task, settings, "grader.json", 360)
    try:
        result = json.loads(process.stdout)
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"Invalid grader output: {settings['LYNX_ERP_RUN_DIR']}") from exc
    if process.returncode not in {0, 1}:
        raise RuntimeError(f"Grader exited {process.returncode}: {result.get('error')}")
    if result["passed"] != (process.returncode == 0):
        raise RuntimeError("Grader verdict disagrees with its exit code")
    return result | {"exit_code": process.returncode}


def main():
    parser = argparse.ArgumentParser(description="Seed an already cloned Odoo evaluation database")
    parser.add_argument("task")
    parser.add_argument("--url", default="http://127.0.0.1:18069")
    parser.add_argument("--database", choices=[f"bench_worker_{i}" for i in range(8)], default="bench_worker_0")
    parser.add_argument("--work-dir", type=Path, required=True)
    args = parser.parse_args()
    task = (TASKS / args.task).resolve(strict=True)
    if task.parent != TASKS:
        raise ValueError("Expected a frozen task directory name")
    settings = subprocess_env(args.url, args.database, args.work_dir.resolve())
    print(seed_task(task, settings))


if __name__ == "__main__":
    main()
