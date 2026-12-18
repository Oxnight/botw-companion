from __future__ import annotations

import os
from pathlib import Path
import re
import sys
from typing import Callable, Mapping


PROC_ROOT = Path("/proc")
# SteamOS mounts SD cards here, with or without a user directory.
REMOVABLE_ROOT = Path("/run/media")
CEMU_FLATPAK = "info.cemu.Cemu"
# Candidate identifiers, not yet checked against a real installation.
RYUJINX_FLATPAKS = ("org.ryujinx.Ryujinx", "io.github.ryubing.Ryujinx")


def _xdg(environ: Mapping[str, str], name: str, fallback: Path) -> Path:
    # The XDG specification treats empty and relative values as unset.
    value = environ.get(name, "")
    return Path(value) if value.startswith("/") else fallback


def data_home(environ: Mapping[str, str], home: Path) -> Path:
    return _xdg(environ, "XDG_DATA_HOME", home / ".local" / "share")


def external_environment(environ: Mapping[str, str]) -> dict[str, str]:
    """Undo PyInstaller's library path before starting a system program."""
    result = dict(environ)
    original = result.pop("LD_LIBRARY_PATH_ORIG", None)
    if original is not None:
        result["LD_LIBRARY_PATH"] = original
    elif getattr(sys, "frozen", False):
        result.pop("LD_LIBRARY_PATH", None)
    return result


def is_extracted(environ: Mapping[str, str]) -> bool:
    """Whether the AppImage runs without FUSE, from an extracted directory."""
    return Path(environ.get("APPDIR", "")).name.startswith("appimage_extracted_")


def companion_data_dir(environ: Mapping[str, str], home: Path) -> Path:
    return data_home(environ, home) / "botw-companion"


def ryujinx_save_roots(environ: Mapping[str, str], home: Path) -> list[Path]:
    configs = [_xdg(environ, "XDG_CONFIG_HOME", home / ".config")]
    configs.extend(home / ".var" / "app" / identifier / "config" for identifier in RYUJINX_FLATPAKS)
    return [config / "Ryujinx" / "bis" / "user" / "save" for config in configs]


def _emudeck_dirs(home: Path) -> list[Path]:
    roots = [home]
    for pattern in ("*", "*/*"):
        try:
            roots.extend(sorted(path.parents[2] for path in
                                REMOVABLE_ROOT.glob(f"{pattern}/Emulation/roms/wiiu")))
        except OSError:
            pass
    return [root / "Emulation" / "roms" / "wiiu" for root in roots]


def cemu_data_dirs(environ: Mapping[str, str], home: Path) -> list[Path]:
    override = environ.get("CEMU_DATA_DIR") or environ.get("BOTW_CEMU_DATA_DIR")
    directories = [Path(override).expanduser()] if override else []
    flatpak = home / ".var" / "app" / CEMU_FLATPAK
    directories.extend([
        _xdg(environ, "XDG_CONFIG_HOME", home / ".config") / "Cemu",
        _xdg(environ, "XDG_DATA_HOME", home / ".local" / "share") / "Cemu",
        flatpak / "config" / "Cemu",
        flatpak / "data" / "Cemu",
    ])
    directories.extend(_emudeck_dirs(home))
    return directories


def host_path(value: str) -> Path | None:
    """Translate the Z: drive written by a Cemu running under Proton or Wine."""
    if not re.match(r"[Zz]:[\\/]", value):
        return None
    return Path("/" + value[3:].replace("\\", "/"))


def process_names(*, strict: bool = False) -> set[str]:
    try:
        entries = [path for path in PROC_ROOT.iterdir() if path.name.isdigit()]
    except OSError as exc:
        if strict:
            raise OSError("Détection des processus impossible") from exc
        return set()
    names: set[str] = set()
    for entry in entries:
        for filename, separator in (("comm", "\n"), ("cmdline", "\0")):
            try:
                text = (entry / filename).read_bytes().decode("utf-8", "replace")
            except OSError:
                continue
            first = text.split(separator, 1)[0]
            name = re.split(r"[\\/]", first)[-1].strip()
            if name:
                names.add(name.casefold())
    return names


# Nintendo's USB and Bluetooth vendor identifier, as written by the kernel.
NINTENDO_VENDOR = ":0000057E:"
HIDRAW_ROOT = Path("/sys/class/hidraw")
DEVICE_ROOT = Path("/dev")


def is_game_mode(environ: Mapping[str, str], names: Callable[[], set[str]] | None = None) -> bool:
    """Whether the application runs in the Steam Deck Game Mode, without a desktop.

    Valve documents no switch for it. The signals below come from community
    reports, so BOTW_COMPANION_GAME_MODE=0 or 1 always has the last word.
    """
    override = environ.get("BOTW_COMPANION_GAME_MODE")
    if override in ("0", "1"):
        return override == "1"
    desktop = environ.get("XDG_CURRENT_DESKTOP", "").casefold()
    if desktop == "gamescope" or environ.get("GAMESCOPE_WAYLAND_DISPLAY"):
        return True
    if desktop or not any(environ.get(name) for name in ("SteamGameId", "SteamAppId")):
        return False
    # Started by Steam with no desktop session: only the Plasma shell tells
    # Desktop Mode apart.
    return "plasmashell" not in (names() if names is not None else process_names())


def blocked_controllers(*, access: Callable[[Path, int], bool] = os.access) -> list[str]:
    """Nintendo controllers that this user may not read."""
    blocked = []
    try:
        devices = sorted(HIDRAW_ROOT.iterdir())
    except OSError:
        return []
    for device in devices:
        try:
            description = (device / "device" / "uevent").read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        if NINTENDO_VENDOR in description.upper() and not access(DEVICE_ROOT / device.name, os.R_OK | os.W_OK):
            blocked.append(device.name)
    return blocked


# The virtual gamepad that Steam Input shows instead of the real controller.
STEAM_VIRTUAL_GAMEPAD = (0x28DE, 0x11FF)


def kernel_driven_controllers() -> list[str]:
    """Nintendo controllers that the kernel driver hid_nintendo has claimed."""
    claimed = []
    try:
        devices = sorted(HIDRAW_ROOT.iterdir())
    except OSError:
        return []
    for device in devices:
        try:
            description = (device / "device" / "uevent").read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        if NINTENDO_VENDOR in description.upper() and "DRIVER=nintendo" in description:
            claimed.append(device.name)
    return claimed


def configured_process_names(base: set[str], env_name: str, environ: Mapping[str, str]) -> set[str]:
    extras = {name.strip().casefold() for name in environ.get(env_name, "").replace(",", ";").split(";") if name.strip()}
    return {name.casefold() for name in base} | extras


def ryujinx_is_running(names: Callable[[], set[str]] | None, environ: Mapping[str, str]) -> bool:
    current = names() if names is not None else process_names()
    expected = configured_process_names({"Ryujinx", "Ryujinx.Ava", "Ryujinx.exe"},
                                        "BOTW_RYUJINX_PROCESS_NAMES", environ)
    return bool(expected.intersection(name.casefold() for name in current))


def cemu_is_running(names: Callable[[], set[str]] | None, environ: Mapping[str, str]) -> bool:
    current = names() if names is not None else process_names()
    expected = configured_process_names({"Cemu", "Cemu_release", "Cemu.exe"},
                                        "BOTW_CEMU_PROCESS_NAMES", environ)
    return bool(expected.intersection(name.casefold() for name in current))
