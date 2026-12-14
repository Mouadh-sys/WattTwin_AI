"""Strict mini JSONPath: $.a.b[0].c only. No filters, wildcards or recursion."""

from __future__ import annotations

import re
from typing import Any

PATH_RE = re.compile(r"\$(?:\.[A-Za-z_][A-Za-z0-9_]{0,40}|\[\d{1,3}\]){1,10}")
_TOKEN = re.compile(r"\.([A-Za-z_][A-Za-z0-9_]*)|\[(\d+)\]")


def resolve(data: Any, path: str) -> Any:
    if not PATH_RE.fullmatch(path):
        raise KeyError("bad path")
    cur = data
    for m in _TOKEN.finditer(path):
        key, idx = m.group(1), m.group(2)
        if key is not None:
            if not isinstance(cur, dict) or key not in cur:
                raise KeyError(path)
            cur = cur[key]
        else:
            i = int(idx)
            if not isinstance(cur, list) or i >= len(cur):
                raise KeyError(path)
            cur = cur[i]
    return cur
