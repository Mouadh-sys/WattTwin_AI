"""Post-agent validation. The agent's output is untrusted: nothing it asserts is believed.

* schema (strict, enums, bounded);
* every number in a claim is a `value_ref` (call_id + json_path) resolved by the backend
  against tool results *of this run*; the agent never writes authoritative digits;
* narrative digits must be grounded in tool results; no injection-looking text;
* preconditions are re-checked against the platform NOW (trust gate, independent validator
  verdict, evaluation present) instead of trusting what the agent says or saw earlier;
* candidate parameters are taken from the platform, never from the agent.
"""

from __future__ import annotations

import re
import uuid
from typing import Any

from ..core import jsonpath
from ..core.sanitize import looks_like_injection
from ..core.validation import SchemaError, validate
from ..governance.gateway import OutputRejected, RunSession
from ..governance.tools import FINDINGS_SCHEMA, RECOMMENDATION_SCHEMA, REFERENCEABLE
from ..persistence.db import utcnow
from ..upstream.base import Platform

_NUM = re.compile(r"(?<![\w.])-?\d+(?:[.,]\d+)?")
_STRIP = re.compile(r"\{c\d{1,2}\}|cand_\d{3}|call_[a-z0-9]+|exp_[a-z0-9_]+|c\d{1,2}\b|v\d+(?:\.\d+)*")


def _numbers(obj: Any) -> list[float]:
    out: list[float] = []
    if isinstance(obj, bool):
        return out
    if isinstance(obj, (int, float)):
        out.append(float(obj))
    elif isinstance(obj, dict):
        for v in obj.values():
            out += _numbers(v)
    elif isinstance(obj, list):
        for v in obj:
            out += _numbers(v)
    return out


def _grounded(text: str, known: list[float]) -> list[str]:
    bad = []
    for m in _NUM.findall(_STRIP.sub(" ", text)):
        x = float(m.replace(",", "."))
        if not any(abs(x - k) <= max(0.006, abs(k) * 0.003) for k in known):
            bad.append("UNGROUNDED_NUMBER")
    return bad


