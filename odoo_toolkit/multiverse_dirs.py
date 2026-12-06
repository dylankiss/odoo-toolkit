"""Find the multiverse a folder is in, with the standard library only, for what starts often, like the wrapper."""

import os
from pathlib import Path

WORKTREE_SOURCE_DIR = ".worktree-source"


def get_current_dir() -> Path:
    """Get the current directory as you see it in your terminal, without resolving links.

    Inside a linked repository, like `19.0/upgrade`, that's still inside the version directory, while the operating
    system only knows the directory the link points to.
    """
    logical = os.environ.get("PWD")
    if logical and Path(logical).is_absolute() and Path(logical).exists() and Path(logical).samefile(Path.cwd()):
        return Path(logical)
    return Path.cwd()


def find_multiverse_dir(start: Path) -> Path | None:
    """Find the multiverse directory containing a path, recognized by its `.worktree-source` directory."""
    # Not `resolve()`, which would follow links out of the version directory.
    start = Path(os.path.abspath(start.expanduser()))  # noqa: PTH100
    return next((d for d in (start, *start.parents) if (d / WORKTREE_SOURCE_DIR).is_dir()), None)
