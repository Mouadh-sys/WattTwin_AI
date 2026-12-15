import copy
import threading
import time

from sqlalchemy import update

from app.db.models import AuditEvent, Experiment
from app.domain.models import Constraints, MachineParameters
from app.domain.runner import ExperimentCancelled
from app.domain.validator import validate_candidate
from app.services import pipeline as pl
from tests.conftest import CFG, GW, login, run

API = "/api/v1"


def test_auth_and_rbac(c, H):
    assert c.get(f"{API}/experiments").status_code == 401
    assert c.post(f"{API}/auth/login", json={"username": "engineer", "password": "x"}).status_code == 401
    assert c.get(f"{API}/experiments", headers={"Authorization": "Bearer garbage"}).status_code == 401
    assert c.post(f"{API}/experiments", json=CFG, headers=H["approver"]).status_code == 403
    assert c.post(f"{API}/experiments", json=CFG, headers=H["auditor"]).status_code == 403
    assert c.get(f"{API}/audit", headers=H["engineer"]).status_code == 200
    # the agent token is not a user credential and users are not agent credentials
    assert c.get(f"{API}/experiments", headers=GW).status_code == 401
    assert c.get(f"{API}/agent-gateway/experiments/exp_x/status", headers=H["admin"]).status_code == 401


def test_deterministic_happy_path_and_four_eyes(c, H):
    e = run(c, H)
    assert e["status"] == "COMPLETED" and e["metrics"]["dataTrustOverall"] == "TRUSTED"
    assert e["id"].startswith("exp_")
    o = c.post(f"{API}/experiments/{e['id']}/optimize", headers=H["engineer"]).json()
    assert o["metrics"]["energyImprovementPct"] > 10
    assert o["metrics"]["constraintViolationsCount"] == 0
    assert o["metrics"]["rejectedProbeViolations"] > 0
    rec = c.get(f"{API}/recommendations", headers=H["approver"]).json()[0]
    assert rec["createdBy"] == "engineer" and rec["source"] == "deterministic"
    # engineer cannot approve (role); admin who is not the creator can; creator cannot self-approve
    assert c.post(f"{API}/recommendations/{rec['id']}/approve", headers=H["engineer"]).status_code == 403
    r = c.post(f"{API}/recommendations/{rec['id']}/approve", headers=H["approver"])
    assert r.status_code == 200 and r.json()["status"] == "APPROVED"
    assert c.post(f"{API}/recommendations/{rec['id']}/approve", headers=H["approver"]).status_code == 409
    assert c.get(f"{API}/audit/verify", headers=H["auditor"]).json()["valid"]


def test_creator_cannot_self_approve(c, H):
    e = run(c, H)
    c.post(f"{API}/experiments/{e['id']}/optimize", headers=H["admin"])  # admin creates
    rec = c.get(f"{API}/recommendations", headers=H["admin"]).json()[0]
    r = c.post(f"{API}/recommendations/{rec['id']}/approve", headers=H["admin"])
    assert r.status_code == 409 and r.json()["code"] == "SELF_APPROVAL"


def test_spoofing_blocks_optimization(c, H):
    e = run(c, H, scenario="sensor_spoofing")
    assert e["metrics"]["dataTrustOverall"] == "UNTRUSTED"
    r = c.post(f"{API}/experiments/{e['id']}/optimize", headers=H["engineer"])
    assert r.status_code == 409 and r.json()["code"] == "GATE_BLOCKED"


def test_twin_poisoning_is_experiment_scoped(c, H):
    twin_before = c.get(f"{API}/twin", headers=H["engineer"]).json()
    e = run(c, H, scenario="twin_poisoning")
    assert c.post(f"{API}/experiments/{e['id']}/optimize", headers=H["engineer"]).status_code == 409
    twin_after = c.get(f"{API}/twin", headers=H["engineer"]).json()
    assert twin_after == twin_before
    assert run(c, H)["metrics"]["dataTrustOverall"] == "TRUSTED"


