from __future__ import annotations

import hashlib
from importlib.resources import files
import json
import re
from .i18n import registry, resource_errors, locale_resource


DATA_FILES = (
    "localization_fr.json",
    "nomenclature_fr_reference.json",
    "catalog_fr_compiled.json",
    "cartography_reference_fr_compiled.json",
    "nomenclature_audit_compiled.json",
    "completion_standard.json",
    "hashes.json",
    "solution_reference.json",
    "korok_reference.json",
    "chest_reference.json",
    "boss_reference.json",
)
WEB_FILES = (
    "i18n.js",
    "language.js",
    "browser_session.js",
    "app.js",
    "route_planner.js",
    "style.css",
    "metrics.css",
    "armor.css",
    "hyrule-map.webp",
    "map-tiles/manifest.json",
)


def _resource(root, relative: str):
    return root.joinpath(*relative.split("/"))


def windows_dsu_errors(dsu_root) -> list[str]:
    """Validate presence, format, and digests of the Windows DSU runtime."""
    errors = []
    required = ("JoyConDSU.exe", "SDL3.dll", "manifest.json", "SDL3-LICENSE.txt")
    for name in required:
        if not dsu_root.joinpath(name).is_file():
            errors.append(f"Ressource DSU Windows absente : {name}")
    manifest_path = dsu_root.joinpath("manifest.json")
    if not manifest_path.is_file():
        return errors
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        errors.append(f"Manifeste DSU Windows invalide : {exc}")
        return errors
    expected = {
        "schema_version": 1,
        "architecture": "x64",
        "protocol": 1001,
        "port": 26760,
    }
    for key, value in expected.items():
        if manifest.get(key) != value:
            errors.append(
                f"Manifeste DSU Windows incohérent : {key}={manifest.get(key)!r}"
            )
    for name, key in (
        ("JoyConDSU.exe", "executable_sha256"),
        ("SDL3.dll", "sdl_sha256"),
    ):
        resource = dsu_root.joinpath(name)
        if not resource.is_file():
            continue
        actual = hashlib.sha256(resource.read_bytes()).hexdigest()
        expected_hash = str(manifest.get(key, "")).casefold()
        if actual != expected_hash:
            errors.append(f"Empreinte DSU Windows invalide : {name}")
    return errors


def macos_dsu_errors(dsu_root) -> list[str]:
    """Validate the Apple Silicon DSU engine bundled with the application."""
    errors = []
    required = (
        "JoyConDSU",
        "libSDL3.0.dylib",
        "launch_managed.sh",
        "manifest.json",
        "SDL3-LICENSE.txt",
    )
    for name in required:
        if not dsu_root.joinpath(name).is_file():
            errors.append(f"Ressource DSU macOS absente : {name}")
    manifest_path = dsu_root.joinpath("manifest.json")
    if not manifest_path.is_file():
        return errors
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        errors.append(f"Manifeste DSU macOS invalide : {exc}")
        return errors
    expected = {
        "schema_version": 1,
        "architecture": "arm64",
        "protocol": 1001,
        "port": 26760,
    }
    for key, value in expected.items():
        if manifest.get(key) != value:
            errors.append(
                f"Manifeste DSU macOS incohérent : {key}={manifest.get(key)!r}"
            )
    for name, key in (
        ("JoyConDSU", "executable_sha256"),
        ("libSDL3.0.dylib", "sdl_sha256"),
    ):
        resource = dsu_root.joinpath(name)
        if not resource.is_file():
            continue
        actual = hashlib.sha256(resource.read_bytes()).hexdigest()
        expected_hash = str(manifest.get(key, "")).casefold()
        if actual != expected_hash:
            errors.append(f"Empreinte DSU macOS invalide : {name}")
    return errors


