#!/bin/bash
set -euo pipefail

if [[ "$(uname -s)" != "Linux" || "$(uname -m)" != "x86_64" ]]; then
  echo "Cette construction doit être exécutée sous Linux x86_64." >&2
  exit 1
fi

readonly PYTHON="${PYTHON:-python3.12}"
readonly PROJECT_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
readonly SOURCE_DIR="$PROJECT_ROOT/third_party/JoyConDSU"
readonly BUILD_DIR="$PROJECT_ROOT/build/joycon-dsu-linux-x86_64"
readonly PACKAGE_DIR="$PROJECT_ROOT/botw_companion/dsu/linux"

# Only the controller and sensor parts of SDL are used; no display or audio.
# $ORIGIN makes the engine load the SDL library stored next to it.
cmake -S "$SOURCE_DIR" -B "$BUILD_DIR" \
  -DCMAKE_BUILD_TYPE=Release \
  -DCMAKE_BUILD_WITH_INSTALL_RPATH=ON \
  '-DCMAKE_INSTALL_RPATH=$ORIGIN' \
  -DJOYCON_DSU_FETCH_SDL=ON \
  -DSDL_SHARED=ON \
  -DSDL_STATIC=OFF \
  -DSDL_UNIX_CONSOLE_BUILD=ON \
  -DSDL_VIDEO=OFF \
  -DSDL_AUDIO=OFF \
  -DSDL_HIDAPI_LIBUSB=OFF \
  -DSDL_TESTS=OFF \
  -DSDL_EXAMPLES=OFF
cmake --build "$BUILD_DIR" --config Release --parallel

readonly EXECUTABLE="$BUILD_DIR/JoyConDSU"
SDL_LIBRARY="$(find -L "$BUILD_DIR" -name 'libSDL3.so.0' -type f -print -quit)"
readonly SDL_LIBRARY
readonly SDL_LICENSE="$BUILD_DIR/_deps/sdl3-src/LICENSE.txt"
# The SDL sources hold a generic file of the same name; read the generated one.
SDL_CONFIG="$(find "$BUILD_DIR/_deps/sdl3-build" -name SDL_build_config.h -path '*/build_config/*' -print -quit)"
readonly SDL_CONFIG
for feature in SDL_JOYSTICK_HIDAPI HAVE_LIBUDEV_H; do
  grep -q "^#define $feature 1" "$SDL_CONFIG" ||
    { echo "SDL a été construit sans $feature : les Joy-Con ne seraient pas lus." >&2; exit 1; }
done

for required in "$EXECUTABLE" "$SDL_LIBRARY" "$SDL_LICENSE"; do
  if [[ ! -f "$required" ]]; then
    echo "Ressource native Linux manquante : $required" >&2
    exit 1
  fi
done
cmp -s "$SDL_LICENSE" "$PROJECT_ROOT/licenses/SDL3-3.4.14.txt" || {
  echo "La licence SDL3 téléchargée ne correspond pas au texte audité." >&2
  exit 1
}

# The engine must find SDL next to itself and must not require libudev, which
# SDL loads when it is present.
for binary in "$EXECUTABLE" "$SDL_LIBRARY"; do
  dynamic="$(readelf -d "$binary")"
  echo "$dynamic" | grep -E "NEEDED|RPATH|RUNPATH" || true
  if echo "$dynamic" | grep -E "NEEDED.*libudev" >/dev/null; then
    echo "Dépendance inattendue à libudev : $binary" >&2
    exit 1
  fi
  if echo "$dynamic" | grep -E "(RPATH|RUNPATH).*\[/" >/dev/null; then
    echo "Chemin propre à la machine de construction : $binary" >&2
    exit 1
  fi
done
readelf -d "$EXECUTABLE" | grep -F '[$ORIGIN]' >/dev/null ||
  { echo "Le moteur ne cherche pas SDL à côté de lui." >&2; exit 1; }

mkdir -p "$PACKAGE_DIR"
cp "$EXECUTABLE" "$PACKAGE_DIR/JoyConDSU"
cp "$SDL_LIBRARY" "$PACKAGE_DIR/libSDL3.so.0"
cp "$SDL_LICENSE" "$PACKAGE_DIR/SDL3-LICENSE.txt"
chmod 755 "$PACKAGE_DIR/JoyConDSU" "$PACKAGE_DIR/launch_managed.sh"
"$PYTHON" - "$PACKAGE_DIR" <<'PY'
import hashlib
import json
from pathlib import Path
import sys

root = Path(sys.argv[1])
manifest = {
    "schema_version": 1,
    "architecture": "x86_64",
    "protocol": 1001,
    "port": 26760,
    "sdl_version": "3.4.14",
    "executable_sha256": hashlib.sha256((root / "JoyConDSU").read_bytes()).hexdigest(),
    "sdl_sha256": hashlib.sha256((root / "libSDL3.so.0").read_bytes()).hexdigest(),
}
(root / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
PY

echo "Moteur JoyConDSU Linux x86_64 construit dans $PACKAGE_DIR"
