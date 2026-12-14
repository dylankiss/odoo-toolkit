import json
import os
import subprocess
import time
from dataclasses import dataclass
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


@dataclass
class FakeContainer:
    """An agent container Docker has, with what `otk` reads of it."""

    running: bool
    labels: dict[str, str]
    image_id: str
    network_id: str


class FakeDocker:
    """Stand in for Docker, with the agent containers that exist, the network and the build of the image."""

    def __init__(
        self,
        monkeypatch: pytest.MonkeyPatch,
        *,
        terminal: bool = False,
        install_fails: bool = False,
        installed: bool = False,
    ) -> None:
        self.containers: dict[str, FakeContainer] = {}
        self.network_id = "network-1"
        self.image_id = "sha256:build-1"
        self.install_fails = install_fails
        # Whether the volume has a Claude Code already.
        self.installed = installed
        self.commands: list[list[str]] = []
        self.installs: list[tuple[str, str]] = []
        # The versions of Claude Code in the volume, and the ones installed on request, like the extension's.
        self.versions: set[str] = set()
        self.version_installs: list[tuple[str, str, str]] = []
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

    def install_claude_code(self, image: str, *, arch: str, version: str | None = None) -> tuple[str, bool]:
        if self.install_fails:
            msg = "curl: (6) Could not resolve host: claude.ai"
            raise ClaudeCodeInstallError(msg)
        if version:
            self.version_installs.append((image, arch, version))
            new = version not in self.versions
            self.versions.add(version)
            return version, new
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

    def removals(self) -> list[list[str]]:
        return [cmd for cmd in self.commands if cmd[:2] == ["docker", "rm"] or cmd[:3] == ["docker", "image", "rm"]]

    def run(self, cmd: list[str], **_: object) -> subprocess.CompletedProcess[str]:
        self.commands.append(cmd)
        match cmd[:3]:
            case ["docker", "container", "inspect"]:
                name = cmd[-1]
                if not (container := self.containers.get(name)):
                    return subprocess.CompletedProcess(cmd, 1, "", f"Error: No such container: {name}")
                info = {
                    "State": {"Running": container.running},
                    "Config": {"Labels": container.labels},
                    "Image": container.image_id,
                    "NetworkSettings": {"Networks": {"otk-dev": {"NetworkID": container.network_id}}},
                }
                assert option(cmd, "--format") == ["{{json .}}"]
                return subprocess.CompletedProcess(cmd, 0, json.dumps(info), "")
            case ["docker", "network", "inspect"]:
                return subprocess.CompletedProcess(cmd, 0, f"{self.network_id}\n", "")
            case ["docker", "image", "inspect"]:
                return subprocess.CompletedProcess(cmd, 0, f"{self.image_id}\n", "")
            case ["docker", "run", *_]:
                labels = dict(label.split("=", 1) for label in option(cmd, "--label"))
                container = FakeContainer(
                    running=True, labels=labels, image_id=self.image_id, network_id=self.network_id
                )
                self.containers[cmd[cmd.index("--name") + 1]] = container
            case ["docker", "exec", name] if cmd[3:5] == ["test", "-x"]:
                assert self.containers[name].running
                version = cmd[5].removeprefix("/opt/claude-code/versions/")
                return subprocess.CompletedProcess(cmd, 0 if version in self.versions else 1, "", "")
            case ["docker", "start", name]:
                self.containers[name].running = True
            case ["docker", "rm", name]:
                del self.containers[name]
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
    docker = FakeDocker(monkeypatch)
    run_claude(monkeypatch, version_dir)
    docker.containers["otk-19.0-agent"].running = running
    docker.commands.clear()

    _, executed = run_claude(monkeypatch, version_dir)

    assert not docker.runs()
    assert not docker.removals()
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
            real_run(cmd, **kwargs)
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


def idle_stop_of(create: list[str]) -> str:
    """Get how long, in seconds, the idle watcher of a created agent container lets it run with nothing in it."""
    main = create[-1]
    assert "idle_watcher.py" in main
    return main.rsplit(" ", 1)[-1]


@pytest.mark.parametrize(
    ("config", "idle_stop"),
    [
        ("", "900"),
        ('[agent_container]\nidle_stop = "5m"\n', "300"),
        ('[agent_container]\nidle_stop = "1h30m"\n', "5400"),
        ("[agent_container]\nidle_stop = 0\n", "0"),
    ],
)
def test_the_idle_watcher_is_the_main_process_of_the_agent_container(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, config: str, idle_stop: str
) -> None:
    multiverse_dir = make_multiverse(tmp_path, "19.0")
    (multiverse_dir / "multiverse.toml").write_text(config)
    docker = FakeDocker(monkeypatch)

    result, _ = run_claude(monkeypatch, multiverse_dir / "19.0")

    [create] = docker.runs()
    assert idle_stop_of(create) == idle_stop
    assert "⚠" not in result.output
    # It's read-only, outside the multiverse.
    watcher = tmp_path / "xdg-state" / "odoo-toolkit" / "agent" / "19.0" / "idle_watcher.py"
    assert f"source={watcher},target=/opt/otk/idle_watcher.py,type=bind,readonly" in option(create, "--mount")
    assert "def check_idle" in watcher.read_text()


