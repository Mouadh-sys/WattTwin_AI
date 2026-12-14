"""FakePlant: seeded, deterministic Python plant implementing `SimulatorAdapter`.

Truth = phase-based process model (`process_model.TRUTH`) + random gaps + demand fluctuation +
thermal lag + sensor noise. Energy KPIs integrate the noise-free true power (the TRUTH path /
virtual energy meter); observed tags carry sensor noise and, later, injected attacks (FIELD path).
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

from app.domain.adapter import PlantOutcome, TagValue, plc_clamp
from app.domain.models import MACHINES, MachineParameters, sha256_hex
from app.domain.process_model import (
    PH_ACTIVE,
    PH_IDLE,
    PH_STANDBY,
    PH_STARTUP,
    TRUTH,
    ModelCoeffs,
    machine_power,
    rate_active,
)


@dataclass(frozen=True)
class PlantSpec:
    version: str = "fakeplant-0.2.0"
    truth: ModelCoeffs = TRUTH
    sensor_noise_rel: float = 0.01
    temp_noise_c: float = 0.3
    vib_noise: float = 0.05
    speed_noise_rel: float = 0.005
    demand_ar: float = 0.8
    demand_sigma: float = 0.015
    thermal_tau_s: float = 60.0
    vib_base: tuple[float, ...] = (0.6, 1.2, 0.9, 0.7)
    vib_k: tuple[float, ...] = (1.8, 2.4, 1.5, 1.1)
    watchdog_s: float = 120.0  # no heartbeat for this long -> PLC reverts to safe setpoints
    safe_setpoints: tuple[float, int] = (0.8, 120)


class FakePlant:
    def __init__(self, spec: PlantSpec | None = None) -> None:
        self.spec = spec or PlantSpec()
        self.version = self.spec.version
        self._sp: MachineParameters | None = None
        self._demand = 0.0
        self._clamped = False
        self._trips = 0

    def prepare(self, setpoints: MachineParameters, demand_uph: float) -> None:
        self._sp, self._clamped = plc_clamp(setpoints)
        self._demand = demand_uph

    def reset(self, seed: int) -> str:
        if self._sp is None:
            raise RuntimeError("prepare() must be called before reset()")
        c = self.spec.truth
        proc_ss, sens_ss = np.random.SeedSequence(seed).spawn(2)
        self._rng = np.random.default_rng(proc_ss)
        self._rng_s = np.random.default_rng(sens_ss)
        self._t = 0.0
        self._last_hb = 0.0
        self._trips = 0
        self._noise = 0.0
        self._units_f, self._units, self._defects = 0.0, 0, 0
        self._energy = dict.fromkeys(MACHINES, 0.0)
        self._idle_energy = 0.0
        self._cycle_start = 0.0
        self._prev_shutdown = False
        self._new_gap()
        self._phase, self._thr, self._util = PH_ACTIVE, 0.0, 0.0
        p0 = machine_power(c, PH_ACTIVE, self._sp.conveyor_speed_mps, 0.8)
        self._temp = {m: c.ambient_c + c.temp_per_kw * p0[m] for m in MACHINES}
        self._max_temp = dict(self._temp)
        self._power = p0
        return sha256_hex([seed, self._sp.model_dump(), 0, 0, 0])[:16]

    def _new_gap(self) -> None:
        c = self.spec.truth
        a, b = (1 - c.gap_spread) * c.gap_mean_s, (1 + c.gap_spread) * c.gap_mean_s
        self._gap = float(self._rng.uniform(a, b))
        assert self._sp is not None
        self._shutdown = self._gap > self._sp.idle_shutdown_s

    def _phase_at(self, tm: float) -> int:
        c, sp = self.spec.truth, self._sp
        assert sp is not None
        while tm >= self._cycle_start + c.active_s + self._gap:
            self._cycle_start += c.active_s + self._gap
            self._prev_shutdown = self._shutdown
            self._new_gap()
        off = tm - self._cycle_start
        if off < c.active_s:
            return PH_STARTUP if (self._prev_shutdown and off < c.startup_s) else PH_ACTIVE
        return PH_IDLE if off - c.active_s < sp.idle_shutdown_s else PH_STANDBY

    def heartbeat(self) -> None:
        self._last_hb = self._t

    def step(self, simulated_seconds: float) -> None:
        dt, sp, c = simulated_seconds, self.spec, self.spec.truth
        assert self._sp is not None
        if self._t - self._last_hb > sp.watchdog_s:  # watchdog: fall back to safe setpoints
            safe = MachineParameters(conveyor_speed_mps=sp.safe_setpoints[0], idle_shutdown_s=sp.safe_setpoints[1])
            if self._sp != safe:
                self._sp, self._trips = safe, self._trips + 1
        self._phase = self._phase_at(self._t + dt / 2)
        self._t += dt
        self._noise = sp.demand_ar * self._noise + float(self._rng.normal(0.0, sp.demand_sigma))
        v = self._sp.conveyor_speed_mps
        cap = c.cap_uph_per_mps * v
        self._thr = min(rate_active(c, self._demand * (1.0 + self._noise)), cap) if self._phase == PH_ACTIVE else 0.0
        self._util = self._thr / cap
        self._power = machine_power(c, self._phase, v, self._util)
        self._units_f += self._thr * dt / 3600.0
        new = int(math.floor(self._units_f)) - self._units
        if new > 0:
            p = c.defect_base + c.defect_speed * max(0.0, v - 1.0)
            p += c.defect_restart if self._prev_shutdown else 0.0
            self._defects += int(self._rng.binomial(new, min(p, 1.0)))
            self._units += new
        alpha = 1.0 - math.exp(-dt / sp.thermal_tau_s)
        for m in MACHINES:
            self._energy[m] += self._power[m] * dt / 3600.0
            target = c.ambient_c + c.temp_per_kw * self._power[m]
            self._temp[m] += (target - self._temp[m]) * alpha
            self._max_temp[m] = max(self._max_temp[m], self._temp[m])
        if self._phase in (PH_IDLE, PH_STANDBY):
            self._idle_energy += sum(self._power.values()) * dt / 3600.0

    def read_tags(self) -> dict[str, TagValue]:
        sp, rng = self.spec, self._rng_s
        assert self._sp is not None
        active = self._phase == PH_ACTIVE
        tags: dict[str, TagValue] = {}
        for i, m in enumerate(MACHINES):
            power = self._power[m] * (1.0 + float(rng.normal(0.0, sp.sensor_noise_rel)))
            temp = self._temp[m] + float(rng.normal(0.0, sp.temp_noise_c))
            vib = sp.vib_base[i] + sp.vib_k[i] * (self._util * self._sp.conveyor_speed_mps if active else 0.1)
            vib += float(rng.normal(0.0, sp.vib_noise))
            tags[f"{m}.power_kw"] = TagValue(power, "kW")
            tags[f"{m}.temperature_c"] = TagValue(temp, "degC")
            tags[f"{m}.vibration_mm_s"] = TagValue(max(0.0, vib), "mm/s")
        v = self._sp.conveyor_speed_mps if active else 0.0
        tags["line.speed_mps"] = TagValue(
            abs(v * (1.0 + float(rng.normal(0.0, sp.speed_noise_rel))) + float(rng.normal(0.0, 0.002))),
            "m/s",
        )
        tags["line.state"] = TagValue(float(self._phase), "enum")
        tags["line.throughput_uph"] = TagValue(
            self._thr * (1.0 + float(rng.normal(0.0, sp.sensor_noise_rel))), "units/h"
        )
        tags["line.units_total"] = TagValue(float(self._units), "units")
        tags["line.defects_total"] = TagValue(float(self._defects), "units")
        return tags

    def stop(self) -> PlantOutcome:
        return PlantOutcome(
            duration_s=self._t,
            total_energy_kwh=sum(self._energy.values()),
            idle_energy_kwh=self._idle_energy,
            energy_by_machine_kwh=dict(self._energy),
            units_total=self._units,
            defective_units=self._defects,
            max_temperature_c=max(self._max_temp.values()),
            max_temperature_by_machine_c=dict(self._max_temp),
            plc_clamped=self._clamped,
            watchdog_trips=self._trips,
        )
