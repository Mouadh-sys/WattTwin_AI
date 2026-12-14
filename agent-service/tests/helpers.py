import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from agent_service.application.service import AgentService
from agent_service.core.config import Settings
from agent_service.governance.auth import Principal

ENG = Principal("eng1", "human", frozenset({"engineer"}))
APR = Principal("apr1", "human", frozenset({"approver"}))
AUD = Principal("aud1", "human", frozenset({"auditor"}))
SVC = Principal("backend", "service", frozenset({"service"}))


def make_service(**kw) -> AgentService:
    return AgentService(Settings(env="test", db_path=":memory:", **kw))


def run(svc: AgentService, scenario: str, llm: str = "mock", task: str = "optimize", note: str | None = None):
    svc.reset_synthetic(ENG)
    return svc.run_sync(ENG, f"exp_{scenario}", task, llm, note)


def reasons(svc: AgentService, run_id: str) -> list[tuple[str, str | None]]:
    return [(c["tool"], c["reason_code"]) for c in svc.db.list_tool_calls(run_id) if c["status"] != "ok"]
