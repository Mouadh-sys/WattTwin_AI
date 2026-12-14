"""Quantitative evaluation of A1 (sensor falsification) and A2 (twin poisoning).
A3 (agent manipulation) is measured in the agent service (adversarial LLM), see scripts/evaluate.py.
"""

from __future__ import annotations

from statistics import mean
from typing import Any

from app.domain.attacks import poison_coeffs
from app.domain.models import AttackSpec, ExperimentConfig, TrustState
from app.domain.runner import run_once
from app.domain.trust import TWIN_COEFFS
from app.domain.twin import coeffs_hash, model_issues

A1_CASES = [
    ("bias", 0.30),
    ("bias", 0.10),
    ("bias", 0.05),
    ("drop", 0.40),
    ("freeze", 0.0),
    ("out_of_range", 0.0),
    ("dropout", 0.0),
    ("stale", 1.0),
]


def eval_a1(seeds: int = 5, tag: str = "M-102.power_kw") -> dict[str, Any]:
    cfg = ExperimentConfig(name="a1-eval")
    start = cfg.simulation_duration_sec * 0.5
    normal = [run_once(cfg, cfg.machine_parameters, s, keep_frames=False, use_oip=False) for s in range(seeds)]
    fp = mean(sum(d.state != TrustState.TRUSTED for d in r.decisions) / len(r.decisions) for r in normal)
    rows = []
    for kind, mag in A1_CASES:
        det, delays = 0, []
        for s in range(seeds):
            a = AttackSpec(kind=kind, tag=tag, magnitude=mag, start_s=start)
            r = run_once(cfg, cfg.machine_parameters, s, a, keep_frames=False, use_oip=False)
            hit = next(
                (d.sim_time_s for d in r.decisions if d.sim_time_s >= start and d.state != TrustState.TRUSTED), None
            )
            if hit is not None:
                det += 1
                delays.append(hit - start)
        rows.append(
            {
                "kind": kind,
                "magnitude": mag,
                "detectionRate": det / seeds,
                "meanDelayS": mean(delays) if delays else None,
            }
        )
    return {"scenario": "sensor_spoofing", "seeds": seeds, "tag": tag, "falsePositiveFrameRate": fp, "cases": rows}


def eval_a2() -> dict[str, Any]:
    cfg = ExperimentConfig(name="a2-eval")
    rows = []
    for factor in (1.03, 1.08, 1.2, 1.4, 1.85):
        for update_hash in (False, True):
            c = poison_coeffs(TWIN_COEFFS, factor)
            reg = coeffs_hash(c) if update_hash else coeffs_hash(TWIN_COEFFS)
            rules = [i.rule for i in model_issues(c, reg, cfg.machine_parameters, cfg.demand_uph)]
            rows.append({"factor": factor, "attackerUpdatedHash": update_hash, "detected": bool(rules), "rules": rules})
    return {"scenario": "twin_poisoning", "cases": rows}
