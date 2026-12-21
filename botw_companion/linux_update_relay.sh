#!/bin/bash
# Replace a stopped AppImage, restart it and restore the previous one if the new
# version does not answer. Only bash and the core utilities are required.
set -euo pipefail

TEST_MODE=0
VERIFY_ONLY=0
ROOT=""
PACKAGE=""
METADATA=""
VERSION=""
RUNTIME_VERSION=""
ORIGINAL_RUNTIME_VERSION=""
DIGEST=""
SIZE=""
PARENT_PID=""
APPLICATION=""
PORT=""
LOG=""
RELEASE_URL=""
PARENT_STOPPED=0
COMMITTED=0
SWAPPED=0
LAUNCHED_PID=""

while [[ $# -gt 0 ]]; do
  case "$1" in
    --test-mode) TEST_MODE=1; shift ;;
    --verify-only) VERIFY_ONLY=1; shift ;;
    --root) ROOT="$2"; shift 2 ;;
    --package) PACKAGE="$2"; shift 2 ;;
    --metadata) METADATA="$2"; shift 2 ;;
    --version) VERSION="$2"; shift 2 ;;
    --runtime-version) RUNTIME_VERSION="$2"; shift 2 ;;
    --current-version) ORIGINAL_RUNTIME_VERSION="$2"; shift 2 ;;
    --digest) DIGEST="$2"; shift 2 ;;
    --size) SIZE="$2"; shift 2 ;;
    --parent-pid) PARENT_PID="$2"; shift 2 ;;
    --application) APPLICATION="$2"; shift 2 ;;
    --port) PORT="$2"; shift 2 ;;
    --log) LOG="$2"; shift 2 ;;
    --release-url) RELEASE_URL="$2"; shift 2 ;;
    *) exit 2 ;;
  esac
done

for value in "$ROOT" "$PACKAGE" "$METADATA" "$VERSION" "$RUNTIME_VERSION" "$DIGEST" \
  "$SIZE" "$PARENT_PID" "$APPLICATION" "$PORT" "$LOG" "$RELEASE_URL" "$ORIGINAL_RUNTIME_VERSION"; do
  [[ -n "$value" ]] || exit 2
done
readonly STATE="$ROOT/installation-linux.json"
readonly EXPECTED_NAME="BOTW_Companion_${VERSION}_Linux_x86_64.AppImage"
readonly STAGING="$APPLICATION.new-$$"
readonly BACKUP="$APPLICATION.backup-$$"

[[ "$ROOT" == /* && "$PACKAGE" == "$ROOT"/* && "$METADATA" == "$ROOT"/* ]] || exit 2
[[ "$LOG" == "$ROOT"/* && "$APPLICATION" == /* ]] || exit 2
[[ "$PACKAGE" == */"$EXPECTED_NAME" ]] || exit 2
[[ "$METADATA" == "$PACKAGE.metadata.json" && ! -L "$PACKAGE" && ! -L "$METADATA" ]] || exit 2
[[ "$DIGEST" =~ ^[0-9a-f]{64}$ && "$SIZE" =~ ^[1-9][0-9]*$ ]] || exit 2
[[ "$PARENT_PID" =~ ^[0-9]+$ && "$PORT" =~ ^[0-9]+$ ]] || exit 2
(( PORT >= 1 && PORT <= 65535 )) || exit 2
[[ "$RELEASE_URL" == "https://github.com/Oxnight/botw-companion/releases/tag/v$VERSION" ]] || exit 2

mkdir -p "$(dirname "$LOG")" "$ROOT"
exec >>"$LOG" 2>&1
printf 'Application: %s\nStaging: %s\nBackup: %s\n' "$APPLICATION" "$STAGING" "$BACKUP"

json_string() {
  local value="${1//\\/\\\\}"
  printf '"%s"' "${value//\"/\\\"}"
}

write_state() {
  local status="$1" message="$2" can_retry="$3" rollback="$4"
  local temporary="$STATE.tmp-$$"
  {
    printf '{"schema_version": 1, "relay_pid": %s, "status": %s, "version": %s, ' \
      "$$" "$(json_string "$status")" "$(json_string "$VERSION")"
    printf '"message": %s, "release_url": %s, "can_retry": %s, ' \
      "$(json_string "$message")" "$(json_string "$RELEASE_URL")" "$can_retry"
    printf '"log_available": true, "log_path": %s, "rollback_performed": %s, "updated_at": %s}\n' \
      "$(json_string "$LOG")" "$rollback" "$(date +%s)"
  } >"$temporary"
  chmod 600 "$temporary"
  mv -f "$temporary" "$STATE"
}

