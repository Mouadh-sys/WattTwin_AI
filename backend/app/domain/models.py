"""Shared domain types and the experiment configuration schema.

The JSON field names are camelCase on purpose: they match `frontend/src/types/industrial.ts`
so the dashboard can consume the API without a translation layer.
"""

from __future__ import annotations

import hashlib
import json
from enum import StrEnum
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator
from pydantic.alias_generators import to_camel

from app.domain.validator_policy import (
    DEFAULT_IDLE_SHUTDOWN_S,
    DEFAULT_MAX_DEFECT_RATE_PCT,
    DEFAULT_MAX_TEMPERATURE_C,
    DEFAULT_MIN_THROUGHPUT_UPH,
    DEFAULT_SPEED_MPS,
    IDLE_BOUNDS,
    SPEED_BOUNDS,
)

MACHINES = ("M-101", "M-102", "M-103", "M-104")
MACHINE_TYPES = {
    "M-101": "conveyor",
    "M-102": "processing",
    "M-103": "sorting",
    "M-104": "packaging",
}


class TrustState(StrEnum):
    TRUSTED = "TRUSTED"
    SUSPECT = "SUSPECT"
    UNTRUSTED = "UNTRUSTED"


class TrustAction(StrEnum):
    PROCEED = "PROCEED"
    REQUEST_MORE_DATA = "REQUEST_MORE_DATA"
    BLOCK_OPTIMIZATION = "BLOCK_OPTIMIZATION"


class Quality(StrEnum):
    GOOD = "GOOD"
    UNCERTAIN = "UNCERTAIN"
    BAD = "BAD"


class Source(StrEnum):
    SIMULATOR = "SIMULATOR"
    PLC = "PLC"
    MODEL = "MODEL"
    DERIVED = "DERIVED"


class ExperimentStatus(StrEnum):
    DRAFT = "DRAFT"
    CONFIGURED = "CONFIGURED"
    QUEUED = "QUEUED"
    RUNNING = "RUNNING"
    CANCELLING = "CANCELLING"
    COMPLETED = "COMPLETED"
    ABORTED = "ABORTED"
    FAILED = "FAILED"
    TIMED_OUT = "TIMED_OUT"
    CANCELLED = "CANCELLED"
    INTERRUPTED = "INTERRUPTED"


class CamelModel(BaseModel):
    model_config = ConfigDict(
        alias_generator=to_camel,
        populate_by_name=True,
        extra="forbid",
    )


class MachineParameters(CamelModel):
    """Operating setpoints = the two decision variables of the optimizer (report, A-09)."""

    conveyor_speed_mps: float = Field(DEFAULT_SPEED_MPS, ge=SPEED_BOUNDS[0], le=SPEED_BOUNDS[1])
    idle_shutdown_s: int = Field(DEFAULT_IDLE_SHUTDOWN_S, ge=IDLE_BOUNDS[0], le=IDLE_BOUNDS[1])


class Constraints(CamelModel):
    min_throughput_uph: float = Field(DEFAULT_MIN_THROUGHPUT_UPH, gt=0)
    max_defect_rate_pct: float = Field(DEFAULT_MAX_DEFECT_RATE_PCT, gt=0, le=100)
    max_temperature_c: float = Field(DEFAULT_MAX_TEMPERATURE_C, gt=20, le=200)
    enforce_safety_invariants: bool = True


class AttackSpec(CamelModel):
    """A synthetic telemetry attack (scenario A1). Applied to observed values only."""

    kind: Literal["bias", "freeze", "out_of_range", "drop", "dropout", "stale"]
    tag: str = Field(pattern=r"^(M-10[1-4]\.(power_kw|temperature_c|vibration_mm_s)|line\.[a-z_]+)$")
    magnitude: float = Field(0.3, ge=0.0, le=10.0)
    start_s: float = Field(0.0, ge=0.0)
    end_s: float | None = None


Scenario = Literal["normal", "sensor_spoofing", "twin_poisoning", "agent_manipulation"]
Objective = Literal["min_total_energy", "min_energy_per_unit", "energy_throughput_tradeoff"]


class ExperimentConfig(CamelModel):
    name: str = Field(min_length=1, max_length=120)
    description: str = Field("", max_length=1000)
    version: str = Field("v1", max_length=32)
    scenario: Scenario = "normal"
    production_target: int = Field(250, gt=0, le=1_000_000)
    simulation_duration_sec: int = Field(3600, ge=300, le=86_400)
    objective: Objective = "min_energy_per_unit"
    constraints: Constraints = Field(default_factory=Constraints)
    machine_parameters: MachineParameters = Field(default_factory=MachineParameters)
    random_seed: int = Field(42, ge=0, le=2**31 - 1)
    time_step_s: float = Field(5.0, ge=1.0, le=60.0)
    sample_period_s: float = Field(30.0, ge=5.0, le=600.0)
    repeats: int = Field(5, ge=1, le=10)
    attack: AttackSpec | None = None

    @model_validator(mode="after")
    def _check_steps(self) -> ExperimentConfig:
        if self.sample_period_s < self.time_step_s:
            raise ValueError("samplePeriodS must be >= timeStepS")
        if self.sample_period_s * 10 > self.simulation_duration_sec:
            raise ValueError("simulation too short: need at least 10 telemetry samples")
        return self

    @property
    def demand_uph(self) -> float:
        """Production load in units/hour implied by target and duration."""
        return self.production_target / self.simulation_duration_sec * 3600.0


def canonical_json(payload: Any) -> str:
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)


def sha256_hex(payload: Any) -> str:
    return hashlib.sha256(canonical_json(payload).encode()).hexdigest()


def config_hash(config: ExperimentConfig) -> str:
    """Hash of everything that influences a run. Frozen once the experiment is CONFIGURED."""
    return sha256_hex(config.model_dump(by_alias=True, mode="json"))
