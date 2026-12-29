"""Which Copilot CLI is installed, and whether it can use the user's own provider."""

from __future__ import annotations

import os
import re
import subprocess
import tempfile
from functools import lru_cache
from pathlib import Path

# A first start can take several seconds while antivirus software scans the executable.
VERSION_PROBE_SECONDS = 15
_ESSENTIAL = {"PATH", "PATHEXT", "SYSTEMROOT", "SYSTEMDRIVE", "WINDIR", "COMSPEC", "TEMP", "TMP"}
#: Older releases ignore some of the provider settings, or all of them.
MINIMUM_VERSION = (1, 0, 22)

Version = tuple[int, int, int]


def parse_version(raw: bytes) -> Version | None:
    match = re.match(rb"GitHub Copilot CLI v?([0-9]{1,5})\.([0-9]{1,5})\.([0-9]{1,5})", raw)
    if match is None:
        return None
    major, minor, patch = (int(part) for part in match.groups())
    return major, minor, patch


def detect_version(prefix: list[str]) -> Version | None:
    identity: list[tuple[int, int] | None] = []
    for part in prefix:
        try:
            stat = Path(part).stat()
            identity.append((stat.st_mtime_ns, stat.st_size))
        except OSError:
            identity.append(None)
    return _probe(tuple(prefix), tuple(identity))


@lru_cache(maxsize=32)
def _probe(prefix: tuple[str, ...], identity: tuple) -> Version | None:
    del identity
    try:
        with tempfile.TemporaryDirectory(prefix="copilot-ca-version-", ignore_cleanup_errors=True) as directory:
            root = Path(directory)
            env = {key: value for key, value in os.environ.items() if key.upper() in _ESSENTIAL}
            for key in ("HOME", "USERPROFILE", "APPDATA", "LOCALAPPDATA", "COPILOT_HOME", "COPILOT_CACHE_HOME"):
                target = root / key
                target.mkdir()
                env[key] = str(target)
            env.update(COPILOT_AUTO_UPDATE="false", COPILOT_OFFLINE="true")
            with (root / "version").open("w+b") as output:
                result = subprocess.run(
                    [*prefix, "--version"],
                    env=env,
                    cwd=root,
                    stdin=subprocess.DEVNULL,
                    stdout=output,
                    stderr=subprocess.DEVNULL,
                    timeout=VERSION_PROBE_SECONDS,
                    check=False,
                )
                output.seek(0)
                return parse_version(output.read(256)) if result.returncode == 0 else None
    except (OSError, subprocess.SubprocessError):
        return None


def too_old(version: Version | None) -> bool:
    """An unknown version is not an old one: a wrapper may print something else."""
    return version is not None and version < MINIMUM_VERSION


def describe(version: Version) -> str:
    return ".".join(map(str, version))
