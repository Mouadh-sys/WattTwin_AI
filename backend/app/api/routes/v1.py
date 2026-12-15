"""REST API for the dashboard. JSON is camelCase to match the React types."""

from __future__ import annotations

import csv
import io
import json
import urllib.error
import urllib.request
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import JSONResponse, PlainTextResponse, Response
from pydantic import BaseModel, Field
from pymodbus.client import ModbusTcpClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.auth import Principal, check_login, current_principal, issue_token, require
from app.core.config import get_settings
from app.db.models import AuditEvent, Experiment, SecurityEvent, TelemetrySample, TrustAssessment
from app.db.session import get_db
from app.domain.models import ExperimentConfig
from app.domain.validator_policy import public_policy
from app.services import dashboard as dash
from app.services import pipeline as pl
from app.services import security_eval as sec

router = APIRouter()
ENG = Depends(require("engineer"))
APPROVER = Depends(require("approver"))
ANY = Depends(current_principal)
AUD = Depends(require("auditor", "engineer", "approver"))
ADMIN = Depends(require("admin"))


def _get(db: Session, exp_id: str) -> Experiment:
    try:
        return pl.get_exp(db, exp_id)
    except pl.NotFound:
        raise HTTPException(404, f"experiment {exp_id} not found") from None


def _iso(d: Any) -> str | None:
    return d.isoformat() + ("Z" if d.tzinfo is None else "") if d else None


def _wrap(fn: Any, *a: Any) -> Any:
    try:
        return fn(*a)
    except pl.Conflict as exc:
        return JSONResponse({"code": exc.code, "detail": exc.detail}, status_code=409)
    except pl.NotFound as exc:
        return JSONResponse({"code": "NOT_FOUND", "detail": str(exc)}, status_code=404)


# ---- auth
class Login(BaseModel):
    username: str = Field(max_length=64)
    password: str = Field(max_length=128)


@router.post("/auth/login")
def login(body: Login, request: Request) -> dict[str, Any]:
    s = request.app.state
    p = check_login(s.users, body.username, body.password)
    if p is None:
        raise HTTPException(401, "invalid credentials")
    return {
        "accessToken": issue_token(s.jwt_secret, p, s.jwt_ttl),
        "tokenType": "bearer",
        "user": {"name": p.name, "role": p.role},
    }


@router.get("/auth/me")
def me(p: Principal = ANY) -> dict[str, str]:
    return {"name": p.name, "role": p.role}


# ---- experiments
@router.get("/experiments")
def list_experiments(db: Session = Depends(get_db), _: Principal = ANY) -> list[dict[str, Any]]:
    return [dash.view(e) for e in db.scalars(select(Experiment).order_by(Experiment.created_at.desc()))]


@router.post("/experiments", status_code=201)
def create(cfg: ExperimentConfig, db: Session = Depends(get_db), p: Principal = ENG) -> dict[str, Any]:
    return dash.view(pl.create_experiment(db, cfg, p.name))


@router.get("/experiments/{exp_id}")
def get_experiment(exp_id: str, db: Session = Depends(get_db), _: Principal = ANY) -> dict[str, Any]:
    return dash.view(_get(db, exp_id))


@router.post("/experiments/{exp_id}/revise", status_code=201)
def revise(exp_id: str, changes: dict[str, Any], db: Session = Depends(get_db), p: Principal = ENG) -> dict[str, Any]:
    """Experiments are immutable once configured: a change creates a new version."""
    old = _get(db, exp_id)
    cfg = ExperimentConfig.model_validate({**old.config, **changes})
    return dash.view(pl.create_experiment(db, cfg, p.name, parent=old))


@router.post("/experiments/{exp_id}/start")
def start(exp_id: str, request: Request, db: Session = Depends(get_db), p: Principal = ENG) -> Any:
    e = _get(db, exp_id)
    queued = _wrap(pl.queue_experiment, db, e, p.name)
    if isinstance(queued, JSONResponse):
        return queued
    request.app.state.experiment_worker.submit(e.id, p.name)
    return dash.view(queued)


@router.post("/experiments/{exp_id}/cancel")
@router.post("/experiments/{exp_id}/stop")
def cancel(exp_id: str, request: Request, db: Session = Depends(get_db), p: Principal = ENG) -> Any:
    e = _get(db, exp_id)
    if e.status == "CONFIGURED":
        r = _wrap(pl.cancel, db, e, p.name)
    else:
        if not request.app.state.experiment_worker.request_cancel(e.id):
            return JSONResponse({"code": "WORKER_NOT_ACTIVE", "detail": "no active worker for experiment"}, 409)
        r = _wrap(pl.request_cancel, db, e, p.name)
    return r if isinstance(r, JSONResponse) else dash.view(r)


