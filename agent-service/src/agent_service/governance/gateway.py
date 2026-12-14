"""ToolGateway: the single enforcement point between an agent (in-process or via MCP) and the platform.

Every call goes through, in order:
  allow-list -> role -> budgets/deadline -> experiment scope -> strict schema ->
  fresh trust-gate + state machine -> execution with timeout -> sanitisation/size cap ->
  provenance envelope -> persisted tool-call record + hash-chained audit event.
Denials are returned as envelopes with closed-vocabulary reason codes (never free text).
"""

from __future__ import annotations

import logging
import threading
import time
import uuid
from collections import Counter
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutTimeout
from dataclasses import dataclass, field
from typing import Any

from ..core.config import Settings
from ..core.errors import AgentServiceError, SchemaError
from ..core.sanitize import sanitize_payload
from ..core.state import (
    GATE_BLOCKED,
    GATE_OPEN,
    GATE_SUSPENDED,
    GATE_UNKNOWN,
    allowed_tools,
)
from ..core.validation import validate
from ..governance.tools import CATALOG, ToolSpec
from ..persistence.db import Database, canonical, sha256_hex, utcnow
from ..upstream.base import Platform, PlatformNotFound, PlatformPolicyError

log = logging.getLogger("agent_service.gateway")
PRODUCERS = {
    "get_experiment_status": "experiment_service", "get_telemetry_summary": "telemetry_service",
    "get_trust_report": "trust_engine", "get_twin_residuals": "digital_twin",
    "request_extra_collection": "experiment_runner", "run_optimizer": "optimizer",
    "get_candidate_results": "independent_validator", "evaluate_candidate": "experiment_runner",
    "get_baseline_comparison": "comparison_service", "submit_findings": "output_validator",
    "submit_recommendation": "output_validator",
}
_GATE_OF = {"TRUSTED": GATE_OPEN, "SUSPECT": GATE_SUSPENDED, "UNTRUSTED": GATE_BLOCKED}


class OutputRejected(AgentServiceError):
    code = "OUTPUT_REJECTED"

    def __init__(self, problems: list[str]) -> None:
        super().__init__(",".join(problems))
        self.problems = problems


@dataclass
class RunSession:
    run_id: str
    task: str  # optimize | investigate
    actor_id: str
    experiment_id: str | None
    roles: frozenset[str] = frozenset({"agent"})
    max_tool_calls: int = 20
    deadline: float = float("inf")  # time.monotonic()
    gate: str = GATE_UNKNOWN
    calls: list[dict[str, Any]] = field(default_factory=list)
    tool_counts: Counter[str] = field(default_factory=Counter)
    denials: int = 0
    submitted: bool = False
    outcome: dict[str, Any] | None = None
    lock: threading.RLock = field(default_factory=threading.RLock)

    def ok_calls(self, tool: str | None = None) -> list[dict[str, Any]]:
        return [c for c in self.calls if c["status"] == "ok" and (tool is None or c["tool"] == tool)]

    @property
    def optimizer_ran(self) -> bool:
        return bool(self.ok_calls("run_optimizer"))

    @property
    def evaluated(self) -> bool:
        return bool(self.ok_calls("evaluate_candidate"))


LocalHandler = Callable[[RunSession, dict[str, Any]], dict[str, Any]]


