#!/bin/bash
set -euo pipefail

if [[ "$(uname -s)" != "Linux" || "$(uname -m)" != "x86_64" ]]; then
  echo "Le paquet doit être construit sous Linux x86_64." >&2
  exit 1
fi

# AlmaLinux 8 sets the oldest supported glibc and still receives security fixes.
readonly PYTHON="${PYTHON:-python3.12}"
readonly PROJECT_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
readonly BUILD_ROOT="$PROJECT_ROOT/build/linux-package"
readonly BUILD_PYTHON="$BUILD_ROOT/venv/bin/python"
readonly SPEC_PATH="$PROJECT_ROOT/linux/BOTW Companion.spec"
readonly APPLICATION="$PROJECT_ROOT/dist/BOTW Companion"
readonly INTERNAL="$APPLICATION/_internal"
readonly APPDIR="$BUILD_ROOT/AppDir"
readonly APPLICATION_ID="fr.oxnight.botw-companion"
readonly VERSION="$("$PYTHON" "$PROJECT_ROOT/tools/release_metadata.py" --field display_version)"
readonly APPIMAGE_PATH="$PROJECT_ROOT/dist/BOTW_Companion_${VERSION}_Linux_x86_64.AppImage"
readonly APPIMAGETOOL_URL="https://github.com/AppImage/appimagetool/releases/download/1.9.1/appimagetool-x86_64.AppImage"
readonly APPIMAGETOOL_SHA256="ed4ce84f0d9caff66f50bcca6ff6f35aae54ce8135408b3fa33abfc3cb384eb0"
readonly RUNTIME_URL="https://github.com/AppImage/type2-runtime/releases/download/20251108/runtime-x86_64"
readonly RUNTIME_SHA256="2fca8b443c92510f1483a883f60061ad09b46b978b2631c807cd873a47ec260d"

download() {
  local url="$1" digest="$2" destination="$3"
  curl --fail --silent --show-error --location --retry 3 --output "$destination" "$url"
  echo "$digest  $destination" | sha256sum --check --quiet
}

"$PYTHON" -c 'import tkinter' || { echo "Tk est absent de ce Python : la fenêtre d'installation manquerait." >&2; exit 1; }
rm -rf "$PROJECT_ROOT/dist" "$APPDIR"
mkdir -p "$BUILD_ROOT"
if [[ ! -x "$BUILD_PYTHON" ]]; then
  "$PYTHON" -m venv "$BUILD_ROOT/venv"
fi
"$BUILD_PYTHON" -m pip install \
  --disable-pip-version-check \
  --quiet \
  "pyinstaller==6.22.2" \
  -r "$PROJECT_ROOT/requirements-runtime.txt"
env PYTHON="$PYTHON" "$PROJECT_ROOT/tools/build_joycon_dsu_linux.sh"
cd "$PROJECT_ROOT"
"$BUILD_PYTHON" -m PyInstaller --noconfirm --clean "$SPEC_PATH"
[[ -x "$APPLICATION/BOTW Companion" ]] || { echo "L'application Linux n'a pas été produite." >&2; exit 1; }

[[ -n "$(find "$INTERNAL" -name '_tkinter*.so')" ]] || { echo "Tk absent de l'application Linux." >&2; exit 1; }

# PyInstaller may rewrite binaries, so the manifest describes the packaged ones.
readonly PACKAGED_DSU="$INTERNAL/botw_companion/dsu/linux"
chmod 755 "$PACKAGED_DSU/JoyConDSU" "$PACKAGED_DSU/launch_managed.sh"
"$PYTHON" - "$PACKAGED_DSU" <<'PY'
import hashlib
import json
from pathlib import Path
import sys

