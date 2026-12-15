"""Simulator adapter contract (system-overview 5.1 / report appendix B).

The backend only knows this protocol. `FakePlant` implements it in pure Python so the whole
platform runs and is tested without the Open Industry Project loop (P0-07b). A runner-backed
adapter (JSON over HTTP/stdio, ADR-0004) must satisfy the same protocol and contract tests.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from app.domain.models import MachineParameters
from app.domain.validator_policy import IDLE_BOUNDS, SPEED_BOUNDS


@dataclass(frozen=True)
class TagValue:
    value: float
    unit: str


@dataclass(frozen=True)
class PlantOutcome:
    duration_s: float
    total_energy_kwh: float
    idle_energy_kwh: float
    energy_by_machine_kwh: dict[str, float]
    units_total: int
    defective_units: int
    max_temperature_c: float
    max_temperature_by_machine_c: dict[str, float]
    plc_clamped: bool = False
    watchdog_trips: int = 0
    state_hash: str = ""

    @property
    def conforming_units(self) -> int:
        return self.units_total - self.defective_units


def plc_clamp(sp: MachineParameters) -> tuple[MachineParameters, bool]:
    """Last line of defence (report 5.5): the PLC refuses out-of-range setpoints."""
    v = min(max(sp.conveyor_speed_mps, SPEED_BOUNDS[0]), SPEED_BOUNDS[1])
    d = min(max(sp.idle_shutdown_s, IDLE_BOUNDS[0]), IDLE_BOUNDS[1])
    return (
        MachineParameters(conveyor_speed_mps=v, idle_shutdown_s=d),
        (v, d) != (sp.conveyor_speed_mps, sp.idle_shutdown_s),
    )


class SimulatorAdapter(Protocol):
    version: str

    def prepare(self, setpoints: MachineParameters, demand_uph: float) -> None: ...

    def reset(self, seed: int) -> str: ...  # returns the initial-state hash (golden-state check)

    def step(self, simulated_seconds: float) -> None: ...

    def heartbeat(self) -> None: ...  # control-loop liveness (simulated PLC watchdog)

    def read_tags(self) -> dict[str, TagValue]: ...

    def stop(self) -> PlantOutcome: ...
