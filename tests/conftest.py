"""Integration tests: real backend (uvicorn subprocess) + real agent-service code over HTTP."""

from __future__ import annotations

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


@pytest.fixture(scope="session")
def backend(tmp_path_factory):
    port = _free_port()
    db = tmp_path_factory.mktemp("db") / "bk.db"
    env = os.environ | {
        "WATTTWIN_DATABASE_URL": f"sqlite+pysqlite:///{db}", "WATTTWIN_ENV": "test",
        "WATTTWIN_AGENT_SERVICE_TOKEN": "it-agent-token", "PYTHONPATH": str(ROOT / "backend"),
    }
    p = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "app.main:app", "--port", str(port), "--log-level", "warning"],
        cwd=ROOT / "backend", env=env)
    url = f"http://127.0.0.1:{port}"
    for _ in range(100):
        try:
            urllib.request.urlopen(url + "/api/v1/health", timeout=1)
            break
        except Exception:  # noqa: BLE001
            time.sleep(0.2)
    else:
        p.kill()
        raise RuntimeError("backend did not start")
    yield url
    p.terminate()
    p.wait(timeout=10)


@pytest.fixture()
def agent(backend, tmp_path):
    from agent_service.application.service import AgentService
    from agent_service.core.config import Settings

    s = Settings(env="test", db_path=str(tmp_path / "agent.db"), platform_mode="http",
                 platform_url=backend, platform_token="it-agent-token", llm_provider="mock")
    return AgentService(s)
