"""Scenario A1 (sensor falsification) and A2 (twin poisoning) injectors.

Synthetic, applied only inside the isolated simulation. A1 alters *observed* readings, never
the plant truth, so KPIs computed from plant outcome remain evidence.
"""

from __future__ import annotations

from dataclasses import replace

from app.domain.models import AttackSpec, Quality
from app.domain.process_model import ModelCoeffs
from app.domain.telemetry import Frame

POISON_FIELDS = ("dyn_kw_1", "dyn_kw_2", "dyn_kw_3", "dyn_kw_4")


def default_attack(scenario: str, duration_s: float) -> AttackSpec | None:
    if scenario == "sensor_spoofing":
        return AttackSpec(kind="bias", tag="M-102.power_kw", magnitude=0.30, start_s=duration_s * 0.5)
    return None


class SensorAttack:
    def __init__(self, spec: AttackSpec) -> None:
        self.spec = spec
        self._held: float | None = None
        self._last_clean: float | None = None

    def active(self, t: float) -> bool:
        s = self.spec
        return t >= s.start_s and (s.end_s is None or t <= s.end_s)

    def apply(self, frame: Frame) -> Frame:
        s = self.spec
        r = frame.readings.get(s.tag)
        if r is None or r.value is None:
            return frame
        if not self.active(frame.sim_time_s):
            self._last_clean = r.value
            return frame
        v = r.value
        new = r
        if s.kind == "bias":
            new = replace(r, value=v * (1.0 + s.magnitude))
        elif s.kind == "drop":
            new = replace(r, value=v * (1.0 - s.magnitude))
        elif s.kind == "out_of_range":
            new = replace(r, value=v * 10.0 + 100.0)
        elif s.kind == "freeze":
            if self._held is None:
                self._held = self._last_clean if self._last_clean is not None else v
            new = replace(r, value=self._held)
        elif s.kind == "dropout":
            new = replace(r, value=None, quality=Quality.BAD)
        elif s.kind == "stale":
            lag = max(s.magnitude, 1.0) * 100.0
            new = replace(r, source_time_s=frame.sim_time_s - lag)
        frame.readings[s.tag] = new
        return frame


def poison_coeffs(coeffs: ModelCoeffs, factor: float) -> ModelCoeffs:
    """A2: scale the dynamic-power calibration constants of the twin."""
    return coeffs.scaled(factor, POISON_FIELDS)
