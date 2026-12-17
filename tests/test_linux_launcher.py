from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from botw_companion import linux_launcher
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
    register_application,
    show_error,
    standalone_executable,
)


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
        with patch.object(linux_launcher.sys, "frozen", True, create=True):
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

    def test_server_arguments_keep_the_emulator_watcher(self):
        self.assertEqual(
            _server_arguments(["--server", "--port", "9000", "--sans-navigateur",
                               "--arreter-avec-emulateur"]),
            ["interface", "--port", "9000", "--sans-navigateur", "--arreter-avec-emulateur"],
        )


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

    def test_only_an_appimage_is_registered(self):
        with patch.object(linux_launcher, "install_menu_entry") as install:
            register_application({}, None)
            install.assert_not_called()
            register_application({"APPIMAGE": "/a.AppImage", "APPDIR": "/mount"}, None)
            install.assert_called_once()


if __name__ == "__main__":
    unittest.main()