@router.post("/experiments/{exp_id}/optimize")
def optimize(exp_id: str, request: Request, db: Session = Depends(get_db), p: Principal = ENG) -> Any:
    """Deterministic mode (no agent): same gates, same validator, same approval step."""
    r = _wrap(pl.optimize, db, _get(db, exp_id), p.name, request.app.state.signer)
    return r if isinstance(r, JSONResponse) else dash.view(r)


@router.get("/experiments/{exp_id}/manifest")
def manifest(exp_id: str, db: Session = Depends(get_db), _: Principal = ANY) -> dict[str, Any]:
    e = _get(db, exp_id)
    return {"manifest": (e.run_info or {}).get("manifest"), "verification": pl.verify_manifest(e)}


def _experiment_report(db: Session, e: Experiment) -> dict[str, Any]:
    return {
        "title": f"Experiment report: {e.name}",
        "experiment": dash.view(e),
        "candidates": dash.candidates_view(e),
        "trust": e.trust or {},
        "manifest": {
            "manifest": (e.run_info or {}).get("manifest"),
            "verification": pl.verify_manifest(e),
        },
        "recommendation": e.recommendation,
        "limitations": [
            "This report contains simulation results, not evidence from physical equipment.",
            "Candidate outcomes are recommendations only; approval remains a separate backend action.",
        ],
    }


@router.get("/experiments/{exp_id}/report")
def experiment_report(exp_id: str, db: Session = Depends(get_db), _: Principal = ANY) -> dict[str, Any]:
    return _experiment_report(db, _get(db, exp_id))


@router.get("/experiments/{exp_id}/export")
def export_experiment(
    exp_id: str,
    fmt: str = Query("json", alias="format", pattern="^(json|csv)$"),
    db: Session = Depends(get_db),
    _: Principal = ANY,
) -> Any:
    e = _get(db, exp_id)
    report = _experiment_report(db, e)
    filename = f"{e.id}-report"
    if fmt == "json":
        return JSONResponse(
            report,
            headers={"Content-Disposition": f'attachment; filename="{filename}.json"'},
        )

    fields = [
        "record_type",
        "experiment_id",
        "name",
        "status",
        "scenario",
        "objective",
        "config_hash",
        "started_at",
        "completed_at",
        "progress_pct",
        "total_energy_kwh",
        "baseline_energy_kwh",
        "energy_per_unit_kwh",
        "throughput_uph",
        "quality_rate_pct",
        "constraint_violations_count",
        "rejected_probe_violations",
        "candidate_id",
        "origin",
        "candidate_status",
        "predicted_energy_kwh",
        "predicted_savings_pct",
        "predicted_throughput_uph",
        "predicted_quality_pct",
        "validator_passed",
        "manifest_intact",
    ]
    experiment = report["experiment"]
    metrics = experiment["metrics"]
    config = experiment["config"]
    rows = [
        {
            "record_type": "experiment",
            "experiment_id": e.id,
            "name": e.name,
            "status": e.status,
            "scenario": config["scenario"],
            "objective": config["objective"],
            "config_hash": e.config_hash,
            "started_at": experiment["startedAt"],
            "completed_at": experiment["completedAt"],
            "progress_pct": experiment["progressPct"],
            "total_energy_kwh": metrics["totalEnergyKwh"],
            "baseline_energy_kwh": metrics["baselineEnergyKwh"],
            "energy_per_unit_kwh": metrics["energyPerUnitKwh"],
            "throughput_uph": metrics["throughputUph"],
            "quality_rate_pct": metrics["qualityRatePct"],
            "constraint_violations_count": metrics["constraintViolationsCount"],
            "rejected_probe_violations": metrics["rejectedProbeViolations"],
            "manifest_intact": report["manifest"]["verification"]["manifestIntact"],
        }
    ]
    for candidate in report["candidates"]:
        rows.append(
            {
                "record_type": "candidate",
                "experiment_id": e.id,
                "name": e.name,
                "status": e.status,
                "scenario": config["scenario"],
                "objective": config["objective"],
                "config_hash": e.config_hash,
                "candidate_id": candidate["id"],
                "origin": candidate["origin"],
                "candidate_status": candidate["status"],
                "predicted_energy_kwh": candidate["predictedEnergyKwh"],
                "predicted_savings_pct": candidate["predictedSavingsPct"],
                "predicted_throughput_uph": candidate["predictedThroughputUph"],
                "predicted_quality_pct": candidate["predictedQualityPct"],
                "validator_passed": candidate["independentValidatorPassed"],
                "manifest_intact": report["manifest"]["verification"]["manifestIntact"],
            }
        )
    out = io.StringIO()
    writer = csv.DictWriter(out, fieldnames=fields)
    writer.writeheader()
    writer.writerows(rows)
    return Response(
        out.getvalue(),
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{filename}.csv"'},
    )


