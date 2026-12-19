from __future__ import annotations

import argparse
import html
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import time
from typing import Callable, Mapping
from urllib.parse import quote
from urllib.request import Request
import webbrowser

from . import __version__
from .browser_handoff import await_browser_handoff
from .launcher_support import launcher_error, launcher_log
from .lifecycle import (
    loopback_port_available as port_available,
    open_loopback, probe_companion_server, resolve_loopback_startup,
)
from .linux_desktop import UNINSTALL_OPTION
from .linux_installer import QUIT, set_up, uninstall
from .linux_permissions import ALLOW_OPTION, allow_controllers
from .platforms import companion_data_dir
from .platforms.linux import external_environment, is_extracted, is_game_mode, restart_environment


DEFAULT_PORT = 8765
DEFAULT_READY_TIMEOUT = 30.0


class LauncherError(RuntimeError):
    pass


def load_config(path: Path) -> dict:
    if not path.is_file():
        return {}
    try:
        value = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise LauncherError("Configuration Linux invalide") from exc
    if not isinstance(value, dict):
        raise LauncherError("La configuration Linux doit être un objet JSON")
    return value


def authenticated_browser_url(port: int, identity: Mapping[str, object]) -> str:
    url = f"http://127.0.0.1:{port}"
    token = identity.get("session_token")
    return f"{url}/#session={quote(token, safe='')}" if isinstance(token, str) and token else url


def request_shutdown(port: int, session_token: str | None = None, *,
                     opener=open_loopback) -> bool:
    headers = {"X-BOTW-Session-Token": session_token} if session_token else {}
    try:
        with opener(Request(
            f"http://127.0.0.1:{port}/api/shutdown",
            data=b"",
            headers=headers,
            method="POST",
        ), timeout=1.5) as response:
            return getattr(response, "status", 200) == 200
    except OSError:
        return False


def wait_until_stopped(port: int, timeout: float = 8.0, *,
                       probe=probe_companion_server,
                       clock: Callable[[], float] = time.monotonic,
                       sleep: Callable[[float], None] = time.sleep) -> bool:
    deadline = clock() + timeout
    while clock() < deadline:
        if probe(port, timeout=0.2) is None and port_available(port):
            return True
        sleep(0.1)
    return False


def wait_until_ready(port: int, expected_version: str, process, *,
                     timeout: float = DEFAULT_READY_TIMEOUT,
                     probe=probe_companion_server,
                     clock: Callable[[], float] = time.monotonic,
                     sleep: Callable[[float], None] = time.sleep) -> dict:
    deadline = clock() + timeout
    while clock() < deadline:
        identity = probe(port, timeout=0.3)
        if identity is not None:
            if identity.get("version") != expected_version:
                raise LauncherError(
                    "Une autre version de BOTW Companion utilise encore le port local"
                )
            return identity
        if process.poll() is not None:
            raise LauncherError(
                "Le serveur BOTW Companion s’est arrêté pendant son démarrage"
            )
        sleep(0.15)
    raise LauncherError("Le serveur BOTW Companion n’a pas répondu dans le délai prévu")


def server_command(executable: Path, project_root: Path, port: int,
                   config: Mapping[str, object], *, frozen: bool) -> list[str]:
    command = (
        [str(executable), "--server"]
        if frozen
        else [str(executable), "-m", "botw_companion", "interface"]
    )
    save_path = config.get("save_path")
    if save_path:
        if frozen:
            command.extend(["--save-path", str(save_path)])
        else:
            command.append(str(save_path))
    command.extend([
        "--port",
        str(port),
        "--sans-navigateur",
        "--arreter-avec-emulateur",
    ])
    return command


