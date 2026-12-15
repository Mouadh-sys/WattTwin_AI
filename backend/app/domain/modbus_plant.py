"""FakePlant adapter with an emulated PLC and Modbus TCP telemetry collector."""

from __future__ import annotations

import math
import struct

from pymodbus.client import ModbusTcpClient

from app.domain.adapter import TagValue
from app.domain.models import MachineParameters
from app.domain.plant import FakePlant
from app.domain.process_model import PH_ACTIVE, PH_STANDBY, PH_STARTUP

INPUTS_ADDRESS = 0
SCAN_TICKS_ADDRESS = 16
RESET_ADDRESS = 17
OUTPUTS_ADDRESS = 100
COILS_ADDRESS = 0


def _real_words(value: float) -> list[int]:
    return list(struct.unpack(">HH", struct.pack(">f", value)))


def _dint_words(value: int) -> list[int]:
    return list(struct.unpack(">HH", struct.pack(">i", value)))


def _decode_real(words: list[int]) -> float:
    return float(struct.unpack(">f", struct.pack(">HH", *words))[0])


class ModbusPlant(FakePlant):
    """Use the FakePlant process model, with the PLC phase and speed read over Modbus."""

    def __init__(self, host: str, port: int, unit_id: int = 1) -> None:
        super().__init__()
        self.host, self.port, self.unit_id = host, port, unit_id
        self.version = "plc-emulator-pymodbus-0.1.0"
        self._plc_phase = PH_ACTIVE
        self._plc_belt_running = True
        self._plc_speed_sp = 0.8

    def prepare(self, setpoints: MachineParameters, demand_uph: float) -> None:
        super().prepare(setpoints, demand_uph)
        self._command_speed = self._sp.conveyor_speed_mps if self._sp else setpoints.conveyor_speed_mps
        self._feed_rate = demand_uph

    def reset(self, seed: int) -> str:
        reset_hash = super().reset(seed)
        self._plc_phase = PH_ACTIVE
        self._plc_belt_running = True
        self._plc_speed_sp = self._command_speed
        client = ModbusTcpClient(self.host, port=self.port, timeout=2)
        try:
            if not client.connect():  # type: ignore[no-untyped-call]
                raise ConnectionError(f"cannot connect to PLC emulator at {self.host}:{self.port}")
            response = client.write_register(RESET_ADDRESS, 1, slave=self.unit_id)
            if response.isError():
                raise RuntimeError(f"PLC emulator rejected controller reset: {response}")
        finally:
            client.close()  # type: ignore[no-untyped-call]
        return reset_hash

    def _phase_at(self, tm: float) -> int:
        return self._plc_phase if hasattr(self, "_plc_phase") else super()._phase_at(tm)

    def step(self, simulated_seconds: float) -> None:
        assert self._sp is not None
        demand_phase = FakePlant._phase_at(self, self._t + simulated_seconds / 2)
        demand = int(demand_phase in (PH_ACTIVE, PH_STARTUP))
        belt_running = int(self._phase != PH_STANDBY)
        belt_speed = self._command_speed if belt_running else 0.0
        values = [0] * 17
        values[0:2] = _real_words(self._command_speed)
        values[2:4] = _real_words(float(self._sp.idle_shutdown_s))
        values[4:6] = _real_words(max(self._feed_rate, 1.0))
        values[6:8] = [demand, belt_running]
        values[8:10] = _real_words(belt_speed)
        values[10:12] = _real_words(self._t * belt_speed)
        values[12:14] = _dint_words(self._units)
        values[14:16] = _dint_words(self._units)
        values[16] = max(1, min(65535, math.ceil(simulated_seconds * 100)))

        client = ModbusTcpClient(self.host, port=self.port, timeout=2)
        try:
            if not client.connect():  # type: ignore[no-untyped-call]
                raise ConnectionError(f"cannot connect to PLC emulator at {self.host}:{self.port}")
            write = client.write_registers(
                INPUTS_ADDRESS,
                values,
                slave=self.unit_id,
            )
            if write.isError():
                raise RuntimeError(f"PLC emulator rejected input registers: {write}")
            coils = client.read_coils(COILS_ADDRESS, count=2, slave=self.unit_id)
            registers = client.read_holding_registers(OUTPUTS_ADDRESS, count=3, slave=self.unit_id)
            if coils.isError() or registers.isError():
                raise RuntimeError("PLC emulator failed to return output registers")
            self._plc_belt_running = bool(coils.bits[0])
            self._plc_speed_sp = _decode_real(registers.registers[:2])
            self._plc_phase = int(registers.registers[2])
        finally:
            client.close()  # type: ignore[no-untyped-call]

        super().step(simulated_seconds)

    def read_tags(self) -> dict[str, TagValue]:
        tags = super().read_tags()
        tags["line.state"] = TagValue(float(self._plc_phase), "enum")
        tags["line.speed_mps"] = TagValue(self._plc_speed_sp if self._plc_belt_running else 0.0, "m/s")
        return tags
