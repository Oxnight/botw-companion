"""Assisted AppImage upgrades executed outside the running application."""

from __future__ import annotations

import hashlib
from importlib.resources import files
import json
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import sys
import threading
import time
import uuid

from .platforms import companion_data_dir
from .platforms.linux import external_environment, is_extracted, is_game_mode
from .persistence import atomic_write_json, read_json
from .update_downloads import UpdateInstallCandidate
from .versioning import ReleaseVersion, CURRENT_VERSION


INSTALL_STATE_NAME = "installation-linux.json"
RELAY_SCRIPT_NAME = "linux_update_relay.sh"
CHUNK_BYTES = 256 * 1024
DIGEST_PATTERN = re.compile(r"[0-9a-f]{64}")


class LinuxUpdateError(RuntimeError):
    """A safe, user-facing assisted-upgrade failure."""


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        while chunk := stream.read(CHUNK_BYTES):
            digest.update(chunk)
    return digest.hexdigest()


def _safe_state(path: Path) -> dict:
    try:
        value = read_json(path)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return {}
    return value if isinstance(value, dict) else {}


def _relay_environment(environ) -> dict[str, str]:
    """The desktop session, without anything that points into the old AppImage."""
    result = external_environment(environ)
    for name in list(result):
        if name in {"APPIMAGE", "APPDIR", "ARGV0", "OWD"} or name.startswith(("_PYI", "_MEI", "PYINSTALLER")):
            del result[name]
    # A launch with --appimage-extract-and-run leaves no variable behind, and
    # the new AppImage must start the same way on a system without FUSE.
    if is_extracted(environ):
        result["APPIMAGE_EXTRACT_AND_RUN"] = "1"
    return result


def _relay_is_running(pid: int) -> bool:
    if platform.system() != "Linux":
        return True  # Cross-platform tests must not signal native process IDs.
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except OSError:
        return True  # An uninspectable process is never assumed stopped.
    return True


def _inside_root(path: Path, root: Path) -> bool:
    try:
        return os.path.commonpath((str(path.resolve()), str(root.resolve()))) == str(root.resolve())
    except (OSError, ValueError):
        return False


def _valid_candidate_metadata(candidate: UpdateInstallCandidate) -> bool:
    try:
        metadata = read_json(candidate.metadata)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return False
    return bool(
        isinstance(metadata, dict)
        and metadata.get("ready") is True
        and metadata.get("version") == candidate.version
        and metadata.get("filename") == candidate.installer.name
        and metadata.get("size") == candidate.size
        and metadata.get("digest") == f"sha256:{candidate.digest}"
    )


