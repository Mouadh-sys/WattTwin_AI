"""OipPlant: timeline construction and phase->power mapping (OIP stubbed); real OIP run only if configured."""

import os

import pytest

from app.domain import oip_plant
from app.domain.models import ExperimentConfig, MachineParameters
from app.domain.oip_plant import OipConfig, OipPlant, value_at
from app.domain.runner import run_once


def fake_series(duration: float) -> dict:
    return {
        "Phase": [(0.0, 2), (100.0, 1), (130.0, 0), (200.0, 3), (210.0, 2)],
        "BeltRunning": [(0.0, True), (130.0, False), (200.0, True)],
        "SpeedSP": [(0.0, 0.85)],
        "Delivered": [(0.0, 0), *[(10.0 * i, i) for i in range(1, int(duration // 10))]],
        "__facts__": [(0.0, [])],
    }


def make(monkeypatch, sp: MachineParameters) -> OipPlant:
    monkeypatch.setattr(oip_plant, "run_oip", lambda cfg, spec: fake_series(spec["duration"]))
    p = OipPlant(OipConfig(oip_dir=oip_plant.REPO_ROOT), duration_s=600)
    p.prepare(sp, 750.0)
    p.reset(7)
    return p


def test_value_at_is_piecewise_constant():
    s = [(0.0, 1), (10.0, 2)]
    assert value_at(s, 0.0) == 1 and value_at(s, 9.99) == 1 and value_at(s, 10.0) == 2


def test_timeline_carries_setpoints_and_alternating_demand(monkeypatch):
    p = make(monkeypatch, MachineParameters(conveyor_speed_mps=0.85, idle_shutdown_s=20))
    spec = p._timeline(7)
    tags = {(i["tag"], i["value"]) for i in spec["inputs"] if i["at"] == 0}
    assert ("SpeedCmd", 0.85) in tags and ("IdleShutdownS", 20.0) in tags and ("Demand", True) in tags
    demand = [i["value"] for i in spec["inputs"] if i["tag"] == "Demand"]
    assert demand[:4] == [True, False, True, False]
    feeds = [i["value"] for i in spec["inputs"] if i["tag"] == "FeedRateUph"]
    assert max(feeds) <= 600.0 * 0.85 + 1e-6  # capped by the belt cadence limit


def test_timeline_is_seeded(monkeypatch):
    p = make(monkeypatch, MachineParameters(conveyor_speed_mps=0.85, idle_shutdown_s=20))
    assert p._timeline(7) == p._timeline(7) and p._timeline(7) != p._timeline(8)


def test_phase_drives_power_and_energy(monkeypatch):
    p = make(monkeypatch, MachineParameters(conveyor_speed_mps=0.85, idle_shutdown_s=20))
    powers = {}
    for _ in range(int(300 / 5)):
        p.step(5.0)
        powers[p._phase] = sum(p._power.values())
    assert powers[2] > powers[1] > powers[0]  # ACTIVE > IDLE > STANDBY
    out = p.stop()
    assert out.total_energy_kwh > 0 and out.units_total > 0 and out.idle_energy_kwh > 0


@pytest.mark.skipif(not os.environ.get("WATTTWIN_OIP_DIR"), reason="needs a pinned Open-Industry-Project checkout")
def test_real_oip_run_is_deterministic():
    os.environ["WATTTWIN_PLANT"] = "oip"
    cfg = ExperimentConfig(name="oip", simulation_duration_sec=600, repeats=1, sample_period_s=30)
    a = run_once(cfg, MachineParameters(conveyor_speed_mps=0.9, idle_shutdown_s=30), 5)
    b = run_once(cfg, MachineParameters(conveyor_speed_mps=0.9, idle_shutdown_s=30), 5)
    assert a.kpis == b.kpis and a.kpis["unitsTotal"] > 0
