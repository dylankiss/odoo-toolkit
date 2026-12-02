import json
import os
import subprocess
from pathlib import Path
from typing import IO, Any

import pytest
from typer.testing import CliRunner, Result

from odoo_toolkit.dev import forwarder as dev_forwarder
from odoo_toolkit.dev import run as dev_run
from odoo_toolkit.main import app
from odoo_toolkit.mv.config import MULTIVERSE_CONFIG_DIR
from odoo_toolkit.versions import OdooVersion
from tests.dev.test_claude import Executed, FakeDocker, option
from tests.mv.conftest import make_version_dir


class FakeForwarder:
    """The `docker run` of a forwarder, which runs as long as its input is open, or fails with an error."""

    def __init__(self, cmd: list[str], *, error: str | None = None, **kwargs: Any) -> None:  # noqa: ANN401
        self.cmd = cmd
        self.kwargs = kwargs
        read, write = os.pipe()
        os.close(read)
        self.stdin: IO[bytes] = os.fdopen(write, "wb")
        self.returncode: int | None = None
        if error:
            kwargs["stderr"].write(error.encode())
            self.returncode = 125

    def kill(self) -> None:
        pass

    def poll(self) -> int | None:
        return self.returncode


def _ignore(_: object) -> None:
    pass


def _always_free(_: int) -> bool:
    return True


