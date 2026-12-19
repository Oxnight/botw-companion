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

# The first-launch assistant must open a real window with each dialog tool.
for desktop in GNOME KDE; do
  rm -f "$WORK/home/.local/share/botw-companion/"{installation,launcher}.json
  XDG_CURRENT_DESKTOP="$desktop" xvfb-run --auto-servernum bash -c '
    "$0" --port 18783 >"$1/wizard.out" 2>&1 &
    launcher=$!
    found=""
    for ((attempt = 1; attempt <= 60; attempt++)); do
      window="$(xdotool search --name "BOTW Companion" 2>/dev/null | sed -n 1p)"
      if [[ -n "$window" ]]; then
        found="$(cat "/proc/$(xdotool getwindowpid "$window" 2>/dev/null)/comm" 2>/dev/null || true)"
        break
      fi
      kill -0 "$launcher" 2>/dev/null || break
      sleep 1
    done
    echo "assistant affiché par : ${found:-aucune fenêtre}"
    pkill -x zenity || true
    pkill -x kdialog || true
    sleep 3
    # The runtime does not pass a signal on: stop the launcher itself, by its identifier.
    for child in $(pgrep -P "$launcher"); do
      kill -TERM "$child" 2>/dev/null || true
    done
    for ((attempt = 1; attempt <= 20; attempt++)); do
      kill -0 "$launcher" 2>/dev/null || break
      sleep 0.5
    done
    [[ "$found" == "$2" ]]
  ' "$APPLICATION" "$WORK" "$([[ "$desktop" == KDE ]] && echo kdialog || echo zenity)"
done
echo "Assistant validé avec zenity et kdialog."
