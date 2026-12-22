#!/usr/bin/env python3
"""Check that every platform uses the single version source."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import sys


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from botw_companion.versioning import CURRENT_VERSION, ReleaseVersion  # noqa: E402
from tools.upgrade_baselines import resolve_baselines  # noqa: E402


def require(path: Path, needle: str, description: str) -> str | None:
    text = path.read_text(encoding="utf-8")
    if needle not in text:
        return f"{path}: configuration manquante pour {description}"
    return None


def errors(root: Path, tag: str | None = None) -> list[str]:
    version = CURRENT_VERSION
    findings: list[str] = []
    checks = (
        (root / "pyproject.toml", 'dynamic = ["version"]', "la version Python dynamique"),
        (root / "pyproject.toml", 'version = {file = ["botw_companion/VERSION"]}', "la source Python"),
        (root / "botw_companion" / "__init__.py", "CURRENT_VERSION.pep440", "le runtime"),
        (root / "windows" / "BOTW Companion.spec", "BOTW_WINDOWS_VERSION_FILE", "PyInstaller Windows"),
        (root / "windows" / "BOTW Companion.iss", "{#MyAppVersion}", "Inno Setup"),
        (root / "tools" / "build_windows_app.ps1", "tools\\release_metadata.py", "la construction Windows"),
        (root / "macos" / "BOTW Companion.spec", "CURRENT_VERSION.macos_bundle", "le bundle macOS"),
        (root / "tools" / "build_macos_app.sh", "--field dmg_name", "la construction macOS"),
        (root / ".github" / "workflows" / "release.yml", 'tags: ["v*"]', "les tags génériques"),
        (root / ".github" / "workflows" / "release.yml", "steps.version.outputs.installer_name", "l'asset Windows dynamique"),
        (root / ".github" / "workflows" / "release.yml", "steps.version.outputs.dmg_name", "l'asset macOS dynamique"),
    )
    findings.extend(result for item in checks if (result := require(*item)))

    package = json.loads((root / "package.json").read_text(encoding="utf-8"))
    lock = json.loads((root / "package-lock.json").read_text(encoding="utf-8"))
    if "version" in package or "version" in lock or "version" in lock.get("packages", {}).get("", {}):
        findings.append("package.json/package-lock.json: version applicative dupliquée")

    try:
        resolve_baselines(
            version,
            ReleaseVersion.parse((root / "packaging" / "UPGRADE_BASELINE").read_text(encoding="utf-8")),
        )
    except (OSError, ValueError) as error:
        findings.append(str(error))
    if tag is not None and tag != version.tag:
        findings.append(f"Tag invalide : {tag!r}, attendu {version.tag!r}")

    workflow = (root / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8")
    if "SHA256" + "SUMS" in workflow or "sha256" + "sum" in workflow.casefold():
        findings.append("Le workflow ne doit publier aucun fichier de sommes de contrôle")

    findings.extend(literal_version_errors(root, version))
    return findings


def literal_version_errors(root: Path, version: ReleaseVersion) -> list[str]:
    """Reject duplicated application versions, not compatibility references.

    Documentation and synthetic tests describe independent example versions.
    A stable version must not match the prefix of a prerelease identifier.
    """
    findings: list[str] = []
    excluded = {
        root / "botw_companion" / "VERSION",
        root / "packaging" / "UPGRADE_BASELINE",
        root / "tests",
        root / "docs",
        root / ".git",
        root / ".idea",
    }
    patterns = [
        re.compile(rf"(?<![\w.])v?{re.escape(value)}(?![\w.-])")
        for value in {version.display, version.pep440}
    ]
    for path in root.rglob("*"):
        generated = any(
            part in {"build", "dist", "test-results", "__pycache__", ".pytest_cache", "node_modules", ".venv", "venv"}
            or part.endswith(".egg-info")
            for part in path.parts
        )
        if generated or not path.is_file() or path in excluded or any(parent in excluded for parent in path.parents):
            continue
        if path.suffix.lower() in {".md", ".iml", ".png", ".webp", ".ico", ".icns", ".zip", ".dmg", ".exe", ".dll"}:
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue
        if path == root / "tools" / "upgrade_baselines.py":
            # The first releases of the compatibility policy are references, not the application version.
            text = re.sub(r'^FIRST_(?:STABLE|LINUX) = ReleaseVersion\.parse\("[^"\n]+"\)$', "", text,
                          flags=re.MULTILINE)
        if path == root / "third_party" / "JoyConDSU" / "CMakeLists.txt":
            # JoyConDSU has its own project version; keep scanning the other literals.
            text = re.sub(
                r"^([ \t]*project\([ \t]*JoyConDSU[ \t\r\n]+VERSION[ \t\r\n]+)\d+\.\d+\.\d+(?=[ \t\r\n)])",
                r"\1", text, flags=re.MULTILINE,
            )
        if any(pattern.search(text) for pattern in patterns):
            findings.append(f"{path}: version courante dupliquée hors de botw_companion/VERSION")
    return findings


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--tag")
    args = parser.parse_args(argv)
    findings = errors(ROOT, args.tag)
    if findings:
        print("\n".join(findings), file=sys.stderr)
        return 1
    print(f"Version cohérente depuis une source unique : {CURRENT_VERSION.display}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
