"""Set `otk-claude-wrapper` as the process wrapper of the Claude Code extension, in the Visual Studio Code user settings.

The extension only reads `claudeCode.claudeProcessWrapper` from the user settings, so that is the one file of the user's
machine outside the multiverse `otk mv setup` changes, and only when the user agrees.
"""

import json
import os
import shutil
import sys
import sysconfig
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from rich.markup import escape
from typer import confirm

from odoo_toolkit.common import console, print_success, print_warning

WRAPPER_SETTING = "claudeCode.claudeProcessWrapper"
WRAPPER_SCRIPT = "otk-claude-wrapper"


def offer_claude_wrapper(*, ask: bool) -> None:
    """Set the wrapper in the user settings when the user agrees, or print the line to add when that isn't safe.

    :param ask: Whether to ask first. Otherwise, the wrapper is set without asking.
    """
    settings_file = get_user_settings_file()
    # Without its user settings folder, Visual Studio Code isn't used on this machine.
    if not settings_file.parent.is_dir():
        if not ask:
            print_warning(f"No Visual Studio Code user settings in [u]{settings_file.parent}[/u].\n")
        return
    wrapper = get_wrapper_path()
    if not wrapper:
        print_warning(f"Can't find [b]{WRAPPER_SCRIPT}[/b], which should be installed next to [b]otk[/b].\n")
        return
    settings = _SettingsFile.read(settings_file)
    if settings.has_wrapper(wrapper):
        return

    if ask:
        if not can_ask():
            _print_line_to_add(
                wrapper,
                "To run Claude in the agent container from the Claude Code extension, add this line to "
                f"[u]{settings_file}[/u]:",
            )
            return
        replacing = f", replacing [b]{escape(str(settings.wrapper))}[/b]" if settings.wrapper else ""
        if not confirm(
            "Set the process wrapper of the Claude Code extension in your Visual Studio Code user settings"
            f"{replacing}, so the extension runs Claude in the agent container in your multiverse?",
            default=True,
        ):
            return

    if not settings.write_wrapper(wrapper):
        _print_line_to_add(
            wrapper,
            f"Can't change [u]{settings_file}[/u] without losing anything, like its comments. Add this line to it:",
        )
        return
    print_success(f"Set [b]{WRAPPER_SETTING}[/b] in [u]{settings_file}[/u].\n")


def get_user_settings_file() -> Path:
    """Get the user settings file of Visual Studio Code on this platform."""
    if sys.platform == "darwin":
        config_dir = Path.home() / "Library" / "Application Support"
    elif sys.platform == "win32":
        config_dir = Path(os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming")
    else:
        config_dir = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    return config_dir / "Code" / "User" / "settings.json"


def get_wrapper_path() -> Path | None:
    """Get the path of `otk-claude-wrapper` of this installation of odoo-toolkit, or the one on the `PATH`."""
    name = f"{WRAPPER_SCRIPT}.exe" if sys.platform == "win32" else WRAPPER_SCRIPT
    script = Path(sysconfig.get_path("scripts")) / name
    if script.is_file():
        return script
    found = shutil.which(WRAPPER_SCRIPT)
    return Path(found) if found else None


def can_ask() -> bool:
    """Whether a question can be asked, which needs someone at a terminal."""
    return sys.stdin.isatty()


@dataclass(frozen=True)
class _SettingsFile:
    """The user settings file of Visual Studio Code, as far as the wrapper is concerned."""

    path: Path
    text: str
    # The settings, or None if writing them back would lose more than their formatting, like comments.
    rewritable: dict[str, Any] | None

    @classmethod
    def read(cls, path: Path) -> "_SettingsFile":
        try:
            text = path.read_bytes().decode() if path.exists() else ""
        except (OSError, UnicodeDecodeError):
            return cls(path, "", None)
        return cls(path, text, _parse_rewritable(text))

    @property
    def wrapper(self) -> object:
        """The wrapper set in the settings, if they can be read."""
        return self.rewritable.get(WRAPPER_SETTING) if self.rewritable is not None else None

    def has_wrapper(self, wrapper: Path) -> bool:
        """Whether the wrapper is set already, also by hand, as printed, in a file that can't be rewritten."""
        if self.rewritable is not None:
            return self.wrapper == str(wrapper)
        return json.dumps(WRAPPER_SETTING) in self.text and json.dumps(str(wrapper)) in self.text

    def write_wrapper(self, wrapper: Path) -> bool:
        """Set the wrapper, keeping how the file is written.

        Its indentation (tabs, like Visual Studio Code, when new), line endings, final newline and permissions stay.

        :return: Whether it could be written.
        """
        if self.rewritable is None:
            return False
        indent = next(
            (line[: len(line) - len(line.lstrip())] for line in self.text.splitlines() if line[:1] in {" ", "\t"}),
            "\t",
        )
        newline = "\r\n" if "\r\n" in self.text else "\n"
        final_newline = newline if self.text.endswith("\n") or not self.text else ""
        settings = {**self.rewritable, WRAPPER_SETTING: str(wrapper)}
        content = json.dumps(settings, indent=indent, ensure_ascii=False).replace("\n", newline) + final_newline
        # A link to the settings, like from a dotfiles repository, stays a link.
        target = self.path.resolve()
        temporary_file = target.with_name(f".{target.name}.otk.tmp")
        try:
            temporary_file.write_bytes(content.encode("utf-8"))
            if target.exists():
                shutil.copymode(target, temporary_file)
            temporary_file.replace(target)
        except (OSError, UnicodeEncodeError):
            temporary_file.unlink(missing_ok=True)
            return False
        return True


def _parse_rewritable(text: str) -> dict[str, Any] | None:
    """Parse the settings, or get None if writing them back would lose more than their formatting.

    That's the case for comments, trailing commas and keys written twice, which Visual Studio Code accepts.
    """
    if not text.strip():
        return {}
    has_duplicates = False

    def check_unique(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
        nonlocal has_duplicates
        has_duplicates |= len({key for key, _ in pairs}) != len(pairs)
        return dict(pairs)

    try:
        settings = json.loads(text, object_pairs_hook=check_unique)
    except ValueError:
        return None
    if not isinstance(settings, dict) or has_duplicates:
        return None
    return settings  # pyright: ignore[reportUnknownVariableType]


def _print_line_to_add(wrapper: Path, message: str) -> None:
    """Print a message, followed by the line that sets the wrapper, to add to the settings by hand."""
    print_warning(message)
    console.print(f"  {json.dumps(WRAPPER_SETTING)}: {json.dumps(str(wrapper))}\n", markup=False, highlight=False)
