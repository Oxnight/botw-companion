#!/bin/bash
# Start the official Cemu without any game and check that its process and its
# data directories are the ones the Companion looks for.
set -euo pipefail

readonly PROJECT_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
readonly WORK="$(mktemp -d)"
readonly CEMU="$WORK/Cemu.AppImage"
readonly CEMU_URL="https://github.com/cemu-project/Cemu/releases/download/v2.6/Cemu-2.6-x86_64.AppImage"
readonly CEMU_SHA256="0c20c4aeb800bb13d9bab9474ef45a6f8fcde6402cad9b32ac2a1bbd03186313"
emulator=""

cleanup() {
  [[ -z "$emulator" ]] || kill -- "-$emulator" 2>/dev/null || true
}
trap cleanup EXIT

curl --fail --silent --show-error --location --retry 3 --output "$CEMU" "$CEMU_URL"
echo "$CEMU_SHA256  $CEMU" | sha256sum --check --quiet
chmod 755 "$CEMU"
mkdir -p "$WORK/home"
export HOME="$WORK/home"
unset XDG_DATA_HOME XDG_CONFIG_HOME

# Name every missing system library at once instead of one per run.
(cd "$WORK" && "$CEMU" --appimage-extract >/dev/null)
missing="$(find "$WORK/squashfs-root" -type f -perm -u+x -name 'Cemu*' -exec ldd {} + | grep "not found" || true)"
[[ -z "$missing" ]] || printf 'Bibliothèques absentes :\n%s\n' "$missing" >&2

cd "$PROJECT_ROOT"
APPIMAGE_EXTRACT_AND_RUN=1 setsid xvfb-run --auto-servernum "$CEMU" >"$WORK/cemu.log" 2>&1 &
emulator=$!
status=1
for ((attempt = 1; attempt <= 120; attempt++)); do
  if python3 - <<'PY'
import sys
from botw_companion.platforms import cemu_is_running
sys.exit(0 if cemu_is_running(system="Linux", environ={}) else 1)
PY
  then
    status=0
    break
  fi
  sleep 1
done
sleep 10

echo "--- processus"
for process in /proc/[0-9]*; do
  name="$(cat "$process/comm" 2>/dev/null || true)"
  [[ "${name,,}" != *cemu* ]] || echo "$name | $(tr '\0' ' ' <"$process/cmdline")"
done
echo "--- fichiers créés"
find "$WORK/home" -maxdepth 5 | sed "s|$WORK/home|~|"
echo "--- journal"
tail -n 20 "$WORK/cemu.log"
[[ $status -eq 0 ]] || { echo "Cemu n'est pas détecté." >&2; exit 1; }
python3 - <<'PY'
import os
from pathlib import Path
from botw_companion.platforms.linux import cemu_data_dirs

known = [path for path in cemu_data_dirs({}, Path(os.environ["HOME"])) if path.is_dir()]
if not known:
    raise SystemExit("Aucun dossier de Cemu n'est parmi ceux que le Companion consulte.")
print("Dossiers reconnus :", *known, sep="\n  ")
PY
