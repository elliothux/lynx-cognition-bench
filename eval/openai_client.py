import os
import re
import time

import httpx

RETRIABLE = {408, 425, 429, 500, 502, 503, 504}


def response_error(response):
    try:
        payload = response.json()
    except ValueError:
        payload = None
    error = payload.get("error") if isinstance(payload, dict) else None
    code = (error.get("code") or error.get("type")) if isinstance(error, dict) else None
    suffix = f" ({code})" if isinstance(code, str) and re.fullmatch(r"[a-z][a-z0-9_]{1,63}", code) else ""
    return RuntimeError(f"Chat API returned HTTP {response.status_code}{suffix}")


class ChatClient:
    def __init__(self, base_url, model, key_env, *, timeout=1200, retries=5):
        self.endpoint = base_url.rstrip("/") + "/chat/completions"
        self.model = model
        self.retries = retries
        credential = os.environ.get(key_env)
        if not credential:
            raise ValueError(f"Missing API key environment variable {key_env}")
        self.http = httpx.Client(headers={"Authorization": f"Bearer {credential}"}, timeout=timeout)

    def close(self):
        self.http.close()

    def request_with_meta(self, messages, **options):
        body = {"model": self.model, "messages": messages, **options}
        for attempt in range(self.retries + 1):
            try:
                response = self.http.post(self.endpoint, json=body)
                if response.is_success:
                    payload = response.json()
                    choice = payload["choices"][0]
                    meta = {
                        "finish_reason": choice.get("finish_reason"),
                        "stop_reason": choice.get("stop_reason"),
                        "usage": payload.get("usage"),
                    }
                    return choice["message"], meta
                if response.status_code not in RETRIABLE or attempt == self.retries:
                    raise response_error(response)
                retry_after = response.headers.get("Retry-After", "")
                delay = max(int(retry_after), 2 ** attempt) if retry_after.isascii() and retry_after.isdecimal() else 2 ** attempt
            except (httpx.TimeoutException, httpx.NetworkError, httpx.RemoteProtocolError):
                if attempt == self.retries:
                    raise
                delay = 2 ** attempt
            time.sleep(min(max(delay, 1), 60))
        raise RuntimeError("Chat API attempts exhausted")

    def request(self, messages, **options):
        message, _ = self.request_with_meta(messages, **options)
        return message
