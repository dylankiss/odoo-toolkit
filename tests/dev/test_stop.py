import subprocess
from pathlib import Path

import pytest
from typer.testing import CliRunner, Result

from odoo_toolkit.dev import stop
from odoo_toolkit.main import app
from tests.mv.conftest import make_version_dir

# The running containers of the toolkit, with their version and role labels.
CONTAINERS = {
    "otk-19.0-8069": ("19.0", "run"),
    "otk-18.0-8070": ("18.0", "run"),
    "otk-19.0-shell-1": ("19.0", "shell"),
    "otk-19.0-agent": ("19.0", "agent"),
    "otk-18.0-agent": ("18.0", "agent"),
}


class FakeDocker:
    """Answer the `docker ps` of `otk dev stop` from the running containers, and remember what it stops."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.stopped: list[str] = []
        monkeypatch.setattr(stop.subprocess, "run", self.run)
        monkeypatch.setattr(stop, "check_docker", lambda: None)
        monkeypatch.setattr(stop, "stop_services", lambda: None)

    def run(self, cmd: list[str], **_: object) -> subprocess.CompletedProcess[str]:
        if cmd[:2] == ["docker", "ps"]:
            filters = [cmd[i + 1] for i, arg in enumerate(cmd) if arg == "--filter"]
            names = [
                name
                for name, (version, role) in CONTAINERS.items()
                if all(f.endswith((".version", f".version={version}", f".role={role}")) for f in filters)
            ]
            return subprocess.CompletedProcess(cmd, 0, "\n".join(names), "")
        if cmd[:2] == ["docker", "stop"]:
            self.stopped += cmd[2:]
        return subprocess.CompletedProcess(cmd, 0, "", "")


def run_stop(monkeypatch: pytest.MonkeyPatch, cwd: Path, *args: str) -> Result:
    monkeypatch.chdir(cwd)
    monkeypatch.setenv("PWD", str(cwd))
    return CliRunner().invoke(app, ["dev", "stop", *args])


def test_stop_stops_odoo_and_the_agent_containers(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    docker = FakeDocker(monkeypatch)

    result = run_stop(monkeypatch, tmp_path)

    assert result.exit_code == 0, result.output
    # Your shells keep running.
    assert sorted(docker.stopped) == ["otk-18.0-8070", "otk-18.0-agent", "otk-19.0-8069", "otk-19.0-agent"]


def test_stop_in_a_version_directory_stops_the_containers_of_that_version(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    version_dir = make_version_dir(tmp_path / "mv")
    (tmp_path / "mv" / ".worktree-source").mkdir()
    docker = FakeDocker(monkeypatch)

    result = run_stop(monkeypatch, version_dir)

    assert result.exit_code == 0, result.output
    assert sorted(docker.stopped) == ["otk-19.0-8069", "otk-19.0-agent"]


def test_stop_with_a_port_only_stops_that_odoo(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    docker = FakeDocker(monkeypatch)

    result = run_stop(monkeypatch, tmp_path, "--port", "8070")

    assert result.exit_code == 0, result.output
    assert docker.stopped == ["otk-18.0-8070"]


def test_stop_all_stops_every_container_of_the_toolkit_and_the_services(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    version_dir = make_version_dir(tmp_path / "mv")
    (tmp_path / "mv" / ".worktree-source").mkdir()
    docker = FakeDocker(monkeypatch)

    # Inside a version directory too, it stops the containers of every version.
    result = run_stop(monkeypatch, version_dir, "--all")

    assert result.exit_code == 0, result.output
    assert sorted(docker.stopped) == sorted(CONTAINERS)
    assert "Stopped PostgreSQL, Mailpit and pgAdmin." in result.output


def test_stop_says_when_nothing_runs(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    version_dir = make_version_dir(tmp_path / "mv", "17.0")
    (tmp_path / "mv" / ".worktree-source").mkdir()
    docker = FakeDocker(monkeypatch)

    result = run_stop(monkeypatch, version_dir)

    assert result.exit_code == 0, result.output
    assert docker.stopped == []
    assert "No Odoo or agent container is running for 17.0." in result.output
