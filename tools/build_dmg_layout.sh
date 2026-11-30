#!/bin/bash
# Record the disk image window layout with Finder and keep it in macos/dmg.
# Run it only when the layout or the background changes, in a logged-in macOS
# session. Finder asks once for permission to be automated. Native builds copy
# the recorded file and never script Finder.
set -euo pipefail

if [[ "$(uname -s)" != "Darwin" ]]; then
  echo "The disk image layout can only be recorded on macOS." >&2
  exit 1
fi

readonly PROJECT_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
readonly BACKGROUND="$PROJECT_ROOT/macos/dmg/background.tiff"
readonly LAYOUT="$PROJECT_ROOT/macos/dmg/DS_Store"
readonly VOLUME_NAME="BOTW Companion"
readonly VOLUME="/Volumes/$VOLUME_NAME"

[[ -f "$BACKGROUND" ]] || { echo "Missing background: $BACKGROUND" >&2; exit 1; }
[[ ! -e "$VOLUME" ]] || { echo "Eject the mounted \"$VOLUME_NAME\" volume first." >&2; exit 1; }

# Finder records the disk image location inside the layout. Use a neutral
# directory so that no account name reaches the committed file.
readonly WORK="$(mktemp -d /private/tmp/botw-dmg-layout.XXXXXX)"
attached=0
cleanup() {
  [[ $attached -eq 0 ]] || /usr/bin/hdiutil detach "$VOLUME" -quiet || true
  rm -rf "$WORK"
}
trap cleanup EXIT

mkdir -p "$WORK/root/$VOLUME_NAME.app/Contents" "$WORK/root/.background"
ln -s /Applications "$WORK/root/Applications"
cp "$BACKGROUND" "$WORK/root/.background/background.tiff"
/usr/bin/hdiutil create -volname "$VOLUME_NAME" -srcfolder "$WORK/root" \
  -fs HFS+ -format UDRW "$WORK/layout.dmg" >/dev/null
/usr/bin/hdiutil attach "$WORK/layout.dmg" -readwrite -noautoopen >/dev/null
attached=1

# Window content is 660 x 420; the bounds also include the title bar. Icon
# centres match the artwork drawn by tools/build_installer_art.cjs.
/usr/bin/osascript <<'APPLESCRIPT'
tell application "Finder"
  tell disk "BOTW Companion"
    open
    set current view of container window to icon view
    set toolbar visible of container window to false
    set statusbar visible of container window to false
    set bounds of container window to {200, 120, 860, 572}
    set viewOptions to icon view options of container window
    set arrangement of viewOptions to not arranged
    set icon size of viewOptions to 112
    set text size of viewOptions to 12
    set background picture of viewOptions to file ".background:background.tiff"
    set position of item "BOTW Companion.app" of container window to {170, 200}
    set position of item "Applications" of container window to {490, 200}
    delay 2
  end tell
  -- Finder keeps the view options only when it ejects the open window itself:
  -- closing the window first discards them (observed on macOS 27).
  eject disk "BOTW Companion"
end tell
APPLESCRIPT

sleep 4
[[ ! -e "$VOLUME" ]] || { echo "Finder did not eject the volume." >&2; exit 1; }
attached=0
/usr/bin/hdiutil attach "$WORK/layout.dmg" -readonly -nobrowse -noautoopen >/dev/null
attached=1
[[ -s "$VOLUME/.DS_Store" ]] || { echo "Finder did not record the layout." >&2; exit 1; }
cp "$VOLUME/.DS_Store" "$WORK/DS_Store.finder"
# Drop the bookmark that identifies this Mac and clear unused space.
python3 "$PROJECT_ROOT/tools/sanitize_dmg_layout.py" "$WORK/DS_Store.finder" "$WORK/DS_Store"

python3 - "$WORK/DS_Store" "$(id -un)" <<'PY'
from pathlib import Path
import plistlib
import struct
import sys

data, account = Path(sys.argv[1]).read_bytes(), sys.argv[2]
# Window bounds, icon view options (background) and icon positions.
missing = [record for record in (b"bwsp", b"icvp", b"Iloc") if record not in data]
if missing:
    raise SystemExit("The recorded layout is incomplete: " + b", ".join(missing).decode())
start = data.index(b"icvpblob") + 8
size = struct.unpack(">I", data[start:start + 4])[0]
view = plistlib.loads(data[start + 4:start + 4 + size])
if view.get("backgroundType") != 2 or view.get("iconSize") != 112 or view.get("arrangeBy") != "none":
    raise SystemExit("Finder did not record the background and icon settings.")
for needle in ("/Users/", account):
    for encoding in ("utf-8", "utf-16-be"):
        if needle.encode(encoding) in data:
            raise SystemExit("The recorded layout contains a personal path and was discarded.")
PY
cp "$WORK/DS_Store" "$LAYOUT"
echo "Layout recorded: $LAYOUT"
