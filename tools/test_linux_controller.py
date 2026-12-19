#!/usr/bin/env python3
"""Read a simulated controller through the packaged motion engine, as an emulator would.

Usage, on Linux with sudo and /dev/uhid: test_linux_controller.py ENGINE [--kernel-driver]
"""

from __future__ import annotations

import os
from pathlib import Path
import signal
import socket
import struct
import subprocess
import sys
import tempfile
import time
from typing import NoReturn
import zlib

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from botw_companion.linux_permissions import RULES  # noqa: E402
from botw_companion.platforms import linux  # noqa: E402


DSU_ADDRESS = ("127.0.0.1", 26760)


def fail(message: str) -> NoReturn:
    raise SystemExit(message)


def wait_for(condition, seconds: float):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        value = condition()
        if value:
            return value
        time.sleep(0.25)
    return None


def nintendo_hidraw() -> list[str]:
    found = []
    for device in Path("/sys/class/hidraw").glob("hidraw*"):
        try:
            description = (device / "device" / "uevent").read_text(encoding="utf-8")
        except OSError:
            continue
        if linux.NINTENDO_VENDOR in description.upper():
            found.append(device.name)
    return found


def data_request(client_id: int) -> bytes:
    payload = struct.pack("<IBB6s", 0x100002, 0, 0, b"")
    header = struct.pack("<4sHHII", b"DSUC", 1001, len(payload), 0, client_id)
    crc = zlib.crc32(header + payload) & 0xFFFFFFFF
    return struct.pack("<4sHHII", b"DSUC", 1001, len(payload), crc, client_id) + payload


def motion(client: socket.socket):
    """The accelerometer in g and the gyroscope in degrees per second of one packet."""
    client.settimeout(1.0)
    client.sendto(data_request(0x424F5457), DSU_ADDRESS)
    try:
        packet = client.recv(256)
        # The engine streams: only the newest queued packet describes the present.
        client.setblocking(False)
        while True:
            packet = client.recv(256)
    except BlockingIOError:
        pass
    except OSError:
        return None
    if len(packet) != 100 or packet[:4] != b"DSUS" or struct.unpack_from("<I", packet, 16)[0] != 0x100002:
        return None
    return struct.unpack_from("<3f", packet, 76), struct.unpack_from("<3f", packet, 88)


def inventory(engine: Path) -> list[list[str]]:
    result = subprocess.run([str(engine), "--list-controllers"], capture_output=True, text=True, timeout=40)
    print(result.stdout + result.stderr, end="", flush=True)
    return [line.split("\t") for line in result.stdout.splitlines() if line.startswith("CONTROLLER\t")]


def check_motion(engine: Path, controller) -> None:
    log = tempfile.TemporaryFile("w+", encoding="utf-8", errors="replace")
    server = subprocess.Popen([str(engine)], stdout=log, stderr=subprocess.STDOUT)
    try:
        client = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sample = wait_for(lambda: motion(client), 40)
        if not sample:
            fail("Le moteur n'a envoyé aucune donnée de mouvement.")
        accel = sum(value * value for value in sample[0]) ** 0.5
        print(f"accéléromètre {accel:.2f} g, gyroscope {sample[1]}")
        if not 0.85 < accel < 1.15:
            fail("L'accéléromètre ne mesure pas la pesanteur simulée.")
        controller.send_signal(signal.SIGUSR1)

        def rotating():
            latest = motion(client)
            return latest if latest and max(abs(value) for value in latest[1]) > 20 else None

        sample = wait_for(rotating, 15)
        if not sample:
            fail("La rotation simulée n'arrive pas jusqu'à l'émulateur.")
        print(f"rotation reçue : {sample[1]}")
    finally:
        server.terminate()
        server.wait(timeout=10)
        log.seek(0)
        # Errors are written unbuffered and therefore come first in the file.
        lines = [line for line in log.read().splitlines() if line.strip() and "IMMOBILE" not in line]
        print("\n".join(lines[:20] + lines[-20:] if len(lines) > 40 else lines))
        log.close()


def check_permission_rule(device: str) -> None:
    rules = Path("/run/udev/rules.d/70-botw-companion-controllers.rules")
    subprocess.run(["sudo", "mkdir", "-p", str(rules.parent)], check=True)
    subprocess.run(["sudo", "tee", str(rules)], input=RULES, text=True, check=True, stdout=subprocess.DEVNULL)
    subprocess.run(["sudo", "udevadm", "control", "--reload-rules"], check=True)
    result = subprocess.run(["sudo", "udevadm", "test", f"/sys/class/hidraw/{device}"],
                            capture_output=True, text=True, check=False)
    if "70-botw-companion-controllers.rules" not in result.stdout + result.stderr or \
            "uaccess" not in result.stdout + result.stderr:
        fail("La règle d'accès ne s'applique pas à la manette simulée.")
    print("Règle d'accès appliquée à la manette.")


def main(argv: list[str]) -> int:
    if not argv:
        fail(__doc__ or "")
    engine, kernel_driver = Path(argv[0]).resolve(), "--kernel-driver" in argv
    controller = subprocess.Popen(
        ["sudo", sys.executable, str(PROJECT_ROOT / "tools" / "emulate_switch_controller.py")])
    try:
        devices = wait_for(nintendo_hidraw, 20)
        if not devices:
            fail("La manette simulée n'apparaît pas.")
        # Let the kernel finish its own dialogue with the controller.
        time.sleep(5 if kernel_driver else 1)
        devices = nintendo_hidraw()
        claimed = linux.kernel_driven_controllers()
        print(f"hidraw : {devices} ; pris par hid_nintendo : {claimed}")
        if not os.access(f"/dev/{devices[0]}", os.R_OK | os.W_OK):
            if linux.blocked_controllers() != devices:
                fail("La manette inaccessible n'est pas signalée.")
            print("Accès refusé détecté.")
            check_permission_rule(devices[0])
            # A hosted runner has no seat, so the access the rule grants is given by hand.
            subprocess.run(["sudo", "chmod", "666", *[f"/dev/{name}" for name in devices]], check=True)
        found = inventory(engine)
        motion_capable = [line for line in found if line[5] == "1" and line[6] == "1"]
        if kernel_driver:
            # What the driver leaves visible is the question; both answers are reported.
            print("Avec hid_nintendo, gyroscope", "visible." if motion_capable else "invisible.")
            if not motion_capable:
                return 0
        elif not motion_capable:
            fail("Le moteur ne voit pas le gyroscope de la manette simulée.")
        check_motion(engine, controller)
        print("Manette simulée validée", "avec" if kernel_driver else "sans", "hid_nintendo.")
        return 0
    finally:
        # sudo passes the signal on to the emulator.
        controller.send_signal(signal.SIGTERM)
        controller.wait(timeout=10)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
