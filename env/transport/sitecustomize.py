"""Reuse HTTP connections only inside the ERP benchmark subprocesses."""

import atexit
import os


if os.environ.get("LYNX_PHASE2_POOLED_JSON2") == "1":
    import httpx
    import odoolib.json2

    client = httpx.Client()
    atexit.register(client.close)
    odoolib.json2.httpx = client
