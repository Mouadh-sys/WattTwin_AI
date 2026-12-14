"""API-key authentication, role-based permissions, rate limiting (stdlib)."""

from __future__ import annotations

import hashlib
import hmac
import json
import secrets
import threading
import time
from dataclasses import dataclass

from ..core.errors import AuthError, ForbiddenError

PERMISSIONS: dict[str, frozenset[str]] = {
    "engineer": frozenset({"runs:create", "runs:read", "recs:read", "synthetic:reset"}),
    "approver": frozenset({"runs:read", "recs:read", "recs:decide"}),
    "auditor": frozenset({"runs:read", "recs:read", "audit:read"}),
    "service": frozenset({"runs:create", "runs:read", "recs:read"}),
    "agent": frozenset(),  # the agent has tool access only via the gateway; no REST permission at all
}


@dataclass(frozen=True)
class Principal:
    id: str
    type: str  # human | service
    roles: frozenset[str]

    def can(self, perm: str) -> bool:
        if perm == "recs:decide" and self.type != "human":
            return False  # approval is a human act, never a service/agent act
        return any(perm in PERMISSIONS.get(r, frozenset()) for r in self.roles)


def authorize(p: Principal, perm: str) -> None:
    if not p.can(perm):
        raise ForbiddenError(f"missing permission {perm}", code="FORBIDDEN")


def hash_key(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def generate_key() -> tuple[str, str]:
    token = "wt_" + secrets.token_urlsafe(32)
    return token, hash_key(token)


class ApiKeyAuthenticator:
    def __init__(self, entries: list[dict[str, object]]) -> None:
        self._keys: list[tuple[str, Principal]] = []
        for e in entries:
            roles = frozenset(e["roles"])  # type: ignore[arg-type]
            ptype = str(e["type"])
            if ptype not in ("human", "service") or not roles <= set(PERMISSIONS):
                raise ValueError(f"invalid principal {e.get('id')}")
            if ptype == "service" and "approver" in roles:
                raise ValueError("service principals can never hold the approver role")
            h = str(e["key_sha256"])
            if len(h) != 64:
                raise ValueError("key_sha256 must be a sha256 hex digest")
            self._keys.append((h, Principal(str(e["id"]), ptype, roles)))

    @classmethod
    def from_json(cls, text: str) -> ApiKeyAuthenticator:
        return cls(json.loads(text))

    def authenticate(self, token: str | None) -> Principal:
        if not token:
            raise AuthError("missing credentials")
        h = hash_key(token)
        found: Principal | None = None
        for kh, pr in self._keys:  # constant-time compare, no early exit
            if hmac.compare_digest(kh, h):
                found = pr
        if found is None:
            raise AuthError("invalid credentials")
        return found

    def __len__(self) -> int:
        return len(self._keys)


class RateLimiter:
    def __init__(self, per_minute: int) -> None:
        self.cap, self.rate = float(per_minute), per_minute / 60.0
        self._b: dict[str, tuple[float, float]] = {}
        self._lock = threading.Lock()

    def allow(self, key: str) -> bool:
        now = time.monotonic()
        with self._lock:
            tokens, last = self._b.get(key, (self.cap, now))
            tokens = min(self.cap, tokens + (now - last) * self.rate)
            if tokens < 1:
                self._b[key] = (tokens, now)
                return False
            self._b[key] = (tokens - 1, now)
            return True
