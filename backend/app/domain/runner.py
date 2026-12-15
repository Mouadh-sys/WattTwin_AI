"""Experiment runner: prepare -> reset -> step/collect -> stop, with trust evaluation."""

from __future__ import annotations

import math
import os
import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from statistics import mean, pstdev

from app.domain.attacks import SensorAttack
from app.domain.models import (
    MACHINES,
    AttackSpec,
    ExperimentConfig,
    MachineParameters,
    Quality,
)
from app.domain.oip_plant import make_plant
from app.domain.plant import FakePlant
from app.domain.process_model import ModelCoeffs
from app.domain.telemetry import Frame, Reading
from app.domain.trust import DRIFT_WINDOW, TWIN_COEFFS, TrustContext, TrustDecision, assess


@dataclass
class RunResult:
    seed: int
    kpis: dict[str, float]
    frames: list[Frame] = field(default_factory=list)
    decisions: list[TrustDecision] = field(default_factory=list)
    plant_version: str = ""
    duration_s: float = 0.0


class ExperimentCancelled(Exception):
    """Raised when an experiment cancellation request reaches the simulation loop."""


def run_once(
    config: ExperimentConfig,
    setpoints: MachineParameters,
    seed: int,
    attack: AttackSpec | None = None,
    keep_frames: bool = True,
    twin: ModelCoeffs = TWIN_COEFFS,
    stall_after_s: float | None = None,
    use_oip: bool = True,
    cancel_event: threading.Event | None = None,
    progress_callback: Callable[[float], None] | None = None,
    duration_s: float | None = None,
) -> RunResult:
    run_duration_s = duration_s if duration_s is not None else config.simulation_duration_sec
    if run_duration_s <= 0:
        raise ValueError("run duration must be positive")
    plant = make_plant(run_duration_s) if use_oip else FakePlant()
    plant.prepare(setpoints, config.demand_uph)
    plant.reset(seed)
    if duration_s is None:
        dt, period = config.time_step_s, config.sample_period_s
        n_steps = int(run_duration_s // dt)
    else:
        n_steps = max(1, math.ceil(run_duration_s / config.time_step_s))
        dt = run_duration_s / n_steps
        period = min(config.sample_period_s, max(dt, run_duration_s / 10))
    ctx = TrustContext(setpoints, config.demand_uph, period, twin)
    injector = SensorAttack(attack) if attack else None

    frames: list[Frame] = []
    decisions: list[TrustDecision] = []
    per_sample = max(1, round(period / dt))
    progress_interval = max(1, n_steps // 100)
    obs_power_kwh = 0.0

    for i in range(1, n_steps + 1):
        if cancel_event and cancel_event.is_set():
            raise ExperimentCancelled
        plant.step(dt)
        if not (stall_after_s is not None and i * dt > stall_after_s):
            plant.heartbeat()
        if i % per_sample:
            continue
        t = i * dt
        tags = plant.read_tags()
        frame = Frame(t, len(frames), {k: Reading(v.value, t, v.unit, Quality.GOOD) for k, v in tags.items()})
        if injector:
            frame = injector.apply(frame)
        frames.append(frame)
        decisions.append(assess(frames[-DRIFT_WINDOW:], ctx))
        obs_power_kwh += (
            sum(r.value for m in MACHINES if (r := frame.readings[f"{m}.power_kw"]).value is not None) * period / 3600.0
        )
        if progress_callback and i % progress_interval == 0:
            progress_callback(i / n_steps)

    if cancel_event and cancel_event.is_set():
        raise ExperimentCancelled

    o = plant.stop()
    hours = o.duration_s / 3600.0
    conforming = o.conforming_units
    kpis = {
        "totalEnergyKwh": o.total_energy_kwh,
        "observedEnergyKwh": obs_power_kwh,
        "idleEnergyKwh": o.idle_energy_kwh,
        "idleEnergySharePct": 100.0 * o.idle_energy_kwh / o.total_energy_kwh,
        "unitsTotal": float(o.units_total),
        "conformingUnits": float(conforming),
        "defectiveUnits": float(o.defective_units),
        "throughputUph": o.units_total / hours,
        "defectRatePct": 100.0 * o.defective_units / max(1, o.units_total),
        "qualityRatePct": 100.0 * conforming / max(1, o.units_total),
        "energyPerUnitKwh": o.total_energy_kwh / conforming if conforming else math.inf,
        "maxTemperatureC": o.max_temperature_c,
        "watchdogTrips": float(o.watchdog_trips),
        "plcClamped": float(o.plc_clamped),
    }
    return RunResult(seed, kpis, frames if keep_frames else [], decisions, plant.version, o.duration_s)


def aggregate(results: list[RunResult]) -> dict[str, dict[str, float]]:
    """Mean and standard deviation across repeated runs (seeds)."""
    out: dict[str, dict[str, float]] = {}
    for key in results[0].kpis:
        vals = [r.kpis[key] for r in results]
        out[key] = {"mean": mean(vals), "std": pstdev(vals) if len(vals) > 1 else 0.0}
    return out


def run_repeats(
    config: ExperimentConfig,
    setpoints: MachineParameters,
    seeds: list[int],
    attack: AttackSpec | None = None,
    keep_first_frames: bool = False,
    twin: ModelCoeffs = TWIN_COEFFS,
    cancel_event: threading.Event | None = None,
    progress_callback: Callable[[float], None] | None = None,
) -> list[RunResult]:
    """Repeated seeded runs; with the OIP plant they run in parallel (one headless process each)."""
    from concurrent.futures import ThreadPoolExecutor

    def one(i_seed: tuple[int, int]) -> RunResult:
        i, seed = i_seed

        def report_run_progress(run_progress: float) -> None:
            if progress_callback:
                progress_callback((i + run_progress) / len(seeds))

        return run_once(
            config,
            setpoints,
            seed,
            attack,
            keep_frames=(keep_first_frames and i == 0),
            twin=twin,
            cancel_event=cancel_event,
            progress_callback=report_run_progress,
        )

    if os.environ.get("WATTTWIN_PLANT", "fake").lower() != "oip" or len(seeds) == 1:
        return [one(x) for x in enumerate(seeds)]
    with ThreadPoolExecutor(max_workers=len(seeds)) as ex:
        return list(ex.map(one, enumerate(seeds)))
