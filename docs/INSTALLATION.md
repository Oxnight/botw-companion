# Installing and updating BOTW Companion

Players should use the files published on
[GitHub Releases](https://github.com/Oxnight/botw-companion/releases). Cloning
the repository and installing development tools are not required.

## Compatibility

| Platform | Package | Supported configuration |
| --- | --- | --- |
| Windows | `_Setup.exe` | Windows 10 version 1809 or later, Windows 11, x64 processor |
| macOS | `_macOS_arm64.dmg` | macOS 14 or later, Apple Silicon only |

The packages include Python, offline data and maps, JoyConDSU, SDL3, licenses,
icons, and the launcher. Python, Git, Node.js, CMake, Homebrew, Xcode, Visual
Studio, and PyCharm are not required.

## Windows

1. Download the file ending in `_Setup.exe`.
2. Run the installer. Keep the desktop-shortcut option enabled if desired.
3. Open **BOTW Companion** from the desktop or Start menu.

The installer offers English, French, and Russian. On first launch the Companion
starts in that language. A language chosen in the application is kept and takes
priority.

The per-user installation requires no administrator privileges and is stored
in:

```text
%LOCALAPPDATA%\Programs\BOTW Companion
```

The Windows package is not signed with a commercial certificate. If SmartScreen
shows a warning, confirm that the file came from
`github.com/Oxnight/botw-companion/releases` before using the additional
information option to run it.

## macOS Apple Silicon

1. Download the file ending in `_macOS_arm64.dmg`.
2. Open the DMG.
3. Drag **BOTW Companion** onto the **Applications** shortcut in the window.
4. Open BOTW Companion from Applications.

The macOS package uses an ad hoc signature and is not notarized. If macOS blocks
it, attempt to open it once, confirm that the DMG came from the official
Releases page, then use **System Settings > Privacy & Security > Open Anyway**.

## First launch

The launcher opens the local interface in the default browser. The initial
guide explains the detected save and optional motion controls. Use **Help** to
open the complete help center or restart the guided tour.

If no save is found, see
[No save was detected](TROUBLESHOOTING.md#no-save-was-detected).

## Linux x86_64

Linux packages are not published yet. Allow an AppImage built by the project to
be executed, then open it. On first launch it asks for the language, then
whether to install: it copies itself to `~/Applications`, adds its entry to the
application menu and, when chosen, a desktop shortcut. It can also run without
installing anything. **Uninstall** in the menu entry stops the application,
removes the installed files and its own browser profiles, and keeps your data.
If you allowed controllers, the rule stays in
`/etc/udev/rules.d/70-botw-companion-controllers.rules` until you delete it. Without a dialog tool (`zenity` or `kdialog`), it only adds
its menu entry. Without FUSE, start it with `--appimage-extract-and-run`.

### Steam Deck

The Game Mode behaviour below follows community reports and tests with a
simulated browser; it has not been tried on a real Steam Deck.

1. In Desktop Mode, install Firefox from Discover if it is not there. Game Mode
   shows the page in a browser, and without one it cannot even display an error.
2. Open the AppImage once and choose to install it.
3. Right-click **BOTW Companion** in the application menu and choose
   **Add to Steam**.
4. In Game Mode, start it from the Library. The page opens full screen in its own
   browser profile; closing that window ends the application.
5. In the shortcut's controller settings, choose *Gamepad with Mouse Trackpad*
   (or use the touch screen) to point at the page.

To use another browser, add `"browser_command": ["flatpak", "run", "org.example.Browser",
"--kiosk", "{url}"]` to `launcher.json` in the data folder. When the Game Mode
detection is wrong, set `BOTW_COMPANION_GAME_MODE` to `1` or `0` in the shortcut's
launch options. Startup errors appear as a page in the same browser; the log is
`launcher.log` in the data folder.

An assisted update installs and checks the new version, then asks you to start it
again from the Library. Reading the built-in motion sensors of the Steam Deck has
not been verified; motion controls use Joy-Con and other controllers as on the
other systems. Valve's own rules usually allow access to those controllers
already; if **Allow controllers** asks for a password you have not set, run
`passwd` in a terminal of Desktop Mode first.

## Updating

BOTW Companion briefly checks GitHub Releases at startup. When a newer
compatible version is available, a banner offers the correct package. Select
**Download the update** to start a managed download, or use **Updates** to
repeat the version check manually.

When offline, the check times out quickly and silently. Save analysis, maps,
guides, tracking, and motion controls remain available. A download never starts
without a user action.

The banner reports downloaded bytes, total size, progress, and transfer speed.
**Cancel** keeps the valid partial file; **Try again** resumes it when GitHub still serves
the same asset. BOTW Companion restarts from zero if the remote validator has
changed. It rejects an incomplete package or one whose size or SHA-256 digest
does not match the GitHub Release metadata. This internal verification does not
create or publish a checksum text file.

Verified packages are stored under the `updates` subdirectory of the user data
directory.

On an installed Windows copy, the primary action becomes **Install and
restart** after verification. A confirmation is required. BOTW Companion
then starts an external updater relay, stops JoyConDSU and the local server,
and opens the normal visible Setup assistant. Setup is instructed not to force
applications closed and never to restart Windows. The Companion is relaunched
after Setup completes; the downloaded installer is removed only after the new
version answers its local health check.

If Setup is cancelled or fails, the verified installer and diagnostic log are
kept so the operation can be retried. A portable or source checkout does not
offer assisted installation.

On an installed Apple Silicon copy, the primary action also becomes **Install
and restart**. A detached relay mounts the verified DMG read-only, checks the
bundle identifier, version, ad hoc signature, arm64 binaries, and linked paths,
then prepares the new bundle beside the existing one. The old application is
kept as a temporary backup until the new local server answers its health check.
If that check fails, the relay restores and reopens the previous bundle.

macOS may request administrator authorization when the destination folder is
not writable. The updater does not disable Gatekeeper or remove quarantine
metadata. The package is not notarized, so the first launch of a new build
may still require **System Settings > Privacy & Security > Open Anyway**. The
relay waits for that decision before treating startup as failed.

Older installed versions without assisted macOS installation require a manual
drag-and-replace from the DMG.

There is no need to uninstall first. The package can also be downloaded
manually from Releases.

Manual tracking, routes, preferences, and backups remain in a separate user
directory:

```text
Windows: %LOCALAPPDATA%\BOTW Companion
macOS:   ~/Library/Application Support/BOTW Companion
```

These labels are shown in the English interface. Before publication, the workflow tests clean installation and assisted upgrade
paths on Windows and macOS, including a verified restart and preservation of
the reference Application Support data.

## Uninstalling

- Windows: use **Installed apps > BOTW Companion > Uninstall**.
- macOS: move **BOTW Companion.app** from Applications to the Trash.

Personal data is intentionally preserved. Export it first if needed, then
delete the user directory above to remove it.