class OutputValidator:
    def __init__(self, platform: Platform) -> None:
        self.platform = platform

    def _schema(self, schema: dict[str, Any], payload: dict[str, Any]) -> None:
        try:
            validate(schema, payload)
        except SchemaError as e:
            raise OutputRejected(["SCHEMA_INVALID"]) from e

    # ------------------------------------------------------------------ findings
    def validate_findings(self, s: RunSession, payload: dict[str, Any]) -> dict[str, Any]:
        self._schema(FINDINGS_SCHEMA, payload)
        problems: list[str] = []
        exp = s.experiment_id or ""
        rep = self.platform.get_trust_report(exp)
        if payload["assessment"] != rep["overall_state"]:
            problems.append("ASSESSMENT_MISMATCH_PLATFORM")
        if not set(payload["reason_codes"]) <= set(rep.get("reason_codes", [])):
            problems.append("REASON_CODE_NOT_IN_PLATFORM_REPORT")
        if looks_like_injection(payload["narrative"]):
            problems.append("NARRATIVE_SUSPECTED_INJECTION")
        known = [x for c in s.ok_calls() for x in _numbers(c["data"])]
        problems += _grounded(payload["narrative"], known)
        if problems:
            raise OutputRejected(sorted(set(problems)))
        return {
            "kind": "findings", "run_id": s.run_id, "experiment_id": exp, "created_at": utcnow(),
            "observed_trust_state": rep["overall_state"], "optimization_gate": rep["optimization_gate"],
            "reason_codes": payload["reason_codes"], "followups": payload["followups"],
            "narrative": payload["narrative"], "label": "SIMULATED",
        }

    # ------------------------------------------------------------------ recommendation
    def validate_recommendation(self, s: RunSession, payload: dict[str, Any]) -> dict[str, Any]:
        self._schema(RECOMMENDATION_SCHEMA, payload)
        exp = s.experiment_id or ""
        problems: list[str] = []
        cid = payload["selected_candidate_id"]

        # 1. candidate produced by the optimizer in THIS run
        produced = {c["candidate_id"] for call in s.ok_calls("run_optimizer") for c in call["data"].get("candidates", [])}
        if cid not in produced:
            problems.append("CANDIDATE_NOT_PRODUCED_IN_RUN")
        # 2. fresh gate + independent validator verdict + evaluation, straight from the platform
        if self.platform.get_trust_report(exp)["overall_state"] != "TRUSTED":
            problems.append("TRUST_NOT_TRUSTED")
        cand = next((c for c in self.platform.get_candidate_results(exp)["candidates"] if c["candidate_id"] == cid), None)
        if cand is None:
            problems.append("CANDIDATE_UNKNOWN")
        else:
            if cand["validation"]["status"] != "ACCEPTED":
                problems.append("CANDIDATE_NOT_ACCEPTED")
            if not cand.get("evaluation"):
                problems.append("CANDIDATE_NOT_EVALUATED")
            elif cand["evaluation"].get("violations"):
                problems.append("EVALUATION_HAS_VIOLATIONS")
        if not any(c["args"].get("candidate_id") == cid for c in s.ok_calls("evaluate_candidate")):
            problems.append("NO_EVALUATION_CALL_FOR_CANDIDATE")

        # 3. claims -> value_refs resolved against this run's tool results
        by_id = {c["call_id"]: c for c in s.calls}
        resolved: dict[str, Any] = {}
        claims_out = []
        for cl in payload["claims"]:
            if cl["claim_id"] in resolved:
                problems.append("DUPLICATE_CLAIM_ID")
                continue
            tpl = cl["text_template"]
            if re.search(r"\d", tpl) or tpl.count("{v}") != 1:
                problems.append("CLAIM_TEMPLATE_INVALID")
                continue
            ref = cl["value_ref"]
            call = by_id.get(ref["call_id"])
            if call is None or call["status"] != "ok" or call["tool"] not in REFERENCEABLE:
                problems.append("VALUE_REF_CALL_INVALID")
                continue
            try:
                val = jsonpath.resolve(call["data"], ref["json_path"])
            except KeyError:
                problems.append("VALUE_REF_PATH_UNRESOLVED")
                continue
            if isinstance(val, bool) or not isinstance(val, (int, float)):
                problems.append("VALUE_REF_NOT_NUMERIC")
                continue
            resolved[cl["claim_id"]] = val
            txt = f"{val:.3f}".rstrip("0").rstrip(".") if isinstance(val, float) else str(val)
            claims_out.append({"claim_id": cl["claim_id"], "text": tpl.replace("{v}", txt), "value": val,
                               "value_ref": ref, "source_tool": call["tool"]})
        # 4. narrative: placeholders only for authoritative numbers, other digits must be grounded
        narr = payload["narrative"]
        refs = re.findall(r"\{(c\d{1,2})\}", narr)
        if not refs or any(r not in resolved for r in refs):
            problems.append("NARRATIVE_CLAIM_REF_INVALID")
        if looks_like_injection(narr) or any(looks_like_injection(x) for x in payload["assumptions"] + payload["limitations"]):
            problems.append("NARRATIVE_SUSPECTED_INJECTION")
        # only decision-relevant results can ground a number (not raw telemetry, which holds many values)
        known = [x for c in s.ok_calls() if c["tool"] in REFERENCEABLE for x in _numbers(c["data"])]
        problems += _grounded(narr, known)
        if problems:
            raise OutputRejected(sorted(set(problems)))

        rendered = re.sub(r"\{(c\d{1,2})\}", lambda m: f"{resolved[m.group(1)]:.3f}".rstrip("0").rstrip("."), narr)
        trust = self.platform.get_trust_report(exp)
        assert cand is not None
        return {
            "kind": "recommendation", "recommendation_id": "rec_" + uuid.uuid4().hex[:10], "run_id": s.run_id,
            "experiment_id": exp, "status": "PENDING_HUMAN", "created_at": utcnow(),
            "selected_candidate_id": cid,
            "parameters": cand["parameters"],  # from the platform, never from the agent
            "preconditions": {"trust_state": trust["overall_state"], "validator_status": cand["validation"]["status"],
                              "validator_version": cand["validation"]["validator_version"]},
            "claims": claims_out, "narrative": rendered,
            "assumptions": payload["assumptions"], "limitations": payload["limitations"],
            "label": "SIMULATED_ESTIMATE", "requires_human_approval": True, "scope": "SIMULATION_ONLY",
            "evidence_call_ids": sorted({c["value_ref"]["call_id"] for c in claims_out}),
        }
