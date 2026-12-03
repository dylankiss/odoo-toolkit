import os
import subprocess
import time
from pathlib import Path

import pytest
from typer.testing import CliRunner, Result

from odoo_toolkit.dev import claude, runtime
from odoo_toolkit.dev.claude_code import CHECK_INTERVAL, ClaudeCodeInstallError
from odoo_toolkit.main import app
from odoo_toolkit.versions import OdooVersion
from tests.mv.conftest import make_version_dir


class Executed(Exception):  # noqa: N818
    """What replaced the process of `otk`."""

    def __init__(self, command: list[str]) -> None:
        super().__init__(command)
        self.command = command


class FakeDocker:
    """Stand in for Docker, with the agent containers that exist, and whether they run."""

    def __init__(
        self,
        monkeypatch: pytest.MonkeyPatch,
        *,
        containers: dict[str, bool] | None = None,
        terminal: bool = False,
        install_fails: bool = False,
        installed: bool = False,
    ) -> None:
        self.containers = dict(containers or {})
        self.install_fails = install_fails
        # Whether the volume has a Claude Code already.
        self.installed = installed
        self.commands: list[list[str]] = []
        self.installs: list[tuple[str, str]] = []
        self.services_started = 0
        self.images: list[str] = []
        monkeypatch.setattr(claude.subprocess, "run", self.run)
        monkeypatch.setattr(claude, "check_docker", lambda: None)
        monkeypatch.setattr(claude, "start_services", self.start_services)
        monkeypatch.setattr(claude, "ensure_image", self.ensure_image)
        monkeypatch.setattr(claude, "install_claude_code", self.install_claude_code)
        monkeypatch.setattr(claude, "has_claude_code", self.has_claude_code)
        monkeypatch.setattr(claude, "get_native_arch", lambda: "arm64")
        monkeypatch.setattr(claude, "is_terminal", lambda: terminal)
        monkeypatch.setattr(claude.os, "execvp", self.execvp)

    def start_services(self) -> None:
        self.services_started += 1

    def ensure_image(self, version: OdooVersion, *, build: bool, arch: str) -> None:
        assert not build
        assert arch == "arm64"
        self.images.append(version.name)

    def install_claude_code(self, image: str, *, arch: str) -> tuple[str, bool]:
        if self.install_fails:
            msg = "curl: (6) Could not resolve host: claude.ai"
            raise ClaudeCodeInstallError(msg)
        self.installs.append((image, arch))
        self.installed = True
        return "2.1.400", True

    def has_claude_code(self, image: str, *, arch: str) -> bool:
        assert (image, arch) == ("dylankiss/odoo-dev:19.0", "arm64")
        return self.installed

    def execvp(self, file: str, args: list[str]) -> None:
        assert file == args[0]
        raise Executed(args)

    def runs(self) -> list[list[str]]:
        return [cmd for cmd in self.commands if cmd[:2] == ["docker", "run"]]

    def run(self, cmd: list[str], **_: object) -> subprocess.CompletedProcess[str]:
        self.commands.append(cmd)
        match cmd[:2]:
            case ["docker", "inspect"]:
                name = cmd[-1]
                if name not in self.containers:
                    return subprocess.CompletedProcess(cmd, 1, "", f"Error: No such object: {name}")
                return subprocess.CompletedProcess(cmd, 0, f"{str(self.containers[name]).lower()}\n", "")
            case ["docker", "run"]:
                self.containers[cmd[cmd.index("--name") + 1]] = True
            case ["docker", "start"]:
                self.containers[cmd[-1]] = True
            case _:
                pass
        return subprocess.CompletedProcess(cmd, 0, "", "")


def run_claude(monkeypatch: pytest.MonkeyPatch, cwd: Path, *args: str) -> tuple[Result, list[str] | None]:
    """Run `otk dev claude` in a folder, and get the command it replaced its process with, if any."""
    monkeypatch.chdir(cwd)
    monkeypatch.setenv("PWD", str(cwd))
    result = CliRunner().invoke(app, ["dev", "claude", *args])
    executed = result.exception.command if isinstance(result.exception, Executed) else None
    return result, executed