# One HTTP exchange with the local server, without curl.
request() {
  local method="$1" path="$2" header="${3:-}"
  (
    exec 3<>"/dev/tcp/127.0.0.1/$PORT" || exit 1
    printf '%s %s HTTP/1.1\r\nHost: 127.0.0.1:%s\r\nConnection: close\r\nContent-Length: 0\r\n' \
      "$method" "$path" "$PORT" >&3
    [[ -z "$header" ]] || printf '%s\r\n' "$header" >&3
    printf '\r\n' >&3
    timeout 10 cat <&3
  ) 2>/dev/null
}

json_value() {
  sed -n "s/.*\"$1\": *\"\{0,1\}\([A-Za-z0-9_.-]*\)\"\{0,1\}.*/\1/p" <<<"$2" | sed -n 1p
}

wait_for_parent() {
  local deadline=$((SECONDS + 45))
  [[ "$PARENT_PID" == "0" ]] && return 0
  while kill -0 "$PARENT_PID" 2>/dev/null; do
    (( SECONDS < deadline )) || return 1
    sleep 0.2
  done
}

wait_for_version() {
  local expected="$1" identity
  local deadline=$((SECONDS + (TEST_MODE == 1 ? 45 : 180)))
  while (( SECONDS < deadline )); do
    identity="$(request GET /api/version || true)"
    if [[ "$identity" == *'"application": "BOTW Companion"'* &&
      "$(json_value version "$identity")" == "$expected" ]]; then
      return 0
    fi
    sleep 0.5
  done
  return 1
}

probe_version() {
  if [[ "$TEST_MODE" == "1" && "${BOTW_UPDATE_FORCE_RESTART_FAILURE:-0}" == "1" ]]; then
    return 1
  fi
  wait_for_version "$RUNTIME_VERSION"
}

launch_application() {
  if [[ "$TEST_MODE" == "1" || "$VERIFY_ONLY" == "1" ]]; then
    "$APPLICATION" --server --port "$PORT" --sans-navigateur >>"$LOG" 2>&1 &
  else
    # An update restarts the application: the setup window must not hold it back.
    BOTW_COMPANION_UPDATE_RESTART=1 nohup "$APPLICATION" --port "$PORT" >>"$LOG" 2>&1 &
  fi
  LAUNCHED_PID=$!
}

stop_new_application() {
  local identity token
  identity="$(request GET /api/version || true)"
  token="$(sed -n 's/.*"session_token": *"\([A-Za-z0-9_-]*\)".*/\1/p' <<<"$identity" | sed -n 1p)"
  if [[ -n "$token" ]]; then
    request POST /api/shutdown "X-BOTW-Session-Token: $token" >/dev/null || true
  fi
  if [[ -n "$LAUNCHED_PID" ]]; then
    local deadline=$((SECONDS + 30))
    while kill -0 "$LAUNCHED_PID" 2>/dev/null; do
      if (( SECONDS >= deadline )); then
        kill -KILL "$LAUNCHED_PID" 2>/dev/null || true
        break
      fi
      sleep 0.2
    done
    LAUNCHED_PID=""
  fi
}

# Reopen the application after a failure, unless Steam has to do it.
reopen_application() {
  [[ "$VERIFY_ONLY" == "1" ]] || launch_application
}

restore_backup() {
  [[ -f "$BACKUP" ]] || return 1
  stop_new_application
  mv -f "$BACKUP" "$APPLICATION" || return 1
  SWAPPED=0
  launch_application
  wait_for_version "$ORIGINAL_RUNTIME_VERSION" || return 1
  [[ "$VERIFY_ONLY" == "0" ]] || stop_new_application
}

cleanup() {
  rm -f "$STAGING"
  local relay_directory
  relay_directory="$(cd "$(dirname "$0")" 2>/dev/null && pwd -P || true)"
  if [[ "$relay_directory" == "$ROOT/relay-linux/"* ]]; then
    rm -rf "$relay_directory" >/dev/null 2>&1 || true
  fi
}

