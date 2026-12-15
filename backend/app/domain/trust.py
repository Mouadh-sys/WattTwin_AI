"""Digital twin expectations + trust engine (report 4.1, first stage of the two-stage gate).

Rules: freshness, missing, range, persistent twin residual (z-score on power, per phase),
temperature/power consistency (lagged), freeze. Thresholds are starting values; calibrate on
normal + perturbed runs (see `scripts/evaluate.py`).
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from statistics import mean

from app.domain.models import MACHINES, MachineParameters, TrustAction, TrustState
from app.domain.process_model import (
    TRUTH,
    ModelCoeffs,
    active_throughput,
    machine_power,
)
from app.domain.telemetry import CONTINUOUS_SUFFIXES, UNITS, Frame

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
EXPECTED_TAGS = {f"{machine}.{metric}" for machine in MACHINES for metric in UNITS if metric in CONTINUOUS_SUFFIXES}
EXPECTED_TAGS |= {f"line.{metric}" for metric in UNITS if metric not in CONTINUOUS_SUFFIXES}
MAX_RATE_PER_S = {
    "power_kw": 3.0,
    "temperature_c": 1.0,
    "vibration_mm_s": 2.0,
    "speed_mps": 0.5,
    "throughput_uph": 250.0,
}
DRIFT_WINDOW, DRIFT_MIN_SAMPLES, DRIFT_THRESHOLD = 20, 4, 0.06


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
    if r is None or r.value is None or not math.isfinite(r.value) or not r.value.is_integer():
        return None
    phase = int(r.value)
    return phase if phase in range(4) else None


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
    """Evaluate the latest frame using the recent telemetry window."""
    cur, period_s = history[-1], ctx.period_s
    reasons: list[Reason] = []
    S, U = TrustState.SUSPECT, TrustState.UNTRUSTED

    if not math.isfinite(cur.sim_time_s) or cur.sim_time_s < 0 or cur.sequence < 0:
        reasons.append(Reason("schema", "frame", "time and sequence must be finite and non-negative", U))

    for tag in sorted(EXPECTED_TAGS - cur.readings.keys()):
        reasons.append(Reason("schema", tag, "required telemetry tag is absent", U))

    for tag, r in cur.readings.items():
        if tag not in EXPECTED_TAGS:
            reasons.append(Reason("schema", tag, "telemetry tag is not in the registered schema", U))
            continue
        metric = tag.rpartition(".")[2]
        expected_unit = UNITS[metric]
        if r.unit != expected_unit:
            reasons.append(Reason("schema", tag, f"unit {r.unit!r} does not match {expected_unit!r}", U))
            continue
        if r.value is None:
            prev = history[-2].readings.get(tag) if len(history) > 1 else None
            sev = U if prev is not None and prev.value is None else S
            reasons.append(Reason("missing_value", tag, "no value received", sev))
            continue
        if not math.isfinite(r.value):
            reasons.append(Reason("schema", tag, "telemetry value must be finite", U))
            continue
        if not math.isfinite(r.source_time_s):
            reasons.append(Reason("schema", tag, "source timestamp must be finite", U))
            continue
        age = cur.sim_time_s - r.source_time_s
        if age > 3 * period_s:
            reasons.append(Reason("freshness", tag, f"sample is {age:.0f}s old", U))
        lo, hi = LIMITS.get(metric, (float("-inf"), float("inf")))
        if not lo <= r.value <= hi:
            reasons.append(Reason("range", tag, f"{r.value:.2f} outside [{lo}, {hi}]", U))
        if metric == "state" and (not r.value.is_integer() or int(r.value) not in range(4)):
            reasons.append(Reason("schema", tag, "state must be an integer phase from 0 to 3", U))

    if len(history) > 1:
        prev_frame = history[-2]
        elapsed = cur.sim_time_s - prev_frame.sim_time_s
        if elapsed <= 0 or cur.sequence <= prev_frame.sequence:
            reasons.append(Reason("schema", "frame", "time and sequence must increase between frames", U))
        else:
            for tag, current in cur.readings.items():
                previous = prev_frame.readings.get(tag)
                if (
                    tag not in EXPECTED_TAGS
                    or previous is None
                    or current.value is None
                    or previous.value is None
                    or not math.isfinite(current.value)
                    or not math.isfinite(previous.value)
                ):
                    continue
                metric = tag.rpartition(".")[2]
                if metric in {"units_total", "defects_total"}:
                    if current.value < previous.value:
                        reasons.append(Reason("rate_of_change", tag, "monotonic counter decreased", U))
                    continue
                max_rate = MAX_RATE_PER_S.get(metric)
                if max_rate is not None and abs(current.value - previous.value) / elapsed > max_rate:
                    reasons.append(
                        Reason(
                            "rate_of_change",
                            tag,
                            f"change exceeds {max_rate:g} {UNITS[metric]}/s",
                            U,
                        )
                    )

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
        power_drift = []
        for frame in history[-DRIFT_WINDOW:]:
            if _phase(frame) != 2:
                continue
            reading = frame.readings.get(f"{m}.power_kw")
            if reading is None or reading.value is None or not math.isfinite(reading.value):
                continue
            expected = ctx.expected_power(2)[m]
            if expected > 0:
                power_drift.append((reading.value - expected) / expected)
        if len(power_drift) >= DRIFT_MIN_SAMPLES:
            avg_drift = mean(power_drift)
            if abs(avg_drift) > DRIFT_THRESHOLD:
                reasons.append(
                    Reason(
                        "windowed_drift",
                        f"{m}.power_kw",
                        f"mean active power residual {avg_drift:+.1%} over {len(power_drift)} frames",
                        U,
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
