#!/usr/bin/env python3
"""Present a Nintendo Switch Pro Controller to Linux through uhid, for tests.

The replies follow what SDL 3.4.14 (SDL_hidapi_switch.c) and the kernel driver
hid-nintendo ask of a Bluetooth controller. SIGUSR1 makes it start rotating.
"""

from __future__ import annotations

import os
import select
import signal
import struct
import sys
import time


VENDOR = 0x057E
PRODUCT = 0x2009
BLUETOOTH = 0x05
NAME = b"Pro Controller"
MAC = bytes.fromhex("98b6e9000001")
REPORT_SIZE = 49
# One g on the vertical axis with the factory sensitivity below.
ONE_G = 4096
ROTATION = 1500

UHID_OUTPUT = 6
UHID_GET_REPORT = 9
UHID_GET_REPORT_REPLY = 10
UHID_CREATE2 = 11
UHID_INPUT2 = 12
UHID_SET_REPORT = 13
UHID_SET_REPORT_REPLY = 14
UHID_EVENT_SIZE = 4380

# A gamepad collection with the report identifiers that both drivers use.
REPORT_DESCRIPTOR = bytes(
    [0x05, 0x01, 0x09, 0x05, 0xA1, 0x01, 0x06, 0x00, 0xFF, 0x15, 0x00, 0x26, 0xFF, 0x00, 0x75, 0x08, 0x95, 0x30]
    + [byte for report in (0x21, 0x30, 0x3F) for byte in (0x85, report, 0x09, 0x01, 0x81, 0x02)]
    + [byte for report in (0x01, 0x10) for byte in (0x85, report, 0x09, 0x02, 0x91, 0x02)]
    + [0xC0]
)


def _stick_pair(first: int, second: int) -> bytes:
    """Two 12-bit values in three bytes, as the calibration memory holds them."""
    return bytes([first & 0xFF, ((second & 0x0F) << 4) | (first >> 8), second >> 4])


def flash_memory() -> bytes:
    """The parts of the controller memory that hold the factory calibration."""
    memory = bytearray([0xFF]) * 0x10000
    imu = struct.pack("<12h", 0, 0, 0, 16384, 16384, 16384, 0, 0, 0, 13371, 13371, 13371)
    memory[0x6020:0x6020 + len(imu)] = imu
    center, extent = _stick_pair(2048, 2048), _stick_pair(1500, 1500)
    # The left stick stores maximum, center, minimum; the right one center, minimum, maximum.
    sticks = extent + center + extent + center + extent + extent
    memory[0x603D:0x603D + len(sticks)] = sticks
    return bytes(memory)


class SwitchController:
    """Turn the reports of the host into replies, without touching any device."""

    def __init__(self):
        self.memory = flash_memory()
        self.timer = 0
        self.rotating = False
        self.samples = 0
        self.subcommands: list[int] = []

    def _state(self) -> bytes:
        self.timer = (self.timer + 1) & 0xFF
        # Battery full, no button, both sticks centered.
        return bytes([self.timer, 0x8E, 0, 0, 0]) + _stick_pair(2048, 2048) * 2 + b"\0"

    def _sample(self) -> bytes:
        # A real sensor is never perfectly still: the engine rejects a silent one.
        self.samples += 1
        noise = [(self.samples * step) % 5 - 2 for step in (1, 2, 3, 4, 7, 9)]
        rotation = ROTATION if self.rotating else 0
        values = (0, 0, ONE_G, 0, 0, rotation)
        return struct.pack("<6h", *(value + shift for value, shift in zip(values, noise)))

    def input_report(self) -> bytes:
        samples = b"".join(self._sample() for _ in range(3))
        return (b"\x30" + self._state() + samples).ljust(REPORT_SIZE, b"\0")

    def reply(self, report: bytes) -> bytes | None:
        """The answer to one output report, or None when it expects none."""
        if len(report) < 11 or report[0] != 0x01:
            return None
        command, arguments = report[10], report[11:]
        self.subcommands.append(command)
        acknowledgement, data = 0x80, b""
        if command == 0x02:
            acknowledgement, data = 0x82, bytes([0x04, 0x33, 0x03, 0x02]) + MAC + bytes([0x01, 0x01])
        elif command == 0x10 and len(arguments) >= 5:
            address, length = struct.unpack("<IB", arguments[:5])
            length = min(length, 29)
            acknowledgement, data = 0x90, arguments[:5] + self.memory[address:address + length]
        answer = b"\x21" + self._state() + bytes([acknowledgement, command]) + data
        return answer[:REPORT_SIZE].ljust(REPORT_SIZE, b"\0")


def create_event() -> bytes:
    body = struct.pack("<128s64s64sHHIIII", NAME, b"botw-companion-test", MAC.hex(":").encode(),
                       len(REPORT_DESCRIPTOR), BLUETOOTH, VENDOR, PRODUCT, 0x8001, 0)
    return struct.pack("<I", UHID_CREATE2) + body + REPORT_DESCRIPTOR.ljust(4096, b"\0")


def input_event(report: bytes) -> bytes:
    return struct.pack("<IH", UHID_INPUT2, len(report)) + report.ljust(4096, b"\0")


def main() -> int:
    controller = SwitchController()
    device = os.open("/dev/uhid", os.O_RDWR)
    running = True

    def stop(*_args):
        nonlocal running
        running = False

    def rotate(*_args):
        controller.rotating = True

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    signal.signal(signal.SIGUSR1, rotate)
    os.write(device, create_event())
    print("Manette simulée créée", flush=True)
    next_report = time.monotonic()
    seen: set[int] = set()
    while running:
        ready = select.select([device], [], [], max(0.0, next_report - time.monotonic()))[0]
        if ready:
            event = os.read(device, UHID_EVENT_SIZE)
            kind = struct.unpack_from("<I", event)[0]
            if kind == UHID_OUTPUT:
                size = struct.unpack_from("<H", event, 4 + 4096)[0]
                answer = controller.reply(event[4:4 + size])
                if answer is not None:
                    os.write(device, input_event(answer))
                for command in set(controller.subcommands) - seen:
                    seen.add(command)
                    print(f"sous-commande 0x{command:02x}", flush=True)
            elif kind in (UHID_GET_REPORT, UHID_SET_REPORT):
                # No feature report exists: answer with an error instead of letting the host wait.
                identifier = struct.unpack_from("<I", event, 4)[0]
                if kind == UHID_GET_REPORT:
                    os.write(device, struct.pack("<IIHH", UHID_GET_REPORT_REPLY, identifier, 5, 0))
                else:
                    os.write(device, struct.pack("<IIH", UHID_SET_REPORT_REPLY, identifier, 5))
        if time.monotonic() >= next_report:
            os.write(device, input_event(controller.input_report()))
            next_report = max(next_report + 0.015, time.monotonic())
    os.close(device)
    return 0


if __name__ == "__main__":
    sys.exit(main())
