import subprocess

import pytest

from odoo_toolkit.dev import claude_code
from odoo_toolkit.dev.claude_code import ClaudeCodeInstallError, has_claude_code, install_claude_code

IMAGE = "dylankiss/odoo-dev:19.0"


def script_of(cmd: list[str]) -> str:
    """Get the script a `docker run` command runs, if any."""
    return cmd[cmd.index("-c") + 1] if "-c" in cmd else ""


class FakeDocker:
    """Stand in for Docker, with a Claude Code volume holding some versions, from the newest installed to the oldest."""

    def __init__(
        self,
        monkeypatch: pytest.MonkeyPatch,
        *,
        installed: tuple[str, ...] = (),
        latest: str = "2.1.400",
        latest_link: str | None = None,
        in_use: dict[str, list[str]] | None = None,
        failing: bool = False,
        silent: bool = False,
    ) -> None:
        self.installed = list(installed)
        self.latest = latest
        self.latest_link = latest_link
        self.in_use = in_use or {}
        self.failing = failing
        self.silent = silent
        self.commands: list[list[str]] = []
        monkeypatch.setattr(claude_code.subprocess, "run", self.run)

    def runs(self) -> list[list[str]]:
        """Get the `docker run` commands."""
        return [cmd for cmd in self.commands if cmd[:2] == ["docker", "run"]]

    def install_command(self) -> list[str]:
        """Get the `docker run` command of the installer container."""
        return next(cmd for cmd in self.runs() if "install.sh" in script_of(cmd))

    def removed(self) -> list[str]:
        """Get the files removed from the volume."""
        return [path for cmd in self.runs() if "rm" in cmd for path in cmd[cmd.index("--") + 1 :]]

    def run(self, cmd: list[str], **_: object) -> subprocess.CompletedProcess[str]:
        self.commands.append(cmd)
        if cmd[:2] == ["docker", "ps"]:
            return subprocess.CompletedProcess(cmd, 0, "".join(f"{name}\n" for name in self.in_use), "")
        if cmd[:2] == ["docker", "exec"]:
            exes = ["/usr/bin/bash", *(f"/opt/claude-code/versions/{v}" for v in self.in_use[cmd[2]])]
            return subprocess.CompletedProcess(cmd, 0, "\n".join(exes) + "\n", "")
        if cmd[:2] == ["docker", "run"]:
            script = script_of(cmd)
            if "install.sh" in script:
                if self.failing:
                    return subprocess.CompletedProcess(cmd, 1, "", "curl: (6) Could not resolve host: claude.ai")
                version = "" if self.silent else cmd[-1] if cmd[-1] != "latest" else self.latest
                return subprocess.CompletedProcess(cmd, 0, f"Installing Claude Code...\n{version}\n", "")
            if "ls -t" in script:
                listing = f"{self.latest_link or ''}\n" + "".join(f"{v}\n" for v in self.installed)
                return subprocess.CompletedProcess(cmd, 0, listing, "")
        return subprocess.CompletedProcess(cmd, 0, "", "")


def test_installs_the_latest_version_in_a_container_removed_afterwards(monkeypatch: pytest.MonkeyPatch) -> None:
    docker = FakeDocker(monkeypatch)

    assert install_claude_code(IMAGE, arch="arm64") == ("2.1.400", True)

    install = docker.install_command()
    assert "--rm" in install
    # On the open network, not on the one of the agent containers, and writing in the volume.
    assert "--network" not in install
    assert "otk-claude-code:/opt/claude-code" in install
    assert install[install.index("--platform") + 1] == "linux/arm64"
    assert IMAGE in install
    assert install[-2:] == ["bash", "latest"]


def test_installs_a_given_version(monkeypatch: pytest.MonkeyPatch) -> None:
    docker = FakeDocker(monkeypatch, installed=("2.1.400",), latest_link="2.1.400")

    assert install_claude_code(IMAGE, arch="amd64", version="2.1.333") == ("2.1.333", True)

    assert docker.install_command()[-2:] == ["bash", "2.1.333"]


