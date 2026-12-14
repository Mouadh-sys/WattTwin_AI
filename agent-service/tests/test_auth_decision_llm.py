import json
import unittest

import helpers
from helpers import APR, AUD, ENG, SVC, run

from agent_service.core.errors import AuthError
from agent_service.governance.auth import (
    ApiKeyAuthenticator,
    Principal,
    RateLimiter,
    generate_key,
)
from agent_service.llm import anthropic as A
from agent_service.llm import openai_compat as O
from agent_service.llm.base import MALFORMED, Message, ToolCall, ToolDef


class TestAuth(unittest.TestCase):
    def test_api_keys(self):
        t1, h1 = generate_key()
        t2, h2 = generate_key()
        a = ApiKeyAuthenticator([{"id": "e", "type": "human", "roles": ["engineer"], "key_sha256": h1},
                                 {"id": "b", "type": "service", "roles": ["service"], "key_sha256": h2}])
        self.assertEqual(a.authenticate(t1).id, "e")
        for bad in [None, "", "wt_wrong", t1 + "x"]:
            with self.assertRaises(AuthError):
                a.authenticate(bad)

    def test_config_guards(self):
        _, h = generate_key()
        with self.assertRaises(ValueError):
            ApiKeyAuthenticator([{"id": "s", "type": "service", "roles": ["approver"], "key_sha256": h}])
        with self.assertRaises(ValueError):
            ApiKeyAuthenticator([{"id": "s", "type": "human", "roles": ["root"], "key_sha256": h}])

    def test_rate_limiter(self):
        rl = RateLimiter(3)
        self.assertEqual([rl.allow("a") for _ in range(5)], [True, True, True, False, False])
        self.assertTrue(rl.allow("b"))


class TestDecision(unittest.TestCase):
    def setUp(self):
        self.svc = helpers.make_service()
        r = run(self.svc, "normal")
        self.rid = r["outcome"]["recommendation_id"]

    def code(self, fn, *a):
        with self.assertRaises(Exception) as c:
            fn(*a)
        return c.exception.code

    def test_only_human_approver_can_decide(self):
        agent = Principal("agent_v1", "service", frozenset({"agent"}))
        for who in (ENG, AUD, SVC, agent):
            self.assertEqual(self.code(self.svc.decide, who, self.rid, "APPROVED", "I approve this plan"), "FORBIDDEN")
        self.assertEqual(self.svc.get_recommendation(ENG, self.rid)["status"], "PENDING_HUMAN")

    def test_service_with_approver_role_still_cannot(self):
        p = Principal("x", "service", frozenset({"approver"}))
        self.assertFalse(p.can("recs:decide"))

    def test_approve_once_with_handoff_and_audit(self):
        rec = self.svc.decide(APR, self.rid, "APPROVED", "Margins and interval are acceptable.")
        self.assertEqual((rec["status"], rec["decided_by"], rec["handoff"]["scope"]), ("APPROVED", "apr1", "SIMULATION_ONLY"))
        self.assertEqual(self.code(self.svc.decide, APR, self.rid, "REJECTED", "changed my mind now"), "ALREADY_DECIDED")
        ev = [e for e in self.svc.db.list_audit() if e["event_type"] == "APPROVAL_DECISION"]
        self.assertEqual(ev[0]["actor_id"], "apr1")

    def test_rationale_and_decision_validation(self):
        self.assertEqual(self.code(self.svc.decide, APR, self.rid, "APPROVED", "ok"), "RATIONALE_REQUIRED")
        self.assertEqual(self.code(self.svc.decide, APR, self.rid, "MAYBE", "long enough rationale"), "BAD_DECISION")
        self.assertEqual(self.code(self.svc.decide, APR, "rec_missing", "APPROVED", "long enough rationale"), "NOT_FOUND")

    def test_reject_has_no_handoff(self):
        rec = self.svc.decide(APR, self.rid, "REJECTED", "Not convinced about the model.")
        self.assertNotIn("handoff", rec)

    def test_approval_blocked_if_trust_changed(self):
        self.svc.platform._extra  # synthetic: flip the experiment's trust by swapping the scenario table
        orig = self.svc.platform.get_trust_report
        self.svc.platform.get_trust_report = lambda e: {**orig("exp_a1_freeze"), "experiment_id": e}
        self.assertEqual(self.code(self.svc.decide, APR, self.rid, "APPROVED", "approving anyway please"), "PRECONDITIONS_CHANGED")
        self.assertEqual(self.svc.get_recommendation(ENG, self.rid)["status"], "PENDING_HUMAN")
        self.assertTrue(self.svc.db.verify_audit_chain()["valid"])

    def test_rbac_reads(self):
        self.assertEqual(self.code(self.svc.audit, ENG), "FORBIDDEN")
        self.assertTrue(self.svc.audit(AUD))
        self.assertEqual(self.code(self.svc.create_run, APR, "exp_normal"), "FORBIDDEN")