root = Path(sys.argv[1])
manifest = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
manifest["executable_sha256"] = hashlib.sha256((root / "JoyConDSU").read_bytes()).hexdigest()
manifest["sdl_sha256"] = hashlib.sha256((root / "libSDL3.so.0").read_bytes()).hexdigest()
(root / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
PY

# Display and font libraries belong to the player's system: an old copy breaks on a newer one.
for library in libX11.so.6 libxcb.so.1 libfontconfig.so.1 libfreetype.so.6 libGL.so.1 libwayland-client.so.0; do
  [[ -z "$(find "$INTERNAL" -name "$library")" ]] || { echo "Bibliothèque du système embarquée : $library" >&2; exit 1; }
done
echo "Bibliothèques embarquées :"
find "$INTERNAL" -maxdepth 1 \( -name '*.so' -o -name '*.so.*' \) -exec basename {} \; | sort

# Ship the license files of every distribution library that was bundled.
while IFS= read -r library; do
  if package="$(rpm -qf --queryformat '%{NAME}' "/usr/lib64/$(basename "$library")" 2>/dev/null)"; then
    mkdir -p "$INTERNAL/licenses/system/$package"
    while IFS= read -r license; do
      [[ ! -f "$license" ]] || cp "$license" "$INTERNAL/licenses/system/$package/"
    done < <(rpm -qL "$package")
  else
    echo "Bibliothèque sans paquet système : $(basename "$library")"
  fi
done < <(find "$INTERNAL" -maxdepth 1 \( -name '*.so' -o -name '*.so.*' \))

for document in LICENSE THIRD_PARTY_NOTICES.md DATA_SOURCES.md PRIVACY.md SECURITY.md \
  licenses/PYTHON-3.12.txt licenses/SDL3-3.4.14.txt licenses/CERTIFI-MPL-2.0.txt licenses/APPIMAGE-RUNTIME.txt licenses/TCL-TK.txt; do
  [[ -f "$INTERNAL/$document" ]] || { echo "Document absent de l'application Linux : $document" >&2; exit 1; }
done

mkdir -p "$APPDIR/usr/lib"
cp -a "$APPLICATION" "$APPDIR/usr/lib/botw-companion"
ln -s "usr/lib/botw-companion/BOTW Companion" "$APPDIR/AppRun"
cat > "$APPDIR/$APPLICATION_ID.desktop" <<DESKTOP
[Desktop Entry]
Type=Application
Name=BOTW Companion
Exec=AppRun
Icon=$APPLICATION_ID
Terminal=false
Categories=Game;Utility;
DESKTOP
# The icon is the 256 px image stored in the macOS icon file.
"$PYTHON" - "$PROJECT_ROOT/macos/BOTW Companion.icns" "$APPDIR/$APPLICATION_ID.png" <<'PY'
import struct
import sys
from pathlib import Path

data = Path(sys.argv[1]).read_bytes()
offset = 8
while offset < len(data):
    kind, length = data[offset:offset + 4], struct.unpack(">I", data[offset + 4:offset + 8])[0]
    if kind == b"ic08":
        Path(sys.argv[2]).write_bytes(data[offset + 8:offset + length])
        break
    offset += length
else:
    raise SystemExit("Icône 256 px introuvable")
PY

download "$APPIMAGETOOL_URL" "$APPIMAGETOOL_SHA256" "$BUILD_ROOT/appimagetool"
download "$RUNTIME_URL" "$RUNTIME_SHA256" "$BUILD_ROOT/runtime"
chmod 755 "$BUILD_ROOT/appimagetool"
ARCH=x86_64 APPIMAGE_EXTRACT_AND_RUN=1 "$BUILD_ROOT/appimagetool" \
  --runtime-file "$BUILD_ROOT/runtime" "$APPDIR" "$APPIMAGE_PATH"

APPIMAGE_EXTRACT_AND_RUN=1 "$APPIMAGE_PATH" --package-self-test
APPIMAGE_EXTRACT_AND_RUN=1 "$APPIMAGE_PATH" --package-network-self-test

echo "Application autonome : $APPIMAGE_PATH"
