import os
import subprocess
import sys
from pathlib import Path

import pytest

from odoo_toolkit import claude_wrapper
from tests.dev.test_claude import Executed, FakeDocker, make_multiverse, option

EXTENSION_DIR = "/Users/me/.vscode/extensions/anthropic.claude-code-2.1.333-darwin-arm64"
EXTENSION_BINARY = f"{EXTENSION_DIR}/resources/native-binary/claude"


def run_wrapper(monkeypatch: pytest.MonkeyPatch, cwd: Path, *args: str) -> list[str]:
    """Run the wrapper like the extension does, in a folder, and get the command it replaced its process with."""
    monkeypatch.chdir(cwd)
    monkeypatch.setenv("PWD", str(cwd))
    with pytest.raises(Executed) as executed:
        claude_wrapper.main(["otk-claude-wrapper", EXTENSION_BINARY, *args])
    return executed.value.command


@pytest.mark.parametrize("where", ["outside", "/"])
def test_the_wrapper_runs_the_extensions_own_claude_outside_the_multiverse(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, where: str
) -> None:
    make_multiverse(tmp_path, "19.0")
    (tmp_path / "outside").mkdir()
    docker = FakeDocker(monkeypatch)

    executed = run_wrapper(monkeypatch, tmp_path / where, "--claude-in-chrome-mcp", "--input-format", "stream-json")

    assert executed == [EXTENSION_BINARY, "--claude-in-chrome-mcp", "--input-format", "stream-json"]
    assert not docker.commands


@pytest.mark.parametrize("argv", [["otk-claude-wrapper"], []])
def test_the_wrapper_needs_the_extensions_claude(capsys: pytest.CaptureFixture[str], argv: list[str]) -> None:
    with pytest.raises(SystemExit) as exited:
        claude_wrapper.main(argv)

    assert exited.value.code == 2
    assert capsys.readouterr().err == "Usage: otk-claude-wrapper <claude binary> [args...]\n"


@pytest.fixture
def extension_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """Set the environment the extension runs Claude with, and nothing else of it, like the one of this test run."""
    for name in list(os.environ):
        if name.startswith(("CLAUDE_CODE_", "CLAUDE_AGENT_")) or name == "MCP_CONNECTION_NONBLOCKING":
            monkeypatch.delenv(name)
    monkeypatch.setenv("CLAUDE_CODE_ENTRYPOINT", "claude-vscode")
    monkeypatch.setenv("CLAUDE_AGENT_SDK_VERSION", "0.2.100")
    monkeypatch.setenv("MCP_CONNECTION_NONBLOCKING", "true")
    monkeypatch.setenv("CLAUDE_CODE_SSE_PORT", "12345")
    monkeypatch.setenv("ANTHROPIC_LOG", "debug")


