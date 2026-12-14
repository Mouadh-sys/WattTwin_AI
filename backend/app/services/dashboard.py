"""Read models for the React dashboard (shapes follow frontend/src/types/industrial.ts)."""

from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Experiment, TelemetrySample, TrustAssessment
from app.domain.models import MACHINE_TYPES, MACHINES
from app.domain.process_model import PH_ACTIVE, PH_IDLE, PH_STANDBY, PH_STARTUP, ModelCoeffs
from app.domain.trust import LIMITS, SIGMA_ABS, SIGMA_REL, TrustContext
from app.domain.twin import REFERENCE_HASH, coeffs_hash
from app.services import pipeline as pl

NAMES = {"M-101": "Conveyor", "M-102": "Processing", "M-103": "Sorting", "M-104": "Packaging"}


def _iso(d: Any) -> str | None:
    return d.isoformat() + ("Z" if d.tzinfo is None else "") if d else None


def best_candidate(e: Experiment) -> dict[str, Any] | None:
    return pl._best_candidate(e)


def view(e: Experiment) -> dict[str, Any]:
    b = e.baseline or {}
    best = best_candidate(e)
    full = best["evaluation"]["full"] if best else b
    done = e.status == "COMPLETED"
    run_info = e.run_info or {}

    def m(k: str, src: dict[str, Any] = b) -> float:
        return src[k]["mean"] if src and k in src else 0.0

    accepted = [c for c in e.candidates or [] if c["validation"]["status"] == "ACCEPTED"]
    n_viol = sum(
        len(c["validation"]["violations"]) + len((c.get("evaluation") or {}).get("violations", [])) for c in accepted
    )
    rejected_probe_violations = sum(
        len(c["validation"]["violations"]) + len((c.get("evaluation") or {}).get("violations", []))
        for c in e.candidates or []
        if c["validation"]["status"] != "ACCEPTED"
    )
    return {
        "id": e.id,
        "status": e.status,
        "startedAt": _iso(e.started_at),
        "completedAt": _iso(e.completed_at),
        "progressPct": 100 if done else run_info.get("progressPct", 0),
        "currentSimTimeSec": e.config["simulationDurationSec"] if done else run_info.get("currentSimTimeSec", 0),
        "parentId": e.parent_id,
        "versionN": e.version_n,
        "configHash": e.config_hash,
        "config": e.config | {"id": e.id, "createdAt": _iso(e.created_at)},
        "trust": e.trust,
        "runInfo": {k: v for k, v in (e.run_info or {}).items() if k != "baselineRuns"},
        "metrics": {
            "totalEnergyKwh": m("totalEnergyKwh", full),
            "baselineEnergyKwh": m("totalEnergyKwh"),
            "energyPerUnitKwh": m("energyPerUnitKwh", full),
            "baselineEnergyPerUnitKwh": m("energyPerUnitKwh"),
            "energyImprovementPct": best["evaluation"]["gain_vs_baseline_pct"]["mean"] if best else 0.0,
            "throughputUph": m("throughputUph", full),
            "qualityRatePct": m("qualityRatePct", full),
            "conformingUnits": m("conformingUnits", full),
            "defectiveUnits": m("defectiveUnits", full),
            "idleEnergySharePct": m("idleEnergySharePct", full),
            "constraintViolationsCount": n_viol,
            "rejectedProbeViolations": rejected_probe_violations,
            "dataTrustOverall": (e.trust or {}).get("gate", "UNTRUSTED"),
        },
    }


