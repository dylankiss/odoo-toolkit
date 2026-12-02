"""The process wrapper of the Claude Code extension of Visual Studio Code: `claudeCode.claudeProcessWrapper`.

The extension runs it with its own Claude binary as the first argument, then Claude's arguments, in the folder of the
window. In the multiverse, Claude runs in the agent container, as with `otk dev claude`. Outside it, the extension's own
binary runs, unchanged. The setting is user-wide, so this runs before every conversation of every window: until it knows
Claude runs in the multiverse, it only imports the standard library.
"""

import os
import re
import sys
from pathlib import Path
from typing import NoReturn

from odoo_toolkit.multiverse_dirs import find_multiverse_dir, get_current_dir

# The folder of the extension, which its binary is in, like `anthropic.claude-code-2.1.333-darwin-arm64`.
EXTENSION_DIR_PATTERN = re.compile(r"anthropic\.claude-code-(\d+\.\d+\.\d+)(?:-[a-z0-9]+)*")


def main(argv: list[str] | None = None) -> NoReturn:
    """Run Claude for the extension, in the agent container of the window's version, or the extension's own binary."""
    argv = sys.argv if argv is None else argv
    if len(argv) < 2:  # noqa: PLR2004
        sys.stderr.write(f"Usage: {Path(argv[0]).name if argv else 'otk-claude-wrapper'} <claude binary> [args...]\n")
        sys.exit(2)
    binary, args = argv[1], argv[2:]
    work_dir = get_current_dir()
    # The extension runs some helpers from `/`, like `--claude-in-chrome-mcp`, which belong to the extension's own.
    if work_dir == Path(work_dir.anchor) or not find_multiverse_dir(work_dir):
        _exec([binary, *args])
    # Only now, since the multiverse needs them.
    from typer import Exit  # noqa: PLC0415

    from odoo_toolkit.dev.claude import start_claude  # noqa: PLC0415

    try:
        start_claude(work_dir, args, extension=True, claude_code_version=get_extension_version(binary))
    except Exit as e:
        sys.exit(e.exit_code)


def get_extension_version(binary: str) -> str | None:
    """Get the version of the extension from the path of its binary, or None if it isn't in the extension's folder.

    :param binary: The path, like `…/anthropic.claude-code-2.1.333-darwin-arm64/resources/native-binary/claude`.
    """
    return next(
        (match.group(1) for part in Path(binary).parts if (match := EXTENSION_DIR_PATTERN.fullmatch(part))), None
    )


def _exec(command: list[str]) -> NoReturn:
    """Replace this process with the command, so the extension talks to it directly."""
    sys.stdout.flush()
    sys.stderr.flush()
    os.execvp(command[0], command)  # noqa: S606