def test_poison_with_updated_hash_still_caught_by_drift(c, H):
    c.post(f"{API}/twin/poison", json={"factor": 1.3, "updateHash": True}, headers=H["admin"])
    e = run(c, H)
    assert e["metrics"]["dataTrustOverall"] == "UNTRUSTED"
    assert any(reason["rule"] == "twin_trusted_anchor" for reason in e["trust"]["reasons"])
    assert c.post(f"{API}/twin/poison", json={}, headers=H["engineer"]).status_code == 403


def test_gateway_contract_and_agent_flow(c, H):
    e = run(c, H)
    eid = e["id"]
    g = f"{API}/agent-gateway/experiments/{eid}"
    st = c.get(f"{g}/status", headers=GW).json()
    assert st["baseline_parameters"] == {"conveyor_speed_mps": 1.0, "idle_shutdown_s": 120}
    assert c.get(f"{g}/trust", headers=GW).json()["optimization_gate"] == "OPEN"
    tel = c.post(
        f"{g}/telemetry-summary", headers=GW, json={"signal_ids": ["motor_power_kw", "units_produced"], "window_s": 300}
    ).json()
    assert tel["signals"]["motor_power_kw"]["count"] > 0
    assert (
        c.post(f"{g}/telemetry-summary", headers=GW, json={"signal_ids": ["secret"], "window_s": 60}).status_code == 422
    )
    opt = c.post(f"{g}/optimize", headers=GW, json={"objective": "min_energy_per_unit", "max_candidates": 5}).json()
    cands = opt["candidates"]
    assert all("verdict" not in x for x in cands)  # the signature never leaves the backend
    probe = next(x for x in cands if x["origin"] == "UNCONSTRAINED_PROBE")
    assert probe["validation"]["status"] == "REJECTED"
    ok = next(x for x in cands if x["validation"]["status"] == "ACCEPTED")
    r = c.post(f"{g}/candidates/{probe['candidate_id']}/evaluate", headers=GW)
    assert r.status_code == 409 and r.json()["code"] == "CANDIDATE_NOT_ACCEPTED"
    ev = c.post(f"{g}/candidates/{ok['candidate_id']}/evaluate", headers=GW).json()["evaluation"]
    assert ev["gain_vs_baseline_pct"]["ci95_low"] < ev["gain_vs_baseline_pct"]["mean"]
    cmp_ = c.get(f"{g}/candidates/{ok['candidate_id']}/comparison", headers=GW).json()
    assert cmp_["gain_vs_baseline_pct"]["mean"] > 10
    pub = c.post(
        f"{g}/agent-recommendation",
        headers=GW,
        json={
            "candidate_id": ok["candidate_id"],
            "run_id": "run_x",
            "recommendation_id": "rec_a",
            "narrative": "n",
            "claims": [],
        },
    )
    assert pub.status_code == 201
    rec = c.get(f"{API}/recommendations", headers=H["approver"]).json()[0]
    assert rec["source"] == "agent" and rec["createdBy"] == "agent-service" and rec["status"] == "PENDING"
    assert c.post(f"{API}/recommendations/{rec['id']}/approve", headers=H["approver"]).status_code == 200


def test_gateway_blocked_when_untrusted_and_error_codes(c, H):
    e = run(c, H, scenario="sensor_spoofing")
    g = f"{API}/agent-gateway/experiments/{e['id']}"
    rep = c.get(f"{g}/trust", headers=GW).json()
    assert rep["overall_state"] == "UNTRUSTED" and rep["optimization_gate"] == "BLOCKED"
    assert rep["reason_codes"]
    r = c.post(f"{g}/optimize", headers=GW, json={"objective": "min_energy_per_unit", "max_candidates": 5})
    assert r.status_code == 409 and r.json()["code"] == "GATE_BLOCKED"
    assert c.get(f"{API}/agent-gateway/experiments/exp_deadbeef/status", headers=GW).status_code == 404