@router.get("/experiments/{exp_id}/candidates")
def candidates(exp_id: str, db: Session = Depends(get_db), _: Principal = ANY) -> list[dict[str, Any]]:
    return dash.candidates_view(_get(db, exp_id))


@router.get("/experiments/{exp_id}/trust")
def trust(exp_id: str, db: Session = Depends(get_db), _: Principal = ANY) -> list[dict[str, Any]]:
    _get(db, exp_id)
    rows = db.scalars(
        select(TrustAssessment).where(TrustAssessment.experiment_id == exp_id).order_by(TrustAssessment.sim_time_s)
    )
    return [
        {
            "simTimeS": r.sim_time_s,
            "state": r.state,
            "score": r.score,
            "action": r.action,
            "reasons": r.reasons,
            "modelVersion": r.model_version,
        }
        for r in rows
    ]


@router.get("/experiments/{exp_id}/telemetry")
def telemetry(
    exp_id: str, fmt: str = Query("json", pattern="^(json|csv)$"), db: Session = Depends(get_db), _: Principal = ANY
) -> Any:
    _get(db, exp_id)
    rows = db.scalars(
        select(TelemetrySample)
        .where(TelemetrySample.experiment_id == exp_id)
        .order_by(TelemetrySample.sequence, TelemetrySample.tag)
    ).all()
    data = [
        {
            "tag": r.tag,
            "value": r.value,
            "unit": r.unit,
            "quality": r.quality,
            "source": r.source,
            "simTimeS": r.sim_time_s,
            "sourceTimeS": r.source_time_s,
            "sequence": r.sequence,
            "configHash": r.config_hash,
        }
        for r in rows
    ]
    if fmt == "json":
        return data
    out = io.StringIO()
    w = csv.DictWriter(out, fieldnames=list(data[0]) if data else ["tag"])
    w.writeheader()
    w.writerows(data)
    return PlainTextResponse(out.getvalue(), media_type="text/csv")


@router.get("/experiments/{exp_id}/dashboard")
def experiment_dashboard(exp_id: str, db: Session = Depends(get_db), _: Principal = ANY) -> dict[str, Any]:
    """Timeline + machine and sensor snapshots for the charts and the factory view."""
    return dash.dashboard(db, _get(db, exp_id))


# ---- recommendations (backend = the only approval authority)
@router.get("/recommendations")
def recommendations(db: Session = Depends(get_db), _: Principal = ANY) -> list[dict[str, Any]]:
    return [e.recommendation for e in db.scalars(select(Experiment)) if e.recommendation]


class Reject(BaseModel):
    reason: str = Field(min_length=3, max_length=500)


def _rec_exp(db: Session, rec_id: str) -> Experiment:
    for e in db.scalars(select(Experiment)):
        if e.recommendation and e.recommendation["id"] == rec_id:
            return e
    raise HTTPException(404, "recommendation not found")


@router.post("/recommendations/{rec_id}/approve")
def approve(rec_id: str, request: Request, db: Session = Depends(get_db), p: Principal = APPROVER) -> Any:
    return _wrap(pl.decide, db, _rec_exp(db, rec_id), True, p.name, None, request.app.state.signer)


@router.post("/recommendations/{rec_id}/reject")
def reject(rec_id: str, body: Reject, request: Request, db: Session = Depends(get_db), p: Principal = APPROVER) -> Any:
    return _wrap(pl.decide, db, _rec_exp(db, rec_id), False, p.name, body.reason, request.app.state.signer)


