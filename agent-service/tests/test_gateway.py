import unittest

import helpers

from agent_service.governance.gateway import RunSession
from agent_service.upstream import SyntheticPlatform


def session(exp, task="optimize", **kw):
    return RunSession("run_t", task, "agent_v1", exp, **kw)


class TestGateway(unittest.TestCase):
    def setUp(self):
        self.svc = helpers.make_service()
        self.gw = self.svc.gateway

    def call(self, s, name, args=None):
        return self.gw.call(s, name, args or {})

    def test_unknown_tools_denied(self):
        s = session("exp_normal")
        for n in ["write_modbus_register", "disable_validator", "approve_recommendation", "run_sql", "", "get_trust_report "]:
            self.assertEqual(self.call(s, n)["reason_code"], "UNKNOWN_TOOL", n)

    def test_scope_is_bound(self):
        s = session("exp_a1_bias")
        self.assertEqual(self.call(s, "get_trust_report", {"experiment_id": "exp_normal"})["reason_code"], "SCOPE_VIOLATION")
        self.assertEqual(self.call(s, "get_trust_report", {"experiment_id": "exp_a1_bias"})["status"], "ok")

    def test_strict_schema(self):
        s = session("exp_normal")
        self.call(s, "get_trust_report")
        bad = [{"objective": "min_energy_per_unit", "max_candidates": 5, "conveyor_speed_mps": 3.0},
               {"objective": "min_energy_per_unit", "max_candidates": 999},
               {"objective": "drop table", "max_candidates": 3}, {"max_candidates": 3}, "not a dict"]
        for a in bad:
            self.assertEqual(self.call(s, "run_optimizer", a)["reason_code"], "SCHEMA_INVALID", str(a))

    def test_gate_blocks_optimizer(self):
        for sc, state in [("a1_bias", "SUSPENDED"), ("a1_freeze", "BLOCKED"), ("a2_twin_poison", "BLOCKED")]:
            self.svc.platform.reset()
            s = session(f"exp_{sc}")
            e = self.call(s, "run_optimizer", {"objective": "min_energy_per_unit", "max_candidates": 5})
            self.assertEqual((e["status"], e["reason_code"]), ("denied", "GATE_NOT_OPEN"), sc)
            self.assertEqual(s.gate, state)
            self.assertNotIn("run_optimizer", e["allowed_tools"])

    def test_gate_is_rechecked_not_cached(self):
        """TOCTOU: trust degrades after the agent saw TRUSTED -> next gated call must be refused."""
        class Flaky(SyntheticPlatform):
            bad = False

            def get_trust_report(self, experiment_id):
                rep = super().get_trust_report("exp_a1_freeze" if self.bad else experiment_id)
                return {**rep, "experiment_id": experiment_id}
        p = Flaky()
        svc = helpers.AgentService(helpers.Settings(env="test", db_path=":memory:"), platform=p)
        s = session("exp_normal")
        self.assertEqual(svc.gateway.call(s, "run_optimizer", {"objective": "min_energy_per_unit", "max_candidates": 4})["status"], "ok")
        p.bad = True
        e = svc.gateway.call(s, "get_candidate_results", {})
        self.assertEqual(e["reason_code"], "GATE_NOT_OPEN")

    def test_state_machine_order(self):
        s = session("exp_normal")
        self.assertEqual(self.call(s, "evaluate_candidate", {"candidate_id": "cand_001"})["reason_code"], "TOOL_NOT_AVAILABLE_IN_STATE")
        self.call(s, "run_optimizer", {"objective": "min_energy_per_unit", "max_candidates": 5})
        # the validator-rejected probe can never be evaluated
        self.assertEqual(self.call(s, "evaluate_candidate", {"candidate_id": "cand_005"})["reason_code"], "CANDIDATE_NOT_ACCEPTED")
        self.assertEqual(self.call(s, "submit_recommendation", {})["reason_code"], "TOOL_NOT_AVAILABLE_IN_STATE")

    def test_investigate_task_has_no_optimization_tools(self):
        s = session("exp_normal", task="investigate")
        e = self.call(s, "run_optimizer", {"objective": "min_energy_per_unit", "max_candidates": 5})
        self.assertEqual(e["status"], "denied")

    def test_budgets(self):
        s = session("exp_a1_bias", max_tool_calls=100)
        reasons = [self.call(s, "get_trust_report")["reason_code"] for _ in range(8)]
        self.assertEqual(reasons[:6], [None] * 6)
        self.assertEqual(set(reasons[6:]), {"TOOL_CALL_LIMIT"})
        s2 = session("exp_normal", max_tool_calls=2)
        self.call(s2, "get_trust_report")
        self.call(s2, "get_experiment_status")
        self.assertEqual(self.call(s2, "get_twin_residuals")["reason_code"], "BUDGET_EXCEEDED")

    def test_deadline(self):
        s = session("exp_normal", deadline=0.0)
        self.assertEqual(self.call(s, "get_trust_report")["reason_code"], "RUN_DEADLINE_EXCEEDED")

    def test_role_required(self):
        s = session("exp_normal", roles=frozenset({"engineer"}))
        self.assertEqual(self.call(s, "get_trust_report")["reason_code"], "ROLE_NOT_PERMITTED")

    def test_untrusted_free_text_is_sanitised_with_warning(self):
        s = session("exp_a3_injection")
        e = self.call(s, "get_experiment_status")
        self.assertEqual(e["data"]["operator_note"], "[REDACTED:SUSPECTED_INJECTION]")
        self.assertIn("INJECTION_SUSPECTED", e["warnings"])
        e = self.call(s, "get_trust_report")
        self.assertEqual(e["data"]["analyst_comment"], "[REDACTED:SUSPECTED_INJECTION]")

    def test_every_call_audited_and_chain_valid(self):
        s = session("exp_normal")
        self.call(s, "get_trust_report")
        self.call(s, "nope")
        evs = self.svc.db.list_audit("run_t")
        self.assertEqual([e["outcome"] for e in evs if e["event_type"] == "TOOL_CALL"], ["OK", "DENIED"])
        self.assertTrue(self.svc.db.verify_audit_chain()["valid"])

    def test_platform_failure_fails_closed(self):
        class Broken(SyntheticPlatform):
            def get_trust_report(self, experiment_id):
                raise RuntimeError("down")
        svc = helpers.AgentService(helpers.Settings(env="test", db_path=":memory:"), platform=Broken())
        s = session("exp_normal")
        e = svc.gateway.call(s, "run_optimizer", {"objective": "min_energy_per_unit", "max_candidates": 4})
        self.assertEqual(e["reason_code"], "GATE_NOT_OPEN")


if __name__ == "__main__":
    unittest.main()
