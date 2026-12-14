"""HttpPlatform: talks to the future WattTwin FastAPI backend (application services only).

Implemented by the backend under /api/v1/agent-gateway/ (service token). The backend re-checks
every recommendation and is the only approval authority. Covered by the live contract test
(`tests/test_live_contract.py` at the repo root).
Never point this at Modbus/PLC: the agent service has no such code path.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from typing import Any

from .base import Platform, PlatformNotFound, PlatformPolicyError


class HttpPlatform(Platform):
    def __init__(self, base_url: str, token: str, timeout: int = 10) -> None:
        if not base_url or not token:
            raise ValueError("platform_url and platform_token are required for http mode")
        self.base, self.token, self.timeout = base_url.rstrip("/") + "/api/v1/agent-gateway", token, timeout

    def _req(self, method: str, path: str, body: dict[str, Any] | None = None) -> dict[str, Any]:
        req = urllib.request.Request(self.base + path, method=method, data=json.dumps(body).encode() if body is not None else None,
                                     headers={"authorization": f"Bearer {self.token}", "content-type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                return json.loads(r.read())
        except urllib.error.HTTPError as e:
            if e.code == 404:
                raise PlatformNotFound(path) from e
            if e.code in (409, 422):
                try:
                    code = str(json.loads(e.read()).get("code", "POLICY_DENIED"))
                except ValueError:
                    code = "POLICY_DENIED"
                raise PlatformPolicyError(code) from e
            raise

    def experiment_exists(self, experiment_id: str) -> bool:
        try:
            self._req("GET", f"/experiments/{experiment_id}/status")
            return True
        except PlatformNotFound:
            return False

    def get_experiment_status(self, e: str) -> dict[str, Any]:
        return self._req("GET", f"/experiments/{e}/status")

    def get_telemetry_summary(self, e: str, signal_ids: list[str], window_s: int) -> dict[str, Any]:
        return self._req("POST", f"/experiments/{e}/telemetry-summary", {"signal_ids": signal_ids, "window_s": window_s})

    def get_trust_report(self, e: str) -> dict[str, Any]:
        return self._req("GET", f"/experiments/{e}/trust")

    def get_twin_residuals(self, e: str) -> dict[str, Any]:
        return self._req("GET", f"/experiments/{e}/twin-residuals")

    def request_extra_collection(self, e: str, duration_s: int, signal_ids: list[str]) -> dict[str, Any]:
        return self._req("POST", f"/experiments/{e}/extra-collection", {"duration_s": duration_s, "signal_ids": signal_ids})

    def run_optimizer(self, e: str, objective: str, max_candidates: int) -> dict[str, Any]:
        return self._req("POST", f"/experiments/{e}/optimize", {"objective": objective, "max_candidates": max_candidates})

    def evaluate_candidate(self, e: str, candidate_id: str) -> dict[str, Any]:
        return self._req("POST", f"/experiments/{e}/candidates/{candidate_id}/evaluate")

    def get_candidate_results(self, e: str) -> dict[str, Any]:
        return self._req("GET", f"/experiments/{e}/candidates")

    def get_baseline_comparison(self, e: str, candidate_id: str) -> dict[str, Any]:
        return self._req("GET", f"/experiments/{e}/candidates/{candidate_id}/comparison")

    def publish_recommendation(self, e: str, rec: dict[str, Any]) -> dict[str, Any]:
        return self._req("POST", f"/experiments/{e}/agent-recommendation", {
            "candidate_id": rec["selected_candidate_id"], "run_id": rec["run_id"],
            "recommendation_id": rec["recommendation_id"], "narrative": rec["narrative"][:1500],
            "claims": [{"claim_id": c["claim_id"], "text": c["text"], "value": c["value"],
                        "source_tool": c["source_tool"]} for c in rec["claims"]],
            "assumptions": rec["assumptions"], "limitations": rec["limitations"]})
