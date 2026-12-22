#!/bin/bash
# Start the packaged application as a player would, on a system that provides
# no Python, curl or desktop: menu entry, server, second launch and shutdown.
set -euo pipefail

[[ $# -ge 1 && $# -le 2 && -f "$1" ]] || { echo "Usage : $0 application.AppImage [ancienne.AppImage]" >&2; exit 2; }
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

# First-launch assistant where the window cannot open (no display server answers), with a
# fake dialog tool that answers like a player: English, installation with a desktop
# shortcut, then uninstallation. tools/test_linux_wizard.sh checks the window itself.
readonly WIZARD="$WORK/wizard"
mkdir -p "$WIZARD/home/Desktop" "$WIZARD/bin"
cat >"$WIZARD/bin/zenity" <<'ZENITY'
#!/bin/sh
case "$*" in
  *--list*"Langue"*) echo en ;;
  *--list*) echo desktop ;;
esac
exit 0
ZENITY
chmod 755 "$WIZARD/bin/zenity"
wizard() {
  HOME="$WIZARD/home" PATH="$WIZARD/bin:$PATH" DISPLAY=:4747 XDG_CURRENT_DESKTOP=GNOME "$@"
}
readonly INSTALLED="$WIZARD/home/Applications/BOTW_Companion.AppImage"
: >"$OPENED"
wizard "$APPLICATION" --port "$PORT" &
launcher=$!
for ((attempt = 1; attempt <= 120; attempt++)); do
  [[ -s "$OPENED" ]] && break
  sleep 0.25
done
[[ -s "$OPENED" ]] || fail "L'application n'a pas démarré après l'assistant."
grep -F "boîtes de dialogue zenity" "$WIZARD/home/.local/share/botw-companion/launcher.log" >/dev/null ||
  fail "Les boîtes de dialogue de secours n'ont pas été utilisées."
[[ -x "$INSTALLED" ]] || fail "L'application n'a pas été installée."
grep -F "$INSTALLED" "$WIZARD/home/.local/share/applications/fr.oxnight.botw-companion.desktop" >/dev/null ||
  fail "Le menu ne désigne pas la copie installée."
[[ -x "$WIZARD/home/Desktop/fr.oxnight.botw-companion.desktop" ]] || fail "Raccourci du bureau absent."
grep -F '"en"' "$WIZARD/home/.local/share/botw-companion/presentation.json" >/dev/null ||
  fail "La langue choisie n'a pas été retenue."
token="$(sed -n '1s/.*#session=//p' "$OPENED")"
request POST /api/shutdown "X-BOTW-Session-Token: $token" >/dev/null
for ((attempt = 1; attempt <= 80; attempt++)); do
  kill -0 "$launcher" 2>/dev/null || break
  sleep 0.25
done
launcher=""
# The menu entry starts the installed copy, which therefore removes its own file.
wizard "$INSTALLED" --desinstaller || fail "La désinstallation a échoué."
[[ ! -e "$INSTALLED" && ! -e "$WIZARD/home/Desktop/fr.oxnight.botw-companion.desktop" &&
  ! -e "$WIZARD/home/.local/share/applications/fr.oxnight.botw-companion.desktop" ]] ||
  fail "La désinstallation a laissé des fichiers."
[[ -f "$WIZARD/home/.local/share/botw-companion/presentation.json" ]] || fail "Données perdues."
echo "Assistant d'installation validé."

# Stopping with the emulator: once Cemu has been seen and then closed, the application
# ends. A copy of bash named Cemu stands for it, as the process name is what counts; it
# waits on a pipe, so it starts no other process.
mkdir -p "$WORK/emulator"
cp "$(command -v bash)" "$WORK/emulator/Cemu"
mkfifo "$WORK/emulator/wait"
"$WORK/emulator/Cemu" -c 'exec 3<>"$0"; read -r -t 600 <&3' "$WORK/emulator/wait" &
emulator=$!
: >"$OPENED"
"$APPLICATION" --port "$PORT" &
launcher=$!
for ((attempt = 1; attempt <= 120; attempt++)); do
  [[ -s "$OPENED" ]] && break
  sleep 0.25
done
[[ -s "$OPENED" ]] || fail "Le lanceur n'a pas démarré avec l'émulateur."
grep -F '"Cemu"' <<<"$(request GET /api/version)" >/dev/null || fail "L'émulateur n'est pas détecté."
kill "$emulator"
for ((attempt = 1; attempt <= 480; attempt++)); do
  kill -0 "$launcher" 2>/dev/null || break
  sleep 0.25
done
! kill -0 "$launcher" 2>/dev/null || fail "L'application ne s'est pas arrêtée avec l'émulateur."
launcher=""
echo "Arrêt avec l'émulateur validé."

