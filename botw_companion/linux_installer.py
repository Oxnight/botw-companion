"""First-launch assistant and uninstaller of the Linux AppImage.

It plays the part of the Windows installer with the dialog boxes of the desktop.
Without a dialog tool or a display, the application only registers itself in the menu.
"""

from __future__ import annotations

from dataclasses import dataclass
import os
from pathlib import Path
import shutil
import subprocess
from typing import Mapping

from . import __version__
from .i18n import default_locale, message, registry
from .launcher_support import remember_language, saved_language
from .linux_desktop import (
    APPLICATION_ID, desktop_entry, install_menu_entry, remove_menu_entry,
)
from .persistence import atomic_write_json, read_json
from .platforms.linux import external_environment, is_extracted
from .versioning import ReleaseVersion


RECORD_NAME = "installation.json"
CHUNK_BYTES = 1024 * 1024
# Returned when the player asked not to open the application now.
QUIT = "quit"
TITLE = "BOTW Companion"
# Shown before any language is chosen.
LANGUAGE_PROMPT = "Langue · Language · Язык"


def languages() -> list[tuple[str, str]]:
    """The enabled languages under their own names, the default one first."""
    locales = registry()["locales"]
    ordered = sorted(locales, key=lambda identity: identity != default_locale())
    return [(identity, locales[identity]["native_name"]) for identity in ordered]


def installed_path(home: Path) -> Path:
    # One stable name, so that assisted updates replace the installed file.
    return home / "Applications" / "BOTW_Companion.AppImage"


def desktop_directory(environ: Mapping[str, str], home: Path) -> Path | None:
    config = environ.get("XDG_CONFIG_HOME") or str(home / ".config")
    try:
        lines = (Path(config) / "user-dirs.dirs").read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeDecodeError):
        lines = []
    for line in lines:
        name, _, value = line.partition("=")
        if name.strip() == "XDG_DESKTOP_DIR":
            directory = Path(value.strip().strip('"').replace("$HOME", str(home)))
            # A desktop set to the home directory means that there is none.
            return directory if directory != home and directory.is_dir() else None
    fallback = home / "Desktop"
    return fallback if fallback.is_dir() else None


def dialog_tool(environ: Mapping[str, str], *, which=shutil.which) -> tuple[str, str] | None:
    if not (environ.get("DISPLAY") or environ.get("WAYLAND_DISPLAY")):
        return None
    names = ("zenity", "kdialog")
    if "kde" in environ.get("XDG_CURRENT_DESKTOP", "").casefold():
        names = ("kdialog", "zenity")
    for name in names:
        executable = which(name)
        if executable:
            return name, executable
    return None


def _dialog(tool: tuple[str, str], arguments: list[str], *, run) -> subprocess.CompletedProcess:
    return run([tool[1], *arguments], check=False, capture_output=True, text=True,
               env=external_environment(os.environ))


def choose(tool: tuple[str, str], text: str, options, *, run=subprocess.run) -> str | None:
    """One choice among (key, label) pairs, the first one preselected."""
    if tool[0] == "zenity":
        arguments = ["--list", "--radiolist", f"--title={TITLE}", f"--text={text}", "--width=560",
                     "--height=320", "--column= ", "--column= ", "--column=key", "--hide-column=3",
                     "--print-column=3"]
        for index, (key, label) in enumerate(options):
            arguments.extend(["TRUE" if index == 0 else "FALSE", label, key])
    else:
        arguments = ["--title", TITLE, "--radiolist", text]
        for index, (key, label) in enumerate(options):
            arguments.extend([key, label, "on" if index == 0 else "off"])
    result = _dialog(tool, arguments, run=run)
    answer = (result.stdout or "").strip()
    return answer if result.returncode == 0 and answer in {key for key, _label in options} else None


def confirm(tool: tuple[str, str], text: str, *, run=subprocess.run) -> bool:
    arguments = (["--question", f"--title={TITLE}", "--no-markup", f"--text={text}"]
                 if tool[0] == "zenity" else ["--title", TITLE, "--yesno", text])
    return _dialog(tool, arguments, run=run).returncode == 0


def inform(tool: tuple[str, str], text: str, *, run=subprocess.run) -> None:
    arguments = (["--info", f"--title={TITLE}", "--no-markup", f"--text={text}"]
                 if tool[0] == "zenity" else ["--title", TITLE, "--msgbox", text])
    _dialog(tool, arguments, run=run)



@dataclass(frozen=True)
class Answer:
    mode: str  # "menu", "desktop" or "portable"
    launch: bool = True


