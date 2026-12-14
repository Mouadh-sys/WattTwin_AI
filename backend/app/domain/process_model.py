"""Analytical model of the sorting line, shared by the plant (truth coefficients) and the
digital twin (calibrated coefficients).

Workload (report 5.1): cycles of an ACTIVE burst followed by an idle GAP. After `idle_shutdown_s`
seconds of gap the line goes to STANDBY; the next burst then pays a STARTUP (no production, power
peak, slightly more defects). Decision variables: belt speed v and idle shutdown delay d.
All values are simulated/modelled, never measurements of a real plant.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field, replace
from typing import Any

from app.domain.models import MACHINES, MachineParameters

PH_STANDBY, PH_IDLE, PH_ACTIVE, PH_STARTUP = 0, 1, 2, 3


@dataclass(frozen=True)
class ModelCoeffs:
    cap_uph_per_mps: float = 600.0
    active_s: float = 150.0
    gap_mean_s: float = 150.0
    gap_spread: float = 0.5  # gap ~ U[(1-s)*mean, (1+s)*mean]
    startup_s: float = 10.0
    standby_frac: float = 0.1
    startup_dyn_frac: float = 0.8
    util_floor: float = 0.4
    idle_kw_1: float = 0.8
    idle_kw_2: float = 2.0
    idle_kw_3: float = 0.9
    idle_kw_4: float = 1.2
    dyn_kw_1: float = 5.2
    dyn_kw_2: float = 8.6
    dyn_kw_3: float = 2.7
    dyn_kw_4: float = 4.4
    defect_base: float = 0.015
    defect_speed: float = 0.06  # per m/s above 1.0
    defect_restart: float = 0.008
    ambient_c: float = 25.0
    temp_per_kw: float = 4.0

    def idle(self, i: int) -> float:
        return float(getattr(self, f"idle_kw_{i + 1}"))

    def dyn(self, i: int) -> float:
        return float(getattr(self, f"dyn_kw_{i + 1}"))

    def to_dict(self) -> dict[str, float]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ModelCoeffs:
        return cls(**{k: float(v) for k, v in data.items()})

    def scaled(self, factor: float, fields: tuple[str, ...]) -> ModelCoeffs:
        return replace(self, **{f: getattr(self, f) * factor for f in fields})


TRUTH = ModelCoeffs()


def machine_power(c: ModelCoeffs, phase: int, v: float, util: float) -> dict[str, float]:
    out: dict[str, float] = {}
    for i, m in enumerate(MACHINES):
        idle, dyn = c.idle(i), c.dyn(i)
        if phase == PH_ACTIVE:
            out[m] = idle + dyn * v * v * (c.util_floor + (1 - c.util_floor) * util)
        elif phase == PH_STARTUP:
            out[m] = idle + c.startup_dyn_frac * dyn
        elif phase == PH_IDLE:
            out[m] = idle
        else:
            out[m] = c.standby_frac * idle
    return out


def rate_active(c: ModelCoeffs, demand_uph: float) -> float:
    return demand_uph * (c.active_s + c.gap_mean_s) / c.active_s


def active_throughput(c: ModelCoeffs, v: float, demand_uph: float) -> tuple[float, float]:
    cap = c.cap_uph_per_mps * v
    thr = min(rate_active(c, demand_uph), cap)
    return thr, thr / cap


def gap_stats(c: ModelCoeffs, d: float) -> tuple[float, float, float]:
    """(P(shutdown), E[min(G,d)], E[max(G-d,0)]) for G ~ U[a,b]."""
    g = c.gap_mean_s
    a, b = (1 - c.gap_spread) * g, (1 + c.gap_spread) * g
    if d <= a:
        over, p = g - d, 1.0
    elif d >= b:
        over, p = 0.0, 0.0
    else:
        over, p = (b - d) ** 2 / (2 * (b - a)), (b - d) / (b - a)
    return p, g - over, over


@dataclass(frozen=True)
class OperatingPoint:
    demand_uph: float
    throughput_uph: float  # cycle average
    defect_rate_pct: float
    total_power_kw: float  # cycle average
    idle_share_pct: float
    p_shutdown: float
    util: float
    active_power_kw: dict[str, float] = field(default_factory=dict)
    temp_c: dict[str, float] = field(default_factory=dict)

    @property
    def conforming_uph(self) -> float:
        return self.throughput_uph * (1.0 - self.defect_rate_pct / 100.0)

    @property
    def energy_per_conforming_kwh(self) -> float:
        return self.total_power_kw / self.conforming_uph if self.conforming_uph > 0 else float("inf")


def compute_operating_point(c: ModelCoeffs, sp: MachineParameters, demand_uph: float) -> OperatingPoint:
    v, d = sp.conveyor_speed_mps, float(sp.idle_shutdown_s)
    a_s, cyc = c.active_s, c.active_s + c.gap_mean_s
    thr_a, util = active_throughput(c, v, demand_uph)
    p_sd, e_wait, e_stby = gap_stats(c, d)
    prod_s = a_s - p_sd * c.startup_s
    p_act = machine_power(c, PH_ACTIVE, v, util)
    p_idle_tot = sum(c.idle(i) for i in range(4))
    p_start_tot = sum(machine_power(c, PH_STARTUP, v, util).values())
    e_idle = p_idle_tot * e_wait + c.standby_frac * p_idle_tot * e_stby
    e_cycle = sum(p_act.values()) * prod_s + p_start_tot * p_sd * c.startup_s + e_idle  # kW*s
    defect = c.defect_base + c.defect_speed * max(0.0, v - 1.0) + c.defect_restart * p_sd
    return OperatingPoint(
        demand_uph=demand_uph,
        throughput_uph=thr_a * prod_s / cyc,
        defect_rate_pct=100.0 * defect,
        total_power_kw=e_cycle / cyc,
        idle_share_pct=100.0 * e_idle / e_cycle,
        p_shutdown=p_sd,
        util=util,
        active_power_kw=p_act,
        temp_c={m: c.ambient_c + c.temp_per_kw * p_act[m] for m in MACHINES},
    )
