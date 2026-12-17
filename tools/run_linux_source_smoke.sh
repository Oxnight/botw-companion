#!/usr/bin/env bash
# Run from source inside a distribution container, as a player's system would:
# the distribution's own Python, Linux discovery tests and a real local server.
set -euo pipefail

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
  retry apt-get install -qq -y python3 python3-venv >/dev/null
elif command -v dnf >/dev/null; then
  retry dnf install -q -y python3 python3-pip
elif command -v pacman >/dev/null; then
  retry pacman -Syu --noconfirm --quiet python >/dev/null
elif command -v zypper >/dev/null; then
  retry zypper --non-interactive --quiet install python3 python3-pip >/dev/null
else
  echo "Gestionnaire de paquets non reconnu" >&2
  exit 1
fi

readonly PROJECT_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$PROJECT_ROOT"
export PYTHONDONTWRITEBYTECODE=1
export BOTW_COMPANION_DATA_DIR
BOTW_COMPANION_DATA_DIR="$(mktemp -d)"
venv="$(mktemp -d)/venv"
python3 -m venv "$venv"
"$venv/bin/python" --version
"$venv/bin/python" -m pip install --disable-pip-version-check --quiet -r requirements-runtime.txt
"$venv/bin/python" -m unittest tests.test_linux_platform tests.test_platforms tests.test_save

"$venv/bin/python" -m botw_companion interface --port 18765 --sans-navigateur &
server=$!
trap 'kill "$server" 2>/dev/null || true' EXIT
"$venv/bin/python" - <<'PY'
import json
import time
from urllib.request import ProxyHandler, build_opener

opener = build_opener(ProxyHandler({}))


def get(path):
    with opener.open("http://127.0.0.1:18765" + path, timeout=5) as response:
        return response.read()


for attempt in range(120):
    try:
        identity = json.loads(get("/api/version"))
        break
    except OSError:
        time.sleep(0.25)
else:
    raise SystemExit("Le serveur n'a pas répondu")
assert identity["platform"]["id"] == "linux", identity["platform"]
for language in ("fr", "en", "ru"):
    assert f'<html lang="{language}"'.encode() in get(f"/?lang={language}")
print("Serveur Linux joignable :", identity["version"])
PY
