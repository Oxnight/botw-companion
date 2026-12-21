#!/usr/bin/env bash
# Go through the setup window of the AppImage with the keyboard, on a virtual display
# inside a distribution container, and keep a screenshot of every page.
set -euo pipefail

[[ $# -eq 2 && -f "$1" && -d "$2" ]] || { echo "Usage : $0 application.AppImage dossier_des_captures" >&2; exit 2; }
readonly SCREENSHOTS="$2"

# Distribution mirrors time out now and then, sometimes for a few minutes.
retry() {
  local attempt
  for attempt in 1 2 3 4; do
    "$@" && return 0
    sleep $((attempt * 30))
  done
  "$@"
}

if command -v apt-get >/dev/null; then
  export DEBIAN_FRONTEND=noninteractive
  retry apt-get update -qq
  retry apt-get install -qq -y xvfb xdotool imagemagick fonts-dejavu libx11-6 libfontconfig1 >/dev/null
elif command -v dnf >/dev/null; then
  retry dnf install -q -y xorg-x11-server-Xvfb xdotool ImageMagick dejavu-sans-fonts dejavu-serif-fonts \
    libX11 fontconfig
elif command -v pacman >/dev/null; then
  retry pacman -Syu --noconfirm --quiet xorg-server-xvfb xdotool imagemagick ttf-dejavu libx11 fontconfig >/dev/null
elif command -v zypper >/dev/null; then
  retry zypper --non-interactive --quiet install xorg-x11-server-Xvfb xdotool ImageMagick dejavu-fonts \
    libX11-6 fontconfig >/dev/null
else
  echo "Gestionnaire de paquets non reconnu" >&2
  exit 1
fi

readonly WORK="$(mktemp -d)"
readonly APPLICATION="$WORK/BOTW Companion.AppImage"
cp "$1" "$APPLICATION"
chmod 755 "$APPLICATION"
export APPIMAGE_EXTRACT_AND_RUN=1 DISPLAY=:99
unset XDG_DATA_HOME XDG_CONFIG_HOME WAYLAND_DISPLAY BOTW_COMPANION_GAME_MODE

Xvfb "$DISPLAY" -screen 0 1280x800x24 -nolisten tcp >/dev/null 2>&1 &
display=$!
launcher=""
trap 'kill "$display" ${launcher:+"$launcher"} 2>/dev/null || true' EXIT
sleep 2

fail() {
  echo "$1" >&2
  cat "$HOME/.local/share/botw-companion/launcher.log" >&2 || true
  exit 1
}

# Wait for a page, keep a picture of it, then press the given keys.
page() {
  local name="$1" picture="$2"
  shift 2
  for ((attempt = 1; attempt <= 120; attempt++)); do
    grep -F "Assistant : page $name" "$HOME/.local/share/botw-companion/launcher.log" >/dev/null 2>&1 && break
    sleep 0.5
  done
  ((attempt <= 120)) || fail "La page « $name » n'est pas apparue."
  sleep 1
  import -window root -crop "$(window_geometry)" "$SCREENSHOTS/$picture.png"
  local key
  for key in "$@"; do
    xdotool key "$key"
    sleep 0.3
  done
}

window_geometry() {
  local window X Y WIDTH HEIGHT
  window="$(xdotool search --onlyvisible --name "BOTW Companion|Langue" 2>/dev/null | tail -n 1)"
  [[ -n "$window" ]] || fail "Aucune fenêtre visible."
  eval "$(xdotool getwindowgeometry --shell "$window")"
  echo "${WIDTH}x${HEIGHT}+${X}+${Y}"
}

ended() {
  for ((attempt = 1; attempt <= 120; attempt++)); do
    kill -0 "$launcher" 2>/dev/null || break
    sleep 0.5
  done
  kill -0 "$launcher" 2>/dev/null && fail "Le lanceur tourne encore."
  wait "$launcher" || fail "Le lanceur a échoué."
  launcher=""
}

# Each language installs without opening the application, then uninstalls.
for language in fr en ru; do
  export HOME="$WORK/$language"
  mkdir -p "$HOME/Desktop"
  "$APPLICATION" --port 18790 >"$WORK/$language.out" 2>&1 &
  launcher=$!
  case "$language" in
    fr) page langue "$language-1-langue" space Return ;;
    en) page langue "$language-1-langue" Tab space Return ;;
    ru) page langue "$language-1-langue" Tab Tab space Return ;;
  esac
  page bienvenue "$language-2-bienvenue" Return
  page licence "$language-3-licence" space Return
  page dossier "$language-4-dossier" Return
  page options "$language-5-options" Return
  page pret "$language-6-pret" Return
  page fin "$language-7-fin" space Return
  ended
  grep -F "fenêtre de l'application" "$HOME/.local/share/botw-companion/launcher.log" >/dev/null ||
    fail "La fenêtre de l'application n'a pas été utilisée."
  grep -F "\"$language\"" "$HOME/.local/share/botw-companion/presentation.json" >/dev/null ||
    fail "La langue « $language » n'a pas été retenue."
  [[ -x "$HOME/Applications/BOTW_Companion.AppImage" &&
    -x "$HOME/Desktop/fr.oxnight.botw-companion.desktop" ]] || fail "Installation incomplète."

  # The answer of the confirmation starts on "No": move to "Yes" first.
  : >"$HOME/.local/share/botw-companion/launcher.log"
  # The menu entry starts the installed copy, which therefore removes its own file.
  "$HOME/Applications/BOTW_Companion.AppImage" --desinstaller >>"$WORK/$language.out" 2>&1 &
  launcher=$!
  page question "$language-8-desinstaller" Tab space
  page information "$language-9-desinstalle" Return
  ended
  [[ ! -e "$HOME/Applications/BOTW_Companion.AppImage" &&
    ! -e "$HOME/Desktop/fr.oxnight.botw-companion.desktop" ]] || fail "Désinstallation incomplète."
  echo "Assistant validé en « $language »."
