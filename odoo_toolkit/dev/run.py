import os
import sys
from enum import StrEnum
from pathlib import Path
from typing import Annotated

from typer import Context, Exit, Option, Typer

from odoo_toolkit.common import (
    EMPTY_LIST,
    console,
    normalize_list_option,
    print_error,
    print_warning,
)
from odoo_toolkit.mv.config import get_repo_dirs
from odoo_toolkit.versions import OdooVersion

from .agent import build_agent_exec_command, ensure_agent_container
from .common import check_docker, ensure_image, get_run_containers, get_version_dir, start_services
from .forwarder import start_forwarder
from .image_check import notify_outdated_images
from .images import Arch, get_native_arch
from .runtime import (
    RunOptions,
    build_odoo_command,
    build_run_command,
    check_mountable,
    find_free_port,
    get_addons_paths,
    get_git_identity,
    get_ssh_agent,
    is_port_free,
    normalize_volume,
)

app = Typer()


class Platform(StrEnum):
    """The architectures the images are built for."""

    AMD64 = "amd64"
    ARM64 = "arm64"


BuildOption = Annotated[bool, Option("--build", help="Build the image on your machine instead of pulling it.")]
PullOption = Annotated[bool, Option("--pull", help="Pull the latest image, even if you have one already.")]
RESTRICTED_HELP = (
    "in the agent container of the version instead, where it only reaches the allowed domains, through the egress "
    "proxy. This is the isolation of the agent container, not Claude Code's sandbox."
)


@app.command(context_settings={"allow_extra_args": True, "ignore_unknown_options": True})
def run(
    context: Context,
    port: Annotated[int, Option("--port", "-p", help="The port to reach Odoo on, on your machine.")] = 8069,
    debug: Annotated[
        bool,
        Option("--debug", help="Start Odoo under the debugger, waiting for Visual Studio Code to attach."),
    ] = False,
    debug_port: Annotated[int, Option("--debug-port", help="The port of the debugger, on your machine.")] = 5678,
    upgrade: Annotated[
        bool,
        Option("--upgrade", help="Add the upgrade scripts of `upgrade` and `upgrade-util` to the upgrade path."),
    ] = False,
    community: Annotated[
        bool,
        Option("--community", help="Only load the modules of Odoo Community (`odoo/addons`)."),
    ] = False,
    exclude: Annotated[
        list[str],
        Option(
            "--exclude",
            "-x",
            help="Leave these repositories out of the addons path, like `enterprise` or `odoofin,design-themes`.",
        ),
    ] = EMPTY_LIST,
    volume: Annotated[
        list[str],
        Option(
            "--volume",
            "-v",
            help="Mount a file or folder of your machine in the container, like `~/etc-odoo:/etc/odoo:ro`. Can be "
            "used several times. A path starting with `~` or `.` is made absolute, and the path must exist.",
        ),
    ] = EMPTY_LIST,
    env: Annotated[
        list[str],
        Option(
            "--env",
            "-e",
            help="Set an environment variable in the container, like `REQUESTS_CA_BUNDLE=/etc/ca.pem`. Can be used "
            "several times.",
        ),
    ] = EMPTY_LIST,
    build: BuildOption = False,
    pull: PullOption = False,
    db_port: Annotated[
        int | None,
        Option(
            "--db-port",
            help="The port to reach PostgreSQL on, on your machine. Defaults to the one it runs on, or `5432`. Changing "
            "it interrupts the connections to PostgreSQL for a moment.",
        ),
    ] = None,
    platform: Annotated[
        Platform | None,
        Option(
            "--platform",
            help="Run the image of this architecture. On Apple Silicon, `amd64` runs emulated and slower, but has what "
            "only exists for amd64, like Paper Muncher. Defaults to the architecture of this machine.",
        ),
    ] = None,
    restricted: Annotated[
        bool,
        Option("--restricted", help=f"Run Odoo {RESTRICTED_HELP} Odoo and the debugger are published on `127.0.0.1`."),
    ] = False,
) -> None:
    """Run :rocket: Odoo for the current Odoo Multiverse version directory, in Docker.

    Run this command anywhere inside one of the multiverse version directories (like `19.0`). It starts PostgreSQL and
    Mailpit if needed, and runs Odoo in a container with the same environment as Runbot, removed when Odoo stops
    (`Ctrl+C`).\n
    \n
    The addons path contains every repository of the version directory with modules in it, like `enterprise`,
    `odoo/addons`, and linked repositories like `odoofin`. Use `--community` to only load Odoo Community, or
    `--exclude` to leave out repositories. Use `--volume` and `--env` to give the container files and settings of your
    machine, like the configuration of a linked repository. Pass any other Odoo options after `--`, like
    `otk dev run -- -d mydb -i sale`.
    """
    version_dir, version = get_version_dir()
    exclude = normalize_list_option(exclude)
    volumes = [normalize_volume(spec) for spec in volume]
    for spec in volumes:
        source = spec.partition(":")[0]
        # Docker would create a missing folder as `root`, instead of telling you the path is wrong.
        if source.startswith("/") and not Path(source).exists():
            print_error(f"Can't mount [u]{source}[/u], since it doesn't exist.\n")
            raise Exit(1)
    if restricted:
        _check_restricted(platform, volumes=volumes)
    if unknown := sorted(set(exclude) - {path.name for path in get_repo_dirs(version_dir, include_linked=True)}):
        print_warning(f"There is no [b]{'[/b], [b]'.join(unknown)}[/b] in [u]{version_dir}[/u] to leave out.\n")

    for name, wanted in (("--port", port), ("--debug-port", debug_port if debug else None)):
        if wanted and not is_port_free(wanted):
            free = find_free_port(wanted + 1)
            suggestion = f" Try [b]{name} {free}[/b]." if free else ""
            print_error(f"Port [b]{wanted}[/b] is already in use, probably by another Odoo.{suggestion}\n")
            raise Exit(1)

    arch = platform.value if platform else get_native_arch()
    _prepare(version_dir, version, arch=arch, build=build, pull=pull, db_port=db_port)

    options = RunOptions(
        version_dir=version_dir,
        version=version,
        port=port,
        debug_port=debug_port if debug else None,
        upgrade=upgrade,
        odoo_args=list(context.args),
        arch=arch,
        exclude=exclude,
        community=community,
        volumes=volumes,
        env=env,
    )
    if restricted:
        ensure_agent_container(version_dir, arch=arch)
        # Odoo and the debugger listen on the same ports as on your machine, since other Odoos may run in the container.
        command = build_agent_exec_command(
            version.name,
            work_dir=version_dir,
            command=build_odoo_command(options, debug_listen_port=debug_port),
            tty=sys.stdin.isatty(),
            env=os.environ,
            extra_env=env,
        )
        # Kept until Odoo replaces `otk`, which then holds the forwarder's input.
        _forwarder = start_forwarder(version.name, port=port, debug_port=debug_port if debug else None)
    else:
        command = build_run_command(
            options,
            multiverse_dir=version_dir.parent,
            git_identity=get_git_identity(),
            tty=sys.stdin.isatty(),
            ssh_agent=get_ssh_agent(),
        )
    addons_paths = get_addons_paths(version_dir, exclude=exclude, community=community)
    addons = ", ".join(str(path.relative_to(version_dir)) for path in addons_paths)
    # Visual Studio Code's task waits for these lines, so they must not wrap.
    console.print(
        f"otk: starting Odoo {version.name} ({arch}) on http://localhost:{port}", highlight=False, soft_wrap=True
    )
    console.print(f"otk: addons path: {addons}", highlight=False, soft_wrap=True)
    _exec(command)


