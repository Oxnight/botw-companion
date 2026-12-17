#!/bin/bash
# Start the packaged application as a player would, on a system that provides
# no Python, curl or desktop: menu entry, server, second launch and shutdown.
set -euo pipefail

[[ $# -eq 1 && -f "$1" ]] || { echo "Usage : $0 chemin/vers/application.AppImage" >&2; exit 2; }
readonly PORT=18780
readonly WORK="$(mktemp -d)"
readonly APPLICATION="$WORK/Jeux et outils/BOTW Companion.AppImage"
readonly DATA="$WORK/home/.local/share"
readonly ENTRY="$DATA/applications/fr.oxnight.botw-companion.desktop"
readonly OPENED="$WORK/opened-url"
launcher=""

cleanup() {
  [[ -z "$launcher" ]] || kill "$launcher" 2>/dev/null || true
}
trap cleanup EXIT

fail() {
  echo "$1" >&2
  cat "$DATA/botw-companion/launcher.log" >&2 2>/dev/null || true
  exit 1
}

request() {
  local method="$1" path="$2" header="${3:-}"
  exec 3<>"/dev/tcp/127.0.0.1/$PORT" || return 1
  printf '%s %s HTTP/1.1\r\nHost: 127.0.0.1:%s\r\nConnection: close\r\nContent-Length: 0\r\n' \
    "$method" "$path" "$PORT" >&3
  [[ -z "$header" ]] || printf '%s\r\n' "$header" >&3
  printf '\r\n' >&3
  cat <&3
  exec 3<&-
}

mkdir -p "$(dirname "$APPLICATION")" "$WORK/home" "$WORK/bin"
cp "$1" "$APPLICATION"
chmod 755 "$APPLICATION"
printf '#!/bin/sh\nprintf "%%s\\n" "$1" >>"%s"\n' "$OPENED" >"$WORK/bin/xdg-open"
chmod 755 "$WORK/bin/xdg-open"
export HOME="$WORK/home" PATH="$WORK/bin:$PATH"
unset XDG_DATA_HOME XDG_CONFIG_HOME

"$APPLICATION" --package-self-test
"$APPLICATION" --package-network-self-test
"$APPLICATION" --port "$PORT" &
launcher=$!
for ((attempt = 1; attempt <= 240; attempt++)); do
  [[ ! -s "$OPENED" ]] || break
  kill -0 "$launcher" 2>/dev/null || fail "Le lanceur s'est arrêté pendant le démarrage."
  sleep 0.25
done
[[ -s "$OPENED" ]] || fail "Le navigateur n'a pas été ouvert."
grep -F "http://127.0.0.1:$PORT/#session=" "$OPENED" >/dev/null || fail "Adresse ouverte inattendue."
grep -F "Exec=" "$ENTRY" >/dev/null || fail "Entrée de menu absente."
grep -F "$APPLICATION" "$ENTRY" >/dev/null || fail "L'entrée de menu ne désigne pas l'application."
if [[ -n "${BOTW_EXPECT_MOUNT:-}" ]]; then
  grep -F "/.mount_" /proc/mounts >/dev/null || fail "L'AppImage n'est pas montée par FUSE."
fi

identity="$(request GET /api/version)"
grep -F '"id": "linux"' <<<"$identity" >/dev/null || fail "Le serveur ne s'annonce pas sous Linux."
for language in fr en ru; do
  request GET "/?lang=$language" | grep -a -F "<html lang=\"$language\"" >/dev/null ||
    fail "Page $language absente."
done

"$APPLICATION" --port "$PORT" || fail "La seconde ouverture a échoué."
for ((attempt = 1; attempt <= 40; attempt++)); do
  [[ "$(wc -l <"$OPENED")" -lt 2 ]] || break
  sleep 0.25
done
[[ "$(wc -l <"$OPENED")" -ge 2 ]] || fail "La seconde ouverture n'a pas rouvert le navigateur."
# The first server must still read its files once the second launch has ended.
for resource in /app.js /style.css /map-tiles/z3/7_6.webp; do
  request GET "$resource" | grep -a -F " 200 " >/dev/null || fail "Ressource perdue : $resource"
done

token="$(sed -n '1s/.*#session=//p' "$OPENED")"
# The motion server starts without any controller and then waits for one.
grep -F '"state": "off"' <<<"$(request GET /api/dsu)" >/dev/null || fail "Moteur gyroscope indisponible."
started="$(request POST /api/dsu/start "X-BOTW-Session-Token: $token")"
grep -E '"state": "(waiting_controller|starting)"' <<<"$started" >/dev/null ||
  fail "Le serveur DSU n'a pas démarré : $started"
motion=""
for ((attempt = 1; attempt <= 80; attempt++)); do
  motion="$(request GET /api/dsu)"
  ! grep -F '"state": "waiting_controller"' <<<"$motion" >/dev/null || break
  sleep 0.25
done
grep -F '"state": "waiting_controller"' <<<"$motion" >/dev/null ||
  fail "Le serveur DSU ne répond pas sur le port 26760."
request POST /api/dsu/stop "X-BOTW-Session-Token: $token" >/dev/null
grep -F '"state": "off"' <<<"$(request GET /api/dsu)" >/dev/null || fail "Le serveur DSU ne s'arrête pas."
request POST /api/shutdown "X-BOTW-Session-Token: $token" >/dev/null
for ((attempt = 1; attempt <= 80; attempt++)); do
  kill -0 "$launcher" 2>/dev/null || break
  sleep 0.25
done
! kill -0 "$launcher" 2>/dev/null || fail "Le lanceur tourne encore après l'arrêt."
launcher=""

"$APPLICATION" --retirer-du-menu
[[ ! -e "$ENTRY" ]] || fail "L'entrée de menu n'a pas été retirée."
[[ -d "$DATA/botw-companion" ]] || fail "Les données personnelles ont disparu."
echo "AppImage validée : $(. /etc/os-release && echo "$PRETTY_NAME")"