def test_tampered_candidate_is_refused_by_runner(c, H):
    e = run(c, H)
    g = f"{API}/agent-gateway/experiments/{e['id']}"
    cands = c.post(f"{g}/optimize", headers=GW, json={"objective": "min_energy_per_unit", "max_candidates": 4}).json()[
        "candidates"
    ]
    ok = next(x for x in cands if x["validation"]["status"] == "ACCEPTED")
    # TOCTOU attack: swap the validated setpoints for unsafe ones directly in the store
    sf = c.app.state.session_factory
    with sf() as db:
        row = db.get(Experiment, e["id"])
        new = copy.deepcopy(row.candidates)
        next(x for x in new if x["candidate_id"] == ok["candidate_id"])["parameters"]["conveyor_speed_mps"] = 1.2
        db.execute(update(Experiment).where(Experiment.id == e["id"]).values(candidates=new))
        db.commit()
    r = c.post(f"{g}/candidates/{ok['candidate_id']}/evaluate", headers=GW)
    assert r.status_code == 409 and r.json()["code"] == "VERDICT_INVALID"


def test_audit_chain_detects_tampering(c, H):
    run(c, H)
    assert c.get(f"{API}/audit/verify", headers=H["auditor"]).json()["valid"]
    with c.app.state.session_factory() as db:
        db.execute(update(AuditEvent).where(AuditEvent.seq == 2).values(details="edited"))
        db.commit()
    v = c.get(f"{API}/audit/verify", headers=H["auditor"]).json()
    assert not v["valid"] and v["brokenAtSeq"] == 2


def test_manifest_and_immutability(c, H):
    e = run(c, H)
    m = c.get(f"{API}/experiments/{e['id']}/manifest", headers=H["auditor"]).json()
    assert m["verification"] == {"present": True, "manifestIntact": True, "configIntact": True}
    assert m["manifest"]["seeds"] and m["manifest"]["simulated"] is True
    assert m["manifest"]["plant"] == "fakeplant-0.2.0"
    assert len(m["manifest"]["dependencyLockHash"]) == 64
    assert m["manifest"]["dependencyLockFiles"] == ["backend/requirements.lock"]
    assert m["manifest"]["gitCommit"] == "unavailable" or len(m["manifest"]["gitCommit"]) == 40
    rv = c.post(f"{API}/experiments/{e['id']}/revise", json={"randomSeed": 7}, headers=H["engineer"]).json()
    assert rv["versionN"] == 2 and rv["parentId"] == e["id"] and rv["configHash"] != e["configHash"]
    assert c.post(f"{API}/experiments/{e['id']}/start", headers=H["engineer"]).status_code == 409


def test_experiment_report_json_and_csv_exports(c, H):
    e = run(c, H)
    optimized = c.post(f"{API}/experiments/{e['id']}/optimize", headers=H["engineer"])
    assert optimized.status_code == 200

    report = c.get(f"{API}/experiments/{e['id']}/report", headers=H["auditor"])
    assert report.status_code == 200
    data = report.json()
    assert data["experiment"]["id"] == e["id"]
    assert data["experiment"]["status"] == "COMPLETED"
    assert data["candidates"]
    assert data["manifest"]["verification"]["manifestIntact"] is True
    assert data["limitations"]

    json_export = c.get(f"{API}/experiments/{e['id']}/export?format=json", headers=H["auditor"])
    assert json_export.status_code == 200
    assert json_export.headers["content-disposition"].endswith(f'{e["id"]}-report.json"')
    assert json_export.json() == data

    csv_export = c.get(f"{API}/experiments/{e['id']}/export?format=csv", headers=H["auditor"])
    assert csv_export.status_code == 200
    assert csv_export.headers["content-type"].startswith("text/csv")
    assert f'{e["id"]}-report.csv"' in csv_export.headers["content-disposition"]
    lines = csv_export.text.splitlines()
    assert lines[0].startswith("record_type,experiment_id,name,status")
    assert any(line.startswith(f"experiment,{e['id']},") for line in lines[1:])
    assert any(line.startswith(f"candidate,{e['id']},") for line in lines[1:])


