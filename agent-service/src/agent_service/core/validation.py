"""Tiny strict schema validator (JSON-Schema subset) used for tool arguments and outputs.

Rules: unknown keys are rejected, bool is never an int, strings/arrays are length-bounded.
Schemas are plain dicts so they can be sent verbatim to an LLM / MCP client as inputSchema.
"""

from __future__ import annotations

import re
from typing import Any

from ..core.errors import SchemaError


def validate(schema: dict[str, Any], value: Any, path: str = "$") -> None:
    problems: list[str] = []
    _check(schema, value, path, problems)
    if problems:
        raise SchemaError(problems[:10])


def _check(s: dict[str, Any], v: Any, path: str, out: list[str]) -> None:
    t = s.get("type")
    if "const" in s and v != s["const"]:
        out.append(f"{path}: must equal {s['const']!r}")
        return
    if "enum" in s and v not in s["enum"]:
        out.append(f"{path}: not in allowed values")
        return
    if t == "object":
        if not isinstance(v, dict):
            out.append(f"{path}: expected object")
            return
        props = s.get("properties", {})
        for req in s.get("required", []):
            if req not in v:
                out.append(f"{path}.{req}: required")
        if not s.get("additionalProperties", False):
            for k in v:
                if k not in props:
                    out.append(f"{path}.{k}: unexpected property")
        for k, sub in props.items():
            if k in v:
                _check(sub, v[k], f"{path}.{k}", out)
    elif t == "array":
        if not isinstance(v, list):
            out.append(f"{path}: expected array")
            return
        if len(v) > s.get("maxItems", 50):
            out.append(f"{path}: too many items")
            return
        if len(v) < s.get("minItems", 0):
            out.append(f"{path}: too few items")
        if s.get("uniqueItems") and len({repr(x) for x in v}) != len(v):
            out.append(f"{path}: items must be unique")
        for i, item in enumerate(v):
            _check(s.get("items", {}), item, f"{path}[{i}]", out)
    elif t == "string":
        if not isinstance(v, str):
            out.append(f"{path}: expected string")
            return
        if len(v) > s.get("maxLength", 500):
            out.append(f"{path}: too long")
        if len(v) < s.get("minLength", 0):
            out.append(f"{path}: too short")
        if "pattern" in s and not re.fullmatch(s["pattern"], v):
            out.append(f"{path}: bad format")
    elif t == "integer":
        if isinstance(v, bool) or not isinstance(v, int):
            out.append(f"{path}: expected integer")
            return
        _range(s, v, path, out)
    elif t == "number":
        if isinstance(v, bool) or not isinstance(v, (int, float)) or v != v or abs(v) == float("inf"):
            out.append(f"{path}: expected finite number")
            return
        _range(s, v, path, out)
    elif t == "boolean":
        if not isinstance(v, bool):
            out.append(f"{path}: expected boolean")


def _range(s: dict[str, Any], v: float, path: str, out: list[str]) -> None:
    if "minimum" in s and v < s["minimum"]:
        out.append(f"{path}: below minimum")
    if "maximum" in s and v > s["maximum"]:
        out.append(f"{path}: above maximum")