def candidates_view(e: Experiment) -> list[dict[str, Any]]:
    base_e = (e.baseline or {}).get("totalEnergyKwh", {}).get("mean", 0.0)
    out = []
    for c in e.candidates or []:
        ev, v, sp = c.get("evaluation"), c["validation"], c["parameters"]
        full = ev["full"] if ev else None
        pred = c["predictedFull"]
        gain = ev["gain_vs_baseline_pct"]["mean"] if ev else None
        notes = "; ".join(f"{x['constraint_id']}: {x.get('detail', '')}" for x in v["violations"])
        out.append(
            {
                "id": c["candidate_id"],
                "experimentId": e.id,
                "origin": c["origin"],
                "title": f"{c['candidate_id']} ({c['origin'].replace('_', ' ').lower()})",
                "proposedChanges": [f"{k}: {sp[k]}" for k in sp],
                "parameters": {"conveyorSpeedMps": sp["conveyor_speed_mps"], "idleShutdownS": sp["idle_shutdown_s"]},
                "predictedEnergyKwh": full["totalEnergyKwh"]["mean"] if full else pred["predictedEnergyKwh"],
                "baselineEnergyKwh": base_e,
                "predictedSavingsPct": gain
                if gain is not None
                else 100.0 * (1 - pred["predictedEnergyKwh"] / base_e)
                if base_e
                else 0.0,
                "predictedThroughputUph": full["throughputUph"]["mean"] if full else pred["predictedThroughputUph"],
                "predictedQualityPct": full["qualityRatePct"]["mean"]
                if full
                else 100.0 - pred["predictedDefectRatePct"],
                "independentValidatorPassed": v["status"] == "ACCEPTED" and not (ev and ev["violations"]),
                "validatorNotes": notes or ("pre-check passed" + ("; post-simulation passed" if ev else "")),
                "status": "REJECTED" if v["status"] != "ACCEPTED" else "SIMULATED" if ev else "VALIDATED",
                "feasibilityScore": 0 if v["status"] != "ACCEPTED" else 100,
                "gainPct": gain,
                "confidence95": [ev["gain_vs_baseline_pct"]["ci95_low"], ev["gain_vs_baseline_pct"]["ci95_high"]]
                if ev
                else None,
            }
        )
    return out


def twin_view(db: Session) -> dict[str, Any]:
    t = pl.get_twin(db)
    active = coeffs_hash(ModelCoeffs.from_dict(t.coeffs))
    return {
        "version": t.version,
        "registeredHash": t.registered_hash,
        "activeHash": active,
        "referenceHash": REFERENCE_HASH,
        "isCalibrated": active == REFERENCE_HASH,
        "hashMatches": active == t.registered_hash,
    }


MACHINE_SPEC = {  # nominal model constants shown in the UI (idle kW, peak kW at max speed)
    "M-101": (0.8, 0.8 + 5.2 * 1.44),
    "M-102": (2.0, 2.0 + 8.6 * 1.44),
    "M-103": (0.9, 0.9 + 2.7 * 1.44),
    "M-104": (1.2, 1.2 + 4.4 * 1.44),
}


def _decisions(db: Session, e: Experiment) -> dict[float, Any]:
    rows = db.scalars(
        select(TrustAssessment).where(TrustAssessment.experiment_id == e.id).order_by(TrustAssessment.sim_time_s)
    ).all()
    return {r.sim_time_s: r for r in rows}


def _frames(db: Session, e: Experiment) -> dict[float, dict[str, float | None]]:
    dur = e.config["simulationDurationSec"]
    rows = db.scalars(
        select(TelemetrySample)
        .where(TelemetrySample.experiment_id == e.id, TelemetrySample.sim_time_s <= dur)
        .order_by(TelemetrySample.sequence)
    ).all()
    frames: dict[float, dict[str, float | None]] = {}
    for r in rows:
        frames.setdefault(r.sim_time_s, {})[r.tag] = r.value
    return frames


