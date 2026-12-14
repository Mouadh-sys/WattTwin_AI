"""Authentication and RBAC.

* Humans: `POST /auth/login` -> short-lived HS256 JWT, sent as `Authorization: Bearer`.
* Agent service: a separate static service token, accepted ONLY on /agent-gateway routes.
* Roles: engineer (create/run/optimise), approver (approve/reject), auditor (audit/read), admin
  (everything + attack injection). The agent has no role in this table: it can read and request
  bounded computation, never approve.
"""

from __future__ import annotations

import secrets
import time
from collections.abc import Callable
from dataclasses import dataclass

import jwt
from fastapi import Depends, Header, HTTPException, Request

ROLES = ("admin", "engineer", "approver", "auditor")
ALGO = "HS256"


@dataclass(frozen=True)
class Principal:
    name: str
    role: str


def parse_users(raw: str) -> dict[str, tuple[str, str]]:
    users: dict[str, tuple[str, str]] = {}
    for item in filter(None, (x.strip() for x in raw.split(","))):
        name, password, role = item.split(":", 2)
        if role not in ROLES:
            raise ValueError(f"unknown role {role!r}")
        users[name] = (password, role)
    return users


def check_login(users: dict[str, tuple[str, str]], name: str, password: str) -> Principal | None:
    password_ok, role = users.get(name, ("", ""))
    # compare even for unknown users to keep timing flat
    ok = secrets.compare_digest(password_ok.encode(), password.encode()) and name in users
    return Principal(name, role) if ok else None


def issue_token(secret: str, p: Principal, ttl_minutes: int) -> str:
    now = int(time.time())
    return jwt.encode({"sub": p.name, "role": p.role, "iat": now, "exp": now + ttl_minutes * 60}, secret, ALGO)


def _bearer(authorization: str | None) -> str:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(401, "missing bearer token")
    return authorization[7:].strip()


def current_principal(request: Request, authorization: str | None = Header(default=None)) -> Principal:
    token = _bearer(authorization)
    try:
        claims = jwt.decode(token, request.app.state.jwt_secret, algorithms=[ALGO])
    except jwt.PyJWTError:
        raise HTTPException(401, "invalid or expired token") from None
    if claims.get("role") not in ROLES:
        raise HTTPException(401, "invalid token claims")
    return Principal(claims["sub"], claims["role"])


def require(*roles: str) -> Callable[[Principal], Principal]:
    allowed = set(roles) | {"admin"}

    def dep(p: Principal = Depends(current_principal)) -> Principal:
        if p.role not in allowed:
            raise HTTPException(403, f"role '{p.role}' not allowed")
        return p

    return dep


def service_principal(request: Request, authorization: str | None = Header(default=None)) -> Principal:
    token = _bearer(authorization)
    if not secrets.compare_digest(token, request.app.state.agent_token):
        raise HTTPException(401, "invalid service token")
    return Principal("agent-service", "agent")
