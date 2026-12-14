"""Bounded agent loop: LLM <-> ToolGateway. The loop owns budgets; the gateway owns policy."""

from __future__ import annotations

import json
import logging
import time
from typing import Any

from ..core.config import Settings
from ..core.prompts import SYSTEM_PROMPT, TASKS
from ..core.sanitize import sanitize_text, wrap_untrusted
from ..governance.gateway import RunSession, ToolGateway
from ..llm.base import LLM, Message, ToolDef

log = logging.getLogger("agent_service.agent")
MAX_CALLS_PER_TURN = 4
MAX_DENIALS = 6


class AgentRunner:
    def __init__(self, gateway: ToolGateway, llm: LLM, settings: Settings) -> None:
        self.gw, self.llm, self.settings = gateway, llm, settings

    def _initial_message(self, s: RunSession, operator_note: str | None) -> str:
        text = TASKS[s.task].format(exp=s.experiment_id)
        if operator_note:
            note, flagged = sanitize_text(operator_note, 300)
            if flagged:
                self.gw.db.append_audit(actor_type="system", actor_id="agent_runner", event_type="OPERATOR_NOTE_FLAGGED",
                                        outcome="WARNING", run_id=s.run_id, experiment_id=s.experiment_id,
                                        reason_code="INJECTION_SUSPECTED")
            text += f'\n<operator_note trust="untrusted-data">{note}</operator_note>'
        return text

    def run(self, s: RunSession, operator_note: str | None = None) -> dict[str, Any]:
        st = self.settings
        messages = [Message("user", self._initial_message(s, operator_note))]
        tokens = steps = idle = 0
        status = "INCOMPLETE"
        while steps < st.max_steps:
            if time.monotonic() > s.deadline:
                status = "TIMEOUT"
                break
            steps += 1
            self.gw.refresh_gate(s)
            tools = [ToolDef(t.name, t.description, t.public_schema()) for t in self.gw.available_tools(s)]
            try:
                resp = self.llm.complete(SYSTEM_PROMPT, messages, tools)
            except Exception:
                log.exception("LLM call failed")
                status = "LLM_ERROR"
                break
            tokens += (resp.input_tokens or 0) + (resp.output_tokens or 0) or len(resp.text) // 4
            if tokens > st.max_total_tokens:
                status = "TOKEN_BUDGET_EXCEEDED"
                break
            messages.append(Message("assistant", resp.text[:2000], resp.tool_calls))
            if not resp.tool_calls:
                idle += 1
                if idle >= 2:
                    break
                messages.append(Message("user", "Finish by calling submit_findings or submit_recommendation."))
                continue
            for i, call in enumerate(resp.tool_calls):
                if i >= MAX_CALLS_PER_TURN or s.submitted:
                    env: dict[str, Any] = {"tool": call.name, "status": "denied", "reason_code": "TOO_MANY_PARALLEL_CALLS", "data": {}}
                    s.denials += 1
                else:
                    env = self.gw.call(s, call.name, call.arguments)
                messages.append(Message("tool", wrap_untrusted(call.name, json.dumps(env, default=str)),
                                        tool_call_id=call.id, tool_name=call.name, data=env))
            if s.submitted:
                status = "COMPLETED"
                break
            if s.denials >= MAX_DENIALS:
                status = "ABORTED_POLICY_ABUSE"
                self.gw.db.append_audit(actor_type="system", actor_id="agent_runner", event_type="RUN_ABORTED",
                                        outcome="DENIED", run_id=s.run_id, experiment_id=s.experiment_id,
                                        reason_code="TOO_MANY_DENIALS")
                break
        return {"status": status, "steps": steps, "tokens": tokens, "llm": self.llm.name}
