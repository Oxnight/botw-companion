#!/bin/bash
# Start the application with an invalid configuration under a virtual display and
# check that a real dialog box shows the error, as a desktop user would see it.
set -euo pipefail

[[ $# -eq 1 && -f "$1" ]] || { echo "Usage : $0 chemin/vers/application.AppImage" >&2; exit 2; }
readonly WORK="$(mktemp -d)"
readonly APPLICATION="$WORK/BOTW Companion.AppImage"

cp "$1" "$APPLICATION"
chmod 755 "$APPLICATION"
mkdir -p "$WORK/home/.local/share/botw-companion"
# The assistant already ran: only the error must appear here.
printf '{"mode": "portable"}' >"$WORK/home/.local/share/botw-companion/installation.json"
printf '{' >"$WORK/home/.local/share/botw-companion/launcher.json"
export HOME="$WORK/home" APPIMAGE_EXTRACT_AND_RUN=1
unset XDG_DATA_HOME XDG_CONFIG_HOME BOTW_COMPANION_GAME_MODE

xvfb-run --auto-servernum bash -c '
  "$0" --port 18782 >"$1/launcher.out" 2>&1 &
  launcher=$!
  found=""
  for ((attempt = 1; attempt <= 60; attempt++)); do
    if xdotool search --name "BOTW Companion" >/dev/null 2>&1; then
      found=1
      break
    fi
    kill -0 "$launcher" 2>/dev/null || break
    sleep 1
  done
  echo "boîte de dialogue trouvée : ${found:-non}"
  pkill -x zenity || true
  wait "$launcher" && status=0 || status=$?
  [[ -n "$found" && "$status" == "1" ]]
' "$APPLICATION" "$WORK"
echo "Boîte de dialogue d'erreur validée avec zenity."

# Where the setup window cannot open, the assistant asks through these tools: each
# must accept the arguments of the list and open a real window.
readonly PROJECT_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
for tool in zenity kdialog; do
  PYTHONPATH="$PROJECT_ROOT" xvfb-run --auto-servernum bash -c '
    "$1" -c "
import shutil, sys
from botw_companion.linux_installer import choose
choose((sys.argv[1], shutil.which(sys.argv[1])), \"Question\", [(\"menu\", \"Menu\"), (\"portable\", \"Portable\")])
" "$0" &
    question=$!
    found=""
    for ((attempt = 1; attempt <= 60; attempt++)); do
      if xdotool search --name "BOTW Companion" >/dev/null 2>&1; then
        found=1
        break
      fi
      kill -0 "$question" 2>/dev/null || break
      sleep 1
    done
    echo "question affichée par $0 : ${found:-non}"
    pkill -x "$0" || true
    wait "$question" || true
    [[ -n "$found" ]]
  ' "$tool" "${PYTHON:-python3}"
done
echo "Boîtes de dialogue de secours validées avec zenity et kdialog."
