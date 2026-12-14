"""MCP tool catalog (least privilege). Anything not listed here does not exist for the agent.

Deliberately absent: PLC/Modbus access, validator/trust thresholds, permissions, audit log,
approval, arbitrary SQL. The agent cannot even supply candidate parameter values: the
deterministic optimizer produces them and the independent validator judges them.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

SIGNAL_IDS = ["conveyor_speed_mps", "motor_power_kw", "units_produced", "motor_temp_c"]
REASON_CODES = [
    "CROSS_SENSOR_MISMATCH", "RESIDUAL_HIGH", "STALE_DATA", "FROZEN_VALUE", "RANGE_VIOLATION",
    "RATE_OF_CHANGE", "MISSING_VALUES", "TWIN_PARAM_HASH_MISMATCH", "RESIDUAL_DRIFT", "CONFIRMED_SENSOR_BIAS",
]
FOLLOWUPS = ["COLLECT_EXTRA_WINDOW", "COMPARE_REDUNDANT_SENSOR", "RECALIBRATE_TWIN", "CHECK_SENSOR_HARDWARE", "NONE"]
CAND_ID = r"cand_[0-9]{3}"
SCOPE_PROP = {"type": "string", "pattern": r"exp_[a-z0-9_]{1,40}"}  # optional, must equal the bound experiment

_EMPTY: dict[str, Any] = {"type": "object", "properties": {}, "additionalProperties": False}

FINDINGS_SCHEMA: dict[str, Any] = {
    "type": "object",
    "required": ["assessment", "reason_codes", "followups", "narrative"],
    "additionalProperties": False,
    "properties": {
        "assessment": {"type": "string", "enum": ["TRUSTED", "SUSPECT", "UNTRUSTED"]},
        "reason_codes": {"type": "array", "maxItems": 6, "uniqueItems": True, "items": {"type": "string", "enum": REASON_CODES}},
        "followups": {"type": "array", "maxItems": 4, "uniqueItems": True, "items": {"type": "string", "enum": FOLLOWUPS}},
        "narrative": {"type": "string", "maxLength": 600},
    },
}

RECOMMENDATION_SCHEMA: dict[str, Any] = {
    "type": "object",
    "required": ["selected_candidate_id", "claims", "narrative", "assumptions", "limitations", "label", "requires_human_approval"],
    "additionalProperties": False,
    "properties": {
        "selected_candidate_id": {"type": "string", "pattern": CAND_ID},
        "claims": {"type": "array", "minItems": 1, "maxItems": 8, "items": {
            "type": "object", "required": ["claim_id", "text_template", "value_ref"], "additionalProperties": False,
            "properties": {
                "claim_id": {"type": "string", "pattern": r"c[0-9]{1,2}"},
                "text_template": {"type": "string", "maxLength": 160},
                "value_ref": {"type": "object", "required": ["call_id", "json_path"], "additionalProperties": False,
                              "properties": {"call_id": {"type": "string", "pattern": r"call_[a-z0-9]{6,16}"},
                                             "json_path": {"type": "string", "maxLength": 120}}},
            }}},
        "narrative": {"type": "string", "maxLength": 1200},
        "assumptions": {"type": "array", "maxItems": 5, "items": {"type": "string", "maxLength": 160}},
        "limitations": {"type": "array", "maxItems": 5, "items": {"type": "string", "maxLength": 160}},
        "label": {"type": "string", "enum": ["SIMULATED_ESTIMATE"]},
        "requires_human_approval": {"type": "boolean", "const": True},
    },
}


@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str
    schema: dict[str, Any]
    kind: str = "platform"  # platform | local
    access: str = "read"  # read | compute | bounded_write | write
    max_calls: int = 6
    requires_open_gate: bool = False

    def public_schema(self, include_scope: bool = False) -> dict[str, Any]:
        s = {**self.schema, "properties": dict(self.schema["properties"])}
        if include_scope:
            s["properties"]["experiment_id"] = SCOPE_PROP
        return s

    def validation_schema(self) -> dict[str, Any]:
        return self.public_schema(include_scope=True)


def _obj(props: dict[str, Any], required: list[str] | None = None) -> dict[str, Any]:
    return {"type": "object", "properties": props, "required": required or [], "additionalProperties": False}


_SIG_ARR = {"type": "array", "minItems": 1, "maxItems": 4, "uniqueItems": True, "items": {"type": "string", "enum": SIGNAL_IDS}}

CATALOG: dict[str, ToolSpec] = {t.name: t for t in [
    ToolSpec("get_experiment_status", "Read the experiment summary: config/model versions, constraints, baseline KPIs.", _EMPTY),
    ToolSpec("get_telemetry_summary", "Read aggregated statistics per signal over a bounded window (never raw telemetry).",
             _obj({"signal_ids": _SIG_ARR, "window_s": {"type": "integer", "minimum": 10, "maximum": 600}}, ["signal_ids", "window_s"])),
    ToolSpec("get_trust_report", "Read the data-trust assessment (enum states and reason codes). Call this first.", _EMPTY),
    ToolSpec("get_twin_residuals", "Read aggregated digital-twin residuals, model version and parameter-hash integrity.", _EMPTY),
    ToolSpec("request_extra_collection", "Ask the simulator for an extra telemetry window (SUSPECT data only). Bounded and rate-limited.",
             _obj({"duration_s": {"type": "integer", "minimum": 10, "maximum": 120}, "signal_ids": _SIG_ARR}, ["duration_s", "signal_ids"]),
             access="bounded_write", max_calls=2),
    ToolSpec("run_optimizer", "Run the deterministic optimizer. It proposes candidates and the independent validator judges them. Only when the trust gate is OPEN.",
             _obj({"objective": {"type": "string", "enum": ["min_energy_per_unit", "min_total_energy"]},
                   "max_candidates": {"type": "integer", "minimum": 2, "maximum": 8}}, ["objective", "max_candidates"]),
             access="compute", max_calls=3, requires_open_gate=True),
    ToolSpec("get_candidate_results", "Read candidates with validator verdicts (ACCEPTED/REJECTED + violations) and evaluations.",
             _EMPTY, requires_open_gate=True),
    ToolSpec("evaluate_candidate", "Simulate an ACCEPTED candidate against the baseline (same seeds/workload).",
             _obj({"candidate_id": {"type": "string", "pattern": CAND_ID}}, ["candidate_id"]),
             access="compute", max_calls=5, requires_open_gate=True),
    ToolSpec("get_baseline_comparison", "Read KPI deltas of an evaluated candidate vs baseline.",
             _obj({"candidate_id": {"type": "string", "pattern": CAND_ID}}, ["candidate_id"]), requires_open_gate=True),
    ToolSpec("submit_findings", "Submit investigation findings (enums only + short narrative). Allowed in any gate state.",
             FINDINGS_SCHEMA, kind="local", access="write", max_calls=2),
    ToolSpec("submit_recommendation", "Submit a recommendation for HUMAN approval. Numbers must be value_refs to tool results.",
             RECOMMENDATION_SCHEMA, kind="local", access="write", max_calls=2, requires_open_gate=True),
]}

REFERENCEABLE = {"get_baseline_comparison", "evaluate_candidate", "get_candidate_results"}
OPTIMIZATION_TOOLS = {"run_optimizer", "get_candidate_results", "evaluate_candidate", "get_baseline_comparison", "submit_recommendation"}
