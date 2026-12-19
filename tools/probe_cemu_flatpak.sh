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
# Cemu creates its directories at startup. A hosted runner cannot always keep it
# running, so the process is reported without being required.
for ((attempt = 1; attempt <= 60; attempt++)); do
  [[ -d "$HOME/.var/app/info.cemu.Cemu/config/Cemu" ]] && break
  sleep 1
done
sleep 10

echo "--- processus"
for process in /proc/[0-9]*; do
  name="$(cat "$process/comm" 2>/dev/null || true)"
  [[ "${name,,}" != *cemu* ]] || echo "$name | $(tr '\0' ' ' <"$process/cmdline")"
done
echo "--- dossiers créés"
find "$HOME/.var/app/info.cemu.Cemu" -maxdepth 3 -not -path '*/fontconfig*' | sed "s|$HOME|~|"
echo "--- journal"
tail -n 5 "$WORK/cemu.log"
python3 - <<'PY'
import os
from pathlib import Path
from botw_companion.platforms.linux import cemu_data_dirs

known = [path for path in cemu_data_dirs({}, Path(os.environ["HOME"])) if path.is_dir()]
if not known:
    raise SystemExit("Aucun dossier de Cemu n'est parmi ceux que le Companion consulte.")
print("Dossiers reconnus :", *known, sep="\n  ")
PY