def launch_server(executable: Path, project_root: Path, port: int,
                  config: Mapping[str, object], log_path: Path, *,
                  popen=subprocess.Popen, frozen: bool):
    environment = os.environ.copy()
    for config_key, env_key in (
        ("ryujinx_process_names", "BOTW_RYUJINX_PROCESS_NAMES"),
        ("cemu_process_names", "BOTW_CEMU_PROCESS_NAMES"),
    ):
        names = config.get(config_key)
        if isinstance(names, list):
            cleaned = [str(name).strip() for name in names if str(name).strip()]
            if cleaned:
                environment[env_key] = ";".join(cleaned)
    if frozen:
        environment["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
    log_path.parent.mkdir(parents=True, exist_ok=True)
    with log_path.open("ab", buffering=0) as log:
        return popen(
            server_command(executable, project_root, port, config, frozen=frozen),
            cwd=project_root,
            env=environment,
            stdin=subprocess.DEVNULL,
            stdout=log,
            stderr=subprocess.STDOUT,
            close_fds=True,
            start_new_session=True,
        )


def open_default_browser(url: str, *, which=shutil.which, popen=subprocess.Popen) -> bool:
    opener = which("xdg-open")
    if not opener:
        return bool(webbrowser.open(url, new=0, autoraise=True))
    # Some desktops keep xdg-open running for as long as the browser.
    popen([opener, url], env=external_environment(os.environ), stdin=subprocess.DEVNULL,
          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    return True


def _firefox(profile: Path, url: str) -> list[str]:
    return ["--kiosk", "--new-instance", "--profile", str(profile), url]


def _chromium(profile: Path, url: str) -> list[str]:
    return ["--kiosk", f"--user-data-dir={profile}", "--no-first-run", url]


# Browsers that Game Mode can show full screen, in order of preference. Each one
# gets its own profile and a new instance: a browser that is already open would
# take the address and end the command at once, and the application would stop.
KIOSK_BROWSERS = (
    ("flatpak", "org.mozilla.firefox", _firefox),
    ("flatpak", "org.chromium.Chromium", _chromium),
    ("flatpak", "com.google.Chrome", _chromium),
    ("native", "firefox", _firefox),
    ("native", "chromium", _chromium),
    ("native", "google-chrome", _chromium),
)


def kiosk_command(url: str, config: Mapping[str, object], *, which=shutil.which,
                  run=subprocess.run, home: Path | None = None,
                  data_root: Path | None = None) -> list[str] | None:
    """The command that shows the page full screen, or None without a browser."""
    custom = config.get("browser_command")
    if isinstance(custom, list) and custom and all(isinstance(item, str) for item in custom):
        return [item.replace("{url}", url) for item in custom]
    root = Path.home() if home is None else home
    support = companion_data_dir(system="Linux") if data_root is None else data_root
    flatpak = which("flatpak")
    for kind, name, arguments in KIOSK_BROWSERS:
        if kind == "flatpak":
            if not flatpak:
                continue
            installed = run([flatpak, "info", name], check=False, stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL, env=external_environment(os.environ))
            if installed.returncode != 0:
                continue
            # The data directory of a Flatpak application is the one place it can always write.
            profile = root / ".var" / "app" / name / "data" / "botw-companion-kiosk"
            command = [flatpak, "run", name, *arguments(profile, url)]
        elif which(name):
            profile = support / "kiosk-profile" / name
            command = [which(name), *arguments(profile, url)]
        else:
            continue
        try:
            profile.mkdir(parents=True, exist_ok=True)
        except OSError:
            pass
        return command
    return None


def open_kiosk_browser(url: str, config: Mapping[str, object], *, which=shutil.which,
                       run=subprocess.run, popen=subprocess.Popen):
    """Start the full-screen browser of Game Mode; the caller waits for it."""
    command = kiosk_command(url, config, which=which, run=run)
    if command is None:
        return None
    return popen(command, env=external_environment(os.environ), stdin=subprocess.DEVNULL,
                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)


def show_error_page(message: str, config: Mapping[str, object], *, opener=open_kiosk_browser):
    """Game Mode has no dialog box: the error becomes a page in the browser."""
    page = (
        '<!doctype html><meta charset="utf-8"><title>BOTW Companion</title>'
        '<body style="font:28px sans-serif;margin:3em;background:#111;color:#eee">'
        f'<h1>BOTW Companion</h1><pre style="white-space:pre-wrap">{html.escape(message)}</pre>'
    )
    # A data address needs no read access to any file, even inside a Flatpak sandbox.
    return opener("data:text/html;charset=utf-8," + quote(page), config)


def show_error(message: str, *, which=shutil.which, runner=subprocess.run) -> None:
    for program, arguments in (
        ("zenity", ["--error", "--title=BOTW Companion", "--no-markup", f"--text={message}"]),
        ("kdialog", ["--title", "BOTW Companion", "--error", message]),
        ("notify-send", ["--urgency=critical", "BOTW Companion", message]),
    ):
        executable = which(program)
        if executable:
            runner([executable, *arguments], check=False, env=external_environment(os.environ),
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return
    if sys.stderr is not None:
        print(message, file=sys.stderr)


def restart_installed(application: Path, arguments: list[str], *, execute=os.execve) -> None:
    """Replace this process with the installed copy, which then owns the session."""
    execute(str(application), [str(application), *arguments], restart_environment(os.environ))


def stop_running_instance(port: int = DEFAULT_PORT, *, probe=probe_companion_server) -> None:
    identity = probe(port, timeout=0.5)
    if identity is not None:
        token = identity.get("session_token")
        if request_shutdown(port, token if isinstance(token, str) else None):
            wait_until_stopped(port, probe=probe)


def standalone_executable(executable: Path, environ: Mapping[str, str], data_root: Path) -> Path:
    # Without FUSE the runtime extracts into one directory shared by every
    # launch and removes it when any of them ends, so the server needs its own.
    if not is_extracted(environ):
        return executable
    source = Path(environ["APPDIR"]).resolve()
    if not executable.is_relative_to(source):
        return executable
    copy = data_root / "extracted-application"
    shutil.rmtree(copy, ignore_errors=True)
    shutil.copytree(source, copy, symlinks=True)
    return copy / executable.relative_to(source)


def stop_all(*processes) -> None:
    for process in processes:
        if process is not None and process.poll() is None:
            process.terminate()


def serve_until_stopped(process, window=None) -> int:
    # An AppImage stays mounted only while its first process runs, so the
    # launcher waits for the server and passes on the end of the session. In
    # Game Mode, closing the full-screen browser ends the application.
    for name in ("SIGTERM", "SIGINT", "SIGHUP"):
        signum = getattr(signal, name, None)
        if signum is not None:
            signal.signal(signum, lambda *_args: stop_all(process, window))
    while window is not None and process.poll() is None:
        if window.poll() is not None:
            stop_all(process)
            break
        time.sleep(0.5)
    code = process.wait()
    stop_all(window)
    return code


def run(*, config_path: Path | None = None,
        port_override: int | None = None,
        probe=probe_companion_server,
        browser=open_default_browser,
        popen=subprocess.Popen,
        frozen: bool | None = None,
        game_mode: bool | None = None,
        kiosk=open_kiosk_browser,
        wait=serve_until_stopped) -> int:
    data_root = companion_data_dir(system="Linux")
    config = load_config(config_path or data_root / "launcher.json")
    port = port_override if port_override is not None else int(config.get("port", DEFAULT_PORT))
    if not 1 <= port <= 65535:
        raise LauncherError("Le port configuré doit être compris entre 1 et 65535")
    identity, available = resolve_loopback_startup(port, probe=probe, available=port_available)
    if identity is not None:
        if identity.get("version") == __version__:
            url = authenticated_browser_url(port, identity)
            if is_game_mode(os.environ) if game_mode is None else game_mode:
                window = kiosk(url, config)
                if window is not None:
                    window.wait()
                    return 0
            browser(url)
            return 0
        token = identity.get("session_token")
        if not request_shutdown(
            port, token if isinstance(token, str) else None
        ) or not wait_until_stopped(port, probe=probe):
            raise LauncherError(
                "L’ancienne version du Companion n’a pas pu être arrêtée proprement"
            )
    elif not available:
        raise LauncherError(
            f"Le port local {port} est déjà occupé par une autre application"
        )
    packaged = bool(getattr(sys, "frozen", False)) if frozen is None else frozen
    executable = standalone_executable(Path(sys.executable).resolve(), os.environ, data_root)
    project_root = executable.parent if packaged else Path(__file__).resolve().parents[1]
    process = launch_server(
        executable,
        project_root,
        port,
        config,
        data_root / "launcher.log",
        popen=popen,
        frozen=packaged,
    )
    identity = wait_until_ready(port, __version__, process, probe=probe)
    window = None
    if (is_game_mode(os.environ) if game_mode is None else game_mode):
        window = kiosk(authenticated_browser_url(port, identity), config)
        if window is None:
            process.terminate()
            raise LauncherError(
                "Aucun navigateur compatible n’a été trouvé. Installe Firefox depuis le mode Bureau."
            )
    elif not await_browser_handoff(port, identity):
        browser(authenticated_browser_url(port, identity))
    return wait(process, window)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--config", type=Path)
    parser.add_argument("--port", type=int)
    parser.add_argument(UNINSTALL_OPTION, dest="uninstall", action="store_true")
    parser.add_argument(ALLOW_OPTION, dest="allow_controllers", action="store_true")
    args, unknown = parser.parse_known_args(argv)
    data_root = companion_data_dir(system="Linux")
    log_path = data_root / "launcher.log"
    game_mode = is_game_mode(os.environ)
    try:
        if unknown:
            raise LauncherError(f"Option de lancement inconnue : {unknown[0]}")
        if args.uninstall:
            port = args.port or int(load_config(data_root / "launcher.json").get("port", DEFAULT_PORT))
            log_path.parent.mkdir(parents=True, exist_ok=True)
            with launcher_log(log_path, __name__) as logger:
                uninstall(os.environ, data_root, logger=logger, stop=lambda: stop_running_instance(port))
            return 0
        if args.allow_controllers:
            try:
                allow_controllers()
            except OSError as exc:
                raise LauncherError(str(exc)) from exc
            return 0
        log_path.parent.mkdir(parents=True, exist_ok=True)
        with launcher_log(log_path, __name__) as logger:
            logger.info("Lancement de BOTW Companion %s", __version__)
            try:
                installed = set_up(os.environ, data_root, game_mode=game_mode, logger=logger)
                if installed == QUIT:
                    return 0
                if installed is not None:
                    restart_installed(installed, sys.argv[1:] if argv is None else argv)
                return run(config_path=args.config, port_override=args.port, game_mode=game_mode)
            except Exception:
                logger.exception("Échec du lanceur Linux")
                raise
    except Exception as exc:
        message = launcher_error(exc, log_path, known=isinstance(exc, LauncherError))
        window = show_error_page(message, {}) if game_mode else None
        if window is not None:
            # Leaving now would make Steam close the window at once.
            window.wait()
        else:
            show_error(message)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
