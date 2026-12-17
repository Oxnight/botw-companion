from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from botw_companion.emulators import emulator_for_path, reliable_running_emulators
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


if __name__ == "__main__":
    unittest.main()
