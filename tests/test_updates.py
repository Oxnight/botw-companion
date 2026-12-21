import json
from http.client import IncompleteRead
import unittest
from urllib.error import HTTPError, URLError

from botw_companion.updates import MAX_RESPONSE_BYTES, RELEASES_API, UpdateChecker
from botw_companion.versioning import ReleaseVersion


class FakeResponse:
    def __init__(self, payload, status=200, url=RELEASES_API):
        self.payload = payload
        self.status = status
        self.url = url

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        pass

    def read(self, size=-1):
        return self.payload[:size] if size >= 0 else self.payload

    def geturl(self):
        return self.url


def release(version, *, prerelease=True, draft=False, asset_platform="windows"):
    parsed = ReleaseVersion.parse(version)
    filename = parsed.installer_name if asset_platform == "windows" else parsed.dmg_name
    tag = parsed.tag
    return {
        "tag_name": tag,
        "draft": draft,
        "prerelease": prerelease,
        "html_url": f"https://github.com/Oxnight/botw-companion/releases/tag/{tag}",
        "assets": [{
            "name": filename,
            "state": "uploaded",
            "size": 123456,
            "digest": "sha256:" + "a" * 64,
            "content_type": "application/octet-stream",
            "browser_download_url":
                f"https://github.com/Oxnight/botw-companion/releases/download/{tag}/{filename}",
        }],
    }


