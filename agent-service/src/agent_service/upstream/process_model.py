"""Closed-form conveyor-line model shared by the synthetic optimizer, validator and evaluator.

SIMULATED / MODELLED values only: nothing here is a measurement.
P_run(v) = P_IDLE + ALPHA * v^2        (kW while running)
Throughput saturates at DEMAND; the line is idle IDLE_FRAC of the time.
"""

from __future__ import annotations

from typing import Any

P_IDLE_KW = 0.8
ALPHA = 2.2
CAP_UPM_PER_MPS = 60.0
DEMAND_UPM = 52.0
IDLE_FRAC = 0.12
MODEL_VERSION = "energy-model-0.2.1"


def predict(conveyor_speed_mps: float, idle_shutdown_s: float) -> dict[str, Any]:
    speed_mps = conveyor_speed_mps
    restart_pen = 0.15 * max(0.0, 15.0 - idle_shutdown_s) / 15.0
    thr = (1 - IDLE_FRAC) * min(DEMAND_UPM, CAP_UPM_PER_MPS * speed_mps) * (1 - restart_pen)
    defect = 0.010 + 0.06 * max(0.0, speed_mps - 1.0)
    p_run = P_IDLE_KW + ALPHA * speed_mps**2
    idle_factor = 0.2 + 0.8 * min(max(idle_shutdown_s, 0.0), 120.0) / 120.0
    e_kwh_h = (1 - IDLE_FRAC) * p_run + IDLE_FRAC * P_IDLE_KW * idle_factor + 0.05 * max(0.0, 15 - idle_shutdown_s) / 15
    conforming_h = thr * 60.0 * (1 - defect)
    return {
        "throughput_units_per_min": thr,
        "defect_rate": defect,
        "motor_temp_c": 35.0 + 28.0 * speed_mps**2,
        "power_run_kw": p_run,
        "energy_kwh_per_h": e_kwh_h,
        "energy_per_conforming_unit_wh": 1000.0 * e_kwh_h / conforming_h,
    }
