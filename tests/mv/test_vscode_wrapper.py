import json
import sys
from pathlib import Path

import pytest
from typer.testing import Result

from odoo_toolkit.mv import vscode_wrapper
from odoo_toolkit.mv.vscode_wrapper import can_ask, get_user_settings_file, get_wrapper_path
from tests.mv.conftest import run_setup, stub_slow_steps

WRAPPER = "/opt/otk/bin/otk-claude-wrapper"
KEY = "claudeCode.claudeProcessWrapper"
QUESTION = "process wrapper"


@pytest.fixture
def settings_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Fake the Visual Studio Code user settings, and a terminal to ask in."""
    stub_slow_steps(monkeypatch)
    settings = tmp_path / "Code" / "User" / "settings.json"
    settings.parent.mkdir(parents=True)
    monkeypatch.setattr(vscode_wrapper, "get_user_settings_file", lambda: settings)
    monkeypatch.setattr(vscode_wrapper, "get_wrapper_path", lambda: Path(WRAPPER))
    monkeypatch.setattr(vscode_wrapper, "can_ask", lambda: True)
    return settings


def run_setup_19(tmp_path: Path, *args: str, answers: str | None = None) -> Result:
    """Run `otk mv setup` for a version, with what you type in `answers`."""
    return run_setup(tmp_path / "mv", "-b", "19.0", "-r", "odoo", *args, answers=answers)


@pytest.mark.usefixtures("github")
def test_setup_sets_the_wrapper_when_you_agree_and_keeps_your_settings(tmp_path: Path, settings_file: Path) -> None:
    settings_file.write_text('{\n\t"editor.fontSize": 14,\n\t"files.exclude": {\n\t\t"**/.git": true\n\t}\n}')

    result = run_setup_19(tmp_path, answers="y\n")

    assert result.exit_code == 0, result.output
    assert result.output.count(QUESTION) == 1
    assert settings_file.read_text() == (
        f'{{\n\t"editor.fontSize": 14,\n\t"files.exclude": {{\n\t\t"**/.git": true\n\t}},\n\t"{KEY}": "{WRAPPER}"\n}}'
    )


@pytest.mark.usefixtures("github")
def test_setup_leaves_your_settings_alone_when_you_decline(tmp_path: Path, settings_file: Path) -> None:
    settings_file.write_text('{"editor.fontSize": 14}')

    result = run_setup_19(tmp_path, answers="n\n")

    assert result.exit_code == 0, result.output
    assert QUESTION in result.output
    assert settings_file.read_text() == '{"editor.fontSize": 14}'


@pytest.mark.usefixtures("github")
def test_setup_prints_the_line_when_it_would_lose_your_comments(tmp_path: Path, settings_file: Path) -> None:
    content = '{\n\t// Big enough.\n\t"editor.fontSize": 14,\n}\n'
    settings_file.write_text(content)

    result = run_setup_19(tmp_path, answers="y\n")

    assert result.exit_code == 0, result.output
    assert settings_file.read_text() == content
    assert f'"{KEY}": "{WRAPPER}"' in result.output


@pytest.mark.usefixtures("github")
def test_setup_does_not_lose_a_setting_you_wrote_twice(tmp_path: Path, settings_file: Path) -> None:
    content = '{"editor.fontSize": 14, "editor.fontSize": 16}'
    settings_file.write_text(content)

    result = run_setup_19(tmp_path, answers="y\n")

    assert result.exit_code == 0, result.output
    assert settings_file.read_text() == content
    assert f'"{KEY}": "{WRAPPER}"' in result.output


@pytest.mark.usefixtures("github")
def test_setup_does_not_ask_with_no_vscode_wrapper(tmp_path: Path, settings_file: Path) -> None:
    settings_file.write_text("{}")

    result = run_setup_19(tmp_path, "--no-vscode-wrapper")

    assert result.exit_code == 0, result.output
    assert QUESTION not in result.output
    assert settings_file.read_text() == "{}"


@pytest.mark.usefixtures("github")
def test_setup_sets_the_wrapper_without_asking_with_vscode_wrapper(tmp_path: Path, settings_file: Path) -> None:
    result = run_setup_19(tmp_path, "--vscode-wrapper")

    assert result.exit_code == 0, result.output
    assert QUESTION not in result.output
    # A new file gets the indentation Visual Studio Code writes.
    assert settings_file.read_text() == f'{{\n\t"{KEY}": "{WRAPPER}"\n}}\n'


@pytest.mark.usefixtures("github", "settings_file")
def test_setup_does_not_ask_again_once_the_wrapper_is_set(tmp_path: Path) -> None:
    assert run_setup_19(tmp_path, answers="y\n").exit_code == 0

    result = run_setup_19(tmp_path)

    assert result.exit_code == 0, result.output
    assert QUESTION not in result.output


@pytest.mark.usefixtures("github")
def test_setup_asks_before_replacing_another_wrapper(tmp_path: Path, settings_file: Path) -> None:
    settings_file.write_text(f'{{\n  "{KEY}": "/usr/local/bin/my-wrapper"\n}}\n')

    result = run_setup_19(tmp_path, answers="y\n")

    assert result.exit_code == 0, result.output
    assert "/usr/local/bin/my-wrapper" in result.output
    assert settings_file.read_text() == f'{{\n  "{KEY}": "{WRAPPER}"\n}}\n'


@pytest.mark.usefixtures("github")
def test_setup_keeps_your_settings_file_a_link(tmp_path: Path, settings_file: Path) -> None:
    dotfiles = tmp_path / "dotfiles" / "settings.json"
    dotfiles.parent.mkdir()
    dotfiles.write_text("{}")
    settings_file.symlink_to(dotfiles)

    assert run_setup_19(tmp_path, answers="y\n").exit_code == 0

    assert settings_file.is_symlink()
    assert json.loads(dotfiles.read_text()) == {KEY: WRAPPER}


@pytest.mark.usefixtures("github")
def test_setup_prints_the_line_instead_of_asking_without_a_terminal(
    tmp_path: Path, settings_file: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(vscode_wrapper, "can_ask", lambda: False)

    result = run_setup_19(tmp_path)

    assert result.exit_code == 0, result.output
    assert not settings_file.exists()
    assert f'"{KEY}": "{WRAPPER}"' in result.output


@pytest.mark.usefixtures("github")
def test_setup_does_not_ask_without_visual_studio_code(tmp_path: Path, settings_file: Path) -> None:
    settings_file.parent.rmdir()

    result = run_setup_19(tmp_path)

    assert result.exit_code == 0, result.output
    assert QUESTION not in result.output
    assert not settings_file.parent.exists()


@pytest.mark.usefixtures("github")
def test_setup_does_not_ask_again_once_you_added_the_line_yourself(tmp_path: Path, settings_file: Path) -> None:
    settings_file.write_text(f'{{\n\t// Mine.\n\t"{KEY}": "{WRAPPER}",\n}}\n')

    result = run_setup_19(tmp_path)

    assert result.exit_code == 0, result.output
    assert QUESTION not in result.output
    assert WRAPPER not in result.output


@pytest.mark.usefixtures("github")
def test_setup_keeps_the_line_endings_and_permissions_of_your_settings(tmp_path: Path, settings_file: Path) -> None:
    settings_file.write_bytes(b'{\r\n    "editor.fontSize": 14\r\n}\r\n')
    settings_file.chmod(0o600)

    assert run_setup_19(tmp_path, answers="y\n").exit_code == 0

    assert settings_file.read_bytes() == (
        f'{{\r\n    "editor.fontSize": 14,\r\n    "{KEY}": "{WRAPPER}"\r\n}}\r\n'.encode()
    )
    assert settings_file.stat().st_mode & 0o777 == 0o600


@pytest.mark.usefixtures("github")
def test_setup_says_when_it_cannot_set_the_wrapper_without_visual_studio_code(
    tmp_path: Path, settings_file: Path
) -> None:
    settings_file.parent.rmdir()

    result = run_setup_19(tmp_path, "--vscode-wrapper")

    assert result.exit_code == 0, result.output
    assert "No Visual Studio Code user settings in" in result.output
    assert not settings_file.parent.exists()


@pytest.mark.usefixtures("github")
def test_setup_says_when_it_cannot_find_the_wrapper(
    tmp_path: Path, settings_file: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(vscode_wrapper, "get_wrapper_path", lambda: None)

    result = run_setup_19(tmp_path, answers="y\n")

    assert result.exit_code == 0, result.output
    assert QUESTION not in result.output
    assert "Can't find otk-claude-wrapper" in result.output
    assert not settings_file.exists()


@pytest.mark.usefixtures("github")
@pytest.mark.parametrize(
    "content",
    [
        # Not UTF-8, which Visual Studio Code writes.
        b'{"editor.fontFamily": "\xff"}',
        # Half of a character, which can't be written as UTF-8.
        b'{"editor.fontFamily": "\\ud800"}',
    ],
)
def test_setup_prints_the_line_when_it_cannot_rewrite_your_settings(
    tmp_path: Path, settings_file: Path, content: bytes
) -> None:
    settings_file.write_bytes(content)

    result = run_setup_19(tmp_path, answers="y\n")

    assert result.exit_code == 0, result.output
    assert settings_file.read_bytes() == content
    assert f'"{KEY}": "{WRAPPER}"' in result.output
    assert not list(settings_file.parent.glob("*.tmp"))


@pytest.mark.parametrize(
    ("platform", "settings"),
    [
        ("darwin", "home/Library/Application Support/Code/User/settings.json"),
        ("win32", "roaming/Code/User/settings.json"),
        ("linux", "xdg-config/Code/User/settings.json"),
    ],
)
def test_the_user_settings_of_visual_studio_code_are_where_it_keeps_them_on_each_platform(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, platform: str, settings: str
) -> None:
    monkeypatch.setattr(sys, "platform", platform)
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("APPDATA", str(tmp_path / "roaming"))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg-config"))

    assert get_user_settings_file() == tmp_path / settings


def test_the_user_settings_on_linux_default_to_the_config_folder_of_your_home(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv("XDG_CONFIG_HOME", raising=False)

    assert get_user_settings_file() == tmp_path / ".config" / "Code" / "User" / "settings.json"


def test_the_wrapper_is_the_one_installed_next_to_otk_or_else_the_one_on_the_path(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    scripts_dir = tmp_path / "venv" / "bin"
    path_dir = tmp_path / "path"
    scripts_dir.mkdir(parents=True)
    path_dir.mkdir()

    def get_path(name: str) -> str:
        assert name == "scripts"
        return str(scripts_dir)

    monkeypatch.setattr(vscode_wrapper.sysconfig, "get_path", get_path)
    monkeypatch.setenv("PATH", str(path_dir))
    assert get_wrapper_path() is None

    on_path = path_dir / "otk-claude-wrapper"
    on_path.write_text("")
    on_path.chmod(0o755)
    assert get_wrapper_path() == on_path

    installed = scripts_dir / "otk-claude-wrapper"
    installed.write_text("")
    assert get_wrapper_path() == installed

    monkeypatch.setattr(sys, "platform", "win32")
    (scripts_dir / "otk-claude-wrapper.exe").write_text("")
    assert get_wrapper_path() == scripts_dir / "otk-claude-wrapper.exe"


@pytest.mark.parametrize("terminal", [True, False])
def test_it_only_asks_in_a_terminal(monkeypatch: pytest.MonkeyPatch, *, terminal: bool) -> None:
    monkeypatch.setattr(sys.stdin, "isatty", lambda: terminal)

    assert can_ask() is terminal