# Game Mode: a full-screen browser replaces the desktop one, and closing it ends the
# application. A fake Flatpak stands for the browser of SteamOS.
readonly KIOSK="$WORK/kiosk"
printf '#!/bin/sh\ncase "$1" in\n  info) exit 0 ;;\n  run) printf "%%s\\n" "$*" >>"%s"; sleep 4; exit 0 ;;\nesac\n' "$KIOSK" >"$WORK/bin/flatpak"
chmod 755 "$WORK/bin/flatpak"
BOTW_COMPANION_GAME_MODE=1 "$APPLICATION" --port "$PORT" &
launcher=$!
for ((attempt = 1; attempt <= 120; attempt++)); do
  [[ -s "$KIOSK" ]] && ! kill -0 "$launcher" 2>/dev/null && break
  sleep 0.25
done
! kill -0 "$launcher" 2>/dev/null || fail "Le mode Jeu n'a pas pris fin avec la fenêtre."
launcher=""
grep -E "run org.mozilla.firefox --kiosk --new-instance --profile [^ ]*botw-companion-kiosk http://127.0.0.1:$PORT/#session=" "$KIOSK" >/dev/null ||
  fail "Commande plein écran inattendue : $(cat "$KIOSK")"
for ((attempt = 1; attempt <= 40; attempt++)); do
  request GET /api/version >/dev/null 2>&1 || break
  sleep 0.25
done
! request GET /api/version >/dev/null 2>&1 || fail "Le serveur tourne encore après la fermeture de la fenêtre."

: >"$KIOSK"
printf '{' >"$DATA/botw-companion/launcher.json"
! BOTW_COMPANION_GAME_MODE=1 "$APPLICATION" --port "$PORT" || fail "Une configuration invalide doit être signalée."
grep -F "data:text/html" "$KIOSK" >/dev/null || fail "L'erreur n'est pas affichée dans le navigateur."
rm -f "$DATA/botw-companion/launcher.json"
echo "Mode Jeu validé avec un navigateur simulé."

