"""Small HTTP client with retries, exponential backoff and secret-safe errors.

Retries: network errors, timeouts, HTTP 429 and 5xx (honouring Retry-After).
No retry: other 4xx (bad key, bad route) - those fail fast with a clear message.
`opener` and `sleep` are injectable so the retry logic is unit-tested offline.
"""
from __future__ import annotations

import json
import random
import socket
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Callable

from .settings import redact

RETRY_STATUS = {429, 500, 502, 503, 504}
USER_AGENT = "energy-market-intelligence/1.0 (+portfolio project)"


class FetchError(RuntimeError):
    """Raised with an already-redacted message."""

    def __init__(self, message: str, status: int | None = None, attempts: int = 0):
        super().__init__(redact(message))
        self.status = status
        self.attempts = attempts


def build_url(base: str, params: list[tuple[str, str]] | None = None) -> str:
    if not params:
        return base
    # keep [] unescaped so EIA-style keys (data[0], facets[series][]) stay readable
    return base + ("&" if "?" in base else "?") + urllib.parse.urlencode(params, safe="[]")


class HttpClient:
    def __init__(self, timeout_s: float = 30, max_attempts: int = 4, backoff_s: float = 1.0,
                 opener: Callable | None = None, sleep: Callable[[float], None] = time.sleep):
        self.timeout_s = timeout_s
        self.max_attempts = max(1, max_attempts)
        self.backoff_s = backoff_s
        self.opener = opener or urllib.request.urlopen
        self.sleep = sleep
        self.log: list[dict] = []  # redacted attempt log

    def get_bytes(self, url: str, headers: dict | None = None, data: bytes | None = None) -> bytes:
        req = urllib.request.Request(url, data=data, headers={"User-Agent": USER_AGENT, **(headers or {})},
                                     method="POST" if data is not None else "GET")
        last_err: str = ""
        status: int | None = None
        for attempt in range(1, self.max_attempts + 1):
            t0 = time.time()
            try:
                with self.opener(req, timeout=self.timeout_s) as r:
                    body = r.read()
                self.log.append({"url": redact(url), "attempt": attempt, "ok": True,
                                 "ms": round((time.time() - t0) * 1000)})
                return body
            except urllib.error.HTTPError as e:
                status = e.code
                detail = ""
                try:
                    detail = e.read()[:300].decode("utf-8", "replace")
                except Exception:
                    pass
                last_err = f"HTTP {e.code}: {detail}".strip()
                retry_after = _retry_after(e)
                retryable = e.code in RETRY_STATUS
            except (urllib.error.URLError, socket.timeout, TimeoutError, ConnectionError, OSError) as e:
                status, retry_after, retryable = None, None, True
                last_err = f"{type(e).__name__}: {getattr(e, 'reason', e)}"
            self.log.append({"url": redact(url), "attempt": attempt, "ok": False, "error": redact(last_err)})
            if not retryable or attempt == self.max_attempts:
                break
            wait = retry_after if retry_after is not None else self.backoff_s * 2 ** (attempt - 1)
            self.sleep(min(wait, 60) + random.uniform(0, 0.25 * self.backoff_s))
        raise FetchError(f"{req.get_method()} {url} failed after {attempt} attempt(s): {last_err}", status, attempt)

    def get_json(self, url: str, headers: dict | None = None) -> dict:
        body = self.get_bytes(url, headers)
        try:
            return json.loads(body)
        except json.JSONDecodeError as e:
            raise FetchError(f"GET {url} returned non-JSON body: {e}")


    def post_json(self, url: str, payload: dict, headers: dict | None = None) -> dict:
        body = self.get_bytes(url, {"Content-Type": "application/json", **(headers or {})},
                              data=json.dumps(payload).encode())
        try:
            return json.loads(body)
        except json.JSONDecodeError as e:
            raise FetchError(f"POST {url} returned non-JSON body: {e}")


def _retry_after(e: urllib.error.HTTPError) -> float | None:
    try:
        v = e.headers.get("Retry-After") if e.headers else None
        return float(v) if v is not None else None
    except (TypeError, ValueError):
        return None