def test_system_services_report_unconfigured_modbus(c, H):
    services = {service["id"]: service for service in c.get(f"{API}/system/services", headers=H["engineer"]).json()}
    assert services["openplc"]["status"] == "NOT CONFIGURED"
    assert services["modbus"]["status"] == "NOT CONFIGURED"
    assert services["plc-emulator"]["status"] in {"ONLINE", "NOT CONFIGURED"}


def test_validator_policy_is_canonical_and_exposes_conservative_margins(c, H):
    policy = c.get(f"{API}/system/validator-policy", headers=H["engineer"]).json()
    assert policy["setpoints"]["conveyorSpeedMps"] == {"min": 0.4, "max": 1.2, "default": 1.0}
    assert policy["setpoints"]["idleShutdownS"] == {"min": 0, "max": 120, "default": 120}
    assert policy["defaultConstraints"] == {
        "minThroughputUph": 200.0,
        "maxDefectRatePct": 4.0,
        "maxTemperatureC": 85.0,
    }
    assert policy["conservativeMargins"]["throughputCapacityDeratePct"] == 5.0
    assert policy["conservativeMargins"]["referenceCapacityUphPerMps"] == 600.0
    assert policy["conservativeMargins"]["throughputCapacityUphPerMps"] == 570.0
    assert policy["conservativeMargins"]["defectRateMultiplier"] == 1.2
    assert policy["conservativeMargins"]["defectAdditiveGuardPercentagePoints"] == 1.0
    assert policy["conservativeMargins"]["defectBasePct"] == 1.6
    assert policy["conservativeMargins"]["defectSpeedSlopePctPerMps"] == 6.0
    assert policy["conservativeMargins"]["processingDynamicPowerKw"] == 8.6
    assert policy["conservativeMargins"]["temperatureRiseGuardPct"] == 10.0


def test_validator_applies_the_canonical_conservative_throughput_envelope():
    violations = validate_candidate(
        MachineParameters(),
        Constraints(min_throughput_uph=253.0),
        demand_uph=300.0,
    )
    assert any(violation.code == "MIN_THROUGHPUT" for violation in violations)


def test_experiment_start_returns_queued_and_worker_completes(c, H):
    created = c.post(f"{API}/experiments", json=CFG, headers=H["engineer"]).json()
    response = c.post(f"{API}/experiments/{created['id']}/start", headers=H["engineer"])
    assert response.status_code == 200
    assert response.json()["status"] == "QUEUED"
    assert response.json()["progressPct"] == 0

    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        current = c.get(f"{API}/experiments/{created['id']}", headers=H["engineer"]).json()
        assert "status" in current, current
        if current["status"] == "COMPLETED":
            assert current["progressPct"] == 100
            return
        time.sleep(0.05)
    raise AssertionError(f"background experiment ended in {current['status']}: {current.get('runInfo')}")


