from pathlib import Path

import pytest


def pytest_configure(config: pytest.Config) -> None:
    """Register the marker of the tests the Runbot sync runs."""
    config.addinivalue_line(
        "markers", "synced: checks the files the Runbot sync writes, so the sync can run only these on what it wrote"
    )


@pytest.fixture(autouse=True)
def no_update_check(monkeypatch: pytest.MonkeyPatch) -> None:
    """Don't ask PyPI for a new version of the toolkit."""
    monkeypatch.setenv("OTK_NO_UPDATE_CHECK", "1")


@pytest.fixture(autouse=True)
def isolated_config(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Keep the tests away from the configuration file of the user."""
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg-config"))


@pytest.fixture(autouse=True)
def isolated_git(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Isolate Git from the user's configuration."""
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(tmp_path / "gitconfig"))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    (tmp_path / "gitconfig").write_text(
        "[user]\n\tname = Test\n\temail = test@example.com\n[init]\n\tdefaultBranch = master\n",
    )


@pytest.fixture(autouse=True)
def isolated_claude_config(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Keep the agent containers of the tests away from the Claude Code configuration of the user."""
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "empty-claude-config"))


@pytest.fixture(autouse=True)
def isolated_state(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Keep what the tests write for the proxy of the agent containers away from the state folder of the user."""
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "xdg-state"))


@pytest.fixture(autouse=True)
def isolated_vscode_settings(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Keep `otk mv setup` away from the Visual Studio Code user settings of the user."""
    from odoo_toolkit.mv import vscode_wrapper  # noqa: PLC0415

    monkeypatch.setattr(
        vscode_wrapper, "get_user_settings_file", lambda: tmp_path / "no-vscode" / "User" / "settings.json"
    )