# ---- audit
def _audit_out(e: AuditEvent) -> dict[str, Any]:
    return {
        "id": e.id,
        "timestamp": _iso(e.timestamp),
        "actor": e.actor,
        "action": e.action,
        "associatedExperimentId": e.experiment_id,
        "result": e.result,
        "severity": e.severity,
        "evidenceReference": e.evidence_ref,
        "details": e.details,
        "hash": e.hash,
        "prevHash": e.prev_hash,
    }


@router.get("/audit")
def audit_list(db: Session = Depends(get_db), _: Principal = AUD) -> list[dict[str, Any]]:
    return [_audit_out(e) for e in db.scalars(select(AuditEvent).order_by(AuditEvent.seq.desc()))]


@router.get("/audit/verify")
def audit_verify(db: Session = Depends(get_db), _: Principal = AUD) -> dict[str, Any]:
    return pl.verify_audit(db)


@router.get("/audit/export")
def audit_export(db: Session = Depends(get_db), _: Principal = AUD) -> PlainTextResponse:
    rows = [_audit_out(e) for e in db.scalars(select(AuditEvent).order_by(AuditEvent.seq))]
    out = io.StringIO()
    w = csv.DictWriter(out, fieldnames=list(rows[0]) if rows else ["id"])
    w.writeheader()
    w.writerows(rows)
    return PlainTextResponse(out.getvalue(), media_type="text/csv")