def linux_dsu_errors(dsu_root) -> list[str]:
    """Validate the x86_64 Linux DSU engine bundled with the application."""
    errors = []
    required = (
        "JoyConDSU",
        "libSDL3.so.0",
        "launch_managed.sh",
        "manifest.json",
        "SDL3-LICENSE.txt",
    )
    for name in required:
        if not dsu_root.joinpath(name).is_file():
            errors.append(f"Ressource DSU Linux absente : {name}")
    manifest_path = dsu_root.joinpath("manifest.json")
    if not manifest_path.is_file():
        return errors
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        errors.append(f"Manifeste DSU Linux invalide : {exc}")
        return errors
    expected = {
        "schema_version": 1,
        "architecture": "x86_64",
        "protocol": 1001,
        "port": 26760,
    }
    for key, value in expected.items():
        if manifest.get(key) != value:
            errors.append(
                f"Manifeste DSU Linux incohérent : {key}={manifest.get(key)!r}"
            )
    for name, key in (
        ("JoyConDSU", "executable_sha256"),
        ("libSDL3.so.0", "sdl_sha256"),
    ):
        resource = dsu_root.joinpath(name)
        if not resource.is_file():
            continue
        actual = hashlib.sha256(resource.read_bytes()).hexdigest()
        expected_hash = str(manifest.get(key, "")).casefold()
        if actual != expected_hash:
            errors.append(f"Empreinte DSU Linux invalide : {name}")
    return errors


def offline_resource_errors(*, windows_dsu: bool = False,
                            macos_dsu: bool = False,
                            linux_dsu: bool = False) -> list[str]:
    """Validate every required resource without network access."""
    data_root = files("botw_companion.data")
    web_root = files("botw_companion.web")
    errors = [
        f"Ressource absente : {name}"
        for root, names in ((data_root, DATA_FILES), (web_root, WEB_FILES))
        for name in names
        if not _resource(root, name).is_file()
    ]
    errors.extend(resource_errors())
    manifest_path = _resource(web_root, "map-tiles/manifest.json")
    if manifest_path.is_file():
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            for level in manifest.get("levels", []):
                for column in range(int(level["columns"])):
                    for row in range(int(level["rows"])):
                        name = f"map-tiles/{level['id']}/{column}_{row}.webp"
                        if not _resource(web_root, name).is_file():
                            errors.append(f"Tuile hors ligne absente : {name}")
        except (KeyError, TypeError, ValueError, json.JSONDecodeError) as exc:
            errors.append(f"Manifeste des tuiles invalide : {exc}")
    if windows_dsu:
        dsu_root = files("botw_companion.dsu").joinpath("windows")
        errors.extend(windows_dsu_errors(dsu_root))
    if macos_dsu:
        if not files("botw_companion").joinpath("macos_update_relay.sh").is_file():
            errors.append("Ressource absente : macos_update_relay.sh")
        dsu_root = files("botw_companion.dsu").joinpath("macos")
        errors.extend(macos_dsu_errors(dsu_root))
    if linux_dsu:
        if not files("botw_companion").joinpath("linux_update_relay.sh").is_file():
            errors.append("Ressource absente : linux_update_relay.sh")
        errors.extend(linux_dsu_errors(files("botw_companion.dsu").joinpath("linux")))
    return errors


def remote_runtime_dependencies() -> list[str]:
    """Detect a remote web resource automatically required by the interface."""
    web_root = files("botw_companion.web")
    findings = []
    for locale in registry()['locales']:
        html = locale_resource('index.html', locale).read_text(encoding='utf-8')
        for match in re.finditer(r"(?:src|href)=[\"'](https?://[^\"']+)", html, re.I):
            findings.append(match.group(1))
    for name in ("style.css", "metrics.css", "armor.css"):
        css = web_root.joinpath(name).read_text(encoding="utf-8")
        for match in re.finditer(r"url\(\s*[\"']?(https?://[^\"')\s]+)", css, re.I):
            findings.append(match.group(1))
    for name in ("app.js", "route_planner.js", "language.js", "browser_session.js", "i18n.js"):
        script = web_root.joinpath(name).read_text(encoding="utf-8")
        for match in re.finditer(r"fetch\(\s*[\"'`](https?://[^\"'`]+)", script, re.I):
            findings.append(match.group(1))
    for locale in registry()['locales']:
        script = locale_resource('locale.js', locale).read_text(encoding='utf-8')
        for match in re.finditer(r"(?:fetch|import)\(\s*[\"'`](https?://[^\"'`]+)", script, re.I):
            findings.append(match.group(1))
    return sorted(set(findings))