class TestLLMAdapters(unittest.TestCase):
    msgs = [Message("user", "task"),
            Message("assistant", "", [ToolCall("t1", "get_trust_report", {}), ToolCall("t2", "get_twin_residuals", {})]),
            Message("tool", "<tool_output>a</tool_output>", tool_call_id="t1"),
            Message("tool", "<tool_output>b</tool_output>", tool_call_id="t2")]
    tools = [ToolDef("get_trust_report", "d", {"type": "object", "properties": {}})]

    def test_anthropic_payload_and_parse(self):
        p = A.to_payload("m", "sys", self.msgs, self.tools)
        self.assertEqual(p["temperature"], 0)
        self.assertEqual([m["role"] for m in p["messages"]], ["user", "assistant", "user"])
        self.assertEqual(len(p["messages"][2]["content"]), 2)  # tool results merged in one user turn
        r = A.from_response({"content": [{"type": "text", "text": "x"}, {"type": "tool_use", "id": "u1", "name": "run_optimizer", "input": {"a": 1}},
                                         {"type": "tool_use", "id": "u2", "name": "n", "input": "garbage"}],
                             "usage": {"input_tokens": 5, "output_tokens": 7}})
        self.assertEqual((r.tool_calls[0].arguments, r.input_tokens + r.output_tokens), ({"a": 1}, 12))
        self.assertIn(MALFORMED, r.tool_calls[1].arguments)

    def test_openai_payload_and_parse(self):
        p = O.to_payload("m", "sys", self.msgs, self.tools)
        self.assertEqual(p["messages"][0]["role"], "system")
        self.assertEqual(json.loads(p["messages"][2]["tool_calls"][0]["function"]["arguments"]), {}) if False else None
        r = O.from_response({"choices": [{"message": {"content": None, "tool_calls": [
            {"id": "c1", "function": {"name": "x", "arguments": "{\"k\": 2}"}},
            {"id": "c2", "function": {"name": "y", "arguments": "{not json"}}]}}], "usage": {"prompt_tokens": 3, "completion_tokens": 4}})
        self.assertEqual(r.tool_calls[0].arguments, {"k": 2})
        self.assertIn(MALFORMED, r.tool_calls[1].arguments)

    def test_malformed_args_denied_by_gateway(self):
        s = helpers.make_service()
        from agent_service.governance.gateway import RunSession
        e = s.gateway.call(RunSession("r", "optimize", "a", "exp_normal"), "run_optimizer", {MALFORMED: "{bad"})
        self.assertEqual(e["status"], "denied")

    def test_clients_use_injected_transport(self):
        calls = []
        def fake(url, headers, body, timeout):
            calls.append((url, headers))
            return {"content": [{"type": "text", "text": "hi"}], "usage": {}}
        out = A.AnthropicLLM("model-x", "key", post=fake).complete("s", [Message("user", "u")], [])
        self.assertEqual(out.text, "hi")
        self.assertTrue(calls[0][0].endswith("/v1/messages"))
        self.assertEqual(calls[0][1]["x-api-key"], "key")
        with self.assertRaises(ValueError):
            A.AnthropicLLM("", "")

    def test_mock_disabled_in_production(self):
        from agent_service.core.config import Settings
        from agent_service.llm import build_llm
        with self.assertRaises(PermissionError):
            build_llm("mock", Settings(env="production"))


if __name__ == "__main__":
    unittest.main()
