from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from botw_companion.dsu import DsuManager
from botw_companion.emulators import emulator_for_path, reliable_running_emulators
from botw_companion.linux_permissions import RULES_PATH, allow_controllers, rule_command
from botw_companion.platforms import (
    cemu_is_running, cemu_save_roots, companion_data_dir, linux, ryujinx_is_running,
    ryujinx_save_roots,
)


class LinuxPathTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.home = Path(temporary.name) / "home"
        self.media = Path(temporary.name) / "media"
        self.home.mkdir()
        patcher = patch.object(linux, "REMOVABLE_ROOT", self.media)
        patcher.start()
        self.addCleanup(patcher.stop)

    def cemu(self, environ=None):
        return cemu_save_roots(system="Linux", environ=environ or {}, home=self.home)

    def settings(self, directory: Path, mlc_path: str):
        directory.mkdir(parents=True)
        (directory / "settings.xml").write_text(
            f"<content><mlc_path>{mlc_path}</mlc_path></content>", encoding="utf-8")

    def test_empty_or_relative_xdg_values_are_ignored(self):
        for value in ("", "relative"):
            environ = {"XDG_DATA_HOME": value, "XDG_CONFIG_HOME": value}
            self.assertEqual(companion_data_dir(system="Linux", environ=environ, home=self.home),
                             self.home / ".local/share/botw-companion")
            self.assertIn(self.home / ".config/Ryujinx/bis/user/save",
                          ryujinx_save_roots(system="Linux", environ=environ, home=self.home))

    def test_native_flatpak_and_emudeck_cemu_directories_are_searched(self):
        card = self.media / "deck" / "card" / "Emulation" / "roms" / "wiiu"
        card.mkdir(parents=True)
        roots = self.cemu()
        for expected in (
            self.home / ".local/share/Cemu/mlc01",
            self.home / ".var/app/info.cemu.Cemu/data/Cemu/mlc01",
            self.home / "Emulation/roms/wiiu/mlc01",
            card / "mlc01",
        ):
            self.assertIn(expected / "usr" / "save", roots)

    def test_mlc_path_is_read_from_the_configuration_directory(self):
        custom = self.home / "games/mlc"
        self.settings(self.home / ".config/Cemu", str(custom))
        self.assertIn(custom / "usr" / "save", self.cemu())

    def test_proton_drive_paths_point_to_the_linux_filesystem(self):
        self.settings(self.home / "Emulation/roms/wiiu", r"Z:\srv\wiiu\mlc01")
        self.assertIn(Path("/srv/wiiu/mlc01/usr/save"), self.cemu())

    def test_discovered_directories_are_attributed_to_their_emulator(self):
        for root in self.cemu():
            self.assertEqual(emulator_for_path(root).id, "cemu")
        for root in ryujinx_save_roots(system="Linux", environ={}, home=self.home):
            self.assertEqual(emulator_for_path(root).id, "ryujinx")


class LinuxProcessTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.proc = Path(temporary.name)
        patcher = patch.object(linux, "PROC_ROOT", self.proc)
        patcher.start()
        self.addCleanup(patcher.stop)

    def process(self, pid: int, comm: str, cmdline: str):
        folder = self.proc / str(pid)
        folder.mkdir()
        (folder / "comm").write_bytes((comm + "\n").encode())
        (folder / "cmdline").write_bytes((cmdline + "\0--flag\0").encode())

    def test_native_and_proton_processes_are_detected(self):
        self.process(10, "Ryujinx", "/opt/ryujinx/Ryujinx")
        self.process(11, "MainThread", "Z:\\Emulation\\roms\\wiiu\\Cemu.exe")
        self.assertTrue(ryujinx_is_running(system="Linux", environ={}))
        self.assertTrue(cemu_is_running(system="Linux", environ={}))
        self.assertEqual({item.id for item in reliable_running_emulators(system="Linux")},
                         {"ryujinx", "cemu"})

    def test_arguments_and_unreadable_entries_do_not_count(self):
        self.process(12, "bash", "/bin/bash")
        (self.proc / "13").mkdir()
        (self.proc / "self").mkdir()
        self.assertFalse(cemu_is_running(system="Linux", environ={}))
        self.assertFalse(ryujinx_is_running(system="Linux", environ={}))

    def test_missing_process_table_is_not_reported_as_absence(self):
        with patch.object(linux, "PROC_ROOT", self.proc / "missing"):
            self.assertFalse(cemu_is_running(system="Linux", environ={}))
            with self.assertRaises(OSError):
                reliable_running_emulators(system="Linux")

class LinuxControllerAccessTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.sys = Path(temporary.name)
        patcher = patch.object(linux, "HIDRAW_ROOT", self.sys)
        patcher.start()
        self.addCleanup(patcher.stop)

    def device(self, name: str, vendor: str):
        folder = self.sys / name / "device"
        folder.mkdir(parents=True)
        (folder / "uevent").write_text(f"HID_ID=0005:{vendor}:00002006\n", encoding="utf-8")

    def test_only_unreadable_nintendo_devices_are_reported(self):
        self.device("hidraw0", "0000057E")
        self.device("hidraw1", "0000046D")
        self.assertEqual(linux.blocked_controllers(access=lambda _path, _mode: False), ["hidraw0"])
        self.assertEqual(linux.blocked_controllers(access=lambda _path, _mode: True), [])


