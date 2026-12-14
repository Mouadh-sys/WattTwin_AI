"""Experiment state machine: which tools exist for the agent *right now*.

One function decides both what is advertised to the LLM and what the gateway enforces,
so a prompt can never widen the surface. Deny by default.
"""

from __future__ import annotations

from ..governance.tools import OPTIMIZATION_TOOLS

GATE_OPEN, GATE_SUSPENDED, GATE_BLOCKED, GATE_UNKNOWN = "OPEN", "SUSPENDED", "BLOCKED", "UNKNOWN"
ALWAYS = {"get_experiment_status", "get_telemetry_summary", "get_trust_report", "get_twin_residuals", "submit_findings"}


def allowed_tools(*, gate: str, task: str, optimizer_ran: bool, evaluated: bool, submitted: bool) -> set[str]:
    if submitted:
        return set()
    out = set(ALWAYS)
    if gate == GATE_SUSPENDED:
        out.add("request_extra_collection")
    if gate == GATE_OPEN and task == "optimize":
        out.add("run_optimizer")
        if optimizer_ran:
            out |= {"get_candidate_results", "evaluate_candidate"}
        if evaluated:
            out |= {"get_baseline_comparison", "submit_recommendation"}
    return out - ({*OPTIMIZATION_TOOLS} if task != "optimize" else set())
