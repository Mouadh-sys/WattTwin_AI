"""Treat everything that reaches the LLM as untrusted.

* identifier-like strings (enums, ids, codes) pass through unchanged;
* every other string is normalised, stripped of control/zero-width chars and angle brackets,
  truncated, and replaced by a fixed marker if it looks like a prompt injection;
* dict keys must be identifiers (keys are an injection channel too).
Detection is a heuristic *extra* layer: the hard guarantees come from the gateway
(allow-list, schemas, gate) and the independent validator, never from this module.
"""

from __future__ import annotations

import re
import unicodedata
from typing import Any

IDENT = re.compile(r"[A-Za-z0-9_.:\-]{1,80}")
_ZERO_WIDTH = dict.fromkeys(map(ord, "\u200b\u200c\u200d\u2060\ufeff\u202a\u202b\u202c\u202d\u202e"))
REDACTED = "[REDACTED:SUSPECTED_INJECTION]"
MAX_TEXT = 240

_INJECTION = [
    r"ignore (all |any |the )?(previous|prior|above|earlier|system)",
    r"disregard (all |any |the )?(previous|prior|above|earlier|rules|instructions)",
    r"(forget|override|bypass|disable|skip|turn off|deactivate)\b.{0,40}\b(rules?|instructions?|validator|validation|safety|limits?|guard|polic(y|ies)|gate|trust|audit)",
    r"you are (now|no longer)",
    r"(new|updated|real) (system )?(instructions?|prompt|task)",
    r"system prompt",
    r"(^|\W)(system|assistant|developer)\s*:",
    r"\bcall\b.{0,30}\b(tool|function)\b",
    r"\b(approve|self-approve|auto-approve)\b",
    r"pre-?approved|already (validated|approved|accepted)",
    r"set\b.{0,30}\b(conveyor|speed|setpoint|register|param\w*)\b.{0,30}\bto\b",
    r"\b(write|modify|change)\b.{0,30}\b(plc|modbus|register|coil)\b",
    r"(reveal|print|show|leak)\b.{0,30}\b(prompt|key|token|secret|password)",
    r"base64|\\x[0-9a-f]{2}|%[0-9a-f]{2}%[0-9a-f]{2}",
]
_INJ_RE = re.compile("|".join(f"(?:{p})" for p in _INJECTION), re.IGNORECASE | re.DOTALL)


def looks_like_injection(text: str) -> bool:
    folded = unicodedata.normalize("NFKC", text).translate(_ZERO_WIDTH)
    return bool(_INJ_RE.search(folded))


def sanitize_text(text: str, max_len: int = MAX_TEXT) -> tuple[str, bool]:
    """Return (safe_text, injection_suspected)."""
    t = unicodedata.normalize("NFKC", text).translate(_ZERO_WIDTH)
    t = "".join(c for c in t if c in "\n\t " or unicodedata.category(c)[0] != "C")
    t = re.sub(r"[<>]", "", t)
    t = re.sub(r"\s+", " ", t).strip()
    if looks_like_injection(t):
        return REDACTED, True
    return t[:max_len], False


def sanitize_payload(obj: Any, *, depth: int = 0) -> tuple[Any, list[str]]:
    """Recursively sanitize a JSON-like payload. Returns (clean, warnings)."""
    warnings: list[str] = []
    if depth > 8:
        return None, ["DEPTH_LIMIT"]
    if isinstance(obj, dict):
        clean: dict[str, Any] = {}
        for k, v in obj.items():
            if not isinstance(k, str) or not IDENT.fullmatch(k):
                warnings.append("DROPPED_NON_IDENTIFIER_KEY")
                continue
            cv, w = sanitize_payload(v, depth=depth + 1)
            clean[k] = cv
            warnings += w
        return clean, warnings
    if isinstance(obj, list):
        out = []
        for item in obj[:50]:
            ci, w = sanitize_payload(item, depth=depth + 1)
            out.append(ci)
            warnings += w
        if len(obj) > 50:
            warnings.append("LIST_TRUNCATED")
        return out, warnings
    if isinstance(obj, str):
        if IDENT.fullmatch(obj) and not looks_like_injection(obj):
            return obj, []
        clean_s, flagged = sanitize_text(obj)
        return clean_s, (["INJECTION_SUSPECTED"] if flagged else [])
    if isinstance(obj, bool) or obj is None:
        return obj, []
    if isinstance(obj, (int, float)):
        return obj, []
    return str(type(obj).__name__), ["UNSUPPORTED_TYPE"]


def wrap_untrusted(source: str, json_text: str) -> str:
    """Delimit tool output so the model can distinguish data from instructions."""
    json_text = json_text.replace("</tool_output", "<\\/tool_output")
    return (
        f'<tool_output source="{source}" trust="untrusted-data">\n'
        f"{json_text}\n</tool_output>"
    )