def dashboard(db: Session, e: Experiment) -> dict[str, Any]:
    if e.status != "COMPLETED":
        return {"timeline": [], "machines": [], "sensors": [], "calibration": twin_view(db)}
    cfg = pl.cfg_of(e)
    frames = _frames(db, e)
    period = cfg.sample_period_s
    ctx = TrustContext(cfg.machine_parameters, cfg.demand_uph, period, pl.twin_coeffs(db))
    timeline, cum, energy_m = [], 0.0, dict.fromkeys(MACHINES, 0.0)
    decisions = _decisions(db, e)
    for t, tags in sorted(frames.items()):
        p = {m: tags.get(f"{m}.power_kw") or 0.0 for m in MACHINES}
        total = sum(p.values())
        cum += total * period / 3600.0
        for m in MACHINES:
            energy_m[m] += p[m] * period / 3600.0
        phase = int(round(tags.get("line.state") or 0))
        exp_p = ctx.expected_power(phase)
        exp_total = sum(exp_p.values())
        dec = decisions.get(t)
        timeline.append(
            {
                "speedMps": tags.get("line.speed_mps"),
                "trust": {"state": dec.state, "score": dec.score, "reasons": dec.reasons} if dec else None,
                "machines": {
                    m: {
                        "powerKw": tags.get(f"{m}.power_kw"),
                        "expectedPowerKw": exp_p[m],
                        "temperatureC": tags.get(f"{m}.temperature_c"),
                        "vibrationMmS": tags.get(f"{m}.vibration_mm_s"),
                        "energyKwh": energy_m[m],
                    }
                    for m in MACHINES
                },
                "timeSeconds": t,
                "totalPowerKw": total,
                "expectedPowerKw": exp_total,
                "activeResidualKw": total - exp_total,
                "cumulativeEnergyKwh": cum,
                "conveyorPowerKw": p["M-101"],
                "processingPowerKw": p["M-102"],
                "sortingPowerKw": p["M-103"],
                "packagingPowerKw": p["M-104"],
                "unitsProduced": tags.get("line.units_total") or 0.0,
                "defectiveUnits": tags.get("line.defects_total") or 0.0,
                "instantThroughputUph": tags.get("line.throughput_uph") or 0.0,
                "lineState": phase,
            }
        )
    last_t = max(frames)
    last = frames[last_t]
    phase = int(round(last.get("line.state") or 0))
    last_dec = db.scalars(
        select(TrustAssessment)
        .where(TrustAssessment.experiment_id == e.id)
        .order_by(TrustAssessment.sim_time_s.desc())
        .limit(1)
    ).first()
    reasons = last_dec.reasons if last_dec else []
    state_of = {"RUNNING": (PH_ACTIVE, PH_STARTUP), "IDLE": (PH_IDLE,), "STOPPED": (PH_STANDBY,)}
    mach_state = next(k for k, v in state_of.items() if phase in v)
    exp_p = ctx.expected_power(phase)
    machines, sensors = [], []
    for m in MACHINES:
        machines.append(
            {
                "id": m,
                "name": NAMES[m],
                "type": MACHINE_TYPES[m],
                "state": mach_state,
                "activePowerKw": last.get(f"{m}.power_kw"),
                "temperatureC": last.get(f"{m}.temperature_c"),
                "vibrationMmS": last.get(f"{m}.vibration_mm_s"),
                "totalEnergyKwh": energy_m[m],
                "speedMps": last.get("line.speed_mps"),
                "statusMessage": mach_state.title(),
            }
        )
        for metric, unit in (("power_kw", "kW"), ("temperature_c", "degC"), ("vibration_mm_s", "mm/s")):
            tag, cur = f"{m}.{metric}", last.get(f"{m}.{metric}")
            expected = exp_p[m] if metric == "power_kw" else None
            rs = [r for r in reasons if r["tag"] == tag]
            lo, hi = LIMITS[metric]
            sensors.append(
                {
                    "id": tag,
                    "machineId": m,
                    "name": f"{NAMES[m]} {metric.split('_')[0]}",
                    "metric": metric,
                    "unit": unit,
                    "currentValue": cur,
                    "expectedValue": expected,
                    "residual": abs(cur - expected) if cur is not None and expected is not None else None,
                    "minRange": lo,
                    "maxRange": hi,
                    "trustState": max(
                        (r["severity"] for r in rs), key=["TRUSTED", "SUSPECT", "UNTRUSTED"].index, default="TRUSTED"
                    ),
                    "zScore": (cur - expected) / (SIGMA_REL * expected + SIGMA_ABS)
                    if cur is not None and expected is not None
                    else None,
                    "anomalyReason": rs[0]["detail"] if rs else None,
                }
            )
    return {
        "timeline": timeline,
        "machines": machines,
        "sensors": sensors,
        "machineSpecs": {m: {"idlePowerKw": a, "peakPowerKw": round(b, 2)} for m, (a, b) in MACHINE_SPEC.items()},
        "calibration": twin_view(db),
        "lastSimTimeS": last_t,
    }
