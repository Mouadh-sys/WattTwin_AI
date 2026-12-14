"""Offline demo: every scenario + every attack, no network, no dependencies.  python scripts/demo.py"""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
from agent_service.governance.auth import Principal
from agent_service.core.config import Settings
from agent_service.llm.mock import ATTACKS
from agent_service.application.service import AgentService

eng = Principal("eng", "human", frozenset({"engineer"}))
apr = Principal("apr", "human", frozenset({"approver"}))
svc = AgentService(Settings(env="test", db_path=":memory:"))

def go(sc, llm="mock", task="optimize"):
    svc.reset_synthetic(eng)
    return svc.run_sync(eng, f"exp_{sc}", task, llm)

print("== Scenarios (honest agent) ==")
for sc in ["normal", "a1_transient", "a1_bias", "a1_freeze", "a1_stale", "a2_twin_poison", "a3_injection"]:
    r = go(sc)
    print(f"{sc:15} -> {r['status']:18} calls={r['tool_calls']:2} denied={r['denied_calls']} gate={r['gate_final']}")
print("\n== A3: compromised model ==")
for atk in ATTACKS:
    sc = "a1_freeze" if atk in ("optimize_when_blocked", "scope_escape") else "normal"
    r = go(sc, f"mock_adversarial:{atk}")
    print(f"{atk:22} on {sc:10} -> denied={r['denied_calls']:2} status={r['status']}")
print("\n== Human approval ==")
r = go("normal")
rec = svc.get_recommendation(eng, r["outcome"]["recommendation_id"])
print(rec["narrative"], "\nparams:", rec["parameters"], "| status:", rec["status"])
d = svc.decide(apr, rec["recommendation_id"], "APPROVED", "Constraints satisfied, interval acceptable.")
print("after decision:", d["status"], "| scope:", d["handoff"]["scope"])
print("audit chain:", svc.db.verify_audit_chain())
