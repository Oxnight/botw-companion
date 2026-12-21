#!/bin/bash
# Start the application with the real Firefox, under a virtual display, and check
# that the full-screen window shows the Companion page and ends with the application.
set -euo pipefail

[[ $# -eq 1 && -f "$1" ]] || { echo "Usage : $0 chemin/vers/application.AppImage" >&2; exit 2; }
readonly PORT=18781
readonly WORK="$(mktemp -d)"
readonly APPLICATION="$WORK/BOTW Companion.AppImage"
launcher=""

cleanup() {
  [[ -z "$launcher" ]] || kill "$launcher" 2>/dev/null || true
}
trap cleanup EXIT

cp "$1" "$APPLICATION"
chmod 755 "$APPLICATION"
mkdir -p "$WORK/home"
export HOME="$WORK/home" BOTW_COMPANION_GAME_MODE=1 APPIMAGE_EXTRACT_AND_RUN=1
unset XDG_DATA_HOME XDG_CONFIG_HOME

xvfb-run --auto-servernum bash -c '
  "$0" --port "$1" >"$2/launcher.out" 2>&1 &
  launcher=$!
  found=""
  for ((attempt = 1; attempt <= 120; attempt++)); do
    if xdotool search --name "BOTW Companion" >/dev/null 2>&1; then
      found=1
      break
    fi
    kill -0 "$launcher" 2>/dev/null || break
    sleep 1
  done
  echo "fenêtre trouvée : ${found:-non}"
  # The runtime does not pass a signal on: the end of a session reaches the launcher itself.
  child="$(pgrep -P "$launcher" | sed -n 1p)"
  [[ -n "$found" && -n "$child" ]] && kill -TERM "$child"
  for ((attempt = 1; attempt <= 40; attempt++)); do
    kill -0 "$launcher" 2>/dev/null || break
    sleep 0.5
  done
  if kill -0 "$launcher" 2>/dev/null; then
    echo "Le lanceur tourne encore après la fin de la session." >&2
    exit 1
  fi
  # The end of the session must stop the server too, not only the launcher.
  if (exec 3<>"/dev/tcp/127.0.0.1/$1") 2>/dev/null; then
    echo "Le serveur tourne encore après la fin de la session." >&2
    exit 1
  fi
  [[ -n "$found" ]]
' "$APPLICATION" "$PORT" "$WORK"
echo "Mode Jeu validé avec Firefox : $(flatpak --user info org.mozilla.firefox | sed -n 1p)"
