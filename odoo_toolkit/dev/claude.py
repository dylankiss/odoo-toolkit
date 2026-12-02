import os
import sys
from pathlib import Path
from typing import Annotated, NoReturn

from typer import Context, Exit, Option, Typer

from odoo_toolkit.common import TransientProgress, print_error, print_warning
from odoo_toolkit.multiverse_dirs import find_multiverse_dir, get_current_dir
from odoo_toolkit.mv.config import find_version_dir
from odoo_toolkit.versions import OdooVersion, get_versions, version_sort_key

from .agent import CLAUDE_CODE_COMMAND, build_claude_command, ensure_agent_container, get_agent_container_name
from .claude_code import (
    ClaudeCodeInstallError,
    get_claude_code_path,
    has_claude_code,
    has_claude_code_version,
    install_claude_code,
    is_check_due,
    record_check,
)
from .common import check_docker, ensure_image, start_services
from .images import Arch, get_native_arch
from .runtime import check_mountable, get_image_tag

app = Typer()


@app.command(context_settings={"allow_extra_args": True, "ignore_unknown_options": True})
def claude(
    context: Context,
    version: Annotated[
        str | None,
        Option(
            "--version",
            help="Run Claude in the agent container of this version, like `19.0`. Defaults to the version directory "
            "you are in, or the newest version of the multiverse at its root.",
        ),
    ] = None,
) -> None:
    """Run :robot: Claude Code in the agent container of the current Odoo Multiverse version directory.

    Run this command anywhere inside your multiverse. Claude runs in the same folder, in the agent container of the
    version, which only reaches the allowed domains, and can't change what runs on your machine later. The container
    is created if needed, and the Claude sessions of a version share it. Pass any other options on to Claude, like
    `otk dev claude --resume`, or after `--`, like `otk dev claude -- --help`.
    """
    start_claude(get_current_dir(), list(context.args), version=version)


def start_claude(
    work_dir: Path,
    args: list[str],
    *,
    version: str | None = None,
    extension: bool = False,
    claude_code_version: str | None = None,
) -> NoReturn:
    """Run Claude Code in the agent container of a version, replacing this process, for you or the extension.

    It makes sure the shared services and the agent container run first.

    :param work_dir: The folder to run it in, inside the multiverse.
    :param args: The arguments for Claude Code.
    :param version: The Odoo version whose agent container to run it in, or None for the one of `work_dir`.
    :param extension: Whether the Claude Code extension runs it, which passes on what it tells Claude in the
        environment.
    :param claude_code_version: The version of Claude Code to run, like the extension's `2.1.333`, installed first if
        the volume doesn't have it. Otherwise, the latest one runs, checked for at most once a day.
    :raises Exit: If it can't run.
    """
    version_dir, odoo_version = _get_version_dir(work_dir, version)
    if problem := check_mountable(version_dir.parent):
        print_error(f"{problem}\n")
        raise Exit(1)
    arch = get_native_arch()
    check_docker()
    ensure_image(odoo_version, build=False, arch=arch)
    if not claude_code_version:
        _update_claude_code(odoo_version, arch=arch)
    start_services()
    spec = ensure_agent_container(version_dir, arch=arch)
    claude_code = CLAUDE_CODE_COMMAND
    if claude_code_version:
        _ensure_claude_code_version(claude_code_version, odoo_version=odoo_version, arch=arch)
        claude_code = get_claude_code_path(claude_code_version)
    _exec(
        build_claude_command(
            version_dir.name,
            work_dir=work_dir,
            args=args,
            tty=is_terminal(),
            env=os.environ,
            extension=extension,
            container_env=spec.env.keys(),
            claude_code=claude_code,
        )
    )


def is_terminal() -> bool:
    """Check whether `otk` runs in a terminal, reading from and writing to it, like Claude does."""
    return sys.stdin.isatty() and sys.stdout.isatty()


def _get_version_dir(work_dir: Path, version: str | None) -> tuple[Path, OdooVersion]:
    """Get the version directory whose agent container Claude runs in, and its Odoo version.

    :param work_dir: The folder you're in.
    :param version: The version you chose, if any.
    :return: The version directory, and its Odoo version.
    :raises Exit: If there is none, like outside the multiverse.
    """
    multiverse_dir = find_multiverse_dir(work_dir)
    if not multiverse_dir:
        print_error(
            "Run this command inside an Odoo Multiverse. Outside it, there is no agent container to isolate Claude.\n"
        )
        raise Exit(1)
    if version:
        version_dir = multiverse_dir / version
        if not version_dir.is_dir() or find_version_dir(version_dir) != version_dir:
            print_error(f"There is no version directory [b]{version}[/b] in [u]{multiverse_dir}[/u].\n")
            raise Exit(1)
    elif not (version_dir := find_version_dir(work_dir)):
        version_dirs = [
            path
            for path in multiverse_dir.iterdir()
            if path.is_dir() and path.name in get_versions() and find_version_dir(path) == path
        ]
        if not version_dirs:
            print_error(f"There is no version directory in [u]{multiverse_dir}[/u] yet.\n")
            raise Exit(1)
        version_dir = max(version_dirs, key=lambda path: version_sort_key(path.name))
    odoo_version = get_versions().get(version_dir.name)
    if not odoo_version:
        print_error(f"Odoo [b]{version_dir.name}[/b] isn't supported by Runbot, so there is no image for it.\n")
        raise Exit(1)
    return version_dir, odoo_version


def _update_claude_code(version: OdooVersion, *, arch: Arch) -> None:
    """Install the latest Claude Code, at most once a day, in the image of a version.

    :raises Exit: If there is no Claude Code at all.
    """
    if not is_check_due():
        return
    try:
        with TransientProgress() as progress:
            progress.add_task("Checking for the latest Claude Code", total=None)
            install_claude_code(get_image_tag(version), arch=arch)
    except ClaudeCodeInstallError as e:
        if not has_claude_code(get_image_tag(version), arch=arch):
            print_error("Installing [b]Claude Code[/b] failed.", str(e))
            raise Exit(1) from e
        # It tries again next time.
        print_warning(f"Checking for the latest Claude Code failed, so Claude runs the one you have: {e}\n")
        return
    record_check()


def _ensure_claude_code_version(claude_code_version: str, *, odoo_version: OdooVersion, arch: Arch) -> None:
    """Install a version of Claude Code, like the extension's, if the volume doesn't have it.

    :param claude_code_version: The version of Claude Code, like `2.1.333`.
    :param odoo_version: The Odoo version whose agent container runs, and whose image installs it.
    :param arch: The architecture of the image.
    :raises Exit: If installing it failed.
    """
    if has_claude_code_version(get_agent_container_name(odoo_version.name), claude_code_version):
        return
    try:
        with TransientProgress() as progress:
            progress.add_task(f"Installing Claude Code {claude_code_version}", total=None)
            install_claude_code(get_image_tag(odoo_version), arch=arch, version=claude_code_version)
    except ClaudeCodeInstallError as e:
        print_error(f"Installing [b]Claude Code {claude_code_version}[/b] failed.", str(e))
        raise Exit(1) from e


def _exec(command: list[str]) -> NoReturn:
    """Replace this process with the command, so the terminal and `Ctrl+C` behave as if you ran it yourself."""
    sys.stdout.flush()
    sys.stderr.flush()
    os.execvp(command[0], command)  # noqa: S606
