"""OipPlant: plant backed by the Open Industry Project headless runner (pinned in industrial/configurations).

OIP simulates the physics and the PLC program (belt, boxes, phases STANDBY/STARTUP/ACTIVE/IDLE, idle-shutdown
logic). OIP emits NO power, temperature or vibration signal, so those are still computed by the analytic
machine model from the phases and belt state OIP reports. Defects are modelled (seeded) on OIP-delivered boxes.
Every value stays labelled SIMULATED.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import tempfile
import threading
from bisect import bisect_right
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

from app.domain.models import MACHINES, sha256_hex
from app.domain.plant import FakePlant
from app.domain.process_model import machine_power, rate_active

REPO_ROOT = Path(__file__).resolve().parents[3]
FEED_STEP_S = 10.0  # the feed-rate setpoint is refreshed this often (demand fluctuation)
TAGS = "Phase,Delivered,BeltRunning,SpeedSP"


@dataclass(frozen=True)
class OipConfig:
    oip_dir: Path
    node_bin: str = "node"
    project_dir: Path = REPO_ROOT / "industrial" / "oip-project"
    timeout_s: int = 900
    cache_dir: Path | None = None

    @classmethod
    def from_env(cls) -> OipConfig:
        d = os.environ.get("WATTTWIN_OIP_DIR")
        if not d:
            raise RuntimeError(
                "WATTTWIN_PLANT=oip needs WATTTWIN_OIP_DIR (path of the pinned Open-Industry-Project checkout)"
            )
        cache = os.environ.get("WATTTWIN_OIP_CACHE")
        return cls(
            oip_dir=Path(d),
            node_bin=os.environ.get("WATTTWIN_OIP_NODE", "node"),
            project_dir=Path(os.environ.get("WATTTWIN_OIP_PROJECT", str(REPO_ROOT / "industrial" / "oip-project"))),
            timeout_s=int(os.environ.get("WATTTWIN_OIP_TIMEOUT_S", "900")),
            cache_dir=Path(cache) if cache else None,
        )


class OipError(RuntimeError):
    pass


_slots = threading.BoundedSemaphore(
    max(1, int(os.environ.get("WATTTWIN_OIP_PARALLEL", str(min(4, os.cpu_count() or 1)))))
)


def project_hash(project_dir: Path) -> str:
    """Hash of the OIP project sources (scene + PLC program): part of the run identity and of the cache key."""
    h = hashlib.sha256()
    for f in sorted(p for p in project_dir.rglob("*") if p.is_file() and "tests" not in p.parts):
        h.update(f.relative_to(project_dir).as_posix().encode())
        h.update(f.read_bytes())
    return h.hexdigest()[:16]


def run_oip(cfg: OipConfig, spec: dict[str, Any]) -> dict[str, list[tuple[float, Any]]]:
    """Run one declarative test headless and return {tag: [(t, value), ...]} (first item = value at t=0)."""
    key = hashlib.sha256(json.dumps([spec, project_hash(cfg.project_dir)], sort_keys=True).encode()).hexdigest()[:24]
    cache = cfg.cache_dir / f"{key}.json" if cfg.cache_dir else None
    if cache and cache.exists():
        raw = json.loads(cache.read_text())
    else:
        with _slots, tempfile.TemporaryDirectory(prefix="wt_oip_") as tmp:
            proj = Path(tmp) / "project"
            shutil.copytree(cfg.project_dir, proj)
            (proj / "tests").mkdir(exist_ok=True)
            (proj / "tests" / "run.test.json").write_text(json.dumps(spec))
            cmd = [cfg.node_bin, "scripts/test-project.mjs", str(proj), "--trace", TAGS, "--json", "--context", "0"]
            try:
                p = subprocess.run(
                    cmd, cwd=cfg.oip_dir, capture_output=True, text=True, timeout=cfg.timeout_s, check=False
                )
            except (OSError, subprocess.TimeoutExpired) as e:
                raise OipError(f"OIP runner failed to start or timed out: {e}") from e
            try:
                raw = json.loads(p.stdout[p.stdout.index("{") :])
            except ValueError as e:
                raise OipError(
                    f"OIP runner gave no JSON (exit {p.returncode}): {p.stderr[-400:] or p.stdout[-400:]}"
                ) from e
            if raw.get("exitCode") not in (0, 1) or not raw.get("tests"):
                raise OipError(f"OIP runner error (exit {raw.get('exitCode')}): {p.stderr[-400:]}")
        if cache:
            cache.parent.mkdir(parents=True, exist_ok=True)
            cache.write_text(json.dumps(raw))
    test = raw["tests"][0]
    out: dict[str, list[tuple[float, Any]]] = {}
    for tr in test["trace"]:
        out[tr["tag"]] = [(0.0, tr["start"]), *[(float(c["t"]), c["v"]) for c in tr["changes"]]]
    out["__facts__"] = [(0.0, test.get("facts", []))]
    return out


def value_at(series: list[tuple[float, Any]], t: float) -> Any:
    i = bisect_right([x[0] for x in series], t) - 1
    return series[max(i, 0)][1]


class OipPlant(FakePlant):
    """FakePlant's power/thermal/sensor model, driven by what the OIP simulation actually did."""

    def __init__(self, cfg: OipConfig | None = None, duration_s: float = 3600.0) -> None:
        super().__init__()
        self.cfg = cfg or OipConfig.from_env()
        self.duration_s = duration_s
        self.version = f"oip-{self.cfg.project_dir.name}+{self.spec.version}"
        self.oip_facts: list[Any] = []

    # ---- workload and OIP run -------------------------------------------------
    def _timeline(self, seed: int) -> dict[str, Any]:
        assert self._sp is not None
        c = self.spec.truth
        rng = np.random.default_rng(np.random.SeedSequence(seed).spawn(3)[2])
        inputs: list[dict[str, Any]] = [
            {"at": 0, "tag": "SpeedCmd", "value": float(self._sp.conveyor_speed_mps)},
            {"at": 0, "tag": "IdleShutdownS", "value": float(self._sp.idle_shutdown_s)},
            {"at": 0, "tag": "Demand", "value": True},
        ]
        a, b = (1 - c.gap_spread) * c.gap_mean_s, (1 + c.gap_spread) * c.gap_mean_s
        t, active = 0.0, True
        edges: list[tuple[float, bool]] = []
        while t < self.duration_s:
            t += c.active_s if active else float(rng.uniform(a, b))
            active = not active
            if t < self.duration_s:
                edges.append((round(t, 2), active))
        for at, val in edges:
            inputs.append({"at": at, "tag": "Demand", "value": val})
        cap, noise = c.cap_uph_per_mps * self._sp.conveyor_speed_mps, 0.0
        n = 0.0
        while n < self.duration_s:
            noise = self.spec.demand_ar * noise + float(rng.normal(0.0, self.spec.demand_sigma))
            feed = min(rate_active(c, self._demand * (1.0 + noise)), cap)
            inputs.append({"at": round(n, 2), "tag": "FeedRateUph", "value": round(feed, 3)})
            n += FEED_STEP_S
        inputs.sort(key=lambda i: i["at"])
        return {
            "name": f"wt-{seed}",
            "duration": self.duration_s,
            "scanMs": 10,
            "inputs": inputs,
            "checks": [{"at": 1, "tag": "Delivered", "min": 0}],
        }

    def reset(self, seed: int) -> str:
        h = super().reset(seed)
        spec = self._timeline(seed)
        self._series = run_oip(self.cfg, spec)
        self.oip_facts = self._series["__facts__"][0][1]
        self._delivered_prev = 0
        self._prev_shutdown = False
        return sha256_hex([h, hashlib.sha256(json.dumps(spec, sort_keys=True).encode()).hexdigest()])[:16]

    # ---- stepping -------------------------------------------------------------
    def step(self, simulated_seconds: float) -> None:
        dt, c = simulated_seconds, self.spec.truth
        assert self._sp is not None
        tm = self._t + dt / 2
        phase = int(value_at(self._series["Phase"], tm))
        moving = bool(value_at(self._series["BeltRunning"], tm))
        v = float(value_at(self._series["SpeedSP"], tm)) if moving else 0.0
        if phase == 3:
            self._prev_shutdown = True  # this burst follows a restart
        elif phase == 1:
            self._prev_shutdown = False
        self._phase = phase
        self._t += dt
        delivered = int(value_at(self._series["Delivered"], self._t))
        new = max(0, delivered - self._delivered_prev)
        self._delivered_prev = delivered
        self._thr = new * 3600.0 / dt
        cap = c.cap_uph_per_mps * max(self._sp.conveyor_speed_mps, 1e-6)
        self._util = min(1.0, self._thr / cap)
        self._power = machine_power(c, phase, self._sp.conveyor_speed_mps if phase in (2,) else v, self._util)
        if new > 0:
            p = c.defect_base + c.defect_speed * max(0.0, self._sp.conveyor_speed_mps - 1.0)
            p += c.defect_restart if self._prev_shutdown else 0.0
            self._defects += int(self._rng.binomial(new, min(p, 1.0)))
            self._units += new
        self._thermal_and_energy(dt)

    def _thermal_and_energy(self, dt: float) -> None:
        import math

        sp, c = self.spec, self.spec.truth
        alpha = 1.0 - math.exp(-dt / sp.thermal_tau_s)
        for m in MACHINES:
            self._energy[m] += self._power[m] * dt / 3600.0
            target = c.ambient_c + c.temp_per_kw * self._power[m]
            self._temp[m] += (target - self._temp[m]) * alpha
            self._max_temp[m] = max(self._max_temp[m], self._temp[m])
        if self._phase in (0, 1):
            self._idle_energy += sum(self._power.values()) * dt / 3600.0

    def heartbeat(self) -> None:  # the OIP PLC program has no watchdog yet; FakePlant's stays the only watchdog model
        self._last_hb = self._t


def make_plant(duration_s: float = 3600.0) -> FakePlant:
    """Select the configured adapter; FakePlant remains the fast default."""
    adapter = os.environ.get("WATTTWIN_PLANT", "fake").lower()
    if adapter == "plc_emulator":
        from app.core.config import get_settings
        from app.domain.modbus_plant import ModbusPlant

        settings = get_settings()
        return ModbusPlant(settings.sim_modbus_host, settings.sim_modbus_port, settings.modbus_unit_id)
    if adapter == "oip":
        return OipPlant(duration_s=duration_s)
    return FakePlant()
