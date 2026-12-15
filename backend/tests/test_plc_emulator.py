import os
import socket
import struct
import subprocess
import sys
import time

import pytest
from pymodbus.client import ModbusTcpClient

from app.core.config import get_settings
from app.domain.modbus_plant import ModbusPlant
from app.domain.models import ExperimentConfig, MachineParameters
from app.domain.runner import run_once
from app.services.plc_emulator import create_context


def _real_words(value: float) -> list[int]:
    return list(struct.unpack(">HH", struct.pack(">f", value)))


def test_plc_emulator_spawner_pulse_matches_three_scan_program() -> None:
    _, controller = create_context()

    def spawner_is_running() -> bool:
        return bool(controller.getValues(1, 1, count=1)[0])  # type: ignore[no-untyped-call]

    controller.setValues(16, 4, _real_words(360000.0))
    controller.setValues(16, 16, [1])
    assert not spawner_is_running()
    for _ in range(3):
        controller.setValues(16, 16, [1])
        assert spawner_is_running()
    controller.setValues(16, 16, [1])
    assert not spawner_is_running()


def test_plc_emulator_executes_program_over_real_modbus_exchange(monkeypatch: pytest.MonkeyPatch) -> None:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    env = os.environ | {"PLC_EMULATOR_HOST": "127.0.0.1", "PLC_EMULATOR_PORT": str(port)}
    server = subprocess.Popen(
        [sys.executable, "-m", "app.services.plc_emulator"],
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    client = ModbusTcpClient("127.0.0.1", port=port, timeout=1)
    try:
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline and server.poll() is None:
            if client.connect():  # type: ignore[no-untyped-call]
                break
            time.sleep(0.05)
        assert client.connected, "PLC emulator did not open its Modbus TCP port"

        inputs = [0] * 17
        inputs[0:2] = _real_words(0.8)
        inputs[2:4] = _real_words(0.0)
        inputs[4:6] = _real_words(250.0)
        inputs[6] = 0
        inputs[16] = 1000
        written = client.write_registers(0, inputs, slave=1)
        assert not written.isError()
        stopped = client.read_holding_registers(100, count=3, slave=1)
        stopped_coils = client.read_coils(0, count=2, slave=1)
        assert not stopped.isError() and not stopped_coils.isError()
        assert stopped.registers[2] == 0
        assert stopped_coils.bits[0] is False

        inputs[6] = 1
        inputs[16] = 1
        written = client.write_registers(0, inputs, slave=1)
        assert not written.isError()
        running = client.read_holding_registers(100, count=3, slave=1)
        running_coils = client.read_coils(0, count=2, slave=1)
        assert not running.isError() and not running_coils.isError()
        assert running.registers[2] == 3
        assert running_coils.bits[0] is True

        plant = ModbusPlant("127.0.0.1", port)
        plant.prepare(MachineParameters(conveyor_speed_mps=0.8, idle_shutdown_s=120), 250.0)
        plant.reset(42)
        plant.step(5.0)
        tags = plant.read_tags()
        assert tags["line.state"].value == 2.0
        assert abs(tags["line.speed_mps"].value - 0.8) < 1e-6
        assert plant.stop().duration_s == 5.0

        monkeypatch.setenv("WATTTWIN_PLANT", "plc_emulator")
        monkeypatch.setenv("WATTTWIN_SIM_MODBUS_HOST", "127.0.0.1")
        monkeypatch.setenv("WATTTWIN_SIM_MODBUS_PORT", str(port))
        get_settings.cache_clear()
        try:
            config = ExperimentConfig(
                name="modbus-integration",
                simulation_duration_sec=300,
                repeats=1,
                time_step_s=5,
                sample_period_s=30,
            )
            result = run_once(config, MachineParameters(conveyor_speed_mps=0.8), 43)
        finally:
            get_settings.cache_clear()
        assert result.plant_version == "plc-emulator-pymodbus-0.1.0"
        assert len(result.frames) == 10
        assert all("line.state" in frame.readings for frame in result.frames)
    finally:
        client.close()  # type: ignore[no-untyped-call]
        server.terminate()
        try:
            server.wait(timeout=5)
        except subprocess.TimeoutExpired:
            server.kill()
            server.wait(timeout=5)
