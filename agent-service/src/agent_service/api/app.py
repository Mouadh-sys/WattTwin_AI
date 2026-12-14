"""FastAPI surface of the agent microservice. Thin: all rules live in AgentService/ToolGateway.

Exercised by tests/test_api.py and by the end-to-end tests in /tests (real backend over HTTP).
"""

from __future__ import annotations

import logging
from typing import Literal

from fastapi import Depends, FastAPI, Header, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from .. import __version__
from ..application.service import AgentService
from ..core.config import Settings
from ..core.errors import (
    AgentServiceError,
    AuthError,
    ConflictError,
    ForbiddenError,
    NotFoundError,
    PolicyError,
    SchemaError,
)
from ..governance.auth import ApiKeyAuthenticator, Principal, RateLimiter, generate_key
from ..governance.tools import CATALOG
from ..upstream.synthetic import SCENARIOS

log = logging.getLogger("agent_service.api")
STATUS = {AuthError: 401, ForbiddenError: 403, NotFoundError: 404, ConflictError: 409, PolicyError: 422, SchemaError: 422}


class RunCreate(BaseModel):
    experiment_id: str = Field(pattern=r"^exp_[a-z0-9_]{1,40}$")
    task: Literal["optimize", "investigate"] = "optimize"
    llm: str = Field("mock", pattern=r"^(mock|configured|mock_adversarial:[a-z_]{1,32})$")
    operator_note: str | None = Field(None, max_length=300)


class DecisionBody(BaseModel):
    decision: Literal["APPROVED", "REJECTED"]
    rationale: str = Field(min_length=10, max_length=500)


def _authenticator(settings: Settings) -> ApiKeyAuthenticator:
    if settings.api_keys_json:
        return ApiKeyAuthenticator.from_json(settings.api_keys_json)
    if settings.env == "production":
        raise RuntimeError("WATTTWIN_AGENT_API_KEYS_JSON is required in production (fail closed)")
    entries, shown = [], []
    for pid, roles in (("dev-engineer", ["engineer"]), ("dev-approver", ["approver"]), ("dev-auditor", ["auditor"])):
        token, h = generate_key()
        entries.append({"id": pid, "type": "human", "roles": roles, "key_sha256": h})
        shown.append(f"  {pid:13} {token}")
    print("DEV API KEYS (ephemeral, printed once):\n" + "\n".join(shown), flush=True)
    return ApiKeyAuthenticator(entries)


def create_app(settings: Settings | None = None, service: AgentService | None = None,
               authenticator: ApiKeyAuthenticator | None = None) -> FastAPI:
    settings = settings or Settings.from_env()
    svc = service or AgentService(settings)
    auth = authenticator or _authenticator(settings)
    limiter = RateLimiter(settings.rate_limit_per_min)
    app = FastAPI(title="WattTwin Agent Service", version=__version__,
                  description="LLM agent + governed MCP tool gateway. Simulation only; never writes to a PLC.")
    if settings.cors_origins:
        app.add_middleware(CORSMiddleware, allow_origins=list(settings.cors_origins), allow_methods=["GET", "POST"],
                           allow_headers=["authorization", "content-type"])

    @app.middleware("http")
    async def guards(request: Request, call_next):  # body cap + security headers
        if int(request.headers.get("content-length") or 0) > settings.max_body_bytes:
            return JSONResponse({"code": "BODY_TOO_LARGE"}, status_code=413)
        resp = await call_next(request)
        resp.headers.update({"X-Content-Type-Options": "nosniff", "Cache-Control": "no-store", "X-Frame-Options": "DENY"})
        return resp

    @app.exception_handler(AgentServiceError)
    async def handle(_: Request, e: AgentServiceError) -> JSONResponse:
        status = next((s for t, s in STATUS.items() if isinstance(e, t)), 500)
        return JSONResponse({"code": e.code, "message": str(e) if status < 500 else "internal error"}, status_code=status)

    def principal(authorization: str | None = Header(default=None)) -> Principal:
        token = authorization[7:] if authorization and authorization.lower().startswith("bearer ") else None
        p = auth.authenticate(token)
        if not limiter.allow(p.id):
            raise PolicyError("rate limit exceeded", code="RATE_LIMITED")
        return p

    @app.exception_handler(PolicyError)
    async def handle_policy(_: Request, e: PolicyError) -> JSONResponse:
        return JSONResponse({"code": e.code, "message": str(e)}, status_code=429 if e.code == "RATE_LIMITED" else 422)

    P = Depends(principal)
    pre = "/api/v1/agent"

    @app.get("/api/v1/health")
    def health() -> dict[str, str]:
        return {"status": "ok", "service": "watttwin-agent", "version": __version__, "environment": settings.env,
                "platform": settings.platform_mode}

    @app.get(pre + "/tools")
    def tools(_: Principal = P) -> list[dict]:
        return [{"name": t.name, "description": t.description, "access": t.access, "max_calls": t.max_calls,
                 "requires_open_gate": t.requires_open_gate, "input_schema": t.public_schema()} for t in CATALOG.values()]

    @app.get(pre + "/scenarios")
    def scenarios(_: Principal = P) -> dict[str, str]:
        return SCENARIOS

    @app.post(pre + "/synthetic/reset", status_code=204, response_model=None)
    def reset(who: Principal = P) -> None:
        svc.reset_synthetic(who)

    @app.post(pre + "/runs", status_code=202)
    def create_run(body: RunCreate, who: Principal = P) -> dict:
        run = svc.create_run(who, body.experiment_id, body.task, body.llm, body.operator_note)
        svc.start_async(run["run_id"])
        return run

    @app.get(pre + "/runs")
    def list_runs(who: Principal = P) -> list[dict]:
        return svc.list_runs(who)

    @app.get(pre + "/runs/{run_id}")
    def get_run(run_id: str, who: Principal = P) -> dict:
        return svc.get_run(who, run_id)

    @app.get(pre + "/runs/{run_id}/tool-calls")
    def tool_calls(run_id: str, who: Principal = P) -> list[dict]:
        return svc.get_tool_calls(who, run_id)

    @app.get(pre + "/recommendations")
    def recs(status: str | None = None, who: Principal = P) -> list[dict]:
        return svc.list_recommendations(who, status)

    @app.get(pre + "/recommendations/{rid}")
    def rec(rid: str, who: Principal = P) -> dict:
        return svc.get_recommendation(who, rid)

    @app.post(pre + "/recommendations/{rid}/decision")
    def decide(rid: str, body: DecisionBody, who: Principal = P) -> dict:
        return svc.decide(who, rid, body.decision, body.rationale)

    @app.get(pre + "/audit")
    def audit(run_id: str | None = None, limit: int = 200, who: Principal = P) -> list[dict]:
        return svc.audit(who, run_id, limit)

    @app.get(pre + "/audit/verify")
    def verify(who: Principal = P) -> dict:
        return svc.verify_audit(who)

    return app