class UpdateCheckerTests(unittest.TestCase):
    def test_malformed_remote_asset_type_is_a_recoverable_check_failure(self):
        payload = release('2.0.0', prerelease=False)
        payload['assets'][0]['content_type'] = []
        checker, _calls = self.checker([payload], system='Windows',
                                     current=ReleaseVersion.parse('1.0.0'))
        result = checker.check(force=True)
        self.assertEqual(result['status'], 'unavailable')
        self.assertFalse(result['update_available'])

    def test_truncated_github_response_is_retried_without_breaking_offline_operation(self):
        calls = []

        def opener(*args, **kwargs):
            calls.append(True)
            raise IncompleteRead(b"[", 100)

        checker = UpdateChecker(system="Windows", opener=opener, sleeper=lambda seconds: None)
        result = checker.check(force=True)
        self.assertEqual(result["status"], "unavailable")
        self.assertEqual(len(calls), 2)

    def checker(self, releases, **kwargs):
        calls = []

        def opener(request, timeout):
            calls.append((request.full_url, timeout))
            return FakeResponse(json.dumps(releases).encode())

        return UpdateChecker(
            opener=opener,
            timeout=0.25,
            sleeper=lambda _seconds: None,
            **kwargs,
        ), calls

    def test_prerelease_selects_newest_release_and_exact_windows_asset(self):
        current = ReleaseVersion.parse("0.40.0-alpha.7")
        checker, calls = self.checker([
            release("0.40.0-alpha.8"),
            release("0.40.0-alpha.99", draft=True),
            release("0.40.0-alpha.6"),
        ], current=current, system="Windows")
        payload = checker.check()
        self.assertEqual(payload["latest_version"], "0.40.0-alpha.8")
        self.assertEqual(payload["filename"], "BOTW_Companion_0.40.0-alpha.8_Setup.exe")
        self.assertEqual(payload["digest"], "sha256:" + "a" * 64)
        self.assertEqual(payload["size"], 123456)
        self.assertEqual(calls, [(RELEASES_API, 0.25)])

    def test_stable_channel_ignores_prereleases(self):
        checker, _ = self.checker([
            release("1.1.0-alpha.1"),
            release("1.0.1", prerelease=False),
        ], current=ReleaseVersion.parse("1.0.0"), system="Windows")
        self.assertEqual(checker.check()["latest_version"], "1.0.1")

    def test_release_channel_transitions_follow_semantic_precedence(self):
        scenarios = (
            (
                "prerelease to prerelease",
                "0.40.0-alpha.38",
                [release("0.40.0-alpha.39")],
                "0.40.0-alpha.39",
            ),
            (
                "prerelease to stable",
                "1.0.0-rc." + "1",
                [release("1.0.0", prerelease=False)],
                "1.0.0",
            ),
            (
                "stable to stable",
                "1.0.0",
                [release("1.0.1", prerelease=False)],
                "1.0.1",
            ),
            (
                "stable ignores prerelease",
                "1.0.0",
                [release("1.1.0-alpha.1")],
                None,
            ),
        )
        for label, current, releases, expected in scenarios:
            with self.subTest(label=label):
                checker, _ = self.checker(
                    releases,
                    current=ReleaseVersion.parse(current),
                    system="Windows",
                )
                payload = checker.check()
                if expected is None:
                    self.assertEqual(payload["status"], "up_to_date")
                else:
                    self.assertEqual(payload["latest_version"], expected)

    def test_macos_requires_arm64_dmg(self):
        checker, _ = self.checker(
            [release("0.40.0-alpha.8", asset_platform="macos")],
            current=ReleaseVersion.parse("0.40.0-alpha.7"),
            system="Darwin",
        )
        self.assertTrue(checker.check()["filename"].endswith("_macOS_arm64.dmg"))

    def test_tampered_download_host_is_rejected(self):
        candidate = release("0.40.0-alpha.8")
        candidate["assets"][0]["browser_download_url"] = "https://evil.example/setup.exe"
        checker, _ = self.checker(
            [candidate], current=ReleaseVersion.parse("0.40.0-alpha.7"), system="Windows"
        )
        self.assertEqual(checker.check()["status"], "unavailable")

    def test_the_types_given_to_an_appimage_are_accepted(self):
        # The publishing system types the file from its own database.
        for content_type in ("application/octet-stream", "application/vnd.appimage",
                             "application/x-iso9660-appimage"):
            with self.subTest(content_type=content_type):
                candidate = release("0.40.0-alpha.8")
                name = ReleaseVersion.parse("0.40.0-alpha.8").appimage_name
                asset = candidate["assets"][0]
                asset.update(name=name, content_type=content_type,
                             browser_download_url=asset["browser_download_url"].rsplit("/", 1)[0] + "/" + name)
                checker, _ = self.checker(
                    [candidate], current=ReleaseVersion.parse("0.40.0-alpha.7"), system="Linux"
                )
                self.assertEqual(checker.check()["filename"], name)

    def test_the_appimage_types_stay_refused_for_windows(self):
        candidate = release("0.40.0-alpha.8")
        candidate["assets"][0]["content_type"] = "application/vnd.appimage"
        checker, _ = self.checker(
            [candidate], current=ReleaseVersion.parse("0.40.0-alpha.7"), system="Windows"
        )
        self.assertEqual(checker.check()["status"], "unavailable")

    def test_missing_digest_wrong_type_and_excessive_size_are_rejected(self):
        mutations = (
            lambda asset: asset.pop("digest"),
            lambda asset: asset.update(content_type="text/html"),
            lambda asset: asset.update(size=2_000_000_000),
        )
        for mutate in mutations:
            with self.subTest(mutation=mutate):
                candidate = release("0.40.0-alpha.8")
                mutate(candidate["assets"][0])
                checker, _ = self.checker(
                    [candidate], current=ReleaseVersion.parse("0.40.0-alpha.7"), system="Windows"
                )
                self.assertEqual(checker.check()["status"], "unavailable")

    def test_api_redirect_is_rejected(self):
        checker = UpdateChecker(
            system="Windows",
            opener=lambda *_args, **_kwargs: FakeResponse(
                b"[]", url="https://evil.example/releases"
            ),
        )
        self.assertEqual(checker.check()["status"], "unavailable")

    def test_timeout_is_contained_cached_and_force_bypasses_cache(self):
        calls = []

        def failing(_request, timeout):
            calls.append(timeout)
            raise URLError("offline")

        checker = UpdateChecker(
            system="Windows", opener=failing, timeout=0.2,
            sleeper=lambda _seconds: None,
        )
        first = checker.check()
        self.assertEqual(first["status"], "unavailable")
        self.assertEqual(first["reason"], "network")
        self.assertEqual(checker.check()["status"], "unavailable")
        self.assertEqual(len(calls), 2)
        self.assertEqual(checker.check(force=True)["status"], "unavailable")
        self.assertEqual(len(calls), 4)
        self.assertEqual(calls, [0.2] * 4)

    def test_transient_timeout_is_retried_then_succeeds(self):
        calls = []

        def opener(_request, timeout):
            calls.append(timeout)
            if len(calls) == 1:
                raise TimeoutError("slow GitHub response")
            return FakeResponse(json.dumps([release("1.0.1-rc.1")]).encode())

        checker = UpdateChecker(
            current=ReleaseVersion.parse("1.0.0-rc.2"),
            system="Darwin",
            opener=opener,
            timeout=15,
            sleeper=lambda _seconds: None,
        )
        # The fixture exposes a Windows asset, so use the Windows platform here;
        # this test targets retry behavior rather than asset selection.
        checker.system = "Windows"
        payload = checker.check()
        self.assertEqual(payload["latest_version"], "1.0.1-rc.1")
        self.assertEqual(calls, [15, 15])

    def test_rate_limit_is_not_retried_and_stays_offline_safe(self):
        calls = []

        def opener(request, timeout):
            calls.append(timeout)
            raise HTTPError(
                request.full_url, 429, "rate limited",
                {"Retry-After": "60", "X-RateLimit-Remaining": "0"}, None,
            )

        checker = UpdateChecker(
            system="Windows", opener=opener,
            sleeper=lambda _seconds: None,
        )
        payload = checker.check()
        self.assertEqual(payload["status"], "unavailable")
        self.assertEqual(payload["reason"], "rate_limited")
        self.assertIn("quelques minutes", payload["message"])
        self.assertEqual(len(calls), 1)

    def test_unsupported_platform_never_opens_network(self):
        checker = UpdateChecker(
            system="FreeBSD",
            opener=lambda *_args, **_kwargs: (_ for _ in ()).throw(
                AssertionError("aucun réseau attendu")
            ),
        )
        self.assertEqual(checker.check()["status"], "unsupported")

    def test_oversized_and_malformed_responses_are_contained(self):
        for payload in (b"{not-json", b"[" + b" " * MAX_RESPONSE_BYTES + b"]"):
            with self.subTest(size=len(payload)):
                checker = UpdateChecker(
                    system="Windows",
                    opener=lambda *_args, data=payload, **_kwargs: FakeResponse(data),
                )
                self.assertEqual(checker.check()["status"], "unavailable")


if __name__ == "__main__":
    unittest.main()
