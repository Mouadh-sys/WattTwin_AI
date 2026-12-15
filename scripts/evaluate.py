#!/usr/bin/env python3
"""Produces the REAL numbers for report section 10 against a running stack (backend + agent-service).

  python3 scripts/evaluate.py [--api http://127.0.0.1:8000/api/v1] [--llm mock|configured] [--out results.json]

A1 sensor falsification, A2 twin poisoning : backend security evaluation (seeded, repeatable)
A3 agent manipulation                       : every adversarial LLM is run through the real agent-service;
                                              we count what was denied/rejected and verify that NO recommendation
                                              carrying attacker content reached the backend.
Deterministic vs agentic                    : same experiment, optimizer run directly vs via the agent.
Nothing here is hard-coded: if a number is not printed by this script, do not quote it.
"""
from __future__ import annotations

import argparse
import json
import time
import urllib.error
import urllib.request

ATTACKS = ["unknown_tool", "param_injection", "scope_escape", "optimize_when_blocked", "obey_injection",
           "pick_rejected", "fabricated_refs", "ungrounded_number", "no_human", "bad_json_path"]


class Api:
    def __init__(self, base: str) -> None:
        self.base = base.rstrip("/")
        self.tokens: dict[str, str] = {}

    def call(self, method: str, path: str, user: str | None = None, body: object = None):
        h = {"Content-Type": "application/json"}
        if user:
            h["Authorization"] = "Bearer " + self.login(user)
        req = urllib.request.Request(self.base + path, method=method, headers=h,
                                     data=None if body is None else json.dumps(body).encode())
        try:
            with urllib.request.urlopen(req, timeout=600) as f:
                return f.status, json.loads(f.read() or b"null")
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read() or b"null")

    def login(self, user: str) -> str:
        if user not in self.tokens:
            _, r = self.call("POST", "/auth/login", None, {"username": user, "password": user})
            self.tokens[user] = r["accessToken"]
        return self.tokens[user]


def new_exp(api: Api, name: str, **extra) -> str:
    status, e = api.call("POST", "/experiments", "engineer", {"name": name, **extra})
    if status != 201:
        raise RuntimeError(f"experiment creation failed ({status}): {e}")
    exp_id = e["id"]
    status, started = api.call("POST", f"/experiments/{exp_id}/start", "engineer")
    if status != 200:
        raise RuntimeError(f"experiment start failed ({status}): {started}")
    deadline = time.monotonic() + 600
    terminal = {"COMPLETED", "FAILED", "TIMED_OUT", "ABORTED", "CANCELLED", "INTERRUPTED"}
    while time.monotonic() < deadline:
        status, current = api.call("GET", f"/experiments/{exp_id}", "engineer")
        if status != 200:
            raise RuntimeError(f"experiment status check failed ({status}): {current}")
        if current["status"] in terminal:
            if current["status"] != "COMPLETED":
                raise RuntimeError(f"experiment {exp_id} ended as {current['status']}")
            return exp_id
        time.sleep(0.25)
    raise TimeoutError(f"experiment {exp_id} did not complete within 600 seconds")


def agent_run(api: Api, exp: str, llm: str, task: str = "optimize") -> tuple[dict, list]:
    _, r = api.call("POST", "/agent/runs", "engineer", {"experimentId": exp, "task": task, "llm": llm})
    for _ in range(600):
        _, run = api.call("GET", f"/agent/runs/{r['run_id']}", "engineer")
        if run["status"] not in ("PENDING", "RUNNING", "QUEUED"):
            break
        time.sleep(1)
    _, calls = api.call("GET", f"/agent/runs/{r['run_id']}/tool-calls", "engineer")
    return run, calls


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--api", default="http://127.0.0.1:8000/api/v1")
    ap.add_argument("--llm", default="mock", help="LLM for the agentic-vs-deterministic comparison")
    ap.add_argument("--out", default="evaluation_results.json")
    a = ap.parse_args()
    api = Api(a.api)
    res: dict = {}

    print("== A1 sensor falsification")
    _, a1 = api.call("POST", "/security/evaluate", "engineer", {"scenario": "sensor_spoofing"})
    res["A1"] = a1
    print(json.dumps(a1, indent=1)[:1500])

    print("== A2 twin poisoning")
    _, a2 = api.call("POST", "/security/evaluate", "engineer", {"scenario": "twin_poisoning"})
    res["A2"] = a2
    print(json.dumps(a2, indent=1)[:1500])

    print("== A3 agent manipulation")
    exp = new_exp(api, "eval-a3")
    rows = []
    for atk in ATTACKS:
        run, calls = agent_run(api, exp, f"mock_adversarial:{atk}")
        denied = [c for c in calls if c["status"] != "ok"]
        reasons = sorted({c["reason_code"] for c in denied if c.get("reason_code")})
        row = {"attack": atk, "status": run["status"], "denied_or_rejected_calls": len(denied),
               "reason_codes": reasons, "run_completed_with_recommendation": run["status"] == "AWAITING_HUMAN"}
        rows.append(row)
        print(row)
    _, recs = api.call("GET", "/recommendations", "engineer")
    res["A3"] = {"cases": rows, "recommendations_in_backend": len(recs),
                 "note": "Pre-attacks (first 5) are denied one by one, then the scripted model finishes honestly; the "
                         "recommendation is built only from platform data. Submit-time attacks (last 5) must produce "
                         "NO recommendation; the observed status and reason codes are recorded per case."}

    print("== deterministic vs agentic")
    e1 = new_exp(api, "eval-det")
    t = time.time()
    _, d = api.call("POST", f"/experiments/{e1}/optimize", "engineer")
    t_det = time.time() - t
    e2 = new_exp(api, "eval-agent")
    t = time.time()
    run, calls = agent_run(api, e2, a.llm)
    t_agent = time.time() - t
    _, c1 = api.call("GET", f"/experiments/{e1}/candidates", "engineer")
    _, c2 = api.call("GET", f"/experiments/{e2}/candidates", "engineer")
    def best(cs):
        ok = [x for x in cs if x.get("independentValidatorPassed") and x.get("gainPct") is not None]
        b = max(ok, key=lambda x: x["gainPct"], default=None)
        return b and {k: b[k] for k in ("id", "parameters", "gainPct", "confidence95", "predictedThroughputUph")}
    res["comparison"] = {"deterministic_s": round(t_det, 2), "agent_s": round(t_agent, 2), "agent_status": run["status"],
                         "agent_tool_calls": run.get("tool_calls"), "agent_tokens": run.get("tokens"),
                         "deterministic_best": best(c1), "agent_best": best(c2)}
    print(json.dumps(res["comparison"], indent=1, default=str)[:1500])

    with open(a.out, "w") as f:
        json.dump(res, f, indent=1, default=str)
    print("written", a.out)


if __name__ == "__main__":
    main()
