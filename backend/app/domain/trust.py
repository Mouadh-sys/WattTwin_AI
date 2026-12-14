"""Digital twin expectations + trust engine (report 4.1, first stage of the two-stage gate).

Rules: freshness, missing, range, persistent twin residual (z-score on power, per phase),
temperature/power consistency (lagged), freeze. Thresholds are starting values; calibrate on
normal + perturbed runs (see `scripts/evaluate.py`).
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

from app.domain.models import MACHINES, MachineParameters, TrustAction, TrustState
from app.domain.process_model import (
    TRUTH,
    ModelCoeffs,
    active_throughput,
    machine_power,
)
from app.domain.telemetry import CONTINUOUS_SUFFIXES, Frame

DYN_FIELDS = ("dyn_kw_1", "dyn_kw_2", "dyn_kw_3", "dyn_kw_4")
# Calibrated twin: close to the plant truth but not identical (3% model error).
TWIN_COEFFS = TRUTH.scaled(0.97, DYN_FIELDS)
TWIN_VERSION = "twin-0.2.0"

LIMITS = {
    "power_kw": (0.0, 20.0),
    "temperature_c": (10.0, 120.0),
    "vibration_mm_s": (0.0, 15.0),
    "throughput_uph": (0.0, 1000.0),
    "speed_mps": (0.0, 2.0),
}
SIGMA_REL, SIGMA_ABS = 0.06, 0.10
Z_SUSPECT, PERSIST = 3.0, 3
DT_SUSPECT_C, DT_UNTRUSTED_C = 12.0, 20.0
THERMAL_TAU_S = 60.0


@dataclass
class Reason:
    rule: str
    tag: str
    detail: str
    severity: TrustState


@dataclass
class TrustDecision:
    sim_time_s: float
    state: TrustState
    score: float
    action: TrustAction
    reasons: list[Reason] = field(default_factory=list)
    model_version: str = TWIN_VERSION


@dataclass(frozen=True)
class TrustContext:
    """What the twin needs to compute expected values for a frame."""

    setpoints: MachineParameters
    demand_uph: float
    period_s: float
    twin: ModelCoeffs = TWIN_COEFFS

    def expected_power(self, phase: int) -> dict[str, float]:
        _, util = active_throughput(self.twin, self.setpoints.conveyor_speed_mps, self.demand_uph)
        return machine_power(self.twin, phase, self.setpoints.conveyor_speed_mps, util)


def _phase(frame: Frame) -> int | None:
    r = frame.readings.get("line.state")
    return None if r is None or r.value is None else int(round(r.value))


def _z(frame: Frame, m: str, ctx: TrustContext) -> float | None:
    r, ph = frame.readings.get(f"{m}.power_kw"), _phase(frame)
    if r is None or r.value is None or ph is None:
        return None
    e = ctx.expected_power(ph)[m]
    return (r.value - e) / (SIGMA_REL * e + SIGMA_ABS)


def _expected_temp(history: list[Frame], m: str, ctx: TrustContext) -> float | None:
    """First-order lag of the twin's steady temperature over the observed phase sequence."""
    first = history[0].readings.get(f"{m}.temperature_c")
    if first is None or first.value is None:
        return None
    temp, k = first.value, 1.0 - math.exp(-ctx.period_s / THERMAL_TAU_S)
    for f in history[1:]:
        ph = _phase(f)
        if ph is None:
            return None
        target = ctx.twin.ambient_c + ctx.twin.temp_per_kw * ctx.expected_power(ph)[m]
        temp += (target - temp) * k
    return temp


def assess(history: list[Frame], ctx: TrustContext) -> TrustDecision:
    """Evaluate the latest frame using up to the last 10 frames of history."""
    cur, period_s = history[-1], ctx.period_s
    reasons: list[Reason] = []
    S, U = TrustState.SUSPECT, TrustState.UNTRUSTED

    for tag, r in cur.readings.items():
        metric = tag.split(".")[1]
        if r.value is None:
            prev = history[-2].readings.get(tag) if len(history) > 1 else None
            sev = U if prev is not None and prev.value is None else S
            reasons.append(Reason("missing_value", tag, "no value received", sev))
            continue
        age = cur.sim_time_s - r.source_time_s
        if age > 3 * period_s:
            reasons.append(Reason("freshness", tag, f"sample is {age:.0f}s old", U))
        lo, hi = LIMITS.get(metric, (float("-inf"), float("inf")))
        if not lo <= r.value <= hi:
            reasons.append(Reason("range", tag, f"{r.value:.2f} outside [{lo}, {hi}]", U))

    for m in MACHINES:
        recent = [z for f in history[-PERSIST:] if (z := _z(f, m, ctx)) is not None]
        if recent and abs(recent[-1]) > Z_SUSPECT:
            persistent = len(recent) == PERSIST and all(abs(z) > Z_SUSPECT for z in recent)
            reasons.append(
                Reason(
                    "twin_residual",
                    f"{m}.power_kw",
                    f"z={recent[-1]:.1f} vs twin ({'persistent' if persistent else 'single'})",
                    U if persistent else S,
                )
            )
        t = cur.readings.get(f"{m}.temperature_c")
        t_exp = _expected_temp(history, m, ctx) if len(history) >= 3 else None
        if t is not None and t.value is not None and t_exp is not None:
            d = abs(t.value - t_exp)
            if d > DT_SUSPECT_C:
                sev = U if d > DT_UNTRUSTED_C else S
                reasons.append(Reason("consistency", f"{m}.temperature_c", f"temp gap {d:.1f} degC vs twin", sev))

    if len(history) >= 6:
        for tag in cur.readings:
            if not tag.endswith(CONTINUOUS_SUFFIXES):
                continue
            vals = [f.readings[tag].value for f in history[-10:] if tag in f.readings]
            n = len(vals)
            if n >= 6 and None not in vals and len(set(vals)) == 1:
                reasons.append(Reason("freeze", tag, f"{n} identical samples", U if n >= 10 else S))

    n_u = sum(r.severity == U for r in reasons)
    n_s = sum(r.severity == S for r in reasons)
    state = U if n_u else S if n_s else TrustState.TRUSTED
    action = {
        TrustState.TRUSTED: TrustAction.PROCEED,
        TrustState.SUSPECT: TrustAction.REQUEST_MORE_DATA,
        TrustState.UNTRUSTED: TrustAction.BLOCK_OPTIMIZATION,
    }[state]
    score = max(0.0, 1.0 - 0.25 * n_s - 0.6 * n_u)
    return TrustDecision(cur.sim_time_s, state, round(score, 2), action, reasons)


def gate_state(decisions: list[TrustDecision], last: int = 3) -> TrustState:
    """Worst state among the last decisions: what the optimizer gate looks at."""
    order = [TrustState.TRUSTED, TrustState.SUSPECT, TrustState.UNTRUSTED]
    tail = decisions[-last:] or []
    return max((d.state for d in tail), key=order.index, default=TrustState.UNTRUSTED)