finish_relay() {
  local result=$?
  trap - EXIT HUP INT TERM
  set +e
  if (( result != 0 && PARENT_STOPPED == 1 && COMMITTED == 0 )); then
    local state
    state="$(cat "$STATE" 2>/dev/null)"
    if [[ "$state" != *'"status": "failed"'* ]]; then
      if (( SWAPPED == 1 )); then
        restore_backup
      else
        reopen_application
      fi
      write_state failed "Le relais Linux a été interrompu. L’application actuelle est conservée." true false
    fi
  fi
  cleanup
  exit "$result"
}
trap finish_relay EXIT
trap 'exit 129' HUP
trap 'exit 130' INT
trap 'exit 143' TERM

# Report a failure that happens before the replacement, and reopen the application.
abandon() {
  local message="$1" code="$2"
  write_state failed "$message" true false
  reopen_application || true
  exit "$code"
}

readonly ORIGINAL_RUNTIME_VERSION

write_state installing "Préparation de la mise à jour Linux…" false false
if ! wait_for_parent; then
  write_state failed "BOTW Companion ne s’est pas arrêté dans le délai prévu." true false
  exit 3
fi
PARENT_STOPPED=1

[[ -f "$PACKAGE" && "$(stat -c '%s' "$PACKAGE")" == "$SIZE" ]] ||
  abandon "Le paquet téléchargé a changé ou est incomplet." 5
[[ "$(sha256sum "$PACKAGE" | cut -d ' ' -f 1)" == "$DIGEST" ]] ||
  abandon "L’empreinte du paquet téléchargé ne correspond plus." 6
metadata="$(tr -d ' \n' <"$METADATA")"
[[ "$metadata" == *'"ready":true'* && "$metadata" == *"\"version\":\"$VERSION\""* &&
  "$metadata" == *"\"filename\":\"$EXPECTED_NAME\""* && ("$metadata" == *"\"size\":$SIZE,"* || "$metadata" == *"\"size\":$SIZE}"*) &&
  "$metadata" == *"\"digest\":\"sha256:$DIGEST\""* ]] ||
  abandon "Les métadonnées locales de la mise à jour ne sont plus valides." 7
[[ -f "$APPLICATION" && -w "$(dirname "$APPLICATION")" ]] ||
  abandon "Le dossier de l’application n’est pas modifiable. Déplace l’AppImage dans ton dossier personnel." 8
required_kb=$(( SIZE * 2 / 1024 + 65536 ))
available_kb="$(df -Pk "$(dirname "$APPLICATION")" | tail -n 1 | tr -s ' ' | cut -d ' ' -f 4)"
(( available_kb >= required_kb )) ||
  abandon "Espace disque insuffisant pour installer et sauvegarder l’ancienne version." 9

cp "$PACKAGE" "$STAGING" && chmod 755 "$STAGING" ||
  abandon "La nouvelle application n’a pas pu être copiée." 10
# A noexec disk or a damaged package fails here, before anything is replaced.
"$STAGING" --package-self-test >/dev/null ||
  abandon "La nouvelle application n’a pas passé les contrôles avant installation." 11

write_state restarting "Installation terminée. Vérification du redémarrage…" false false
cp -p "$APPLICATION" "$BACKUP" || abandon "La version actuelle n’a pas pu être sauvegardée." 12
mv -f "$STAGING" "$APPLICATION" || abandon "Le remplacement a échoué. L’application actuelle est conservée." 13
SWAPPED=1

# CI kills the relay after publication; normal runs cannot activate it.
if [[ "$TEST_MODE" == "1" && "${BOTW_UPDATE_KILL_AFTER_SWAP:-0}" == "1" ]]; then
  kill -KILL "$$"
fi

launch_application
if probe_version; then
  COMMITTED=1
  if [[ "$VERIFY_ONLY" == "1" ]]; then
    stop_new_application
    write_state succeeded "BOTW Companion a été mis à jour. Relance-le depuis ta bibliothèque Steam." false false
  else
    write_state succeeded "BOTW Companion a été mis à jour et redémarré." false false
  fi
  # An interrupted earlier update can leave copies next to the application.
  rm -f "$APPLICATION".backup-* "$APPLICATION".new-* "$PACKAGE" "$METADATA" || true
  exit 0
fi

if restore_backup; then
  write_state failed "La nouvelle version n’a pas démarré ; l’ancienne a été restaurée." true true
  exit 16
fi
write_state failed "Le redémarrage et la restauration n’ont pas pu être confirmés. La sauvegarde est conservée ; consulte le journal." true false
exit 17
