#!/bin/bash
set -u

readonly BINARY="$1"
readonly PARENT_PID="$2"
shift 2
readonly EXTRA_ARGS=("$@")
child_pid=""

cleanup() {
  trap - EXIT INT TERM HUP
  if [[ -n "$child_pid" ]] && kill -0 "$child_pid" 2>/dev/null; then
    kill -TERM "$child_pid" 2>/dev/null || true
    for _attempt in {1..30}; do
      kill -0 "$child_pid" 2>/dev/null || break
      sleep 0.1
    done
    kill -KILL "$child_pid" 2>/dev/null || true
  fi
  [[ -n "$child_pid" ]] && wait "$child_pid" 2>/dev/null || true
}

trap cleanup EXIT INT TERM HUP

if [[ "$(uname -m)" != "x86_64" ]]; then
  echo "BOTW Companion nécessite un ordinateur x86_64." >&2
  exit 1
fi
if [[ ! -x "$BINARY" ]]; then
  echo "Le moteur JoyConDSU intégré est absent ou non exécutable." >&2
  exit 1
fi

if [[ "${EXTRA_ARGS[0]:-}" == "--list-controllers" ]]; then
  exec "$BINARY" ${EXTRA_ARGS[@]+"${EXTRA_ARGS[@]}"}
fi

"$BINARY" ${EXTRA_ARGS[@]+"${EXTRA_ARGS[@]}"} &
child_pid=$!

while kill -0 "$child_pid" 2>/dev/null; do
  if ! kill -0 "$PARENT_PID" 2>/dev/null; then
    exit 0
  fi
  sleep 1
done

wait "$child_pid"
status=$?
child_pid=""
exit $status
