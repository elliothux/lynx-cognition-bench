import argparse
import os
import secrets
import subprocess
import time
from pathlib import Path

from common import PHASE
from env.setup_eval_task import pg

MODULES = "sale_management,stock,purchase,purchase_stock,stock_dropshipping,mrp,delivery,account,contacts"
BASE = "bench_empty_base"
ODOO_SCRIPT = """
admin = env.ref("base.user_admin")
admin.write({"tz": "UTC"})
company = env.ref("base.main_company")
company.partner_id.country_id = env.ref("base.us")
company.currency_id = env.ref("base.USD")
if company.chart_template != "generic_coa":
    env["account.chart.template"].try_loading("generic_coa", company)
env["ir.config_parameter"].sudo().set_param("ir_attachment.location", "db")
key = env["res.users.apikeys"].with_user(admin)._generate("rpc", "phase2 evaluation", None)
env.cr.commit()
print("PHASE2_ODOO_KEY=" + key)
"""


def private_write(path, body):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        handle.write(body)


def run(compose, args, env, *, log, timeout, script=None):
    result = subprocess.run(
        compose + args, env=env, input=script, text=True, capture_output=True,
        timeout=timeout, check=False,
    )
    log.write_text("\n".join(
        row for row in (result.stdout + result.stderr).splitlines() if not row.startswith("PHASE2_ODOO_KEY=")
    ) + "\n", encoding="utf-8")
    if result.returncode:
        raise RuntimeError(f"Compose operation exited {result.returncode}; see {log}")
    return result.stdout


def main():
    parser = argparse.ArgumentParser(description="Prepare a new PostgreSQL 18 / Odoo 19 evaluation base")
    parser.add_argument("--project", default="lynx-bench-eval")
    parser.add_argument("--compose-override", type=Path)
    parser.add_argument("--env-file", type=Path, default=PHASE / "work/eval-db.env")
    parser.add_argument("--pgdata", type=Path, default=PHASE / "work/eval-pgdata")
    parser.add_argument("--key-file", type=Path, default=PHASE / "work/odoo_api_key")
    args = parser.parse_args()
    log_dir = PHASE / "work/bootstrap"
    log_dir.mkdir(parents=True, exist_ok=True)
    env_file = args.env_file.resolve()
    key_file = args.key_file.resolve()
    pgdata = args.pgdata.resolve()
    if not pgdata.is_relative_to(PHASE) or not env_file.is_relative_to(PHASE):
        raise ValueError("Evaluation state must stay in phase2")
    if not env_file.exists():
        password = secrets.token_urlsafe(40)
        private_write(env_file, f"POSTGRES_PASSWORD={password}\nPASSWORD={password}\n")
    env = os.environ | {"LYNX_PHASE2_ODOO_ENV": str(env_file), "LYNX_PHASE2_PGDATA": str(pgdata)}
    compose = ["docker", "compose", "-p", args.project, "-f", str(PHASE / "eval/compose.eval-pool.yaml")]
    if args.compose_override:
        compose += ["-f", str(args.compose_override.resolve(strict=True))]
    run(compose, ["--profile", "bootstrap", "up", "-d", "db"], env, log=log_dir / "postgres.log", timeout=180)
    container = f"{args.project}-db-1"
    for _ in range(30):
        ping = subprocess.run(["docker", "exec", container, "pg_isready", "-U", "odoo", "-d", "postgres"],
                              capture_output=True, timeout=4, check=False)
        if ping.returncode == 0:
            break
        time.sleep(1)
    else:
        raise RuntimeError("PostgreSQL did not become ready")
    state = pg(container, f"SELECT datistemplate AND NOT datallowconn FROM pg_database WHERE datname = '{BASE}'")
    if state == "t" and key_file.exists():
        print(f"Existing base {BASE} is ready")
        return
    if state:
        raise ValueError("An existing base or missing key requires explicit operator recovery")
    if key_file.exists():
        raise ValueError("Choose a new key file for a new Odoo base")
    run(
        compose, ["run", "--rm", "-T", "worker0", "odoo", "server", "-d", BASE, "-i", MODULES,
                  "--without-demo=True", "--stop-after-init", "--no-http", "--max-cron-threads=0"],
        env, log=log_dir / "odoo-init.log", timeout=900,
    )
    output = run(compose, ["run", "--rm", "-T", "worker0", "odoo", "shell", "-d", BASE, "--no-http"],
                 env, log=log_dir / "odoo-config.log", timeout=180, script=ODOO_SCRIPT)
    key, = [row.partition("=")[2].strip() for row in output.splitlines() if row.startswith("PHASE2_ODOO_KEY=")]
    if not key:
        raise RuntimeError("Odoo did not produce an API key")
    private_write(key_file, key + "\n")
    pg(container, f"ALTER DATABASE {BASE} WITH IS_TEMPLATE true ALLOW_CONNECTIONS false")
    print(f"Created {BASE} and saved the local Odoo API credential")


if __name__ == "__main__":
    main()
