"""Shared host settings for the checked-in ERP-Bench clients."""

import os
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parent.parent
PYTHON = ROOT / ".venv/bin/python"
TASKS = ROOT / "tasks"
RUNS = Path(os.environ.get("LYNX_ERP_RUN_DIR", ROOT / "task-runs"))


def task_path(argument):
    candidate = Path(argument)
    if len(candidate.parts) == 1 and not candidate.exists():
        candidate = TASKS / candidate
    return candidate.resolve(strict=True)


def client_env():
    env = os.environ.copy()
    url = urlsplit(env.get("ODOO_URL", "http://127.0.0.1:8069"))
    if (
        url.scheme != "http"
        or not url.hostname
        or url.username is not None
        or url.path not in {"", "/"}
        or url.query
        or url.fragment
    ):
        raise ValueError("ODOO_URL must be an HTTP base URL with no path or credentials")
    env.setdefault("ODOO_HOST", url.hostname)
    env.setdefault("ODOO_PORT", str(url.port if url.port is not None else 80))
    env.setdefault("ODOO_DB", "bench")
    env.setdefault("TZ", "UTC")
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    key = env.get("ODOO_API_KEY", "").strip()
    if not key:
        key_file = Path(env.get("ODOO_API_KEY_FILE", str(ROOT / "odoo_api_key")))
        key = key_file.read_text(encoding="utf-8").strip()
    if not key:
        raise ValueError("Odoo API key is empty")
    env["ODOO_API_KEY"] = key
    return env