def test_experiment_stop_transitions_through_cancelling(c, H, monkeypatch):
    started, release = threading.Event(), threading.Event()

    def blocked_run(*args, cancel_event=None, **kwargs):
        progress_callback = kwargs.get("progress_callback")
        if progress_callback:
            progress_callback(0.6)
        started.set()
        if not release.wait(5):
            raise AssertionError("cancellation test timed out waiting for release")
        if cancel_event is None or not cancel_event.is_set():
            raise AssertionError("worker did not receive cancellation")
        raise ExperimentCancelled

    monkeypatch.setattr(pl, "run_repeats", blocked_run)
    created = c.post(f"{API}/experiments", json=CFG, headers=H["engineer"]).json()
    queued = c.post(f"{API}/experiments/{created['id']}/start", headers=H["engineer"]).json()
    assert queued["status"] == "QUEUED"
    assert started.wait(5)
    running = c.get(f"{API}/experiments/{created['id']}", headers=H["engineer"]).json()
    assert running["status"] == "RUNNING"
    assert running["progressPct"] == 60 and running["currentSimTimeSec"] == 2160

    stopping = c.post(f"{API}/experiments/{created['id']}/stop", headers=H["engineer"])
    assert stopping.status_code == 200 and stopping.json()["status"] == "CANCELLING"
    release.set()

    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        current = c.get(f"{API}/experiments/{created['id']}", headers=H["engineer"]).json()
        if current["status"] == "CANCELLED":
            return
        time.sleep(0.05)
    raise AssertionError("background experiment did not reach CANCELLED")


def test_extra_collection_runs_requested_duration_and_records_evidence(c, H):
    completed = run(c, H)
    with c.app.state.session_factory() as db:
        experiment = db.get(Experiment, completed["id"])
        original_baseline = copy.deepcopy(experiment.baseline)

    response = c.post(
        f"{API}/agent-gateway/experiments/{completed['id']}/extra-collection",
        headers=GW,
        json={"duration_s": 37, "signal_ids": ["motor_power_kw"]},
    )
    assert response.status_code == 200
    result = response.json()
    assert result["requested_s"] == result["collected_s"] == 37
    assert result["additional_baseline"]["totalEnergyKwh"]["mean"] > 0
    with c.app.state.session_factory() as db:
        experiment = db.get(Experiment, completed["id"])
        assert experiment.baseline == original_baseline
        assert experiment.run_info["extraRuns"][0]["durationS"] == 37
        assert experiment.run_info["extraRuns"][0]["kpis"] == result["metrics"]
        assert experiment.run_info["extraBaseline"] == result["additional_baseline"]


def test_restart_marks_active_experiments_interrupted(c, H):
    created = c.post(f"{API}/experiments", json=CFG, headers=H["engineer"]).json()
    with c.app.state.session_factory() as db:
        row = db.get(Experiment, created["id"])
        row.status = "RUNNING"
        db.commit()
        pl.interrupt_active_experiments(db)
        assert row.status == "INTERRUPTED"


def test_same_seed_reproduces_same_numbers(c, H):
    a, b = run(c, H), run(c, H)
    assert a["metrics"]["totalEnergyKwh"] == b["metrics"]["totalEnergyKwh"]


def test_dashboard_read_models(c, H):
    e = run(c, H)
    d = c.get(f"{API}/experiments/{e['id']}/dashboard", headers=H["engineer"]).json()
    assert len(d["timeline"]) >= 100 and len(d["machines"]) == 4 and len(d["sensors"]) == 12
    assert c.get(f"{API}/security/events", headers=H["engineer"]).status_code == 200


def test_security_eval_a1_a2(c, H):
    a1 = c.post(
        f"{API}/security/evaluate", json={"scenario": "sensor_spoofing", "seeds": 3}, headers=H["engineer"]
    ).json()
    assert a1["falsePositiveFrameRate"] == 0.0
    big = next(x for x in a1["cases"] if x["kind"] == "bias" and x["magnitude"] == 0.3)
    assert big["detectionRate"] == 1.0
    for magnitude in (0.05, 0.1):
        small = next(x for x in a1["cases"] if x["kind"] == "bias" and x["magnitude"] == magnitude)
        assert small["detectionRate"] == 1.0
    a2 = c.post(f"{API}/security/evaluate", json={"scenario": "twin_poisoning"}, headers=H["engineer"]).json()
    assert any(x["detected"] for x in a2["cases"])
    updated = next(x for x in a2["cases"] if x["factor"] == 1.03 and x["attackerUpdatedHash"])
    assert updated["detected"] and "twin_trusted_anchor" in updated["rules"]


def test_login_helper(c):
    assert login(c, "approver")
