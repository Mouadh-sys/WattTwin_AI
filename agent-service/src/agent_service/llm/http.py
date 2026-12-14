"""Minimal JSON-over-HTTP helper (stdlib) so the core has zero third-party dependencies."""

from __future__ import annotations

import json
import re
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from typing import Any

PostFn = Callable[[str, dict[str, str], dict[str, Any], int], dict[str, Any]]

MAX_RETRIES = 4          # retries on rate limit (429) / temporary overload (503)
MAX_WAIT_S = 20.0        # never wait longer than this between two attempts


class LLMTransportError(Exception):
    pass


def _retry_delay(e: urllib.error.HTTPError, detail: str, attempt: int) -> float:
    """Seconds to wait before retrying: Retry-After header, else 'try again in 1.9s' in the body, else backoff."""
    try:
        return min(float(e.headers.get("retry-after", "")), MAX_WAIT_S)
    except (TypeError, ValueError):
        pass
    m = re.search(r"try again in ([0-9.]+)\s*(ms|s)", detail)
    if m:
        secs = float(m.group(1)) / (1000 if m.group(2) == "ms" else 1)
        return min(secs + 0.5, MAX_WAIT_S)
    return min(2.0 * (attempt + 1), MAX_WAIT_S)


def post_json(url: str, headers: dict[str, str], body: dict[str, Any], timeout: int) -> dict[str, Any]:
    data = json.dumps(body).encode()
    hdrs = {"content-type": "application/json", "user-agent": "watttwin-agent/0.1", **headers}
    for attempt in range(MAX_RETRIES + 1):
        req = urllib.request.Request(url, data=data, headers=hdrs, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return json.loads(r.read())
        except urllib.error.HTTPError as e:
            try:  # short provider message helps diagnose 400/401/404/429 (never contains our key)
                detail = e.read(600).decode("utf-8", "replace").replace("\n", " ")
            except Exception:  # noqa: BLE001
                detail = ""
            if e.code in (429, 503) and attempt < MAX_RETRIES:
                time.sleep(_retry_delay(e, detail, attempt))
                continue
            raise LLMTransportError(f"HTTP {e.code} {detail[:300]}".strip()) from e
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as e:
            raise LLMTransportError(type(e).__name__) from e
    raise LLMTransportError("retries exhausted")  # pragma: no cover