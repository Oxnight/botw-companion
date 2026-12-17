"""Give the signed-in user access to Nintendo controllers, once."""

from __future__ import annotations

import os
import shutil
import subprocess

from .platforms.linux import external_environment


RULES_PATH = "/etc/udev/rules.d/70-botw-companion-controllers.rules"
# The file name must sort before 73-seat-late.rules, which applies the access tag.
RULES = (
    'KERNEL=="hidraw*", SUBSYSTEM=="hidraw", KERNELS=="*:057E:*", TAG+="uaccess"\n'
)
ALLOW_OPTION = "--autoriser-manettes"


def rule_command(pkexec: str) -> list[str]:
    script = (
        f"printf '%s' '{RULES}' > {RULES_PATH} && udevadm control --reload-rules"
        " && udevadm trigger --subsystem-match=hidraw"
    )
    return [pkexec, "/bin/sh", "-c", script]


def allow_controllers(*, which=shutil.which, runner=subprocess.run) -> None:
    pkexec = which("pkexec")
    if not pkexec:
        raise OSError("Autorisation impossible : pkexec est absent de ce système.")
    result = runner(rule_command(pkexec), check=False, env=external_environment(os.environ))
    if result.returncode != 0:
        raise OSError("L’autorisation des manettes a été refusée ou a échoué.")
