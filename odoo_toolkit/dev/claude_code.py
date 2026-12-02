"""Claude Code for the agent containers, in a volume they mount read-only.

A short-lived installer container installs it with the official installer, on the open network, so none of its download
hosts has to be an allowed domain, and nothing in an agent container can change it. The volume keeps every version in
`versions`, named after it, and `latest` links to the latest one installed. An agent container runs a version from
`versions`, so the ones it uses can be told apart.
"""

import re
import subprocess
import time
from collections.abc import Collection
from pathlib import Path

from odoo_toolkit.common import get_state_dir

from .images import Arch

CLAUDE_CODE_VOLUME = "otk-claude-code"
CLAUDE_CODE_DIR = "/opt/claude-code"
CLAUDE_CODE_VERSIONS_DIR = f"{CLAUDE_CODE_DIR}/versions"
CLAUDE_CODE_LATEST = f"{CLAUDE_CODE_DIR}/latest"
# How many of the versions installed last the volume keeps, besides the ones in use.
KEPT_VERSIONS = 3
# How often `otk dev claude` checks for the latest version, in seconds.
CHECK_INTERVAL = 24 * 60 * 60
# The versions the official installer takes, besides channels like `latest`.
VERSION_PATTERN = re.compile(r"\d+\.\d+\.\d+(-[0-9A-Za-z.-]+)?")

# Installs the version given as the first argument, or `latest`. Claude Code installs itself in the home folder, which is a
# temporary one here, so only the binary goes in the volume, named after its version, through a temporary file of its
# own, so a partial copy is never used. It prints the version.
INSTALL_SCRIPT = f"""\
set -euo pipefail
export HOME="$(mktemp -d)"
curl -fsSL https://claude.ai/install.sh | bash -s -- "$1"
binary="$HOME/.local/bin/claude"
version="$("$binary" --version | cut -d' ' -f1)"
mkdir -p {CLAUDE_CODE_VERSIONS_DIR}
cd {CLAUDE_CODE_DIR}
if [ ! -e "versions/$version" ]; then
    tmp="$(mktemp -p versions .tmp.XXXXXX)"
    cp "$(readlink -f "$binary")" "$tmp"
    chmod 755 "$tmp"
    mv "$tmp" "versions/$version"
fi
touch "versions/$version"
if [ "$1" = latest ]; then
    tmp="$(mktemp -u -p . .latest.XXXXXX)"
    ln -s "versions/$version" "$tmp"
    mv -T "$tmp" latest
fi
echo "$version"
"""
# Prints the version `latest` links to, or an empty line, and then the versions, from the one installed last.
LIST_SCRIPT = f"""\
basename "$(readlink {CLAUDE_CODE_LATEST} || echo '')"
ls -t {CLAUDE_CODE_VERSIONS_DIR} 2>/dev/null || true
"""
# Prints the executables of the processes in an agent container.
EXES_SCRIPT = 'for exe in /proc/[0-9]*/exe; do readlink "$exe"; done 2>/dev/null || true'


class ClaudeCodeInstallError(Exception):
    """Installing Claude Code failed."""


def get_check_file() -> Path:
    """Get the file whose time is the last time the latest Claude Code was installed, in the state folder."""
    return get_state_dir() / "claude-code-checked"


def is_check_due(*, now: float | None = None) -> bool:
    """Check whether it's time to install the latest Claude Code again: never done, or more than a day ago."""
    try:
        checked = get_check_file().stat().st_mtime
    except OSError:
        return True
    return (time.time() if now is None else now) - checked >= CHECK_INTERVAL


def record_check() -> None:
    """Remember that the latest Claude Code was installed now."""
    check_file = get_check_file()
    check_file.parent.mkdir(parents=True, exist_ok=True)
    check_file.touch()


def install_claude_code(image: str, *, arch: Arch, version: str | None = None) -> tuple[str, bool]:
    """Install Claude Code into its volume, and remove the versions that aren't needed anymore.

    The volume keeps the versions installed last, and any version a running agent container uses.

    :param image: The image the installer container runs, the one of a version.
    :param arch: The architecture of the image, the one the agent containers run.
    :param version: The version to install, like `2.1.333`, or None for the latest one, which `latest` then links to.
    :return: The version installed, and whether the volume didn't have it yet.
    :raises ClaudeCodeInstallError: If it failed.
    """
    if version is not None and not VERSION_PATTERN.fullmatch(version):
        msg = f"{version} isn't a version of Claude Code."
        raise ClaudeCodeInstallError(msg)
    latest, installed = _list_versions(image, arch)
    result = _run(
        image,
        arch,
        ["bash", "-c", INSTALL_SCRIPT, "bash", version or "latest"],
        network=None,
        read_only=False,
    )
    if result.returncode:
        msg = (result.stderr.strip() or result.stdout.strip() or "The installer failed.").splitlines()[-1]
        raise ClaudeCodeInstallError(msg)
    lines = result.stdout.split()
    new_version = lines[-1] if lines else ""
    if not VERSION_PATTERN.fullmatch(new_version):
        msg = "The installer didn't say which version it installed."
        raise ClaudeCodeInstallError(msg)
    if version is None:
        latest = new_version
    keep = {*_get_versions_in_use(), *([latest] if latest else [])}
    newest_first = [new_version, *(v for v in installed if v != new_version)]
    if removed := _get_versions_to_remove(newest_first, keep=keep):
        _run(
            image,
            arch,
            ["rm", "-f", "--", *(f"{CLAUDE_CODE_VERSIONS_DIR}/{v}" for v in removed)],
            network="none",
            read_only=False,
        )
    return new_version, new_version not in installed


