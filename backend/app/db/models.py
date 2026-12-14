"""Single persistence layer (SQLAlchemy 2.0). JSON columns keep the MVP schema small."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import JSON, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


def utcnow() -> datetime:
    return datetime.now(UTC)


class Base(DeclarativeBase):
    pass


class Experiment(Base):
    __tablename__ = "experiment"
    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    status: Mapped[str] = mapped_column(String(20), index=True)
    config: Mapped[dict[str, Any]] = mapped_column(JSON)
    config_hash: Mapped[str] = mapped_column(String(64))
    parent_id: Mapped[str | None] = mapped_column(String(40), nullable=True)
    version_n: Mapped[int] = mapped_column(Integer, default=1)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    started_at: Mapped[datetime | None] = mapped_column(nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(nullable=True)
    baseline: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    trust: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    candidates: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    recommendation: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    run_info: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)


class TelemetrySample(Base):
    """Append-only. Rep-0 baseline run only. No unlabelled number: unit, quality, source."""

    __tablename__ = "telemetry_sample"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    experiment_id: Mapped[str] = mapped_column(ForeignKey("experiment.id"), index=True)
    tag: Mapped[str] = mapped_column(String(40))
    value: Mapped[float | None] = mapped_column(Float, nullable=True)
    unit: Mapped[str] = mapped_column(String(16))
    quality: Mapped[str] = mapped_column(String(10))
    source: Mapped[str] = mapped_column(String(12))
    sim_time_s: Mapped[float] = mapped_column(Float)
    source_time_s: Mapped[float] = mapped_column(Float)
    sequence: Mapped[int] = mapped_column(Integer)
    config_hash: Mapped[str] = mapped_column(String(64))
    wall_time: Mapped[datetime] = mapped_column(default=utcnow)


class TrustAssessment(Base):
    __tablename__ = "trust_assessment"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    experiment_id: Mapped[str] = mapped_column(ForeignKey("experiment.id"), index=True)
    sim_time_s: Mapped[float] = mapped_column(Float)
    state: Mapped[str] = mapped_column(String(10))
    score: Mapped[float] = mapped_column(Float)
    action: Mapped[str] = mapped_column(String(24))
    reasons: Mapped[list[dict[str, Any]]] = mapped_column(JSON)
    model_version: Mapped[str] = mapped_column(String(32))


class AuditEvent(Base):
    """Append-only and hash-chained: hash = sha256(prev_hash + canonical content)."""

    __tablename__ = "audit_event"
    seq: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    id: Mapped[str] = mapped_column(String(24), unique=True)
    timestamp: Mapped[datetime] = mapped_column(default=utcnow)
    actor: Mapped[str] = mapped_column(String(40))
    action: Mapped[str] = mapped_column(String(200))
    experiment_id: Mapped[str] = mapped_column(String(40), default="")
    result: Mapped[str] = mapped_column(String(12))
    severity: Mapped[str] = mapped_column(String(8))
    evidence_ref: Mapped[str] = mapped_column(String(60), default="")
    details: Mapped[str] = mapped_column(Text, default="")
    prev_hash: Mapped[str] = mapped_column(String(64))
    hash: Mapped[str] = mapped_column(String(64))


class TwinModel(Base):
    """Single row (id=1): the active twin calibration and its registered hash."""

    __tablename__ = "twin_model"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    version: Mapped[str] = mapped_column(String(32))
    coeffs: Mapped[dict[str, float]] = mapped_column(JSON)
    registered_hash: Mapped[str] = mapped_column(String(64))


class SecurityEvent(Base):
    __tablename__ = "security_event"
    id: Mapped[str] = mapped_column(String(24), primary_key=True)
    timestamp: Mapped[datetime] = mapped_column(default=utcnow)
    scenario: Mapped[str] = mapped_column(String(24))
    payload: Mapped[dict[str, Any]] = mapped_column(JSON)
