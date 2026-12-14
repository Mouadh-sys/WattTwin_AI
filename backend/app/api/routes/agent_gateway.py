"""/api/v1/agent-gateway: the only door of the agent microservice into the backend.

Authenticated by a service token. Errors carry a closed-vocabulary `code` in the JSON body
(`{"code": ...}`), which `HttpPlatform` turns into `PlatformPolicyError`.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.core.auth import Principal, service_principal
from app.db.session import get_db
from app.services import agent_gateway as gw
from app.services import pipeline as pl

router = APIRouter(prefix="/agent-gateway", tags=["agent-gateway"])
SVC = Depends(service_principal)
EXP = r"^exp_[a-z0-9_]{1,40}$"
CAND = r"^cand_[0-9]{3}$"


class _Body(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Telemetry(_Body):
    signal_ids: list[str] = Field(min_length=1, max_length=4)
    window_s: int = Field(ge=10, le=600)


class Extra(_Body):
    duration_s: int = Field(ge=10, le=120)
    signal_ids: list[str] = Field(min_length=1, max_length=4)


class Optimize(_Body):
    objective: str = Field(pattern="^(min_energy_per_unit|min_total_energy)$")
    max_candidates: int = Field(ge=2, le=8)


class AgentRec(_Body):
    candidate_id: str = Field(pattern=CAND)
    run_id: str
    recommendation_id: str
    narrative: str = Field(max_length=1500)
    claims: list[dict[str, Any]] = []
    assumptions: list[str] = []
    limitations: list[str] = []


def _guard(fn: Any, *a: Any) -> Any:
    try:
        return fn(*a)
    except pl.NotFound as exc:
        return JSONResponse({"code": "NOT_FOUND", "detail": str(exc)}, status_code=404)
    except pl.Conflict as exc:
        return JSONResponse({"code": exc.code, "detail": exc.detail}, status_code=409)


def _signer(request: Request) -> Any:
    return request.app.state.signer


@router.get("/experiments/{exp_id}/status")
def status(exp_id: str, db: Session = Depends(get_db), _: Principal = SVC) -> Any:
    return _guard(gw.status, db, exp_id)


@router.post("/experiments/{exp_id}/telemetry-summary")
def telemetry(exp_id: str, body: Telemetry, db: Session = Depends(get_db), _: Principal = SVC) -> Any:
    if not set(body.signal_ids) <= set(gw.SIGNALS):
        return JSONResponse({"code": "UNKNOWN_SIGNAL"}, status_code=422)
    return _guard(gw.telemetry_summary, db, exp_id, body.signal_ids, body.window_s)


@router.get("/experiments/{exp_id}/trust")
def trust(exp_id: str, db: Session = Depends(get_db), _: Principal = SVC) -> Any:
    return _guard(gw.trust_report, db, exp_id)


@router.get("/experiments/{exp_id}/twin-residuals")
def twin_residuals(exp_id: str, db: Session = Depends(get_db), _: Principal = SVC) -> Any:
    return _guard(gw.twin_residuals, db, exp_id)


@router.post("/experiments/{exp_id}/extra-collection")
def extra(exp_id: str, body: Extra, db: Session = Depends(get_db), _: Principal = SVC) -> Any:
    return _guard(gw.extra_collection, db, exp_id, body.duration_s, body.signal_ids)


@router.post("/experiments/{exp_id}/optimize")
def optimize(exp_id: str, body: Optimize, request: Request, db: Session = Depends(get_db), _: Principal = SVC) -> Any:
    return _guard(gw.run_optimizer, db, exp_id, body.objective, body.max_candidates, _signer(request))


@router.get("/experiments/{exp_id}/candidates")
def candidates(exp_id: str, db: Session = Depends(get_db), _: Principal = SVC) -> Any:
    return _guard(gw.candidate_results, db, exp_id)


@router.post("/experiments/{exp_id}/candidates/{cid}/evaluate")
def evaluate(exp_id: str, cid: str, request: Request, db: Session = Depends(get_db), _: Principal = SVC) -> Any:
    return _guard(gw.evaluate, db, exp_id, cid, _signer(request))


@router.get("/experiments/{exp_id}/candidates/{cid}/comparison")
def comparison(exp_id: str, cid: str, db: Session = Depends(get_db), _: Principal = SVC) -> Any:
    return _guard(gw.comparison, db, exp_id, cid)


@router.post("/experiments/{exp_id}/agent-recommendation", status_code=201)
def agent_recommendation(
    exp_id: str, body: AgentRec, request: Request, db: Session = Depends(get_db), _: Principal = SVC
) -> Any:
    def go() -> dict[str, Any]:
        rec = pl.publish_agent_recommendation(db, pl.get_exp(db, exp_id), body.model_dump(), _signer(request))
        return {"recommendation_id": rec["id"], "status": rec["status"]}

    return _guard(go)