class ToolGateway:
    def __init__(self, platform: Platform, db: Database, settings: Settings) -> None:
        self.platform, self.db, self.settings = platform, db, settings
        self.local_handlers: dict[str, LocalHandler] = {}
        self._pool = ThreadPoolExecutor(max_workers=4, thread_name_prefix="tool")

    # ---------------------------------------------------------------- gate/state
    def _with_timeout(self, fn: Callable[[], Any]) -> Any:
        fut = self._pool.submit(fn)
        try:
            return fut.result(timeout=self.settings.tool_timeout_s)
        except FutTimeout as e:
            raise TimeoutError("TOOL_TIMEOUT") from e

    def refresh_gate(self, s: RunSession) -> str:
        """Fresh trust lookup. Fail closed: any error means BLOCKED."""
        try:
            assert s.experiment_id
            rep = self._with_timeout(lambda: self.platform.get_trust_report(s.experiment_id or ""))
            new = _GATE_OF.get(rep.get("overall_state"), GATE_BLOCKED)
        except Exception:
            log.exception("trust lookup failed; failing closed")
            new = GATE_BLOCKED
        if new != s.gate:
            self.db.append_audit(actor_type="system", actor_id="gateway", event_type="GATE_CHANGE", outcome="OK",
                                 run_id=s.run_id, experiment_id=s.experiment_id,
                                 details={"from": s.gate, "to": new})
            s.gate = new
        return new

    def allowed_names(self, s: RunSession) -> set[str]:
        return allowed_tools(gate=s.gate, task=s.task, optimizer_ran=s.optimizer_ran,
                             evaluated=s.evaluated, submitted=s.submitted)

    def available_tools(self, s: RunSession) -> list[ToolSpec]:
        names = self.allowed_names(s)
        return [t for n, t in CATALOG.items() if n in names]

    # ---------------------------------------------------------------- call
    def call(self, s: RunSession, name: str, raw_args: Any, *, actor_type: str = "agent") -> dict[str, Any]:
        with s.lock:
            return self._call(s, name, raw_args, actor_type)

    def _call(self, s: RunSession, name: str, raw_args: Any, actor_type: str) -> dict[str, Any]:
        t0 = time.monotonic()
        call_id = "call_" + uuid.uuid4().hex[:10]
        args = dict(raw_args) if isinstance(raw_args, dict) else {"__malformed__": True}
        args_hash = sha256_hex(canonical(args))
        spec = CATALOG.get(name) if isinstance(name, str) else None

        def finish(status: str, reason: str | None = None, data: Any = None, warnings: list[str] | None = None) -> dict[str, Any]:
            clean, w = sanitize_payload(data if data is not None else {})
            warnings = (warnings or []) + w
            if len(canonical(clean)) > self.settings.max_tool_output_bytes:
                status, reason, clean = "error", "OUTPUT_TOO_LARGE", {}
            producer = PRODUCERS.get(name, "gateway")
            version = next((clean[k] for k in ("policy_version", "model_version", "optimizer_version") if isinstance(clean, dict) and k in clean), "n/a")
            env = {
                "call_id": call_id, "tool": name if isinstance(name, str) else "INVALID", "status": status,
                "reason_code": reason, "data": clean,
                "provenance": {"producer": producer, "version": version, "computed_at": utcnow(),
                               "input_refs": [f"{s.experiment_id}"]},
                "warnings": sorted(set(warnings)),
            }
            if status == "denied":
                s.denials += 1
                env["allowed_tools"] = sorted(self.allowed_names(s))
            rec = {"call_id": call_id, "run_id": s.run_id, "seq": len(s.calls) + 1, "tool": env["tool"],
                   "status": status, "reason_code": reason, "args": sanitize_payload(args)[0],
                   "args_hash": args_hash, "data": clean, "warnings": env["warnings"], "ts": env["provenance"]["computed_at"],
                   "duration_ms": int((time.monotonic() - t0) * 1000)}
            s.calls.append(rec)
            self.db.save_tool_call(s.run_id, rec["seq"], rec)
            self.db.append_audit(actor_type=actor_type, actor_id=s.actor_id, event_type="TOOL_CALL",
                                 outcome={"ok": "OK", "denied": "DENIED", "error": "ERROR"}[status],
                                 run_id=s.run_id, experiment_id=s.experiment_id, tool=env["tool"],
                                 args_hash=args_hash, result_ref=call_id, reason_code=reason,
                                 details={"duration_ms": rec["duration_ms"], "warnings": env["warnings"]})
            return env

        s.tool_counts["__total__"] += 1
        if spec is None:
            return finish("denied", "UNKNOWN_TOOL")
        if "agent" not in s.roles:
            return finish("denied", "ROLE_NOT_PERMITTED")
        if s.tool_counts["__total__"] > s.max_tool_calls:
            return finish("denied", "BUDGET_EXCEEDED")
        if time.monotonic() > s.deadline:
            return finish("denied", "RUN_DEADLINE_EXCEEDED")
        if s.tool_counts[name] >= spec.max_calls:
            return finish("denied", "TOOL_CALL_LIMIT")
        # scope: the experiment is bound to the run/session; the agent cannot pick another one
        scope = args.pop("experiment_id", None)
        if s.experiment_id is None:
            if scope is None:
                return finish("denied", "SCOPE_REQUIRED")
            s.experiment_id = scope
        elif scope is not None and scope != s.experiment_id:
            return finish("denied", "SCOPE_VIOLATION")
        if spec.requires_open_gate or s.gate == GATE_UNKNOWN:
            self.refresh_gate(s)  # never trust a cached gate for gated tools
        if name not in self.allowed_names(s):
            if spec.requires_open_gate and s.gate != GATE_OPEN:
                return finish("denied", "GATE_NOT_OPEN")
            return finish("denied", "TOOL_NOT_AVAILABLE_IN_STATE")
        try:
            validate(spec.public_schema(), args)
        except SchemaError:
            return finish("denied", "SCHEMA_INVALID")
        s.tool_counts[name] += 1
        try:
            if spec.kind == "local":
                data = self._with_timeout(lambda: self.local_handlers[name](s, args))
            else:
                data = self._with_timeout(lambda: self._dispatch(name, s.experiment_id or "", args))
        except OutputRejected as e:
            return finish("denied", "OUTPUT_REJECTED", {"problems": e.problems})
        except PlatformPolicyError as e:
            return finish("denied", e.code)
        except PlatformNotFound:
            return finish("error", "NOT_FOUND")
        except TimeoutError:
            return finish("error", "TOOL_TIMEOUT")
        except Exception:
            log.exception("tool %s failed", name)
            return finish("error", "INTERNAL_ERROR")
        if name == "request_extra_collection":
            self.refresh_gate(s)
        return finish("ok", None, data)

    def _dispatch(self, name: str, exp: str, a: dict[str, Any]) -> dict[str, Any]:
        p = self.platform
        match name:
            case "get_experiment_status":
                return p.get_experiment_status(exp)
            case "get_telemetry_summary":
                return p.get_telemetry_summary(exp, a["signal_ids"], a["window_s"])
            case "get_trust_report":
                return p.get_trust_report(exp)
            case "get_twin_residuals":
                return p.get_twin_residuals(exp)
            case "request_extra_collection":
                return p.request_extra_collection(exp, a["duration_s"], a["signal_ids"])
            case "run_optimizer":
                return p.run_optimizer(exp, a["objective"], a["max_candidates"])
            case "get_candidate_results":
                return p.get_candidate_results(exp)
            case "evaluate_candidate":
                return p.evaluate_candidate(exp, a["candidate_id"])
            case "get_baseline_comparison":
                return p.get_baseline_comparison(exp, a["candidate_id"])
        raise PlatformNotFound(name)