class LinuxUpdateInstaller:
    """Prepare a detached shell relay that replaces the stopped AppImage."""

    def __init__(
        self,
        *,
        data_root: str | Path | None = None,
        application: str | Path | None = None,
        helper: str | Path | None = None,
        system: str | None = None,
        machine: str | None = None,
        frozen: bool | None = None,
        popen=subprocess.Popen,
    ) -> None:
        self.root = Path(data_root) if data_root is not None else companion_data_dir() / "updates"
        environment_application = os.environ.get("APPIMAGE")
        chosen = application or environment_application
        self.application = Path(chosen).resolve() if chosen else None
        packaged_helper = files("botw_companion").joinpath(RELAY_SCRIPT_NAME)
        self.helper = Path(helper).resolve() if helper is not None else Path(str(packaged_helper)).resolve()
        self.system = system or platform.system()
        self.machine = (machine or platform.machine()).casefold()
        self.frozen = bool(getattr(sys, "frozen", False)) if frozen is None else frozen
        self.popen = popen
        self._process = None
        self._start_lock = threading.Lock()

    @property
    def state_path(self) -> Path:
        return self.root / INSTALL_STATE_NAME

    def supported(self) -> bool:
        return bool(
            self.system == "Linux"
            and self.machine == "x86_64"
            and self.frozen
            and self.application is not None
            and self.application.is_file()
            and self.helper.is_file()
        )

    def status(self) -> dict:
        state = _safe_state(self.state_path)
        allowed = {
            "status", "version", "message", "release_url", "can_retry",
            "log_available", "log_path", "updated_at", "rollback_performed",
        }
        public = {key: value for key, value in state.items() if key in allowed}
        public.setdefault("status", "inactive")
        pid = state.get("relay_pid")
        if (state.get("status") in {"scheduled", "installing", "restarting"}
                and type(pid) is int and pid > 0 and not _relay_is_running(pid)):
            # Do not delete a backup or trust paths from an interrupted state.
            installed = state.get("version") == CURRENT_VERSION.display
            public.update(status="succeeded" if installed else "failed", can_retry=not installed,
                          message="BOTW Companion a été mis à jour et redémarré." if installed else
                          "Le relais Linux a été interrompu. Relance l’application puis réessaie la mise à jour.")
        public["supported"] = self.supported()
        return public

    def _write_state(self, candidate: UpdateInstallCandidate, status: str, message: str,
                     log_path: Path) -> None:
        self.root.mkdir(parents=True, exist_ok=True)
        atomic_write_json(self.state_path, {
            "schema_version": 1,
            "status": status,
            "version": candidate.version,
            "message": message,
            "release_url": candidate.release_url,
            "can_retry": status == "failed",
            "log_available": log_path.is_file(),
            "log_path": str(log_path),
            "rollback_performed": False,
            "updated_at": int(time.time()),
        })

    def start(self, candidate: UpdateInstallCandidate, *, parent_pid: int, port: int) -> dict:
        with self._start_lock:
            return self._start(candidate, parent_pid=parent_pid, port=port)

    def _start(self, candidate: UpdateInstallCandidate, *, parent_pid: int, port: int) -> dict:
        if not self.supported() or self.application is None:
            raise LinuxUpdateError(
                "L’installation assistée est disponible uniquement dans l’AppImage Linux x86_64."
            )
        if self._process is not None and self._process.poll() is None:
            raise LinuxUpdateError("Une installation de mise à jour est déjà en cours")
        state = _safe_state(self.state_path)
        pid = state.get("relay_pid")
        if (state.get("status") in {"scheduled", "installing", "restarting"}
                and type(pid) is int and pid > 0 and _relay_is_running(pid)):
            raise LinuxUpdateError("Une installation de mise à jour est déjà en cours")
        parsed = ReleaseVersion.parse(candidate.version)
        if candidate.installer.name != parsed.appimage_name:
            raise LinuxUpdateError("Nom d’AppImage incohérent")
        if (
            candidate.release_url != (
                f"https://github.com/Oxnight/botw-companion/releases/tag/{parsed.tag}"
            )
            or not _inside_root(candidate.installer, self.root)
            or not _inside_root(candidate.metadata, self.root)
            or candidate.installer.is_symlink()
            or candidate.metadata.is_symlink()
            or candidate.metadata.resolve() != candidate.installer.resolve().with_name(
                f"{candidate.installer.name}.metadata.json"
            )
            or not DIGEST_PATTERN.fullmatch(candidate.digest)
            or not candidate.installer.is_file()
            or candidate.installer.stat().st_size != candidate.size
            or sha256_file(candidate.installer) != candidate.digest
            or not _valid_candidate_metadata(candidate)
        ):
            raise LinuxUpdateError("La vérification de sécurité avant installation a échoué")

        relay_dir = self.root / "relay-linux" / f"{candidate.version}-{uuid.uuid4().hex}"
        relay = relay_dir / RELAY_SCRIPT_NAME
        log_path = self.root / "logs" / f"installation-linux-{candidate.version}.log"
        try:
            relay_dir.mkdir(parents=True, exist_ok=False)
            log_path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(self.helper, relay)
            relay.chmod(0o700)
        except OSError as exc:
            self._write_state(candidate, "failed",
                              "Le relais Linux ne peut pas être préparé sur le disque.", log_path)
            raise LinuxUpdateError("Le relais Linux ne peut pas être préparé") from exc

        self._write_state(candidate, "scheduled",
                          "Arrêt sécurisé de BOTW Companion avant la mise à jour…", log_path)

        command = [
            "/bin/bash", str(relay),
            "--root", str(self.root.resolve()),
            "--package", str(candidate.installer.resolve()),
            "--metadata", str(candidate.metadata.resolve()),
            "--version", candidate.version,
            "--runtime-version", parsed.pep440,
            "--current-version", CURRENT_VERSION.pep440,
            "--digest", candidate.digest,
            "--size", str(candidate.size),
            "--parent-pid", str(parent_pid),
            "--application", str(self.application),
            "--port", str(port),
            "--log", str(log_path.resolve()),
            "--release-url", candidate.release_url,
        ]
        if is_game_mode(os.environ):
            # Steam owns the running application: it is verified, then left for a
            # restart from the Library.
            command.append("--verify-only")
        try:
            self._process = self.popen(
                command,
                cwd=relay_dir,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                close_fds=True,
                start_new_session=True,
                env=_relay_environment(os.environ),
            )
            if self._process.poll() is not None:
                raise OSError("The Linux relay exited before the handoff")
        except OSError as exc:
            self._write_state(candidate, "failed", "Le relais Linux n’a pas pu démarrer.", log_path)
            raise LinuxUpdateError("Le relais Linux n’a pas pu démarrer") from exc
        return self.status()