class FakeRunDocker(FakeDocker):
    """Docker for `otk dev run` and `otk dev shell`, which also starts forwarders in the background."""

    def __init__(
        self, monkeypatch: pytest.MonkeyPatch, *, forwarder_error: str | None = None, forwarder_delay: int = 0
    ) -> None:
        super().__init__(monkeypatch, installed=True)
        self.forwarder_error = forwarder_error
        # How many checks a forwarder takes to be created, before it can join the network of the agent container.
        self.forwarder_delay = forwarder_delay
        self.waits = 0
        self.forwarders: list[FakeForwarder] = []
        # Whether the input of each forwarder is passed on to the process that replaced `otk`.
        self.inherited: list[bool] = []
        monkeypatch.setattr(dev_run, "check_docker", lambda: None)
        monkeypatch.setattr(dev_run, "ensure_image", self.ensure_image)
        monkeypatch.setattr(dev_run, "start_services", self.start_services)
        monkeypatch.setattr(dev_run, "notify_outdated_images", _ignore)
        monkeypatch.setattr(dev_run, "get_native_arch", lambda: "arm64")
        monkeypatch.setattr(dev_run, "is_port_free", _always_free)
        monkeypatch.setattr(subprocess, "Popen", self.popen)
        monkeypatch.setattr(dev_forwarder.time, "sleep", self.sleep)

    def sleep(self, _: float) -> None:
        self.waits += 1

    def ensure_image(self, version: OdooVersion, *, build: bool, arch: str, pull: bool = False) -> None:  # noqa: ARG002
        super().ensure_image(version, build=build, arch=arch)

    def start_services(self, db_port: int | None = None) -> None:  # noqa: ARG002
        super().start_services()

    def popen(self, cmd: list[str], **kwargs: Any) -> FakeForwarder:  # noqa: ANN401
        self.commands.append(cmd)
        forwarder = FakeForwarder(cmd, error=self.forwarder_error, **kwargs)
        self.forwarders.append(forwarder)
        return forwarder

    def run(self, cmd: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        forwarders = {forwarder.cmd[forwarder.cmd.index("--name") + 1]: forwarder for forwarder in self.forwarders}
        if cmd[:3] == ["docker", "network", "connect"] and self.waits < self.forwarder_delay:
            self.commands.append(cmd)
            return subprocess.CompletedProcess(cmd, 1, "", f"Error: No such container: {cmd[-1]}")
        if cmd[:3] == ["docker", "container", "inspect"] and (forwarder := forwarders.get(cmd[-1])):
            self.commands.append(cmd)
            running = "false" if forwarder.returncode is not None else "true"
            return subprocess.CompletedProcess(cmd, 0, f"{running}\n", "")
        return super().run(cmd, **kwargs)

    def execvp(self, file: str, args: list[str]) -> None:
        self.inherited = [os.get_inheritable(forwarder.stdin.fileno()) for forwarder in self.forwarders]
        super().execvp(file, args)


def run_otk(monkeypatch: pytest.MonkeyPatch, cwd: Path, *args: str) -> tuple[Result, list[str] | None]:
    """Run `otk` in a folder, and get the command it replaced its process with, if any."""
    monkeypatch.chdir(cwd)
    monkeypatch.setenv("PWD", str(cwd))
    result = CliRunner().invoke(app, list(args))
    executed = result.exception.command if isinstance(result.exception, Executed) else None
    return result, executed


@pytest.fixture
def version_dir(tmp_path: Path) -> Path:
    version_dir = make_version_dir(tmp_path / "mv")
    (tmp_path / "mv" / ".worktree-source").mkdir()
    return version_dir


def test_a_restricted_odoo_runs_in_the_agent_container_with_the_options_of_the_odoo_container(
    monkeypatch: pytest.MonkeyPatch, version_dir: Path
) -> None:
    docker = FakeRunDocker(monkeypatch)

    result, executed = run_otk(
        monkeypatch, version_dir / "odoo", "dev", "run", "--restricted", "--port", "8070", "--", "-d", "mydb"
    )

    assert executed, result.output
    # The agent container is created first, on the network with no route out.
    [create] = [cmd for cmd in docker.runs() if "--detach" in cmd]
    assert create[create.index("--name") + 1] == "otk-19.0-agent"
    assert option(create, "--network") == ["otk-dev"]
    # Odoo runs in it, with the addons path and the shared services of an Odoo container, on the port of your machine.
    assert executed[:2] == ["docker", "exec"]
    assert option(executed, "--workdir") == [str(version_dir)]
    container = executed.index("otk-19.0-agent")
    assert executed[container + 1 :] == [
        str(version_dir / "odoo" / "odoo-bin"),
        f"--addons-path={version_dir / 'enterprise'},{version_dir / 'odoo' / 'addons'}",
        "--db_host=otk-postgres",
        "--db_user=odoo",
        "--db_password=odoo",
        "--http-interface=0.0.0.0",
        "--http-port=8070",
        "--smtp=otk-mailpit",
        "--smtp-port=1025",
        "--data-dir=/home/odoo/.local/share/Odoo",
        "--limit-time-cpu=99999",
        "--limit-time-real=99999",
        "-d",
        "mydb",
    ]
    assert "starting Odoo 19.0 (arm64) on http://localhost:8070" in result.output


def test_a_restricted_odoo_is_published_on_your_machine_for_as_long_as_it_runs(
    monkeypatch: pytest.MonkeyPatch, version_dir: Path
) -> None:
    docker = FakeRunDocker(monkeypatch)

    _, executed = run_otk(monkeypatch, version_dir, "dev", "run", "--restricted", "--debug", "--debug-port", "5679")

    assert executed
    # One forwarder publishes Odoo and the debugger on your machine only, and reaches the agent container on its
    # network.
    [forwarder] = docker.forwarders
    name = forwarder.cmd[forwarder.cmd.index("--name") + 1]
    assert forwarder.cmd[:2] == ["docker", "run"]
    assert option(forwarder.cmd, "--publish") == ["127.0.0.1:8069:8069", "127.0.0.1:5679:5679"]
    assert option(forwarder.cmd, "--network") == ["otk"]
    assert ["docker", "network", "connect", "otk-dev", name] in docker.commands
    # It's removed once its input closes, which the process that replaced `otk` holds until Odoo stops.
    assert {"--rm", "--interactive"} <= set(forwarder.cmd)
    assert docker.inherited == [True]
    # The debugger listens on the same port in the agent container, where other Odoos may run.
    launcher = executed[executed.index("-c") + 1]
    assert "debugpy.listen(('0.0.0.0', 5679))" in launcher


def test_a_restricted_odoo_waits_for_its_forwarder_to_be_created(
    monkeypatch: pytest.MonkeyPatch, version_dir: Path
) -> None:
    docker = FakeRunDocker(monkeypatch, forwarder_delay=2)

    result, executed = run_otk(monkeypatch, version_dir, "dev", "run", "--restricted")

    assert executed, result.output
    assert docker.waits == 2
    assert docker.inherited == [True]


def test_a_restricted_odoo_gets_your_environment_variables(monkeypatch: pytest.MonkeyPatch, version_dir: Path) -> None:
    FakeRunDocker(monkeypatch)

    _, executed = run_otk(monkeypatch, version_dir, "dev", "run", "--restricted", "-e", "A=1", "-e", "B=2,3")

    assert executed
    assert option(executed, "--env") == ["A=1", "B=2,3"]


@pytest.mark.parametrize(
    ("args", "message"),
    [
        (["-v", "/etc:/etc/odoo"], "--volume can't be used with --restricted"),
        (["--platform", "amd64"], "--platform amd64 can't be used with --restricted"),
    ],
)
def test_a_restricted_odoo_refuses_what_the_agent_container_cannot_change(
    monkeypatch: pytest.MonkeyPatch, version_dir: Path, args: list[str], message: str
) -> None:
    docker = FakeRunDocker(monkeypatch)

    result, executed = run_otk(monkeypatch, version_dir, "dev", "run", "--restricted", *args)

    assert not executed
    assert result.exit_code == 1
    assert message in " ".join(result.output.split())
    assert not docker.runs()


def test_a_restricted_odoo_runs_the_architecture_of_this_machine(
    monkeypatch: pytest.MonkeyPatch, version_dir: Path
) -> None:
    FakeRunDocker(monkeypatch)

    _, executed = run_otk(monkeypatch, version_dir, "dev", "run", "--restricted", "--platform", "arm64")

    assert executed


def test_a_restricted_shell_opens_in_the_agent_container(monkeypatch: pytest.MonkeyPatch, version_dir: Path) -> None:
    docker = FakeRunDocker(monkeypatch)

    result, executed = run_otk(monkeypatch, version_dir / "odoo", "dev", "shell", "--restricted")

    assert executed, result.output
    assert docker.services_started == 1
    assert [cmd[cmd.index("--name") + 1] for cmd in docker.runs()] == ["otk-19.0-agent"]
    assert executed == [
        "docker", "exec", "--interactive", "--workdir", str(version_dir), "otk-19.0-agent", "bash",
    ]  # fmt: skip
    # Nothing is published for a shell.
    assert not docker.forwarders


@pytest.mark.parametrize("command", ["run", "shell"])
def test_the_help_of_restricted_says_what_it_isolates(command: str) -> None:
    result = CliRunner().invoke(app, ["dev", command, "--help"], env={"COLUMNS": "200"})

    help_text = " ".join(result.output.replace("│", " ").split())
    assert "only reaches the allowed domains" in help_text
    assert "not Claude Code's sandbox" in help_text


def test_the_attach_configuration_of_visual_studio_code_reaches_a_restricted_debugger(
    monkeypatch: pytest.MonkeyPatch, version_dir: Path
) -> None:
    docker = FakeRunDocker(monkeypatch)
    launch = json.loads((MULTIVERSE_CONFIG_DIR / ".vscode" / "launch.json").read_text())
    [attach] = [config for config in launch["configurations"] if config["name"] == "Odoo: attach to the debugger"]

    _, executed = run_otk(monkeypatch, version_dir, "dev", "run", "--restricted", "--debug")

    assert executed
    # It needs no path mappings, since Odoo runs from the same paths as on your machine.
    assert "pathMappings" not in attach
    assert str(version_dir / "odoo" / "odoo-bin") in executed
    [forwarder] = docker.forwarders
    assert f"127.0.0.1:{attach['connect']['port']}:5678" in option(forwarder.cmd, "--publish")


def test_a_restricted_odoo_does_not_start_when_it_cannot_be_published(
    monkeypatch: pytest.MonkeyPatch, version_dir: Path
) -> None:
    FakeRunDocker(monkeypatch, forwarder_error="Bind for 127.0.0.1:8069 failed: port is already allocated")

    result, executed = run_otk(monkeypatch, version_dir, "dev", "run", "--restricted")

    assert not executed
    assert result.exit_code == 1
    assert "Publishing Odoo on your machine failed" in result.output
    assert "port is already allocated" in result.output
