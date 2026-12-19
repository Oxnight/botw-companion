from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from botw_companion.linux_app import _server_arguments
from botw_companion.linux_desktop import (
    desktop_entry,
    entry_path,
    icon_path,
    install_menu_entry,
    remove_menu_entry,
)
from botw_companion.linux_launcher import (
    LauncherError,
    external_environment,
    load_config,
    open_default_browser,
    restart_installed,
    kiosk_command,
    serve_until_stopped,
    show_error,
    show_error_page,
    standalone_executable,
)
from botw_companion.platforms.linux import is_game_mode


class LinuxLauncherTests(unittest.TestCase):
    def test_invalid_configuration_is_rejected(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "launcher.json"
            self.assertEqual(load_config(path), {})
            for content in ("{", "[]"):
                path.write_text(content, encoding="utf-8")
                with self.assertRaises(LauncherError):
                    load_config(path)

    def test_system_programs_get_the_original_library_path(self):
        self.assertEqual(
            external_environment({"LD_LIBRARY_PATH": "/bundle", "LD_LIBRARY_PATH_ORIG": "/system"}),
            {"LD_LIBRARY_PATH": "/system"},
        )
        with patch("sys.frozen", True, create=True):
            self.assertEqual(external_environment({"LD_LIBRARY_PATH": "/bundle"}), {})

    def test_browser_opens_through_xdg_open(self):
        calls = []
        self.assertTrue(open_default_browser(
            "http://127.0.0.1:8765", which=lambda _name: "/usr/bin/xdg-open",
            popen=lambda command, **options: calls.append(command),
        ))
        self.assertEqual(calls, [["/usr/bin/xdg-open", "http://127.0.0.1:8765"]])

    def test_errors_use_the_first_available_dialog(self):
        calls = []
        show_error("Message", which=lambda name: "/usr/bin/kdialog" if name == "kdialog" else None,
                   runner=lambda command, **options: calls.append(command))
        self.assertEqual(calls[0][0], "/usr/bin/kdialog")
        self.assertIn("Message", calls[0])

    def test_shared_extraction_directory_is_copied_before_serving(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary).resolve()
            extracted = root / "appimage_extracted_0123"
            executable = extracted / "usr/lib/botw-companion/BOTW Companion"
            executable.parent.mkdir(parents=True)
            executable.write_bytes(b"program")
            environ = {"APPDIR": str(extracted)}
            copy = standalone_executable(executable, environ, root / "data")
            self.assertEqual(copy.read_bytes(), b"program")
            self.assertTrue(copy.is_relative_to(root / "data"))
            mounted = {"APPDIR": str(root / ".mount_BOTW")}
            self.assertEqual(standalone_executable(executable, mounted, root / "data"), executable)

    def test_the_installed_copy_takes_over_with_a_clean_environment(self):
        calls = []
        with patch.dict("os.environ", {"APPIMAGE": "/download", "APPDIR": "/mount"}):
            restart_installed(Path("/home/a/Applications/B.AppImage"), ["--port", "9000"],
                              execute=lambda *values: calls.append(values))
        path, arguments, environment = calls[0]
        self.assertEqual(arguments, [path, "--port", "9000"])
        self.assertNotIn("APPIMAGE", environment)
        self.assertNotIn("APPDIR", environment)

    def test_server_arguments_keep_the_emulator_watcher(self):
        self.assertEqual(
            _server_arguments(["--server", "--port", "9000", "--sans-navigateur",
                               "--arreter-avec-emulateur"]),
            ["interface", "--port", "9000", "--sans-navigateur", "--arreter-avec-emulateur"],
        )


class FakeWindow:
    def __init__(self, running=True):
        self.running = running
        self.terminated = False

    def poll(self):
        return None if self.running else 0

    def terminate(self):
        self.terminated = True
        self.running = False


class LinuxGameModeTests(unittest.TestCase):
    def test_game_mode_needs_a_steam_launch_without_a_desktop(self):
        steam = {"SteamGameId": "123"}
        self.assertTrue(is_game_mode(steam, lambda: {"steam"}))
        self.assertFalse(is_game_mode(steam, lambda: {"plasmashell"}))
        self.assertFalse(is_game_mode({**steam, "XDG_CURRENT_DESKTOP": "GNOME"}, lambda: set()))
        self.assertFalse(is_game_mode({}, lambda: set()))
        self.assertTrue(is_game_mode({"XDG_CURRENT_DESKTOP": "gamescope"}))
        self.assertTrue(is_game_mode({"GAMESCOPE_WAYLAND_DISPLAY": "gamescope-0"}))

    def test_the_setting_has_the_last_word(self):
        self.assertFalse(is_game_mode({"BOTW_COMPANION_GAME_MODE": "0", "XDG_CURRENT_DESKTOP": "gamescope"}))
        self.assertTrue(is_game_mode({"BOTW_COMPANION_GAME_MODE": "1"}))

    def test_firefox_flatpak_is_preferred_and_must_be_installed(self):
        class Result:
            def __init__(self, code):
                self.returncode = code

        installed = {"org.mozilla.firefox": 1, "org.chromium.Chromium": 0}
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            command = kiosk_command(
                "http://127.0.0.1:8765", {}, which=lambda name: "/usr/bin/flatpak" if name == "flatpak" else None,
                run=lambda arguments, **_options: Result(installed[arguments[-1]]), home=root, data_root=root)
            profile = root / ".var/app/org.chromium.Chromium/data/botw-companion-kiosk"
            self.assertEqual(command, ["/usr/bin/flatpak", "run", "org.chromium.Chromium", "--kiosk",
                                       f"--user-data-dir={profile}", "--no-first-run", "http://127.0.0.1:8765"])
            self.assertTrue(profile.is_dir())
            self.assertIsNone(kiosk_command("http://x", {}, which=lambda _name: None, home=root, data_root=root))

    def test_firefox_gets_its_own_profile_and_a_new_instance(self):
        class Result:
            returncode = 0

        with tempfile.TemporaryDirectory() as temporary:
            command = kiosk_command("http://x", {}, which=lambda name: "/usr/bin/flatpak",
                                    run=lambda *_a, **_k: Result(), home=Path(temporary), data_root=Path(temporary))
        self.assertEqual(command[:4], ["/usr/bin/flatpak", "run", "org.mozilla.firefox", "--kiosk"])
        self.assertIn("--new-instance", command)
        self.assertEqual(Path(command[command.index("--profile") + 1]).name, "botw-companion-kiosk")

    def test_a_configured_command_replaces_the_search(self):
        command = kiosk_command("http://x", {"browser_command": ["my-browser", "--full", "{url}"]},
                                which=lambda _name: None)
        self.assertEqual(command, ["my-browser", "--full", "http://x"])

    def test_closing_the_window_stops_the_server(self):
        server, window = FakeWindow(), FakeWindow(running=False)
        server.wait = lambda: 0
        self.assertEqual(serve_until_stopped(server, window), 0)
        self.assertTrue(server.terminated)

    def test_the_error_becomes_a_page_without_any_file(self):
        opened = []
        window = show_error_page("Problème <grave>", {},
                                 opener=lambda url, config: opened.append(url) or "fenêtre")
        self.assertEqual(window, "fenêtre")
        self.assertTrue(opened[0].startswith("data:text/html;charset=utf-8,"))
        self.assertIn("%26lt%3Bgrave%26gt%3B", opened[0])


class LinuxMenuEntryTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.home = Path(temporary.name)
        self.icon = self.home / "icon.png"
        self.icon.write_bytes(b"png")

    def test_entry_is_installed_and_removed_with_its_icon(self):
        application = self.home / "Games folder" / "BOTW.AppImage"
        install_menu_entry(application, self.icon, environ={}, home=self.home)
        entry = entry_path({}, self.home)
        self.assertEqual(entry.read_text(encoding="utf-8"), desktop_entry(application))
        self.assertEqual(icon_path({}, self.home).read_bytes(), b"png")
        remove_menu_entry(environ={}, home=self.home)
        self.assertFalse(entry.exists())
        self.assertFalse(icon_path({}, self.home).exists())

    def test_exec_quotes_reserved_characters(self):
        content = desktop_entry(Path("/opt/a b/100%/BOTW.AppImage"))
        self.assertIn('Exec="', content)
        self.assertIn("100%%", content)


if __name__ == "__main__":
    unittest.main()
