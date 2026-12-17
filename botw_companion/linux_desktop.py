"""Add and remove the menu entry of the portable Linux application."""

from __future__ import annotations

import os
from pathlib import Path
import shutil
from typing import Mapping

from .linux_permissions import ALLOW_OPTION
from .platforms.linux import data_home


APPLICATION_ID = "fr.oxnight.botw-companion"
REMOVE_OPTION = "--retirer-du-menu"


def entry_path(environ: Mapping[str, str], home: Path) -> Path:
    return data_home(environ, home) / "applications" / f"{APPLICATION_ID}.desktop"


def icon_path(environ: Mapping[str, str], home: Path) -> Path:
    return data_home(environ, home) / "icons/hicolor/256x256/apps" / f"{APPLICATION_ID}.png"


def _quoted(path: Path) -> str:
    # Exec follows the quoting rules of the Desktop Entry specification.
    value = str(path)
    for character in ('\\', '"', '`', '$'):
        value = value.replace(character, "\\" + character)
    return '"' + value.replace("\\", "\\\\").replace("%", "%%") + '"'


def desktop_entry(application: Path) -> str:
    return "\n".join([
        "[Desktop Entry]",
        "Type=Application",
        "Name=BOTW Companion",
        f"Exec={_quoted(application)}",
        f"TryExec={application}",
        f"Icon={APPLICATION_ID}",
        "Terminal=false",
        "Categories=Game;Utility;",
        "Actions=controllers;remove;",
        "",
        "[Desktop Action controllers]",
        "Name=Allow controllers",
        "Name[fr]=Autoriser les manettes",
        "Name[ru]=Разрешить контроллеры",
        f"Exec={_quoted(application)} {ALLOW_OPTION}",
        "",
        "[Desktop Action remove]",
        "Name=Remove from the menu",
        "Name[fr]=Retirer du menu",
        "Name[ru]=Убрать из меню",
        f"Exec={_quoted(application)} {REMOVE_OPTION}",
        "",
    ])


def install_menu_entry(application: Path, icon: Path, *,
                       environ: Mapping[str, str] | None = None,
                       home: Path | None = None) -> None:
    """Create or repair the entry; a moved application is registered again."""
    values = os.environ if environ is None else environ
    root = Path.home() if home is None else home
    target_icon = icon_path(values, root)
    target_icon.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(icon, target_icon)
    entry = entry_path(values, root)
    entry.parent.mkdir(parents=True, exist_ok=True)
    entry.write_text(desktop_entry(application), encoding="utf-8")


def remove_menu_entry(*, environ: Mapping[str, str] | None = None,
                      home: Path | None = None) -> None:
    values = os.environ if environ is None else environ
    root = Path.home() if home is None else home
    entry_path(values, root).unlink(missing_ok=True)
    icon_path(values, root).unlink(missing_ok=True)