def get_claude_code_path(version: str) -> str:
    """Get the path of a version of Claude Code in an agent container, like `/opt/claude-code/versions/2.1.333`."""
    return f"{CLAUDE_CODE_VERSIONS_DIR}/{version}"


def has_claude_code_version(container: str, version: str) -> bool:
    """Check whether the volume has a version of Claude Code, through a running agent container, which is quick.

    :param container: The name of the running agent container.
    :param version: The version, like `2.1.333`.
    """
    result = subprocess.run(
        ["docker", "exec", container, "test", "-x", get_claude_code_path(version)], capture_output=True, check=False
    )
    return not result.returncode


def has_claude_code(image: str, *, arch: Arch) -> bool:
    """Check whether the volume has a latest Claude Code, the one the agent containers run.

    :param image: The image the container that looks runs, the one of a version.
    :param arch: The architecture of the image.
    """
    return _list_versions(image, arch)[0] is not None


def _get_versions_to_remove(newest_first: list[str], *, keep: Collection[str]) -> list[str]:
    """Get the versions of Claude Code to remove from its volume: all but the ones installed last, and the ones to keep.

    :param newest_first: The versions in the volume, from the one installed last.
    :param keep: The versions to keep anyway, like the ones in use.
    :return: The versions to remove.
    """
    return [version for version in newest_first[KEPT_VERSIONS:] if version not in keep]


def _list_versions(image: str, arch: Arch) -> tuple[str | None, list[str]]:
    """Get the version `latest` links to, if any, and the versions in the volume, from the one installed last."""
    result = _run(image, arch, ["sh", "-c", LIST_SCRIPT], network="none", read_only=True)
    lines = result.stdout.splitlines() if not result.returncode else []
    latest = lines[0].strip() if lines else ""
    installed = [line.strip() for line in lines[1:] if VERSION_PATTERN.fullmatch(line.strip())]
    return (latest if VERSION_PATTERN.fullmatch(latest) else None), installed


def _get_versions_in_use() -> set[str]:
    """Get the versions of Claude Code that run in the containers using its volume, like the agent containers."""
    containers = subprocess.run(
        ["docker", "ps", "--filter", f"volume={CLAUDE_CODE_VOLUME}", "--format", "{{.Names}}"],
        capture_output=True,
        text=True,
        check=False,
    ).stdout.split()
    prefix = f"{CLAUDE_CODE_VERSIONS_DIR}/"
    versions: set[str] = set()
    for container in containers:
        exes = subprocess.run(
            ["docker", "exec", container, "sh", "-c", EXES_SCRIPT], capture_output=True, text=True, check=False
        ).stdout.split()
        versions |= {exe.removeprefix(prefix) for exe in exes if exe.startswith(prefix)}
    return versions


def _run(
    image: str,
    arch: Arch,
    command: list[str],
    *,
    network: str | None,
    read_only: bool,
) -> subprocess.CompletedProcess[str]:
    """Run a command in a container that has the volume of Claude Code, and is removed afterwards.

    It has no name, so one left behind, like after Ctrl+C, doesn't stop the next one.

    :param image: The image to run, the one of a version.
    :param arch: The architecture of the image.
    :param command: The command to run.
    :param network: The network of the container, or None for the open one.
    :param read_only: Whether to mount the volume read-only. Otherwise the command runs as root, who owns the volume.
    :return: The result, with its output.
    """
    run = ["docker", "run", "--rm", "--platform", f"linux/{arch}"]
    run += ["--network", network] if network else []
    run += ["--volume", f"{CLAUDE_CODE_VOLUME}:{CLAUDE_CODE_DIR}" + (":ro" if read_only else "")]
    run += [] if read_only else ["--user", "root"]
    return subprocess.run([*run, image, *command], capture_output=True, text=True, check=False)