class NativeDialogs:
    """The desktop dialog boxes, for a session where the window cannot open."""

    def __init__(self, tool: tuple[str, str], *, run=subprocess.run) -> None:
        self.tool, self.run = tool, run

    def setup(self, *, language: str | None, destination: Path, offers_desktop: bool,
              remember, install) -> Answer | None:
        if language is None:
            language = choose(self.tool, LANGUAGE_PROMPT, languages(), run=self.run)
            if language is None:
                return None
            remember(language)
        options = [("menu", message("linux-setup-choice-menu", language))]
        if offers_desktop:
            options.append(("desktop", message("linux-setup-choice-desktop", language)))
        options.append(("portable", message("linux-setup-option-portable", language)))
        mode = choose(self.tool, message("linux-setup-choice-question", language), options, run=self.run)
        if mode is None:
            return None
        if mode != "portable":
            try:
                install(mode, lambda _fraction: None)
            except OSError:
                self.inform("linux-setup-failed", language)
                raise
            self.inform("linux-setup-done", language)
        return Answer(mode)

    def copy(self, _language: str, work) -> None:
        work(lambda _fraction: None)

    def confirm(self, identity: str, language: str) -> bool:
        return confirm(self.tool, message(identity, language), run=self.run)

    def inform(self, identity: str, language: str) -> None:
        inform(self.tool, message(identity, language), run=self.run)

    def close(self) -> None:
        pass


def front_end(environ: Mapping[str, str], icon: Path, logger, *, which=shutil.which,
              run=subprocess.run):
    """The setup window, the desktop dialog boxes without it, or nothing."""
    if not (environ.get("DISPLAY") or environ.get("WAYLAND_DISPLAY")):
        return None
    try:
        from .linux_wizard import SetupWindow
        window = SetupWindow(icon, logger)
    except Exception:
        # A package without Tk or a display that refuses it: never block a launch.
        logger.warning("Assistant graphique impossible", exc_info=True)
    else:
        logger.info("Assistant : fenêtre de l'application")
        return window
    tool = dialog_tool(environ, which=which)
    if tool is None:
        return None
    logger.info("Assistant : boîtes de dialogue %s", tool[0])
    return NativeDialogs(tool, run=run)

def _read_record(data_root: Path) -> dict:
    try:
        value = read_json(data_root / RECORD_NAME)
    except (OSError, ValueError):
        return {}
    return value if isinstance(value, dict) else {}


def _write_record(data_root: Path, mode: str, *, desktop_shortcut: bool = False) -> None:
    data_root.mkdir(parents=True, exist_ok=True)
    atomic_write_json(data_root / RECORD_NAME, {
        "mode": mode, "version": __version__, "desktop_shortcut": desktop_shortcut,
    })


def _is_newer(recorded: object) -> bool:
    try:
        return ReleaseVersion.parse(__version__).precedence > ReleaseVersion.parse(str(recorded)).precedence
    except ValueError:
        return False


def _copy_application(application: Path, target: Path, progress=lambda _fraction: None) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    staged = target.with_name(target.name + ".new")
    total = application.stat().st_size or 1
    with application.open("rb") as source, staged.open("wb") as destination:
        while chunk := source.read(CHUNK_BYTES):
            destination.write(chunk)
            progress(destination.tell() / total)
    staged.chmod(0o755)
    os.replace(staged, target)

def _write_shortcut(environ: Mapping[str, str], home: Path, application: Path, extracted: bool,
                    *, run) -> bool:
    directory = desktop_directory(environ, home)
    if directory is None:
        return False
    shortcut = directory / f"{APPLICATION_ID}.desktop"
    shortcut.write_text(desktop_entry(application, extracted=extracted), encoding="utf-8")
    shortcut.chmod(0o755)
    try:
        # GNOME only starts a desktop file that the user trusts.
        run(["gio", "set", str(shortcut), "metadata::trusted", "true"], check=False,
            capture_output=True, env=external_environment(os.environ))
    except OSError:
        pass
    return True


