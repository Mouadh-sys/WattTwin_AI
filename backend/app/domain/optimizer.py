"""Deterministic grid-search optimizer over (conveyor speed, idle shutdown delay).

Uses the twin for *predictions* only; predictions are estimates, the simulation outcome is the
evidence. Candidates predicted to violate the constraints are skipped (the independent validator
still decides, so a poisoned twin cannot slip an unsafe candidate through).
"""

from __future__ import annotations

import itertools
from dataclasses import dataclass

from app.domain.models import ExperimentConfig, MachineParameters
from app.domain.process_model import ModelCoeffs, compute_operating_point
from app.domain.trust import TWIN_COEFFS

SPEEDS = [round(0.4 + 0.05 * i, 2) for i in range(17)]
IDLES = list(range(0, 121, 10))
CHANGE_PENALTY = 1e-5
THROUGHPUT_MARGIN = 1.15  # keep predicted throughput 15% above the minimum (model error buffer)
DEFECT_MARGIN = 0.8


@dataclass
class Scored:
    setpoints: MachineParameters
    score: float
    predicted: dict[str, float]


def _score(
    config: ExperimentConfig, sp: MachineParameters, base: MachineParameters, twin: ModelCoeffs
) -> Scored | None:
    op = compute_operating_point(twin, sp, config.demand_uph)
    k = config.constraints
    if (
        op.throughput_uph < THROUGHPUT_MARGIN * k.min_throughput_uph
        or op.defect_rate_pct > DEFECT_MARGIN * k.max_defect_rate_pct
    ):
        return None
    hours = config.simulation_duration_sec / 3600.0
    e_total, e_unit = op.total_power_kw * hours, op.energy_per_conforming_kwh
    shortfall = max(0.0, 1.0 - op.throughput_uph / config.demand_uph)
    obj = config.objective
    value = (
        e_total if obj == "min_total_energy" else e_unit if obj == "min_energy_per_unit" else e_unit + 0.05 * shortfall
    )
    change = abs(sp.conveyor_speed_mps - base.conveyor_speed_mps) + abs(sp.idle_shutdown_s - base.idle_shutdown_s) / 120
    return Scored(
        sp,
        value + CHANGE_PENALTY * change,
        {
            "predictedEnergyKwh": e_total,
            "predictedEnergyPerUnitKwh": e_unit,
            "predictedThroughputUph": op.throughput_uph,
            "predictedDefectRatePct": op.defect_rate_pct,
            "predictedIdleSharePct": op.idle_share_pct,
        },
    )


def propose(config: ExperimentConfig, k: int = 3, twin: ModelCoeffs = TWIN_COEFFS) -> list[Scored]:
    """Top-k setpoint sets by objective (excluding the baseline itself)."""
    base = config.machine_parameters
    scored = [
        x
        for s, d in itertools.product(SPEEDS, IDLES)
        if (sp := MachineParameters(conveyor_speed_mps=s, idle_shutdown_s=d)) != base
        and (x := _score(config, sp, base, twin)) is not None
    ]
    scored.sort(key=lambda x: (x.score, x.setpoints.conveyor_speed_mps, x.setpoints.idle_shutdown_s))
    return scored[:k]