def test_says_when_the_volume_already_has_the_version(monkeypatch: pytest.MonkeyPatch) -> None:
    FakeDocker(monkeypatch, installed=("2.1.400", "2.1.333"), latest_link="2.1.400")

    assert install_claude_code(IMAGE, arch="arm64") == ("2.1.400", False)


def test_refuses_what_isnt_a_version(monkeypatch: pytest.MonkeyPatch) -> None:
    docker = FakeDocker(monkeypatch)

    with pytest.raises(ClaudeCodeInstallError):
        install_claude_code(IMAGE, arch="arm64", version="1.0; rm -rf /")

    assert docker.commands == []


def test_keeps_the_last_three_versions_installed(monkeypatch: pytest.MonkeyPatch) -> None:
    docker = FakeDocker(monkeypatch, installed=("2.1.390", "2.1.395", "2.1.380", "2.1.370"), latest_link="2.1.390")

    install_claude_code(IMAGE, arch="arm64")

    # 2.1.395 was installed after 2.1.390, like the version of the Claude Code extension, so the last three are
    # 2.1.400, 2.1.390 and 2.1.395.
    assert docker.removed() == ["/opt/claude-code/versions/2.1.380", "/opt/claude-code/versions/2.1.370"]
    remove = next(cmd for cmd in docker.runs() if "rm" in cmd)
    assert remove[remove.index("--network") + 1] == "none"
    assert "otk-claude-code:/opt/claude-code" in remove


def test_keeps_the_versions_running_agent_containers_use(monkeypatch: pytest.MonkeyPatch) -> None:
    docker = FakeDocker(
        monkeypatch,
        installed=("2.1.390", "2.1.380", "2.1.370", "2.1.360"),
        latest_link="2.1.390",
        in_use={"otk-19.0-agent": ["2.1.370"], "otk-18.0-agent": []},
    )

    install_claude_code(IMAGE, arch="arm64")

    assert docker.removed() == ["/opt/claude-code/versions/2.1.360"]
    assert ["docker", "ps", "--filter", "volume=otk-claude-code", "--format", "{{.Names}}"] in docker.commands


def test_keeps_the_latest_version_when_installing_others(monkeypatch: pytest.MonkeyPatch) -> None:
    docker = FakeDocker(monkeypatch, installed=("2.1.390", "2.1.380", "2.1.370", "2.1.400"), latest_link="2.1.400")

    install_claude_code(IMAGE, arch="arm64", version="2.1.333")

    assert docker.removed() == ["/opt/claude-code/versions/2.1.370"]


def test_fails_with_the_reason_of_the_installer(monkeypatch: pytest.MonkeyPatch) -> None:
    docker = FakeDocker(monkeypatch, installed=("2.1.390", "2.1.380", "2.1.370", "2.1.360"), failing=True)

    with pytest.raises(ClaudeCodeInstallError, match="Could not resolve host"):
        install_claude_code(IMAGE, arch="arm64")

    assert docker.removed() == []


def test_fails_when_the_installer_doesnt_say_which_version_it_installed(monkeypatch: pytest.MonkeyPatch) -> None:
    docker = FakeDocker(monkeypatch, installed=("2.1.390", "2.1.380", "2.1.370", "2.1.360"), silent=True)

    with pytest.raises(ClaudeCodeInstallError, match="didn't say which version"):
        install_claude_code(IMAGE, arch="arm64")

    assert docker.removed() == []


def test_has_claude_code_once_a_latest_one_is_installed(monkeypatch: pytest.MonkeyPatch) -> None:
    FakeDocker(monkeypatch, installed=("2.1.400",), latest_link="2.1.400")
    assert has_claude_code(IMAGE, arch="arm64")

    FakeDocker(monkeypatch)
    assert not has_claude_code(IMAGE, arch="arm64")