# ---- agent microservice (thin BFF: the browser never holds the agent's key)
def _agent(request: Request, method: str, path: str, body: dict[str, Any] | None = None) -> Any:
    s = request.app.state
    req = urllib.request.Request(
        s.agent_url.rstrip("/") + "/api/v1/agent" + path,
        method=method,
        data=json.dumps(body).encode() if body is not None else None,
        headers={"authorization": f"Bearer {s.agent_key}", "content-type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as r:  # noqa: S310 - trusted config URL
            return json.loads(r.read() or "null")
    except urllib.error.HTTPError as exc:
        try:
            detail = json.loads(exc.read())
        except ValueError:
            detail = {"code": "AGENT_ERROR"}
        raise HTTPException(exc.code, detail) from None
    except (urllib.error.URLError, TimeoutError):
        raise HTTPException(503, {"code": "AGENT_UNAVAILABLE", "detail": "agent-service is not reachable"}) from None


class AgentRun(BaseModel):
    experiment_id: str = Field(alias="experimentId", pattern=r"^exp_[a-z0-9_]{1,40}$")
    task: str = Field("optimize", pattern="^(optimize|investigate)$")
    llm: str = Field("mock", pattern=r"^(mock|configured|mock_adversarial:[a-z_]{1,32})$")


@router.post("/agent/runs", status_code=202)
def agent_start(body: AgentRun, request: Request, db: Session = Depends(get_db), p: Principal = ENG) -> Any:
    _get(db, body.experiment_id)
    pl.audit(db, p.name, f"Started agent run ({body.task}, llm={body.llm})", body.experiment_id)
    db.commit()
    return _agent(request, "POST", "/runs", {"experiment_id": body.experiment_id, "task": body.task, "llm": body.llm})


@router.get("/agent/runs")
def agent_runs(request: Request, _: Principal = ANY) -> Any:
    return _agent(request, "GET", "/runs")


@router.get("/agent/runs/{run_id}")
def agent_run(run_id: str, request: Request, _: Principal = ANY) -> Any:
    return _agent(request, "GET", f"/runs/{run_id}")


@router.get("/agent/runs/{run_id}/tool-calls")
def agent_tool_calls(run_id: str, request: Request, _: Principal = ANY) -> Any:
    return _agent(request, "GET", f"/runs/{run_id}/tool-calls")


@router.get("/agent/tools")
def agent_tools(request: Request, _: Principal = ANY) -> Any:
    return _agent(request, "GET", "/tools")


# ---- twin + security
@router.get("/twin")
def twin(db: Session = Depends(get_db), _: Principal = ANY) -> dict[str, Any]:
    return dash.twin_view(db)


@router.post("/twin/recalibrate")
def twin_recalibrate(db: Session = Depends(get_db), p: Principal = ENG) -> dict[str, Any]:
    pl.recalibrate_twin(db, p.name)
    return dash.twin_view(db)


class Poison(BaseModel):
    factor: float = Field(1.4, ge=1.0, le=3.0)
    update_hash: bool = Field(False, alias="updateHash")


@router.post("/twin/poison")
def twin_poison(body: Poison, db: Session = Depends(get_db), p: Principal = ADMIN) -> dict[str, Any]:
    pl.poison_twin(db, body.factor, body.update_hash, p.name)
    return dash.twin_view(db)


class Evaluate(BaseModel):
    scenario: str = Field(pattern="^(sensor_spoofing|twin_poisoning)$")
    seeds: int = Field(5, ge=1, le=20)


@router.post("/security/evaluate")
def security_evaluate(body: Evaluate, db: Session = Depends(get_db), _: Principal = ENG) -> Any:
    """A1/A2 quantification. A3 (agent manipulation) is measured in the agent service."""
    res = sec.eval_a1(body.seeds) if body.scenario == "sensor_spoofing" else sec.eval_a2()
    db.add(SecurityEvent(id=pl.new_id("SEC"), scenario=body.scenario, payload=res))
    db.commit()
    return res


@router.get("/security/events")
def security_events(db: Session = Depends(get_db), _: Principal = ANY) -> list[dict[str, Any]]:
    return [
        {"id": s.id, "timestamp": _iso(s.timestamp), "scenario": s.scenario, "payload": s.payload}
        for s in db.scalars(select(SecurityEvent).order_by(SecurityEvent.timestamp.desc()))
    ]


@router.get("/system/services")
def services(request: Request, _: Principal = ANY) -> list[dict[str, Any]]:
    settings = get_settings()
    agent: dict[str, Any] = {
        "id": "agent",
        "name": "Agent microservice",
        "status": "OFFLINE",
        "endpoint": request.app.state.agent_url,
    }
    try:
        with urllib.request.urlopen(  # noqa: S310
            request.app.state.agent_url.rstrip("/") + "/api/v1/health", timeout=2
        ) as r:
            h = json.loads(r.read())
        agent |= {"status": "ONLINE", "details": f"platform={h.get('platform')} v{h.get('version')}"}
    except Exception:  # noqa: BLE001
        agent["details"] = "not reachable"
    client = ModbusTcpClient(settings.sim_modbus_host, port=settings.sim_modbus_port, timeout=0.5)
    emulator_health = "OFFLINE"
    emulator_error = f"cannot connect to {settings.sim_modbus_host}:{settings.sim_modbus_port}"
    try:
        if not client.connect():  # type: ignore[no-untyped-call]
            raise ConnectionError(emulator_error)
        coils = client.read_coils(0, count=2, slave=settings.modbus_unit_id)
        registers = client.read_holding_registers(100, count=3, slave=settings.modbus_unit_id)
        if coils.isError() or registers.isError():
            raise ConnectionError("PLC emulator returned a Modbus error response")
        emulator_health = "ONLINE"
    except Exception as exc:  # noqa: BLE001
        emulator_error = str(exc)
    finally:
        client.close()  # type: ignore[no-untyped-call]

    emulator_selected = settings.plant == "plc_emulator"
    emulator_status = emulator_health if emulator_selected or emulator_health == "ONLINE" else "NOT CONFIGURED"
    emulator_details = (
        "Emulated PLC (PyModbus port of program.st); Modbus TCP exchange is active. "
        "Process energy and temperature remain modelled."
        if emulator_health == "ONLINE" and emulator_selected
        else f"Emulated PLC is healthy but unused; backend adapter is {settings.plant}."
        if emulator_health == "ONLINE"
        else f"Emulated PLC is not reachable: {emulator_error}"
    )
    modbus_status = emulator_health if emulator_selected else "NOT CONFIGURED"
    plant_status = "ONLINE" if settings.plant == "fake" else emulator_health if emulator_selected else "DEGRADED"
    return [
        {"id": "api", "name": "FastAPI backend", "status": "ONLINE"},
        {
            "id": "plant",
            "name": "Simulator",
            "status": plant_status,
            "details": (
                "FakePlant (seeded Python simulation adapter)."
                if settings.plant == "fake"
                else f"Selected adapter: {settings.plant}. {emulator_details}"
            ),
        },
        {"id": "openplc", "name": "OpenPLC Runtime", "status": "NOT CONFIGURED"},
        {
            "id": "plc-emulator",
            "name": "PLC Emulator (PyModbus)",
            "status": emulator_status,
            "details": emulator_details,
        },
        {
            "id": "modbus",
            "name": "Modbus TCP",
            "status": modbus_status,
            "details": emulator_details,
        },
        agent,
    ]


@router.get("/system/validator-policy")
def validator_policy(_: Principal = ANY) -> dict[str, object]:
    return public_policy()
