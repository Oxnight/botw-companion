#!/bin/bash
# Start the Flatpak build of Cemu without any game and check that its process
# and its data directories are the ones the Companion looks for.
set -euo pipefail

readonly PROJECT_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
readonly WORK="$(mktemp -d)"
emulator=""

cleanup() {
  [[ -z "$emulator" ]] || kill -- "-$emulator" 2>/dev/null || true
}
trap cleanup EXIT

cd "$PROJECT_ROOT"
setsid xvfb-run --auto-servernum flatpak run info.cemu.Cemu >"$WORK/cemu.log" 2>&1 &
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
find "$HOME/.var/app/info.cemu.Cemu" -maxdepth 4 | sed "s|$HOME|~|"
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