class LinuxControllerHintTests(unittest.TestCase):
    def manager(self, folder: Path, listing: str):
        class Result:
            returncode = 0
            stdout = listing

        for name in ("JoyConDSU", "libSDL3.so.0", "launch_managed.sh"):
            (folder / name).write_bytes(b"")
        return DsuManager(system="Linux", support_dir=folder, probe=lambda: None,
                          executable=folder / "JoyConDSU", sdl_library=folder / "libSDL3.so.0",
                          launcher=folder / "launch_managed.sh", run=lambda *_a, **_k: Result())

    def test_steam_input_is_named_when_only_its_virtual_pad_is_listed(self):
        virtual = "CONTROLLER\t1\t10462\t4607\t1\t0\t0\txbox360\tSteam Virtual Gamepad\t\n"
        with tempfile.TemporaryDirectory() as temporary, \
                patch("botw_companion.dsu.manager.process_names", return_value={"steam"}), \
                patch("botw_companion.dsu.manager.blocked_controllers", return_value=[]), \
                patch("botw_companion.dsu.manager.kernel_driven_controllers", return_value=[]):
            message = self.manager(Path(temporary), virtual).status()["message"]
            self.assertIn("Steam Input", message)
            with patch("botw_companion.dsu.manager.process_names", return_value=set()):
                self.assertNotIn("Steam Input", self.manager(Path(temporary), virtual).status()["message"])

    def test_the_kernel_driver_is_named_when_it_hides_the_motion(self):
        with tempfile.TemporaryDirectory() as temporary, \
                patch("botw_companion.dsu.manager.blocked_controllers", return_value=[]), \
                patch("botw_companion.dsu.manager.kernel_driven_controllers", return_value=["hidraw3"]):
            message = self.manager(Path(temporary), "").status()["message"]
            self.assertIn("hid_nintendo", message)

    def test_kernel_driven_devices_are_read_from_the_system_tree(self):
        with tempfile.TemporaryDirectory() as temporary:
            for name, vendor, driver in (("hidraw0", "0000057E", "nintendo"), ("hidraw1", "0000057E", "hid-generic"),
                                         ("hidraw2", "0000046D", "nintendo")):
                folder = Path(temporary) / name / "device"
                folder.mkdir(parents=True)
                (folder / "uevent").write_text(f"DRIVER={driver}\nHID_ID=0003:{vendor}:00002009\n", encoding="utf-8")
            with patch.object(linux, "HIDRAW_ROOT", Path(temporary)):
                self.assertEqual(linux.kernel_driven_controllers(), ["hidraw0"])


class LinuxMotionServerTests(unittest.TestCase):
    def test_engine_is_searched_next_to_its_library(self):
        with tempfile.TemporaryDirectory() as temporary:
            manager = DsuManager(system="Linux", support_dir=Path(temporary), probe=lambda: None)
            self.assertEqual(manager.executable.parent.name, "linux")
            self.assertEqual(manager.sdl_library, manager.executable.parent / "libSDL3.so.0")


    def test_a_refused_controller_is_explained_even_when_it_is_listed(self):
        listed = "CONTROLLER\t1\t1406\t8201\t5\t0\t0\tswitchpro\tPro Controller\t/dev/input/event3\n"

        class Result:
            returncode = 0
            stdout = listed

        with tempfile.TemporaryDirectory() as temporary:
            folder = Path(temporary)
            for name in ("JoyConDSU", "libSDL3.so.0", "launch_managed.sh"):
                (folder / name).write_bytes(b"")
            manager = DsuManager(system="Linux", support_dir=folder, probe=lambda: None,
                                 executable=folder / "JoyConDSU", sdl_library=folder / "libSDL3.so.0",
                                 launcher=folder / "launch_managed.sh", run=lambda *_a, **_k: Result())
            with patch("botw_companion.dsu.manager.blocked_controllers", return_value=["hidraw0"]):
                for status in (manager.status(), manager.start()):
                    self.assertIn("Autoriser les manettes", status["message"])
                    self.assertFalse(status["running"])
            with patch("botw_companion.dsu.manager.blocked_controllers", return_value=[]):
                manager.stop()
                self.assertEqual(manager.status()["state"], "off")


class LinuxPermissionTests(unittest.TestCase):
    def test_the_rule_is_limited_to_nintendo_devices(self):
        command = rule_command("/usr/bin/pkexec")
        self.assertEqual(command[:3], ["/usr/bin/pkexec", "/bin/sh", "-c"])
        self.assertIn('KERNELS=="*:057E:*"', command[3])
        self.assertLess(RULES_PATH.rsplit("/", 1)[1], "73-seat-late.rules")

    def test_a_refusal_is_reported(self):
        class Result:
            returncode = 126

        with self.assertRaises(OSError):
            allow_controllers(which=lambda _name: "/usr/bin/pkexec", runner=lambda *_a, **_k: Result())
        with self.assertRaises(OSError):
            allow_controllers(which=lambda _name: None)


if __name__ == "__main__":
    unittest.main()
