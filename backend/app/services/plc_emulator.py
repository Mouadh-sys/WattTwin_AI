"""PyModbus TCP emulator for the WattTwin PLC program."""

from __future__ import annotations

import asyncio
import os
import struct
from typing import Any

from pymodbus.datastore import ModbusSequentialDataBlock, ModbusServerContext, ModbusSlaveContext
from pymodbus.server import ModbusTcpServer

HR_INPUTS = 0
HR_SCAN_TICKS = 16
HR_RESET = 17
HR_OUTPUTS = 100
CO_OUTPUTS = 0


def _read_real(context: ModbusSlaveContext, address: int) -> float:
    high, low = context.getValues(3, address, count=2)  # type: ignore[no-untyped-call]
    return float(struct.unpack(">f", struct.pack(">HH", high, low))[0])


def _write_real(context: ModbusSlaveContext, address: int, value: float) -> None:
    words = struct.unpack(">HH", struct.pack(">f", value))
    context.setValues(3, address, list(words))  # type: ignore[no-untyped-call]


class PlcEmulatorContext(ModbusSlaveContext):
    """Execute the ST controller once for each Modbus scan request."""

    def __init__(self) -> None:
        super().__init__(
            di=ModbusSequentialDataBlock(0, [0] * 32),  # type: ignore[no-untyped-call]
            co=ModbusSequentialDataBlock(0, [0] * 16),  # type: ignore[no-untyped-call]
            ir=ModbusSequentialDataBlock(0, [0] * 32),  # type: ignore[no-untyped-call]
            hr=ModbusSequentialDataBlock(0, [0] * 128),  # type: ignore[no-untyped-call]
        )
        self.phase = 2
        self.ticks = 0
        self.feed_ticks = 0
        self.pulse_t = 99
        self.interval = 360000

    def setValues(self, function: Any, address: int, values: Any) -> None:
        super().setValues(function, address, values)  # type: ignore[no-untyped-call]
        if int(function) in (6, 16):
            if address <= HR_RESET < address + len(values) and self.getValues(3, HR_RESET, 1)[0]:  # type: ignore[no-untyped-call]
                self.reset_controller()
                self.setValues(3, HR_RESET, [0])
            if address <= HR_SCAN_TICKS < address + len(values):
                self.scan(self.getValues(3, HR_SCAN_TICKS, count=1)[0])  # type: ignore[no-untyped-call]

    def reset_controller(self) -> None:
        self.phase, self.ticks, self.feed_ticks, self.pulse_t = 2, 0, 0, 99
        self.interval = 360000
        self.setValues(1, CO_OUTPUTS, [1, 0])
        _write_real(self, HR_OUTPUTS, _read_real(self, 0))
        self.setValues(3, HR_OUTPUTS + 2, [self.phase])

    def scan(self, elapsed_ticks: int) -> None:
        speed_cmd = _read_real(self, 0)
        idle_shutdown_s = _read_real(self, 2)
        feed_rate_uph = _read_real(self, 4)
        demand = bool(self.getValues(3, 6, count=1)[0])  # type: ignore[no-untyped-call]
        self.interval = round(360000.0 / feed_rate_uph) if feed_rate_uph > 1.0 else 360000

        spawner_run = False
        for _ in range(max(1, min(int(elapsed_ticks), 65535))):
            if self.pulse_t < 3:
                spawner_run = True
                self.pulse_t += 1
            else:
                spawner_run = False
            belt_run = True
            if self.phase == 0:
                belt_run = False
                if demand:
                    self.phase, self.ticks = 3, 0
            elif self.phase == 3:
                self.ticks += 1
                if self.ticks >= 1000:
                    self.phase, self.feed_ticks = 2, self.interval
            elif self.phase == 2:
                self.feed_ticks += 1
                if self.feed_ticks >= self.interval:
                    self.pulse_t, self.feed_ticks = 0, 0
                if not demand:
                    self.phase, self.ticks = 1, 0
            elif self.phase == 1:
                self.ticks += 1
                if demand:
                    self.phase, self.feed_ticks = 2, self.interval
                elif self.ticks >= round(idle_shutdown_s * 100.0):
                    self.phase = 0
        belt_run = self.phase != 0
        self.setValues(1, CO_OUTPUTS, [int(belt_run), int(spawner_run)])
        _write_real(self, HR_OUTPUTS, speed_cmd)
        self.setValues(3, HR_OUTPUTS + 2, [self.phase])


def create_context() -> tuple[ModbusServerContext, PlcEmulatorContext]:
    device = PlcEmulatorContext()
    return ModbusServerContext(slaves=device, single=True), device  # type: ignore[no-untyped-call]


async def serve(host: str | None = None, port: int | None = None) -> None:
    context, _ = create_context()
    server = ModbusTcpServer(
        context,
        address=(
            host or os.environ.get("PLC_EMULATOR_HOST", "0.0.0.0"),
            port or int(os.environ.get("PLC_EMULATOR_PORT", "502")),
        ),
    )
    await server.serve_forever()


def main() -> None:
    asyncio.run(serve())


if __name__ == "__main__":
    main()
