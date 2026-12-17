"""Select the assisted updater for the packaged operating system."""

from __future__ import annotations

import platform

from .linux_updates import LinuxUpdateError, LinuxUpdateInstaller
from .macos_updates import MacOSUpdateError, MacOSUpdateInstaller
from .windows_updates import WindowsUpdateError, WindowsUpdateInstaller


INSTALLATION_ERRORS = (LinuxUpdateError, MacOSUpdateError, WindowsUpdateError)


def default_update_installer():
    if platform.system() == "Darwin":
        return MacOSUpdateInstaller()
    if platform.system() == "Linux":
        return LinuxUpdateInstaller()
    return WindowsUpdateInstaller()
