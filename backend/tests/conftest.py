import pytest
from fastapi.testclient import TestClient

from app.main import create_app

CFG = {
    "name": "t",
    "scenario": "normal",
    "productionTarget": 250,
    "simulationDurationSec": 3600,
    "objective": "min_energy_per_unit",
    "randomSeed": 42,
    "repeats": 3,
}


@pytest.fixture()
def c():
    with TestClient(create_app("sqlite+pysqlite:///:memory:")) as client:
        yield client


def login(c, user):
    r = c.post("/api/v1/auth/login", json={"username": user, "password": user})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['accessToken']}"}


@pytest.fixture()
def H(c):
    return {u: login(c, u) for u in ("engineer", "approver", "auditor", "admin")}


GW = {"Authorization": "Bearer dev-agent-token"}


def run(c, H, **over):
    e = c.post("/api/v1/experiments", json=CFG | over, headers=H["engineer"]).json()
    return c.post(f"/api/v1/experiments/{e['id']}/start", headers=H["engineer"]).json()
