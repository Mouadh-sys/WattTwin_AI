"""Telemetry frames: what the collector stores. Every value carries provenance."""

from __future__ import annotations

from dataclasses import dataclass, field

from app.domain.models import Quality, Source

UNITS = {
    "power_kw": "kW",
    "temperature_c": "degC",
    "vibration_mm_s": "mm/s",
    "speed_mps": "m/s",
    "state": "enum",
    "throughput_uph": "units/h",
    "units_total": "units",
    "defects_total": "units",
}

COUNTER_TAGS = ("line.units_total", "line.defects_total")
CONTINUOUS_SUFFIXES = ("power_kw", "temperature_c", "vibration_mm_s")


@dataclass(frozen=True)
class Reading:
    value: float | None
    source_time_s: float
    unit: str
    quality: Quality = Quality.GOOD
    source: Source = Source.SIMULATOR


@dataclass
class Frame:
    """One sampling instant: collection time plus one reading per tag."""

    sim_time_s: float
    sequence: int
    readings: dict[str, Reading] = field(default_factory=dict)