def option(cmd: list[str], name: str) -> list[str]:
    """Get the values of an option of a command, like the `--mount` of `docker run`."""
    return [cmd[i + 1] for i, arg in enumerate(cmd[:-1]) if arg == name]


def test_claude_runs_in_the_agent_container_of_the_version_in_the_same_folder(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    version_dir = make_version_dir(tmp_path / "mv")
    (tmp_path / "mv" / ".worktree-source").mkdir()
    docker = FakeDocker(monkeypatch)

    result, executed = run_claude(monkeypatch, version_dir / "odoo" / "addons", "--resume", "-p", "hello")

    assert executed, result.output
    # The shared services and the image are there before the container is created on their network.
    assert docker.services_started == 1
    assert docker.images == ["19.0"]
    [create] = docker.runs()
    assert create[create.index("--name") + 1] == "otk-19.0-agent"
    assert "--detach" in create
    assert option(create, "--network") == ["otk-dev"]
    # Claude runs in the folder you're in, with your arguments, in the read-only Claude Code of the volume.
    assert executed == [
        "docker", "exec", "--interactive", "--workdir", str(version_dir / "odoo" / "addons"),
        "otk-19.0-agent", "/opt/claude-code/latest", "--resume", "-p", "hello",
    ]  # fmt: skip


def test_the_agent_container_is_isolated_with_a_read_only_claude_code(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    multiverse_dir = tmp_path / "mv"
    version_dir = make_version_dir(multiverse_dir)
    (multiverse_dir / ".worktree-source").mkdir()
    (version_dir / ".venv").mkdir()
    docker = FakeDocker(monkeypatch)

    run_claude(monkeypatch, version_dir)

    [create] = docker.runs()
    # The hardening and the network of ADR 0001.
    assert {"--cap-drop=ALL", "--security-opt=no-new-privileges", "--init"} <= set(create)
    assert option(create, "--network") == ["otk-dev"]
    env = option(create, "--env")
    assert "HTTPS_PROXY=http://otk-egress:3128" in env
    mounts = option(create, "--mount")
    # The multiverse at the same path, the `.venv` of your machine hidden, and Claude Code read-only, which can't update
    # itself.
    assert f"source={multiverse_dir},target={multiverse_dir},type=bind" in mounts
    assert f"type=tmpfs,target={version_dir / '.venv'},tmpfs-mode=1777" in mounts
    assert "source=otk-claude-code,target=/opt/claude-code,type=volume,readonly" in mounts
    assert "DISABLE_AUTOUPDATER=1" in env
    # Only the multiverse is mounted writable from your machine, and nothing is published on it.
    writable = [mount for mount in mounts if "type=bind" in mount and not mount.endswith(",readonly")]
    assert writable == [f"source={multiverse_dir},target={multiverse_dir},type=bind"]
    assert "--publish" not in create


def test_the_instructions_for_claude_are_read_only_outside_the_multiverse(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    version_dir = make_version_dir(tmp_path / "mv")
    (tmp_path / "mv" / ".worktree-source").mkdir()
    docker = FakeDocker(monkeypatch)

    run_claude(monkeypatch, version_dir)

    instructions = tmp_path / "xdg-state" / "odoo-toolkit" / "agent" / "19.0" / "CLAUDE.md"
    [create] = docker.runs()
    assert f"source={instructions},target=/home/odoo/.claude/CLAUDE.md,type=bind,readonly" in option(create, "--mount")
    text = instructions.read_text()
    assert "agent container" in text
    # The new setup: Odoo starts directly, there is no Docker, and the editor runs on the user's machine.
    assert f"{version_dir / 'odoo' / 'odoo-bin'}" in text
    assert "Docker isn't available" in text
    assert "editor runs on the user's machine" in text
    assert "launch configuration" not in text
    assert "Visual Studio Code needs" not in text


@pytest.mark.parametrize(("running", "started"), [(True, []), (False, [["docker", "start", "otk-19.0-agent"]])])
def test_the_sessions_of_a_version_share_its_agent_container(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, running: bool, started: list[list[str]]
) -> None:
    version_dir = make_version_dir(tmp_path / "mv")
    (tmp_path / "mv" / ".worktree-source").mkdir()
    docker = FakeDocker(monkeypatch, containers={"otk-19.0-agent": running})

    _, executed = run_claude(monkeypatch, version_dir)

    assert not docker.runs()
    assert [cmd for cmd in docker.commands if cmd[:2] == ["docker", "start"]] == started
    assert executed
    assert executed[executed.index("--workdir") + 2] == "otk-19.0-agent"


def test_a_second_session_starting_at_the_same_time_uses_the_same_container(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    version_dir = make_version_dir(tmp_path / "mv")
    (tmp_path / "mv" / ".worktree-source").mkdir()
    docker = FakeDocker(monkeypatch)
    real_run = docker.run

    def run(cmd: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        if cmd[:2] == ["docker", "run"]:
            # The other session created it first.
            docker.containers["otk-19.0-agent"] = True
            return subprocess.CompletedProcess(cmd, 125, "", 'Conflict. The container name "/otk-19.0-agent" is in use')
        return real_run(cmd, **kwargs)

    monkeypatch.setattr(claude.subprocess, "run", run)

    result, executed = run_claude(monkeypatch, version_dir)

    assert executed, result.output


def test_claude_fails_when_the_agent_container_does_not_start(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    version_dir = make_version_dir(tmp_path / "mv")
    (tmp_path / "mv" / ".worktree-source").mkdir()
    docker = FakeDocker(monkeypatch)

    def run(cmd: list[str], **_: object) -> subprocess.CompletedProcess[str]:
        docker.commands.append(cmd)
        return subprocess.CompletedProcess(cmd, 1, "", "network otk-dev not found")

    monkeypatch.setattr(claude.subprocess, "run", run)

    result, executed = run_claude(monkeypatch, version_dir)

    assert result.exit_code == 1
    assert not executed
    assert "otk-19.0-agent" in result.output
    assert "network otk-dev not found" in result.output


def make_multiverse(tmp_path: Path, *versions: str) -> Path:
    """Lay out a multiverse with these version directories."""
    multiverse_dir = tmp_path / "mv"
    (multiverse_dir / ".worktree-source").mkdir(parents=True)
    for version in versions:
        make_version_dir(multiverse_dir, version)
    return multiverse_dir


def container_of(executed: list[str] | None) -> str | None:
    """Get the container a `docker exec` command runs in."""
    return executed[executed.index("--workdir") + 2] if executed else None


def test_claude_at_the_root_of_the_multiverse_uses_the_newest_version(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    multiverse_dir = make_multiverse(tmp_path, "18.0", "saas-19.2", "19.0")
    FakeDocker(monkeypatch)

    result, executed = run_claude(monkeypatch, multiverse_dir)

    assert container_of(executed) == "otk-saas-19.2-agent", result.output
    assert executed
    assert executed[executed.index("--workdir") + 1] == str(multiverse_dir)


def test_claude_runs_in_the_version_you_choose_in_the_folder_you_are_in(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    multiverse_dir = make_multiverse(tmp_path, "18.0", "19.0")
    docker = FakeDocker(monkeypatch)

    result, executed = run_claude(monkeypatch, multiverse_dir / "19.0" / "odoo", "--version", "18.0", "--resume")

    assert container_of(executed) == "otk-18.0-agent", result.output
    assert executed
    assert executed[executed.index("--workdir") + 1] == str(multiverse_dir / "19.0" / "odoo")
    assert executed[-1] == "--resume"
    assert docker.images == ["18.0"]


@pytest.mark.parametrize(
    ("where", "args", "message"),
    [
        ("outside", (), "inside an Odoo Multiverse"),
        ("mv", ("--version", "17.0"), "no version directory 17.0"),
        ("mv/.worktree-source", (), "no version directory in"),
        ("mv/saas-99.9", (), "Odoo saas-99.9 isn't supported by Runbot"),
    ],
)
def test_claude_fails_when_there_is_no_agent_container_to_run_in(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, where: str, args: tuple[str, ...], message: str
) -> None:
    make_multiverse(tmp_path)
    (tmp_path / "mv" / "saas-99.9").mkdir()
    (tmp_path / "outside").mkdir()
    docker = FakeDocker(monkeypatch)

    result, executed = run_claude(monkeypatch, tmp_path / where, *args)

    assert result.exit_code == 1
    assert not executed
    assert message in " ".join(result.output.split())
    assert not docker.commands


def test_claude_fails_when_the_container_cannot_mount_the_multiverse_at_its_path(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    multiverse_dir = make_multiverse(tmp_path, "19.0")
    # The multiverse is inside the home folder of the container, where its volumes are.
    monkeypatch.setattr(runtime, "HOME", str(tmp_path))
    docker = FakeDocker(monkeypatch)

    result, executed = run_claude(monkeypatch, multiverse_dir / "19.0")

    assert result.exit_code == 1
    assert not executed
    assert "the container needs that path itself" in " ".join(result.output.split())
    assert not docker.commands


@pytest.mark.parametrize(
    ("stdin", "stdout", "terminal"), [(True, True, True), (True, False, False), (False, True, False)]
)
def test_otk_runs_in_a_terminal_when_it_reads_from_and_writes_to_one(
    monkeypatch: pytest.MonkeyPatch, *, stdin: bool, stdout: bool, terminal: bool
) -> None:
    monkeypatch.setattr(claude.sys.stdin, "isatty", lambda: stdin)
    monkeypatch.setattr(claude.sys.stdout, "isatty", lambda: stdout)

    assert claude.is_terminal() is terminal


def test_claude_in_a_terminal_gets_one_in_the_container(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    multiverse_dir = make_multiverse(tmp_path, "19.0")
    FakeDocker(monkeypatch, terminal=True)
    monkeypatch.setenv("TERM", "xterm-256color")
    monkeypatch.setenv("COLORTERM", "truecolor")

    _, executed = run_claude(monkeypatch, multiverse_dir / "19.0")

    assert executed
    assert executed[:4] == ["docker", "exec", "--interactive", "--tty"]
    # Claude shows the colors your terminal has.
    assert option(executed, "--env") == ["TERM=xterm-256color", "COLORTERM=truecolor"]


def test_claude_checks_for_the_latest_claude_code_once_a_day(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    multiverse_dir = make_multiverse(tmp_path, "19.0")
    docker = FakeDocker(monkeypatch)

    run_claude(monkeypatch, multiverse_dir / "19.0")
    _, executed = run_claude(monkeypatch, multiverse_dir / "19.0")

    # In the image of the version, for the architecture the agent container runs.
    assert docker.installs == [("dylankiss/odoo-dev:19.0", "arm64")]
    assert executed

    checked = tmp_path / "xdg-state" / "odoo-toolkit" / "claude-code-checked"
    a_day_ago = time.time() - CHECK_INTERVAL - 1
    os.utime(checked, (a_day_ago, a_day_ago))
    run_claude(monkeypatch, multiverse_dir / "19.0")

    assert len(docker.installs) == 2


def test_claude_runs_the_claude_code_it_has_when_it_cannot_check_for_a_newer_one(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    multiverse_dir = make_multiverse(tmp_path, "19.0")
    # Like one `otk dev pull` installed before `otk dev claude` checked anything.
    FakeDocker(monkeypatch, install_fails=True, installed=True)

    result, executed = run_claude(monkeypatch, multiverse_dir / "19.0")

    assert executed, result.output
    assert "Could not resolve host" in result.output


def test_claude_fails_when_it_cannot_install_claude_code(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    multiverse_dir = make_multiverse(tmp_path, "19.0")
    docker = FakeDocker(monkeypatch, install_fails=True)

    result, executed = run_claude(monkeypatch, multiverse_dir / "19.0")

    assert result.exit_code == 1
    assert not executed
    assert "Could not resolve host" in result.output
    assert not docker.runs()
