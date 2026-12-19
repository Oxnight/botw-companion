"""First-launch assistant and uninstaller of the Linux AppImage.

It plays the part of the Windows installer with the dialog boxes of the desktop.
Without a dialog tool or a display, the application only registers itself in the menu.
"""

from __future__ import annotations

import os
from pathlib import Path
import shutil
import subprocess
from typing import Mapping

from . import __version__
from .i18n import default_locale, registry
from .i18n.presentation import translate_text
from .launcher_support import remember_language, saved_language
from .linux_desktop import (
    APPLICATION_ID, desktop_entry, install_menu_entry, remove_menu_entry,
)
from .persistence import atomic_write_json, read_json
from .platforms.linux import external_environment, is_extracted
from .versioning import ReleaseVersion


RECORD_NAME = "installation.json"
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


def _copy_application(source: Path, target: Path) -> None:
    if source.resolve() == target.resolve():
        return
    target.parent.mkdir(parents=True, exist_ok=True)
    staging = target.with_name(target.name + ".new")
    shutil.copyfile(source, staging)
    staging.chmod(0o755)
    os.replace(staging, target)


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
           which=shutil.which, run=subprocess.run, home: Path | None = None) -> Path | None:
    """Run the assistant once, then keep the menu entry right. Never blocks a launch.

    Return the installed copy when the application must restart from it, so that
    this session and its updates use the installed file and not the download.
    """
    application, mounted = environ.get("APPIMAGE"), environ.get("APPDIR")
    if not application or not mounted:
        return None
    try:
        return _set_up(Path(application), Path(mounted) / f"{APPLICATION_ID}.png", environ, data_root,
                       game_mode, which, run, Path.home() if home is None else home)
    except OSError:
        logger.warning("Installation ou entrée de menu impossible", exc_info=True)
        return None


def _set_up(application: Path, icon: Path, environ: Mapping[str, str], data_root: Path,
            game_mode: bool, which, run, home: Path) -> Path | None:
    record = _read_record(data_root)
    extracted = is_extracted(environ)
    target = installed_path(home)
    tool = None if game_mode else dialog_tool(environ, which=which)
    if record.get("mode") == "portable":
        return None
    if record.get("mode") == "installed" and target.is_file():
        shortcut = bool(record.get("desktop_shortcut"))
        if application.resolve() != target.resolve():
            # A newer file downloaded by hand: offer what an installer would do.
            if not (tool and _is_newer(record.get("version")) and confirm(tool, translate_text(
                    "Remplacer la version installée de BOTW Companion par celle-ci ?",
                    saved_language(data_root)), run=run)):
                return None
            _copy_application(application, target)
            _write_record(data_root, "installed", desktop_shortcut=shortcut)
            install_menu_entry(target, icon, extracted=extracted, environ=environ, home=home)
            return target
        install_menu_entry(target, icon, extracted=extracted, environ=environ, home=home)
        if record.get("version") != __version__:
            _write_record(data_root, "installed", desktop_shortcut=shortcut)
        return None
    if game_mode:
        return None
    if tool is None:
        install_menu_entry(application, icon, extracted=extracted, environ=environ, home=home)
        return None
    # A language already chosen is kept, as the Windows installer keeps it.
    if (data_root / "presentation.json").exists():
        language = saved_language(data_root)
    else:
        language = choose(tool, LANGUAGE_PROMPT, languages(), run=run)
        if language is None:
            # Closed without an answer: start now and ask again next time.
            return None
        data_root.mkdir(parents=True, exist_ok=True)
        remember_language(data_root, language)
    options = [("menu", translate_text("Installer, avec l’entrée de menu", language))]
    if desktop_directory(environ, home) is not None:
        options.append(("desktop", translate_text(
            "Installer, avec l’entrée de menu et un raccourci sur le bureau", language)))
    options.append(("portable", translate_text("Lancer sans rien installer", language)))
    mode = choose(tool, translate_text("Installer BOTW Companion sur cet ordinateur ?", language),
                  options, run=run)
    if mode is None:
        return None
    if mode == "portable":
        _write_record(data_root, "portable")
        return None
    try:
        _copy_application(application, target)
        install_menu_entry(target, icon, extracted=extracted, environ=environ, home=home)
        shortcut = mode == "desktop" and _write_shortcut(environ, home, target, extracted, run=run)
    except OSError:
        inform(tool, translate_text(
            "L’installation a échoué. L’application va s’ouvrir sans être installée.", language), run=run)
        raise
    _write_record(data_root, "installed", desktop_shortcut=shortcut)
    inform(tool, translate_text(
        "BOTW Companion est installé. Tu peux supprimer le fichier téléchargé.", language), run=run)
    return target if application.resolve() != target.resolve() else None


def uninstall(environ: Mapping[str, str], data_root: Path, *, which=shutil.which,
              run=subprocess.run, home: Path | None = None, stop=None) -> None:
    """Remove the menu entry, the shortcut and the installed copy, never the data."""
    root = Path.home() if home is None else home
    tool = dialog_tool(environ, which=which)
    language = saved_language(data_root)
    if tool and not confirm(tool, translate_text(
            "Désinstaller BOTW Companion ? Tes données personnelles sont conservées.", language), run=run):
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
    if tool:
        inform(tool, translate_text("BOTW Companion a été désinstallé.", language), run=run)
