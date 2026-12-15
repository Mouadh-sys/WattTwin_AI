"""Integration tests: real backend (uvicorn subprocess) + real agent-service code over HTTP."""

from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "agent-service" / "src"))


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _wait_for_health(proc, url: str, expected_service: str, log_path: Path) -> None:
    deadline = time.monotonic() + 60
    last_error = "health endpoint did not respond"
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            break
        try:
            with urllib.request.urlopen(url + "/api/v1/health", timeout=2) as response:
                health = json.loads(response.read())
            if (
                health.get("status") == "ok"
                and health.get("service") == expected_service
            ):
                return
            last_error = f"unexpected health response: {health!r}"
        except Exception as exc:  # noqa: BLE001
            last_error = str(exc)
        time.sleep(0.25)
    logs = log_path.read_text(errors="replace")[-4000:] if log_path.exists() else ""
    raise RuntimeError(f"{expected_service} did not become ready: {last_error}\n{logs}")


def _stop_process(proc) -> None:
    if proc.poll() is not None:
        return
    proc.terminate()
    try:
        proc.wait(timeout=10)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait(timeout=10)


@pytest.fixture(scope="session")
def service_ports():
    backend_port = _free_port()
    agent_port = _free_port()
    while agent_port == backend_port:
        agent_port = _free_port()
    return {"backend": backend_port, "agent": agent_port}


@pytest.fixture(scope="session")
def backend(tmp_path_factory, service_ports):
    port = service_ports["backend"]
    db = tmp_path_factory.mktemp("db") / "bk.db"
    log_path = db.parent / "backend.log"
    env = os.environ | {
        "WATTTWIN_DATABASE_URL": f"sqlite+pysqlite:///{db}",
        "WATTTWIN_ENV": "test",
        "WATTTWIN_AGENT_SERVICE_TOKEN": "it-agent-token",
        "PYTHONPATH": str(ROOT / "backend"),
        "WATTTWIN_AGENT_SERVICE_URL": f"http://127.0.0.1:{service_ports['agent']}",
    }
    with log_path.open("w") as log:
        p = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "uvicorn",
                "app.main:app",
                "--port",
                str(port),
                "--log-level",
                "warning",
            ],
            cwd=ROOT / "backend",
            env=env,
            stdout=log,
            stderr=subprocess.STDOUT,
        )
    url = f"http://127.0.0.1:{port}"
    try:
        _wait_for_health(p, url, "watttwin-backend", log_path)
        yield url
    finally:
        _stop_process(p)


@pytest.fixture(scope="session")
def agent_server(backend, tmp_path_factory, service_ports):
    del (
        backend
    )  # the agent process must start only after the backend health check passes
    db_dir = tmp_path_factory.mktemp("agent-service")
    log_path = db_dir / "agent.log"
    env = os.environ | {
        "WATTTWIN_AGENT_ENV": "test",
        "WATTTWIN_AGENT_DB_PATH": str(db_dir / "agent.db"),
        "WATTTWIN_AGENT_PLATFORM_MODE": "http",
        "WATTTWIN_AGENT_PLATFORM_URL": f"http://127.0.0.1:{service_ports['backend']}",
        "WATTTWIN_AGENT_PLATFORM_TOKEN": "it-agent-token",
        "WATTTWIN_AGENT_LLM_PROVIDER": "mock",
        "PYTHONPATH": os.pathsep.join(
            (str(ROOT / "agent-service" / "src"), str(ROOT / "backend"))
        ),
    }
    with log_path.open("w") as log:
        p = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "uvicorn",
                "agent_service.main:app",
                "--port",
                str(service_ports["agent"]),
                "--log-level",
                "warning",
            ],
            cwd=ROOT / "agent-service",
            env=env,
            stdout=log,
            stderr=subprocess.STDOUT,
        )
    url = f"http://127.0.0.1:{service_ports['agent']}"
    try:
        _wait_for_health(p, url, "watttwin-agent", log_path)
        yield url
    finally:
        _stop_process(p)


@pytest.fixture()
def agent(backend, agent_server, tmp_path):
    del (
        agent_server
    )  # do not run agent integration cases until both HTTP services are healthy
    from agent_service.application.service import AgentService
    from agent_service.core.config import Settings

    s = Settings(
        env="test",
        db_path=str(tmp_path / "agent.db"),
        platform_mode="http",
        platform_url=backend,
        platform_token="it-agent-token",
        llm_provider="mock",
    )
    return AgentService(s)