# Assisted update through the relay: upgrade from the older AppImage given as second
# argument, replacement, failed restart and interruption.
if [[ -n "${BOTW_PROJECT_ROOT:-}" ]]; then
  readonly UPDATES="$DATA/botw-companion/updates"
  readonly PACKAGE_VERSION="$(sed -n 1p "$BOTW_PROJECT_ROOT/botw_companion/VERSION")"
  readonly NAME="BOTW_Companion_${PACKAGE_VERSION}_Linux_x86_64.AppImage"
  readonly STATE="$UPDATES/installation-linux.json"

  RELAY="$BOTW_PROJECT_ROOT/botw_companion/linux_update_relay.sh"

  # The arguments are those of the first Linux installer: a later relay test must keep them.
  relay() {
    mkdir -p "$UPDATES"
    cp "$1" "$UPDATES/$NAME"
    local digest size
    digest="$(sha256sum "$UPDATES/$NAME" | cut -d ' ' -f 1)"
    size="$(stat -c '%s' "$UPDATES/$NAME")"
    printf '{"ready": true, "version": "%s", "filename": "%s", "size": %s, "digest": "sha256:%s"}\n' \
      "$PACKAGE_VERSION" "$NAME" "$size" "$digest" >"$UPDATES/$NAME.metadata.json"
    bash "$RELAY" ${TEST_MODE:+"$TEST_MODE"} \
      --root "$UPDATES" --package "$UPDATES/$NAME" --metadata "$UPDATES/$NAME.metadata.json" \
      --version "$PACKAGE_VERSION" --runtime-version "$PACKAGE_VERSION" --current-version "$PACKAGE_VERSION" --digest "$digest" --size "$size" \
      --parent-pid 0 --application "$APPLICATION" --port "$PORT" --log "$UPDATES/installation.log" \
      --release-url "https://github.com/Oxnight/botw-companion/releases/tag/v$PACKAGE_VERSION" "${@:2}"
  }

  stop_server() {
    local identity token
    identity="$(request GET /api/version || true)"
    token="$(sed -n 's/.*"session_token": *"\([A-Za-z0-9_-]*\)".*/\1/p' <<<"$identity" | sed -n 1p)"
    request POST /api/shutdown "X-BOTW-Session-Token: $token" >/dev/null
    sleep 2
  }

  expect_state() {
    grep -F "\"status\": \"$1\"" "$STATE" >/dev/null &&
      grep -F "\"rollback_performed\": $2" "$STATE" >/dev/null ||
      { cat "$UPDATES/installation.log" >&2; fail "État inattendu après $3."; }
  }

  printf 'player data\n' >"$DATA/botw-companion/player-marker"
  TEST_MODE=--test-mode
  if [[ $# -eq 2 ]]; then
    # The restart a player gets: the new version comes back by itself and asks
    # nothing, although the assistant never ran. A dialog would be recorded.
    readonly ASKED="$WORK/asked"
    mkdir -p "$WORK/upgrade-bin"
    printf '#!/bin/sh\necho "$*" >>"%s"\nexit 1\n' "$ASKED" >"$WORK/upgrade-bin/zenity"
    chmod 755 "$WORK/upgrade-bin/zenity"
    cp "$2" "$APPLICATION"
    chmod 755 "$APPLICATION"
    previous="$("$APPLICATION" --package-self-test | cut -d ' ' -f 3)"
    [[ "$previous" != "$PACKAGE_VERSION" ]] || fail "L'ancienne application n'est pas plus ancienne."
    rm -f "$DATA/botw-companion/installation.json"
    # A real update is run by the relay of the installed, older application.
    mkdir -p "$WORK/previous"
    (cd "$WORK/previous" && "$APPLICATION" --appimage-extract >/dev/null)
    RELAY="$WORK/previous/squashfs-root/usr/lib/botw-companion/_internal/botw_companion/linux_update_relay.sh"
    [[ -f "$RELAY" ]] || fail "Le relais de l'ancienne application est introuvable."
    TEST_MODE="" PATH="$WORK/upgrade-bin:$PATH" DISPLAY=:4747 relay "$1" --current-version "$previous" ||
      { cat "$UPDATES/installation.log" >&2; fail "La mise à jour depuis $previous a échoué."; }
    expect_state succeeded false "la mise à jour depuis $previous"
    [[ "$(sha256sum <"$APPLICATION")" == "$(sha256sum <"$1")" ]] || fail "L'ancienne application est restée."
    grep -F "\"version\": \"$PACKAGE_VERSION\"" <<<"$(request GET /api/version)" >/dev/null ||
      fail "La nouvelle version ne répond pas."
    [[ ! -e "$ASKED" ]] || fail "La mise à jour a posé une question : $(cat "$ASKED")"
    stop_server
    echo "Mise à jour depuis la version $previous validée."
    TEST_MODE=--test-mode
    RELAY="$BOTW_PROJECT_ROOT/botw_companion/linux_update_relay.sh"
  fi
  relay "$1" || { cat "$UPDATES/installation.log" >&2; fail "La mise à jour a échoué."; }
  expect_state succeeded false "la mise à jour"
  [[ ! -e "$UPDATES/$NAME" ]] || fail "Le paquet installé n'a pas été nettoyé."
  stop_server

  # Game Mode: the update is verified, then Steam restarts the application.
  relay "$1" --verify-only || { cat "$UPDATES/installation.log" >&2; fail "La vérification seule a échoué."; }
  expect_state succeeded false "la vérification seule"
  grep -F "bibliothèque Steam" "$STATE" >/dev/null || fail "Le message du mode Jeu est absent."
  sleep 2
  ! request GET /api/version >/dev/null 2>&1 || fail "Le serveur de vérification tourne encore."

  ! BOTW_UPDATE_FORCE_RESTART_FAILURE=1 relay "$1" || fail "Un redémarrage raté doit être signalé."
  expect_state failed true "le redémarrage raté"
  ! compgen -G "$APPLICATION.backup-*" >/dev/null || fail "Sauvegarde non restaurée."
  stop_server

  printf 'invalid application' >"$WORK/invalid"
  before="$(sha256sum "$APPLICATION")"
  ! relay "$WORK/invalid" || fail "Un paquet invalide ne doit jamais être installé."
  expect_state failed false "le paquet invalide"
  [[ "$(sha256sum "$APPLICATION")" == "$before" ]] || fail "L'application a été modifiée."
  sleep 3
  stop_server

  ! BOTW_UPDATE_KILL_AFTER_SWAP=1 relay "$1" || fail "Le relais devait être interrompu."
  "$APPLICATION" --package-self-test || fail "L'application n'est plus utilisable après l'interruption."
  compgen -G "$APPLICATION.backup-*" >/dev/null ||
    fail "La sauvegarde a disparu après l'interruption."
  [[ "$(cat "$DATA/botw-companion/player-marker")" == "player data" ]] ||
    fail "Les données personnelles ont changé."
  echo "Mise à jour, retour arrière et interruption validés."
fi

"$APPLICATION" --desinstaller
[[ ! -e "$ENTRY" ]] || fail "L'entrée de menu n'a pas été retirée."
[[ -d "$DATA/botw-companion" ]] || fail "Les données personnelles ont disparu."
# A new shell reads os-release: it defines names that this script already uses.
echo "AppImage validée : $(bash -c '. /etc/os-release && echo "$PRETTY_NAME"')"