@app.command()
def shell(
    build: BuildOption = False,
    pull: PullOption = False,
    platform: Annotated[
        Platform | None,
        Option("--platform", help="Use the image of this architecture. Defaults to the architecture of this machine."),
    ] = None,
    restricted: Annotated[bool, Option("--restricted", help=f"Open the shell {RESTRICTED_HELP}")] = False,
) -> None:
    """Open a :computer: shell in the Odoo container of the current Odoo Multiverse version directory.

    If Odoo is running for this version, the shell opens in its container. Otherwise it opens in a new container with
    the same environment, removed when you exit the shell.
    """
    version_dir, version = get_version_dir()
    tty = sys.stdin.isatty()
    if restricted:
        _check_restricted(platform)
        arch = get_native_arch()
        _prepare(version_dir, version, arch=arch, build=build, pull=pull)
        ensure_agent_container(version_dir, arch=arch)
        _exec(build_agent_exec_command(version.name, work_dir=version_dir, command=["bash"], tty=tty, env=os.environ))
    check_docker()
    if running := get_run_containers(version.name):
        _exec(["docker", "exec", "--interactive", *(["--tty"] if tty else []), running[0], "bash"])

    arch = platform.value if platform else get_native_arch()
    _prepare(version_dir, version, arch=arch, build=build, pull=pull)
    command = build_run_command(
        RunOptions(version_dir=version_dir, version=version, port=None, command=["bash"], arch=arch, role="shell"),
        multiverse_dir=version_dir.parent,
        git_identity=get_git_identity(),
        tty=tty,
        ssh_agent=get_ssh_agent(),
    )
    _exec(command)


def _check_restricted(platform: Platform | None, *, volumes: list[str] | None = None) -> None:
    """Check that the options can be used with `--restricted`.

    :raises Exit: If they can't, since the agent container has its own mounts and runs the architecture of this machine.
    """
    if volumes:
        print_error("[b]--volume[/b] can't be used with [b]--restricted[/b], since the agent container runs already.\n")
        raise Exit(1)
    if platform and platform.value != (native := get_native_arch()):
        print_error(
            f"[b]--platform {platform.value}[/b] can't be used with [b]--restricted[/b], since the agent container runs "
            f"[b]{native}[/b], the architecture of this machine.\n"
        )
        raise Exit(1)


def _prepare(
    version_dir: Path,
    version: OdooVersion,
    *,
    arch: Arch,
    build: bool,
    pull: bool,
    db_port: int | None = None,
) -> None:
    """Make sure the multiverse can be mounted, the image is available, and the services are running.

    :raises Exit: If one of them isn't possible.
    """
    if problem := check_mountable(version_dir.parent):
        print_error(f"{problem}\n")
        raise Exit(1)
    ensure_image(version, build=build, arch=arch, pull=pull)
    start_services(db_port=db_port)
    if not (build or pull):
        # Images stay as they were pulled, so tell when there is a newer build of them.
        notify_outdated_images(version)


def _exec(command: list[str]) -> None:
    """Replace this process with the command, so the terminal and `Ctrl+C` behave as if you ran it yourself."""
    sys.stdout.flush()
    sys.stderr.flush()
    os.execvp(command[0], command)  # noqa: S606