def test_an_invalid_idle_stop_falls_back_to_the_default(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    multiverse_dir = make_multiverse(tmp_path, "19.0")
    (multiverse_dir / "multiverse.toml").write_text('[agent_container]\nidle_stop = "soon"\n')
    docker = FakeDocker(monkeypatch)

    result, _ = run_claude(monkeypatch, multiverse_dir / "19.0")

    [create] = docker.runs()
    assert idle_stop_of(create) == "900"
    assert "idle_stop" in result.output


def test_a_devcontainer_table_is_still_read_with_a_warning(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    (tmp_path / "claude" / "skills").mkdir(parents=True)
    (tmp_path / "claude" / "agents").mkdir()
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "claude"))
    multiverse_dir = make_multiverse(tmp_path, "19.0")
    (multiverse_dir / "multiverse.toml").write_text(
        '[devcontainer]\nclaude_mounts = ["skills"]\nextensions = ["odoo.odoo"]\n'
        '[devcontainer.settings]\n"editor.tabSize" = 2\n'
    )
    docker = FakeDocker(monkeypatch)

    result, executed = run_claude(monkeypatch, multiverse_dir / "19.0")

    assert executed, result.output
    [create] = docker.runs()
    mounts = option(create, "--mount")
    assert f"source={tmp_path / 'claude' / 'skills'},target=/home/odoo/.claude/skills,type=bind,readonly" in mounts
    assert not [mount for mount in mounts if "agents" in mount]
    output = " ".join(result.output.split())
    assert "Rename [devcontainer] to [agent_container]" in output
    assert "extensions and settings" in output


def test_an_agent_container_table_wins_over_a_devcontainer_table(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    multiverse_dir = make_multiverse(tmp_path, "19.0")
    (multiverse_dir / "multiverse.toml").write_text(
        '[agent_container]\nidle_stop = "5m"\n[devcontainer]\nidle_stop = "1h"\n'
    )
    docker = FakeDocker(monkeypatch)

    result, executed = run_claude(monkeypatch, multiverse_dir / "19.0")

    assert executed, result.output
    [create] = docker.runs()
    assert idle_stop_of(create) == "300"
    assert "[devcontainer] in" in result.output
    assert "is ignored, since there is an [agent_container] table" in " ".join(result.output.split())


def test_an_agent_container_docker_describes_unreadably_is_created_again(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    multiverse_dir = make_multiverse(tmp_path, "19.0")
    docker = FakeDocker(monkeypatch)
    run = docker.run

    def run_with_unreadable_inspect(cmd: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        if cmd[:3] == ["docker", "container", "inspect"]:
            docker.commands.append(cmd)
            return subprocess.CompletedProcess(cmd, 0, "{}", "")
        return run(cmd, **kwargs)

    monkeypatch.setattr(claude.subprocess, "run", run_with_unreadable_inspect)

    result, executed = run_claude(monkeypatch, multiverse_dir / "19.0")

    assert executed, result.output
    assert len(docker.runs()) == 1


def make_stopped_agent_container(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> tuple[Path, FakeDocker]:
    """Lay out a multiverse whose agent container of 19.0 was created, and stopped since."""
    multiverse_dir = make_multiverse(tmp_path, "19.0")
    docker = FakeDocker(monkeypatch)
    run_claude(monkeypatch, multiverse_dir / "19.0")
    docker.containers["otk-19.0-agent"].running = False
    docker.commands.clear()
    return multiverse_dir, docker


def test_a_stopped_agent_container_with_a_changed_specification_is_recreated(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    multiverse_dir, docker = make_stopped_agent_container(monkeypatch, tmp_path)
    (multiverse_dir / "multiverse.toml").write_text('[agent_container]\nidle_stop = "5m"\n')

    result, executed = run_claude(monkeypatch, multiverse_dir / "19.0")

    assert executed, result.output
    assert docker.removals() == [["docker", "rm", "otk-19.0-agent"]]
    [create] = docker.runs()
    assert idle_stop_of(create) == "300"


def test_a_stopped_agent_container_on_a_replaced_network_is_recreated(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    multiverse_dir, docker = make_stopped_agent_container(monkeypatch, tmp_path)
    # Like after `otk dev stop --all`.
    docker.network_id = "network-2"

    result, executed = run_claude(monkeypatch, multiverse_dir / "19.0")

    assert executed, result.output
    assert docker.removals() == [["docker", "rm", "otk-19.0-agent"]]
    assert docker.containers["otk-19.0-agent"].network_id == "network-2"


def test_a_stopped_agent_container_from_an_earlier_build_is_recreated_and_the_build_removed(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    multiverse_dir, docker = make_stopped_agent_container(monkeypatch, tmp_path)
    # Like after `otk dev pull`.
    docker.image_id = "sha256:build-2"

    result, executed = run_claude(monkeypatch, multiverse_dir / "19.0")

    assert executed, result.output
    # The earlier build only took space, since only the container kept it.
    assert docker.removals() == [["docker", "rm", "otk-19.0-agent"], ["docker", "image", "rm", "sha256:build-1"]]
    assert docker.containers["otk-19.0-agent"].image_id == "sha256:build-2"


def test_a_running_agent_container_is_never_recreated(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    multiverse_dir, docker = make_stopped_agent_container(monkeypatch, tmp_path)
    docker.containers["otk-19.0-agent"].running = True
    docker.image_id = "sha256:build-2"
    (multiverse_dir / "multiverse.toml").write_text('[agent_container]\nidle_stop = "5m"\n')

    result, executed = run_claude(monkeypatch, multiverse_dir / "19.0")

    assert executed, result.output
    assert not docker.removals()
    assert not docker.runs()
    # You're told why your change isn't there yet, and when it will be.
    output = " ".join(result.output.split())
    assert "otk-19.0-agent" in output
    assert "recreated once nothing runs in it anymore" in output
