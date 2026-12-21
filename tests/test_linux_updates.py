import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import tempfile
import unittest

from botw_companion.i18n.presentation import translate_text
from botw_companion import linux_installer
from botw_companion.linux_desktop import desktop_entry
from botw_companion.platforms.linux import restart_environment
from botw_companion.linux_updates import LinuxUpdateError, LinuxUpdateInstaller
from botw_companion.update_downloads import DownloadTarget, UpdateInstallCandidate
from botw_companion.updates import UpdateChecker
from botw_companion.versioning import CURRENT_VERSION, ReleaseVersion


class FakeProcess:
    def poll(self):
        return None


class LinuxUpdateInstallerTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.application = self.root / "BOTW.AppImage"
        self.application.write_bytes(b"current")
        self.helper = self.root / "helper.sh"
        self.helper.write_bytes(b"#!/bin/bash\n")
        self.updates = self.root / "updates"
        self.updates.mkdir()
        self.commands = []

    def installer(self, **options):
        values = dict(data_root=self.updates, application=self.application, helper=self.helper,
                      system="Linux", machine="x86_64", frozen=True, popen=self.popen)
        values.update(options)
        return LinuxUpdateInstaller(**values)

    def popen(self, command, **options):
        self.commands.append((command, options))
        return FakeProcess()

    def candidate(self, content=b"new package"):
        package = self.updates / CURRENT_VERSION.appimage_name
        package.write_bytes(content)
        digest = hashlib.sha256(content).hexdigest()
        metadata = package.with_name(package.name + ".metadata.json")
        metadata.write_text(json.dumps({
            "ready": True, "version": CURRENT_VERSION.display, "filename": package.name,
            "size": len(content), "digest": f"sha256:{digest}",
        }), encoding="utf-8")
        return UpdateInstallCandidate(
            installer=package, metadata=metadata, version=CURRENT_VERSION.display,
            size=len(content), digest=digest,
            release_url=f"https://github.com/Oxnight/botw-companion/releases/tag/{CURRENT_VERSION.tag}",
        )

    def test_only_a_packaged_appimage_is_supported(self):
        self.assertTrue(self.installer().supported())
        for options in ({"system": "Darwin"}, {"machine": "aarch64"}, {"frozen": False},
                        {"application": self.root / "missing.AppImage"}):
            self.assertFalse(self.installer(**options).supported(), options)

    def test_verified_package_is_handed_to_a_detached_relay(self):
        state = self.installer().start(self.candidate(), parent_pid=123, port=8765)
        self.assertEqual(state["status"], "scheduled")
        command, options = self.commands[0]
        self.assertEqual(command[0], "/bin/bash")
        self.assertEqual(command[command.index("--application") + 1], str(self.application))
        self.assertEqual(command[command.index("--parent-pid") + 1], "123")
        self.assertEqual(command[command.index("--current-version") + 1], CURRENT_VERSION.pep440)
        self.assertTrue(options["start_new_session"])

    def test_changed_package_is_refused(self):
        candidate = self.candidate()
        candidate.installer.write_bytes(b"NEW PACKAGE")
        with self.assertRaises(LinuxUpdateError):
            self.installer().start(candidate, parent_pid=1, port=8765)
        self.assertEqual(self.commands, [])

    def test_relay_does_not_inherit_the_old_appimage(self):
        environment = restart_environment({
            "APPIMAGE": "/a", "APPDIR": "/m", "_PYI_APPLICATION_HOME_DIR": "/x",
            "DISPLAY": ":0", "APPIMAGE_EXTRACT_AND_RUN": "1",
        })
        self.assertEqual(environment, {"DISPLAY": ":0", "APPIMAGE_EXTRACT_AND_RUN": "1"})

    def test_a_launch_without_fuse_is_repeated_without_fuse(self):
        environment = restart_environment({"APPDIR": "/tmp/appimage_extracted_0123"})
        self.assertEqual(environment, {"APPIMAGE_EXTRACT_AND_RUN": "1"})
        # A Linux path keeps its slashes when this test runs on Windows.
        content = desktop_entry(PurePosixPath("/a.AppImage"), extracted=True)
        self.assertIn('Exec="/a.AppImage" --appimage-extract-and-run\n', content)

    def test_every_update_sentence_is_translated(self):
        package = Path(__file__).resolve().parents[1] / "botw_companion"
        relay = (package / "linux_update_relay.sh").read_text(encoding="utf-8")
        installer = (package / "linux_updates.py").read_text(encoding="utf-8")
        sentences = set(re.findall(r'(?:write_state \w+|abandon) "([^"$]+)"', relay))
        sentences |= set(re.findall(r'"((?:Le relais|Nom d|L’installation|Arrêt|Une installation|La vérification)[^"]+)"',
                                    installer))
        self.assertGreater(len(sentences), 15)
        for sentence in sorted(sentences):
            for language in ("en", "ru"):
                self.assertNotEqual(translate_text(sentence, language), sentence, sentence)


class LinuxReleaseSelectionTests(unittest.TestCase):
    def test_linux_downloads_the_appimage(self):
        version = ReleaseVersion.parse("9.0.0")
        checker = UpdateChecker(system="Linux")
        self.assertEqual(checker._platform_and_filename(version), ("linux", version.appimage_name))
        target = DownloadTarget.from_check({
            "update_available": True, "latest_version": "9.0.0", "filename": version.appimage_name,
            "download_url": "https://github.com/Oxnight/botw-companion/releases/download/v9.0.0/"
                            + version.appimage_name,
            "release_url": "https://github.com/Oxnight/botw-companion/releases/tag/v9.0.0",
            "size": 1, "digest": "sha256:" + "0" * 64,
        })
        self.assertEqual(target.filename, version.appimage_name)


class RestartContractTests(unittest.TestCase):
    def test_the_relay_names_the_variable_that_silences_the_setup_window(self):
        package = Path(linux_installer.__file__).parent
        relay = (package / "linux_update_relay.sh").read_text(encoding="utf-8")
        installer = Path(linux_installer.__file__).read_text(encoding="utf-8")
        name = "BOTW_COMPANION_UPDATE_RESTART"
        self.assertIn(f'{name}=1 nohup "$APPLICATION" --port "$PORT"', relay)
        self.assertIn(f'environ.get("{name}") == "1"', installer)


if __name__ == "__main__":
    unittest.main()
