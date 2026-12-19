from pathlib import Path
import re
import tempfile
import unittest

from botw_companion import __version__, linux_installer
from botw_companion.i18n.presentation import translate_text
from botw_companion.launcher_support import saved_language
from botw_companion.linux_desktop import entry_path
from botw_companion.linux_installer import (
    RECORD_NAME, choose, desktop_directory, dialog_tool, installed_path, set_up, uninstall,
)
from botw_companion.persistence import atomic_write_json, read_json


class Result:
    def __init__(self, returncode=0, stdout=""):
        self.returncode = returncode
        self.stdout = stdout


class Player:
    """Answer the dialogs in order, and remember what they asked."""

    def __init__(self, *answers, accepts=True):
        self.answers = list(answers)
        self.accepts = accepts
        self.asked = []

    def __call__(self, command, **_options):
        self.asked.append(command)
        if "--list" in command:
            return Result(stdout=self.answers.pop(0) + "\n") if self.answers else Result(1)
        return Result(0 if self.accepts else 1)


class Logger:
    def warning(self, *_args, **_options):
        raise AssertionError("the assistant failed")


class LinuxInstallerTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.home = Path(temporary.name).resolve()
        (self.home / "Desktop").mkdir()
        self.data = self.home / "data"
        mounted = self.home / "mounted"
        mounted.mkdir()
        (mounted / "fr.oxnight.botw-companion.png").write_bytes(b"png")
        self.download = self.home / "Downloads" / "BOTW.AppImage"
        self.download.parent.mkdir()
        self.download.write_bytes(b"application")
        self.environ = {"APPIMAGE": str(self.download), "APPDIR": str(mounted), "DISPLAY": ":0"}

    def run_set_up(self, player, *, game_mode=False, tool=True, environ=None):
        return set_up(environ or self.environ, self.data, game_mode=game_mode, logger=Logger(),
               which=lambda name: f"/usr/bin/{name}" if tool and name == "zenity" else None,
               run=player, home=self.home)

    def test_installation_copies_the_application_and_keeps_the_language(self):
        restart = self.run_set_up(Player("ru", "desktop"))
        target = installed_path(self.home)
        # The session and its updates continue from the installed file.
        self.assertEqual(restart, target)
        self.assertEqual(target.read_bytes(), b"application")
        self.assertEqual(saved_language(self.data), "ru")
        self.assertIn(str(target), entry_path(self.environ, self.home).read_text(encoding="utf-8"))
        self.assertTrue((self.home / "Desktop/fr.oxnight.botw-companion.desktop").is_file())
        record = read_json(self.data / RECORD_NAME)
        self.assertEqual((record["mode"], record["version"]), ("installed", __version__))

    def test_running_without_installing_leaves_the_menu_alone(self):
        self.run_set_up(Player("fr", "portable"))
        self.assertFalse(installed_path(self.home).exists())
        self.assertFalse(entry_path(self.environ, self.home).exists())
        again = Player("fr", "menu")
        self.run_set_up(again)
        self.assertEqual(again.asked, [])

    def test_a_language_already_chosen_is_not_asked_again(self):
        self.data.mkdir()
        atomic_write_json(self.data / "presentation.json", {"language": "en"})
        player = Player("menu")
        self.run_set_up(player)
        self.assertEqual(saved_language(self.data), "en")
        self.assertEqual(sum("--list" in command for command in player.asked), 1)

    def test_the_languages_come_from_the_registry(self):
        self.assertEqual([identity for identity, _name in linux_installer.languages()], ["fr", "en", "ru"])

    def test_the_installed_copy_does_not_restart_again(self):
        self.run_set_up(Player("en", "menu"))
        environ = {**self.environ, "APPIMAGE": str(installed_path(self.home))}
        self.assertIsNone(self.run_set_up(Player(), environ=environ))

    def test_a_closed_window_asks_again_next_time(self):
        self.run_set_up(Player())
        self.assertFalse((self.data / RECORD_NAME).exists())

    def test_without_a_dialog_tool_the_menu_entry_is_still_created(self):
        self.run_set_up(Player(), tool=False)
        self.assertIn(str(self.download), entry_path(self.environ, self.home).read_text(encoding="utf-8"))
        self.assertFalse((self.data / RECORD_NAME).exists())

    def test_game_mode_shows_no_window(self):
        player = Player("fr", "menu")
        self.run_set_up(player, game_mode=True)
        self.assertEqual(player.asked, [])

    def test_a_newer_download_replaces_the_installed_file_after_consent(self):
        target = installed_path(self.home)
        target.parent.mkdir()
        target.write_bytes(b"old")
        self.data.mkdir()
        atomic_write_json(self.data / RECORD_NAME, {"mode": "installed", "version": "0.9.0"})
        self.run_set_up(Player(accepts=False))
        self.assertEqual(target.read_bytes(), b"old")
        self.run_set_up(Player())
        self.assertEqual(target.read_bytes(), b"application")

    def test_uninstalling_keeps_the_data_and_the_download(self):
        self.run_set_up(Player("en", "desktop"))
        kept = self.data / "manual_tracking.json"
        kept.write_text("{}", encoding="utf-8")
        uninstall(self.environ, self.data, which=lambda name: f"/usr/bin/{name}", run=Player(), home=self.home)
        self.assertFalse(installed_path(self.home).exists())
        self.assertFalse(entry_path(self.environ, self.home).exists())
        self.assertFalse((self.home / "Desktop/fr.oxnight.botw-companion.desktop").exists())
        self.assertTrue(kept.is_file())
        self.assertTrue(self.download.is_file())

    def test_a_refused_uninstallation_changes_nothing(self):
        self.run_set_up(Player("en", "menu"))
        uninstall(self.environ, self.data, which=lambda name: f"/usr/bin/{name}",
                  run=Player(accepts=False), home=self.home)
        self.assertTrue(installed_path(self.home).exists())

    def test_the_dialog_tool_follows_the_desktop(self):
        which = lambda name: f"/usr/bin/{name}"
        self.assertIsNone(dialog_tool({}, which=which))
        self.assertEqual(dialog_tool({"DISPLAY": ":0"}, which=which)[0], "zenity")
        self.assertEqual(dialog_tool({"DISPLAY": ":0", "XDG_CURRENT_DESKTOP": "KDE"}, which=which)[0], "kdialog")

    def test_an_unexpected_answer_is_no_answer(self):
        options = [("menu", "Menu")]
        for tool in ("zenity", "kdialog"):
            run = lambda *_args, **_options: Result(stdout="something\n")
            self.assertIsNone(choose((tool, tool), "Question", options, run=run))

    def test_the_desktop_folder_of_the_session_is_used(self):
        (self.home / "Bureau").mkdir()
        config = self.home / ".config"
        config.mkdir()
        (config / "user-dirs.dirs").write_text('XDG_DESKTOP_DIR="$HOME/Bureau"\n', encoding="utf-8")
        self.assertEqual(desktop_directory({}, self.home), self.home / "Bureau")

    def test_every_sentence_is_translated(self):
        source = Path(linux_installer.__file__).read_text(encoding="utf-8")
        sentences = re.findall(r'translate_text\(\s*"([^"]+)"', source)
        self.assertGreaterEqual(len(sentences), 9)
        for sentence in sentences:
            for language in ("en", "ru"):
                self.assertNotEqual(translate_text(sentence, language), sentence, sentence)


if __name__ == "__main__":
    unittest.main()