done

# A newer download replaces the installed version after consent, then takes over.
request() {
  local method="$1" path="$2" header="${3:-}"
  exec 3<>/dev/tcp/127.0.0.1/18790 || return 1
  printf '%s %s HTTP/1.1\r\nHost: 127.0.0.1:18790\r\nConnection: close\r\nContent-Length: 0\r\n' "$method" "$path" >&3
  [[ -z "$header" ]] || printf '%s\r\n' "$header" >&3
  printf '\r\n' >&3
  cat <&3
  exec 3<&-
}
export HOME="$WORK/replace"
readonly DATA="$HOME/.local/share/botw-companion" OLD="$HOME/Applications/BOTW_Companion.AppImage"
mkdir -p "$DATA" "$HOME/Applications"
printf 'previous version' >"$OLD"
printf '{"mode": "installed", "version": "0.9.0"}' >"$DATA/installation.json"
printf '{"language": "fr"}' >"$DATA/presentation.json"
"$APPLICATION" --port 18790 >"$WORK/replace.out" 2>&1 &
launcher=$!
page question replace-1-question Tab space
identity=""
for ((attempt = 1; attempt <= 240; attempt++)); do
  identity="$(request GET /api/version 2>/dev/null || true)"
  [[ "$identity" == *session_token* ]] && break
  sleep 0.5
done
[[ "$identity" == *session_token* ]] || fail "La nouvelle version installée n'a pas démarré."
grep -F "Assistant : page installation" "$DATA/launcher.log" >/dev/null || fail "La copie n'a pas été montrée."
# sha256sum exists in every image, unlike cmp.
[[ "$(sha256sum <"$OLD")" == "$(sha256sum <"$APPLICATION")" ]] || fail "La version installée n'a pas été remplacée."
token="$(sed -n 's/.*"session_token": *"\([A-Za-z0-9_-]*\)".*/\1/p' <<<"$identity" | sed -n 1p)"
request POST /api/shutdown "X-BOTW-Session-Token: $token" >/dev/null
ended
echo "Remplacement de la version installée validé."

# A high density display draws the window with the artwork at 200 %.
kill "$display"
wait "$display" 2>/dev/null || true
Xvfb "$DISPLAY" -screen 0 2560x1600x24 -dpi 192 -nolisten tcp >/dev/null 2>&1 &
display=$!
sleep 2
export HOME="$WORK/dense"
mkdir -p "$HOME/Desktop"
"$APPLICATION" --port 18790 >"$WORK/dense.out" 2>&1 &
launcher=$!
page langue dense-1-langue Return
page bienvenue dense-2-bienvenue Return
page licence dense-3-licence space Return
page dossier dense-4-dossier Return
page options dense-5-options Return
page pret dense-6-pret Return
page fin dense-7-fin space Return
ended
[[ "$(identify -format '%w' "$SCREENSHOTS/dense-2-bienvenue.png")" == 1192 ]] ||
  fail "La fenêtre n'est pas dessinée à 200 %."
echo "Assistant validé à 200 %."

chmod 644 "$SCREENSHOTS"/*.png
echo "Fenêtre d'installation validée sur $(bash -c '. /etc/os-release && echo "$PRETTY_NAME"')."
