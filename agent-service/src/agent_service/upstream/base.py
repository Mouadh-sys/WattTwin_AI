"""Contract between the agent service and the rest of WattTwin (backend, trust, optimizer...).

The agent never talks to Modbus/PLC/DB: only through this interface, which exposes
read-mostly application services. Implementations: SyntheticPlatform (tests/demo) and
HttpPlatform (future FastAPI backend).
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any


class PlatformNotFound(Exception):
    pass


class PlatformPolicyError(Exception):
    """Business rule violated at the platform side. `code` is a closed-vocabulary string."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


class Platform(ABC):
    @abstractmethod
    def experiment_exists(self, experiment_id: str) -> bool: ...

    @abstractmethod
    def get_experiment_status(self, experiment_id: str) -> dict[str, Any]: ...

    @abstractmethod
    def get_telemetry_summary(self, experiment_id: str, signal_ids: list[str], window_s: int) -> dict[str, Any]: ...

    @abstractmethod
    def get_trust_report(self, experiment_id: str) -> dict[str, Any]: ...

    @abstractmethod
    def get_twin_residuals(self, experiment_id: str) -> dict[str, Any]: ...

    @abstractmethod
    def request_extra_collection(self, experiment_id: str, duration_s: int, signal_ids: list[str]) -> dict[str, Any]: ...

    @abstractmethod
    def run_optimizer(self, experiment_id: str, objective: str, max_candidates: int) -> dict[str, Any]: ...

    @abstractmethod
    def evaluate_candidate(self, experiment_id: str, candidate_id: str) -> dict[str, Any]: ...

    @abstractmethod
    def get_candidate_results(self, experiment_id: str) -> dict[str, Any]: ...

    @abstractmethod
    def get_baseline_comparison(self, experiment_id: str, candidate_id: str) -> dict[str, Any]: ...

    def publish_recommendation(self, experiment_id: str, rec: dict[str, Any]) -> dict[str, Any]:
        """Hand a validated recommendation to the platform, which re-checks it and owns approval.
        Default: no-op (synthetic/standalone mode)."""
        return {}