@pytest.mark.usefixtures("extension_env")
def test_the_wrapper_runs_claude_in_the_agent_container_of_the_windows_version(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    multiverse_dir = make_multiverse(tmp_path, "18.0", "19.0")
    docker = FakeDocker(monkeypatch)
    docker.versions.add("2.1.333")

    executed = run_wrapper(
        monkeypatch, multiverse_dir / "19.0", "--input-format", "stream-json", "--permission-prompt-tool=stdio"
    )

    assert "otk-19.0-agent" in docker.containers
    # In the same folder, with the extension's variables, by name so their values stay out of the command line, and
    # the extension's version of Claude Code, which has the flags the extension uses.
    assert executed == [
        "docker", "exec", "--interactive", "--workdir", str(multiverse_dir / "19.0"),
        "--env", "CLAUDE_AGENT_SDK_VERSION", "--env", "CLAUDE_CODE_ENTRYPOINT", "--env", "CLAUDE_CODE_SSE_PORT",
        "--env", "MCP_CONNECTION_NONBLOCKING",
        "otk-19.0-agent", "/opt/claude-code/versions/2.1.333", "--input-format", "stream-json",
        "--permission-prompt-tool=stdio",
    ]  # fmt: skip
    # Not the latest one, which the extension doesn't need.
    assert not docker.installs
    assert not docker.version_installs


@pytest.mark.usefixtures("extension_env")
def test_the_wrapper_installs_the_extensions_version_of_claude_code_first(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    multiverse_dir = make_multiverse(tmp_path, "19.0")
    docker = FakeDocker(monkeypatch)
    docker.versions.add("2.1.400")

    executed = run_wrapper(monkeypatch, multiverse_dir / "19.0" / "odoo")

    # In the image of the version, for the architecture the agent container runs.
    assert docker.version_installs == [("dylankiss/odoo-dev:19.0", "arm64", "2.1.333")]
    assert executed[-1] == "/opt/claude-code/versions/2.1.333"
    assert executed[executed.index("--workdir") + 1] == str(multiverse_dir / "19.0" / "odoo")


@pytest.mark.usefixtures("extension_env")
def test_the_wrapper_fails_when_it_cannot_install_the_extensions_version(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    multiverse_dir = make_multiverse(tmp_path, "19.0")
    FakeDocker(monkeypatch, install_fails=True)
    monkeypatch.chdir(multiverse_dir / "19.0")
    monkeypatch.setenv("PWD", str(multiverse_dir / "19.0"))

    with pytest.raises(SystemExit) as exited:
        claude_wrapper.main(["otk-claude-wrapper", EXTENSION_BINARY])

    assert exited.value.code == 1
    error = " ".join(capsys.readouterr().err.split())
    assert "Claude Code 2.1.333" in error
    assert "Could not resolve host" in error


@pytest.mark.usefixtures("extension_env")
def test_the_wrapper_at_the_root_of_the_multiverse_uses_the_default_version(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    multiverse_dir = make_multiverse(tmp_path, "18.0", "saas-19.2", "19.0")
    docker = FakeDocker(monkeypatch)
    docker.versions.add("2.1.333")

    executed = run_wrapper(monkeypatch, multiverse_dir, "--resume")

    assert executed[-3:] == [
        "otk-saas-19.2-agent", "/opt/claude-code/versions/2.1.333", "--resume",
    ]  # fmt: skip
    assert executed[executed.index("--workdir") + 1] == str(multiverse_dir)


def test_the_wrapper_only_imports_the_standard_library_outside_the_multiverse() -> None:
    # It starts before every conversation of every window, so it starts fast.
    code = (
        "import sys, odoo_toolkit.claude_wrapper; "
        "print(sorted(m for m in ('typer', 'click', 'rich', 'requests', 'odoo_toolkit.dev') if m in sys.modules))"
    )
    result = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True)

    assert result.stdout.strip() == "[]"


@pytest.mark.usefixtures("extension_env")
def test_the_wrapper_keeps_the_containers_own_settings_and_your_credentials_out(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    multiverse_dir = make_multiverse(tmp_path, "19.0")
    docker = FakeDocker(monkeypatch)
    docker.versions.add("2.1.333")
    # What the agent container sets itself, and your login and provider on your machine.
    monkeypatch.setenv("CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC", "0")
    monkeypatch.setenv("CLAUDE_CODE_OAUTH_TOKEN", "sk-ant-oat01-secret")
    monkeypatch.setenv("CLAUDE_CODE_API_KEY_HELPER_TTL_MS", "1000")
    monkeypatch.setenv("CLAUDE_CODE_USE_BEDROCK", "1")

    executed = run_wrapper(monkeypatch, multiverse_dir / "19.0")

    [create] = docker.runs()
    assert "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC=1" in option(create, "--env")
    assert option(executed, "--env") == [
        "CLAUDE_AGENT_SDK_VERSION", "CLAUDE_CODE_ENTRYPOINT", "CLAUDE_CODE_SSE_PORT", "MCP_CONNECTION_NONBLOCKING",
    ]  # fmt: skip


@pytest.mark.usefixtures("extension_env")
def test_the_wrapper_runs_the_latest_claude_code_when_it_cannot_tell_the_extensions_version(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    multiverse_dir = make_multiverse(tmp_path, "19.0")
    docker = FakeDocker(monkeypatch)
    monkeypatch.chdir(multiverse_dir / "19.0")
    monkeypatch.setenv("PWD", str(multiverse_dir / "19.0"))

    with pytest.raises(Executed) as executed:
        claude_wrapper.main(["otk-claude-wrapper", "/usr/local/bin/claude", "--resume"])

    assert executed.value.command[-2:] == ["/opt/claude-code/latest", "--resume"]
    assert "--env" in executed.value.command
    assert docker.installs == [("dylankiss/odoo-dev:19.0", "arm64")]