def set_up(environ: Mapping[str, str], data_root: Path, *, game_mode: bool, logger,
           which=shutil.which, run=subprocess.run, home: Path | None = None,
           windows=front_end) -> Path | str | None:
    """Run the assistant once, then keep the menu entry right. Never blocks a launch.

    Nothing is asked in Game Mode, nor when an update restarts the application.

    Return the installed copy when the application must restart from it, so that
    this session and its updates use the installed file and not the download,
    or QUIT when the player does not want it opened now.
    """
    application, mounted = environ.get("APPIMAGE"), environ.get("APPDIR")
    if not application or not mounted:
        return None
    icon = Path(mounted) / f"{APPLICATION_ID}.png"
    silent = game_mode or environ.get("BOTW_COMPANION_UPDATE_RESTART") == "1"
    shown = []

    def interface():
        if not shown:
            shown.append(None if silent else windows(environ, icon, logger, which=which, run=run))
        return shown[0]

    try:
        return _set_up(Path(application), icon, environ, data_root, game_mode, interface, run,
                       Path.home() if home is None else home)
    except OSError:
        logger.warning("Installation ou entrée de menu impossible", exc_info=True)
        return None
    finally:
        if shown and shown[0] is not None:
            shown[0].close()


def _set_up(application: Path, icon: Path, environ: Mapping[str, str], data_root: Path,
            game_mode: bool, interface, run, home: Path) -> Path | str | None:
    record = _read_record(data_root)
    extracted = is_extracted(environ)
    target = installed_path(home)
    if record.get("mode") == "portable":
        return None
    if record.get("mode") == "installed" and target.is_file():
        shortcut = bool(record.get("desktop_shortcut"))
        if application.resolve() != target.resolve():
            # A newer file downloaded by hand: offer what an installer would do.
            ui = interface() if _is_newer(record.get("version")) else None
            language = saved_language(data_root)
            if ui is None or not ui.confirm("linux-setup-replace-question", language):
                return None
            ui.copy(language, lambda progress: _copy_application(application, target, progress))
            _write_record(data_root, "installed", desktop_shortcut=shortcut)
            install_menu_entry(target, icon, extracted=extracted, environ=environ, home=home)
            return target
        install_menu_entry(target, icon, extracted=extracted, environ=environ, home=home)
        if record.get("version") != __version__:
            _write_record(data_root, "installed", desktop_shortcut=shortcut)
        return None
    if game_mode:
        return None
    ui = interface()
    if ui is None:
        install_menu_entry(application, icon, extracted=extracted, environ=environ, home=home)
        return None

    def remember(language: str) -> None:
        data_root.mkdir(parents=True, exist_ok=True)
        remember_language(data_root, language)

    def install(mode: str, progress) -> None:
        _copy_application(application, target, progress)
        install_menu_entry(target, icon, extracted=extracted, environ=environ, home=home)
        shortcut = mode == "desktop" and _write_shortcut(environ, home, target, extracted, run=run)
        _write_record(data_root, "installed", desktop_shortcut=shortcut)

    # A language already chosen is kept, as the Windows installer keeps it.
    chosen = saved_language(data_root) if (data_root / "presentation.json").exists() else None
    answer = ui.setup(language=chosen, destination=target,
                      offers_desktop=desktop_directory(environ, home) is not None,
                      remember=remember, install=install)
    if answer is None:
        # Closed without an answer: start now and ask again next time.
        return None
    if answer.mode == "portable":
        _write_record(data_root, "portable")
        return None
    if not answer.launch:
        return QUIT
    return target if application.resolve() != target.resolve() else None


def uninstall(environ: Mapping[str, str], data_root: Path, *, logger, which=shutil.which,
              run=subprocess.run, home: Path | None = None, stop=None, windows=front_end) -> None:
    """Remove the menu entry, the shortcut and the installed copy, never the data."""
    root = Path.home() if home is None else home
    mounted = environ.get("APPDIR", "")
    ui = windows(environ, Path(mounted) / f"{APPLICATION_ID}.png", logger, which=which, run=run)
    language = saved_language(data_root)
    if ui and not ui.confirm("linux-setup-uninstall-question", language):
        ui.close()
        return
    if stop is not None:
        stop()
    record = _read_record(data_root)
    remove_menu_entry(environ=environ, home=root)
    directory = desktop_directory(environ, root)
    if directory is not None:
        (directory / f"{APPLICATION_ID}.desktop").unlink(missing_ok=True)
    if record.get("mode") == "installed":
        installed_path(root).unlink(missing_ok=True)
    # Program copies and browser profiles of the application, never personal data.
    for created in (data_root / "extracted-application", data_root / "kiosk-profile",
                    *root.glob(".var/app/*/data/botw-companion-kiosk")):
        shutil.rmtree(created, ignore_errors=True)
    (data_root / RECORD_NAME).unlink(missing_ok=True)
    if ui:
        ui.inform("linux-setup-uninstalled", language)
        ui.close()
