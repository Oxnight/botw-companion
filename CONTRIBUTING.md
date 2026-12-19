# Contributing to BOTW Companion

Bug fixes, tests, documentation improvements, and reports based on real saves
are welcome.

## Before you start

- Search existing issues before opening a new one.
- Use one issue per problem and include minimal reproduction steps.
- Never attach a personal save, a log containing private paths, or game data.
  Use a small synthetic example instead.
- Follow [`SECURITY.md`](SECURITY.md) for vulnerabilities. Do not report them in
  a public issue.
- Open an issue before starting a large change so its scope can be agreed on.

## Set up the project

Requirements and build instructions are in the
[development guide](docs/DEVELOPMENT.md).

Fork the repository for an external contribution, then create a focused branch
from `master`:

```bash
git switch -c type/short-description
```

Examples include `fix/cemu-detection`, `docs/windows-installation`, and
`test/dlc-save`.

## Change requirements

- Do not edit `botw_companion/VERSION` in an ordinary pull request. The
  maintainer updates it when preparing a release.
- Add or update tests for every behavior change.
- Explain every new runtime dependency and update the applicable license and
  `THIRD_PARTY_NOTICES.md` entries.
- Keep all core features usable offline.
- Include deterministic generated product resources required by a source change
  (compiled offline data and locale outputs). Do not hand-edit those resources.
- Do not commit build output, virtual environments, `node_modules`, saves,
  logs, or local archives.
- Keep user data outside the application directory.
- Describe player-visible changes in the pull request. Release history belongs
  only to GitHub Releases.

## Verify your changes

Use Python 3.12 for development and validation. Activate the environment described
in the [development guide](docs/DEVELOPMENT.md), then install the pinned Node
dependencies before running the required checks:

```bash
npm ci --ignore-scripts
python tools/audit_distribution.py
python tools/check_version_consistency.py
python -m unittest discover -s tests
```

For translation work, follow the complete [translator guide](docs/TRANSLATING.md),
run the generic build/check/coverage commands, and obtain human wording and
official-terminology review. Keep incomplete locales disabled; a complete locale
whose native review is pending may be enabled only with a visible beta label in its
`native_name`.

For interface changes, also run the browser tests described in
[the development guide](docs/DEVELOPMENT.md#browser-tests).

Windows changes must remain compatible with Windows 10/11 x64. macOS changes
must target macOS 14 or later on Apple Silicon. Linux changes must run on x86_64
with glibc 2.28 or later, whatever the distribution. GitHub Actions builds and
tests the native packages.

## Pull requests

Open a focused PR from your fork/branch targeting `master`; a draft is useful
while review or native validation is pending. Be respectful, preserve contributor
attribution, and keep unrelated changes in separate pull requests.
The maintainer reviews code before authorizing CI for an unfamiliar fork.

Explain the problem, the proposed change, and the checks you ran. Before
submitting, confirm that:

- all tests pass;
- the commit contains no build output, logs, or personal files;
- the documentation matches the behavior;
- the three supported platforms were considered;
- licenses were reviewed when a resource or tool was added.

By contributing, you confirm that you have the right to provide the change
under the MIT License in [`LICENSE`](LICENSE).
