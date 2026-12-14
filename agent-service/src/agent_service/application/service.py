"""AgentService: run lifecycle, recommendation store, human decision. Framework-agnostic."""

from __future__ import annotations

import logging
import re
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from ..application.agent import AgentRunner
from ..core.config import Settings
from ..core.errors import ConflictError, ForbiddenError, NotFoundError, PolicyError
from ..core.sanitize import sanitize_text
from ..governance.auth import Principal, authorize
from ..governance.gateway import RunSession, ToolGateway
from ..governance.output_validator import OutputValidator
from ..llm import build_llm
from ..persistence.db import Database, utcnow
from ..upstream import SyntheticPlatform
from ..upstream.base import Platform

log = logging.getLogger("agent_service.service")
EXP_RE = re.compile(r"exp_[a-z0-9_]{1,40}")
TERMINAL = {"AWAITING_HUMAN", "COMPLETED_WITH_FINDINGS", "BLOCKED_BY_TRUST", "FAILED", "INCOMPLETE", "TIMEOUT",
            "LLM_ERROR", "TOKEN_BUDGET_EXCEEDED", "ABORTED_POLICY_ABUSE"}


class AgentService:
    def __init__(self, settings: Settings, db: Database | None = None, platform: Platform | None = None) -> None:
        self.settings = settings
        self.db = db or Database(settings.db_path)
        self.platform = platform or self._build_platform(settings)
        self.gateway = ToolGateway(self.platform, self.db, settings)
        self.validator = OutputValidator(self.platform)
        self.gateway.local_handlers = {"submit_findings": self._submit_findings, "submit_recommendation": self._submit_recommendation}
        self._active: set[str] = set()
        self._lock = threading.Lock()
        self._pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="agent-run")

    @staticmethod
    def _build_platform(s: Settings) -> Platform:
        if s.platform_mode == "synthetic":
            return SyntheticPlatform()
        from ..upstream.http_platform import HttpPlatform
        return HttpPlatform(s.platform_url, s.platform_token, s.tool_timeout_s)

    # ------------------------------------------------------------------ runs
    def create_run(self, who: Principal, experiment_id: str, task: str = "optimize", llm: str = "mock",
                   operator_note: str | None = None) -> dict[str, Any]:
        authorize(who, "runs:create")
        if task not in ("optimize", "investigate"):
            raise PolicyError("bad task", code="BAD_TASK")
        if not EXP_RE.fullmatch(experiment_id) or not self.platform.experiment_exists(experiment_id):
            raise NotFoundError("experiment not found")
        if llm.startswith("mock") and not self.settings.allow_mock_llm:
            raise ForbiddenError("mock LLMs disabled", code="MOCK_DISABLED")
        build_llm(llm, self.settings)  # fail fast on bad spec/config
        with self._lock:
            if experiment_id in self._active:
                raise ConflictError("a run is already active for this experiment", code="RUN_ACTIVE")
            self._active.add(experiment_id)
        run = {"run_id": "run_" + uuid.uuid4().hex[:10], "experiment_id": experiment_id, "task": task, "llm": llm,
               "status": "PENDING", "requested_by": who.id, "created_at": utcnow(),
               "operator_note": sanitize_text(operator_note, 300)[0] if operator_note else None}
        self.db.save_run(run)
        self.db.append_audit(actor_type=who.type, actor_id=who.id, event_type="RUN_CREATED", outcome="OK",
                             run_id=run["run_id"], experiment_id=experiment_id, details={"task": task, "llm": llm})
        return run

    def start_async(self, run_id: str) -> None:
        self._pool.submit(self.execute_run, run_id)

    def execute_run(self, run_id: str) -> dict[str, Any]:
        run = self.db.get_run(run_id)
        if run is None:
            raise NotFoundError("run not found")
        exp = run["experiment_id"]
        t0 = time.monotonic()
        s = RunSession(run_id=run_id, task=run["task"], actor_id="agent_v1", experiment_id=exp,
                       max_tool_calls=self.settings.max_tool_calls, deadline=t0 + self.settings.run_timeout_s)
        try:
            run["status"] = "RUNNING"
            self.db.save_run(run)
            self.db.append_audit(actor_type="system", actor_id="agent_runner", event_type="RUN_STARTED", outcome="OK",
                                 run_id=run_id, experiment_id=exp)
            summary = AgentRunner(self.gateway, build_llm(run["llm"], self.settings), self.settings).run(s, run.get("operator_note"))
            status = summary["status"]
            if status == "COMPLETED":
                kind = (s.outcome or {}).get("kind")
                if kind == "recommendation":
                    status = "AWAITING_HUMAN"
                else:
                    status = "COMPLETED_WITH_FINDINGS" if s.gate == "OPEN" else "BLOCKED_BY_TRUST"
            run.update(summary, status=status, gate_final=s.gate, tool_calls=len(s.calls), denied_calls=s.denials,
                       outcome=s.outcome, duration_s=round(time.monotonic() - t0, 3), finished_at=utcnow())
        except Exception as e:  # never leak details to clients
            run.update(status="FAILED", error=type(e).__name__, finished_at=utcnow())
        finally:
            self.db.save_run(run)
            self.db.append_audit(actor_type="system", actor_id="agent_runner", event_type="RUN_FINISHED",
                                 outcome="OK" if run["status"] in TERMINAL - {"FAILED"} else "ERROR",
                                 run_id=run_id, experiment_id=exp, reason_code=run["status"])
            with self._lock:
                self._active.discard(exp)
        return run

    def run_sync(self, who: Principal, experiment_id: str, task: str = "optimize", llm: str = "mock",
                 operator_note: str | None = None) -> dict[str, Any]:
        run = self.create_run(who, experiment_id, task, llm, operator_note)
        return self.execute_run(run["run_id"])

    # ------------------------------------------------------------------ local (submit_*) tools
    def _submit_findings(self, s: RunSession, args: dict[str, Any]) -> dict[str, Any]:
        s.outcome = self.validator.validate_findings(s, args)
        s.submitted = True
        return {"accepted": True, "kind": "findings", "observed_trust_state": s.outcome["observed_trust_state"]}

    def _submit_recommendation(self, s: RunSession, args: dict[str, Any]) -> dict[str, Any]:
        rec = self.validator.validate_recommendation(s, args)
        self.db.save_recommendation(rec)
        s.outcome = {"kind": "recommendation", "recommendation_id": rec["recommendation_id"]}
        s.submitted = True
        try:  # the platform re-validates and owns approval; failure must not hide the local record
            self.platform.publish_recommendation(rec["experiment_id"], rec)
            published = "OK"
        except Exception as exc:
            published = "PUBLISH_FAILED"
            log.warning("publish_recommendation failed: %s", exc)
        self.db.append_audit(actor_type="system", actor_id="output_validator", event_type="RECOMMENDATION_CREATED",
                             outcome=published, run_id=s.run_id, experiment_id=s.experiment_id, result_ref=rec["recommendation_id"])
        return {"accepted": True, "kind": "recommendation", "recommendation_id": rec["recommendation_id"], "status": "PENDING_HUMAN"}

    # ------------------------------------------------------------------ reads
    def get_run(self, who: Principal, run_id: str) -> dict[str, Any]:
        authorize(who, "runs:read")
        run = self.db.get_run(run_id)
        if run is None:
            raise NotFoundError("run not found")
        return run

    def list_runs(self, who: Principal) -> list[dict[str, Any]]:
        authorize(who, "runs:read")
        return self.db.list_runs()

    def get_tool_calls(self, who: Principal, run_id: str) -> list[dict[str, Any]]:
        self.get_run(who, run_id)
        return self.db.list_tool_calls(run_id)

    def get_recommendation(self, who: Principal, rid: str) -> dict[str, Any]:
        authorize(who, "recs:read")
        rec = self.db.get_recommendation(rid)
        if rec is None:
            raise NotFoundError("recommendation not found")
        return rec

    def list_recommendations(self, who: Principal, status: str | None = None) -> list[dict[str, Any]]:
        authorize(who, "recs:read")
        return self.db.list_recommendations(status)

    def audit(self, who: Principal, run_id: str | None = None, limit: int = 200) -> list[dict[str, Any]]:
        authorize(who, "audit:read")
        return self.db.list_audit(run_id, min(limit, 1000))

    def verify_audit(self, who: Principal) -> dict[str, Any]:
        authorize(who, "audit:read")
        return self.db.verify_audit_chain()

    def reset_synthetic(self, who: Principal) -> None:
        authorize(who, "synthetic:reset")
        if not isinstance(self.platform, SyntheticPlatform) or self.settings.env == "production":
            raise ForbiddenError("only available with the synthetic platform", code="NOT_SYNTHETIC")
        self.platform.reset()

    # ------------------------------------------------------------------ human decision
    def decide(self, who: Principal, rid: str, decision: str, rationale: str) -> dict[str, Any]:
        """Separate backend authorization step: only a human approver; the agent cannot reach this."""
        authorize(who, "recs:decide")
        rec = self.db.get_recommendation(rid)
        if rec is None:
            raise NotFoundError("recommendation not found")
        if decision not in ("APPROVED", "REJECTED"):
            raise PolicyError("bad decision", code="BAD_DECISION")
        rationale, _ = sanitize_text(rationale, 500)
        if len(rationale) < 10:
            raise PolicyError("a justified rationale (>= 10 chars) is required", code="RATIONALE_REQUIRED")
        if rec["status"] != "PENDING_HUMAN":
            raise ConflictError("recommendation already decided", code="ALREADY_DECIDED")
        if decision == "APPROVED":  # re-verify the world has not changed since the agent ran
            exp = rec["experiment_id"]
            trusted = self.platform.get_trust_report(exp)["overall_state"] == "TRUSTED"
            cand = next((c for c in self.platform.get_candidate_results(exp)["candidates"] if c["candidate_id"] == rec["selected_candidate_id"]), None)
            if not trusted or cand is None or cand["validation"]["status"] != "ACCEPTED":
                self.db.append_audit(actor_type=who.type, actor_id=who.id, event_type="APPROVAL_DECISION", outcome="DENIED",
                                     run_id=rec["run_id"], experiment_id=exp, result_ref=rid, reason_code="PRECONDITIONS_CHANGED")
                raise ForbiddenError("trust or validation changed since the recommendation was produced", code="PRECONDITIONS_CHANGED")
        d = {"decision_id": "dec_" + uuid.uuid4().hex[:10], "recommendation_id": rid, "user_id": who.id,
             "decision": decision, "rationale": rationale, "ts": utcnow()}
        if not self.db.save_decision(d):
            raise ConflictError("recommendation already decided", code="ALREADY_DECIDED")
        rec.update(status=decision, decided_by=who.id, decided_at=d["ts"], decision_rationale=rationale)
        if decision == "APPROVED":
            rec["handoff"] = {"consumer": "experiment_runner", "scope": "SIMULATION_ONLY",
                              "parameters": rec["parameters"], "note": "This service never writes to the PLC."}
        self.db.save_recommendation(rec)
        self.db.append_audit(actor_type=who.type, actor_id=who.id, event_type="APPROVAL_DECISION", outcome=decision,
                             run_id=rec["run_id"], experiment_id=rec["experiment_id"], result_ref=rid)
        return rec
