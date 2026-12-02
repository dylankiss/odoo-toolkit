"""The agent container of a version: where Claude Code runs, and a restricted Odoo, isolated as ADR 0001 says.

One per Odoo version, named `otk-<version>-agent`, created from the specification of `odoo_toolkit.dev.container` and
shared by every Claude session and restricted Odoo of that version. Claude Code comes read-only from its volume, with its self-updater off.
"""

import hashlib
import json
import re
import shlex
import subprocess
from collections.abc import Collection, Mapping
from dataclasses import dataclass, replace
from itertools import pairwise
from pathlib import Path
from typing import Any

from typer import Exit

from odoo_toolkit.common import TransientProgress, get_state_dir, print_error, print_warning

from .claude_code import CLAUDE_CODE_DIR, CLAUDE_CODE_LATEST, CLAUDE_CODE_VOLUME
from .common import get_image_id, get_network_id
from .container import (
    AGENT_INSTRUCTIONS_TEMPLATE,
    AgentContainerSpec,
    Mount,
    build_agent_container_spec,
    prepare_agent_container,
)
from .images import Arch
from .runtime import ROLE_LABEL, RUN_LABEL, Role

AGENT_ROLE: Role = "agent"
# The label holding a hash of the `docker run` command that created an agent container, to recreate it when it changed.
SPEC_LABEL = "io.github.dylankiss.odoo-toolkit.spec"
# Claude Code can't update itself: its volume is read-only, and its download hosts aren't allowed domains.
CLAUDE_CODE_ENV = {"DISABLE_AUTOUPDATER": "1"}
CLAUDE_CODE_COMMAND = CLAUDE_CODE_LATEST
# The main process of the container, which stops it once nothing has run in it for a while.
IDLE_WATCHER = Path(__file__).parent / "agent_files" / "idle_watcher.py"
IDLE_WATCHER_TARGET = "/opt/otk/idle_watcher.py"
# What a terminal tells the programs in it about itself, like how many colors it shows.
TERMINAL_ENV = ("TERM", "COLORTERM")
# What the Claude Code extension of Visual Studio Code tells Claude, like how to reach the editor for the selection.
EXTENSION_ENV_PREFIXES = ("CLAUDE_CODE_", "CLAUDE_AGENT_")
EXTENSION_ENV = ("MCP_CONNECTION_NONBLOCKING",)
# What of it stays out: your login, and what chooses another provider, whose login stays on your machine as well.
EXTENSION_CREDENTIALS_PATTERN = re.compile(r"TOKEN|KEY|SECRET|PASSWORD|AUTH|CREDENTIAL|^CLAUDE_CODE_USE_")


def get_agent_container_name(version: str) -> str:
    """Get the name of the agent container of an Odoo version, like `otk-19.0-agent`."""
    return f"otk-{version}-{AGENT_ROLE}"


def get_agent_files_dir(version: str) -> Path:
    """Get the folder of the files the agent container of an Odoo version mounts, outside the multiverse."""
    return get_state_dir() / "agent" / version


def build_agent_spec(version_dir: Path) -> AgentContainerSpec:
    """Build the specification of the agent container of a version directory, with its idle watcher.

    The idle watcher is written next to its other files, outside the multiverse, and mounted read-only.
    """
    files_dir = get_agent_files_dir(version_dir.name)
    spec = build_agent_container_spec(
        version_dir, files_dir=files_dir, instructions_template=AGENT_INSTRUCTIONS_TEMPLATE
    )
    watcher = files_dir / IDLE_WATCHER.name
    return replace(
        spec,
        mounts=(*spec.mounts, Mount("bind", watcher, IDLE_WATCHER_TARGET, read_only=True)),
        files={**spec.files, watcher: IDLE_WATCHER.read_text(encoding="utf-8")},
    )


def build_agent_run_command(spec: AgentContainerSpec, *, version: str, arch: Arch) -> list[str]:
    """Build the `docker run` command that creates the agent container of a version, in the background.

    :param spec: The specification of the container.
    :param version: The Odoo version, like `19.0`.
    :param arch: The architecture to run, the one of the image.
    :return: The command, with a label holding a hash of the rest of it (see `get_spec_hash`).
    """
    create = ["docker", "run", "--detach", "--name", get_agent_container_name(version)]
    run = ["--label", f"{RUN_LABEL}={version}", "--label", f"{ROLE_LABEL}={AGENT_ROLE}"]
    run += ["--platform", f"linux/{arch}", "--network", spec.network, "--workdir", str(spec.work_dir)]
    run += list(spec.run_options)
    for mount in (*spec.all_mounts, Mount("volume", CLAUDE_CODE_VOLUME, CLAUDE_CODE_DIR, read_only=True)):
        run += ["--mount", mount.option()]
    for key, value in {**spec.env, **CLAUDE_CODE_ENV}.items():
        run += ["--env", f"{key}={value}"]
    # The idle watcher keeps it running while anything runs in it, for the sessions that run in it. It runs isolated
    # from the environment and the folder it starts in, which Claude can write.
    watch = f"exec python3 -I {IDLE_WATCHER_TARGET} {shlex.quote(str(spec.idle_stop))}"
    main = f"{spec.venv_link_command}; {watch}" if spec.venv_link_command else watch
    command = [*create, *run, spec.image, "bash", "-c", main]
    spec_hash = hashlib.sha256(json.dumps(command).encode()).hexdigest()[:16]
    return [*create, "--label", f"{SPEC_LABEL}={spec_hash}", *run, spec.image, "bash", "-c", main]


def get_spec_hash(run_command: list[str]) -> str:
    """Get the hash of the specification an agent container is created with, from its `docker run` command."""
    return next(
        value.removeprefix(f"{SPEC_LABEL}=")
        for option, value in pairwise(run_command)
        if option == "--label" and value.startswith(f"{SPEC_LABEL}=")
    )


def build_claude_command(
    version: str,
    *,
    work_dir: Path,
    args: list[str],
    tty: bool,
    env: Mapping[str, str] | None = None,
    extension: bool = False,
    container_env: Collection[str] = (),
    claude_code: str = CLAUDE_CODE_COMMAND,
) -> list[str]:
    """Build the `docker exec` command that runs Claude Code in the agent container of a version.

    :param version: The Odoo version, like `19.0`.
    :param work_dir: The folder to run it in, the one you're in.
    :param args: The arguments for Claude Code.
    :param tty: Whether it runs in a terminal.
    :param env: Your environment, for what a terminal or the extension passes on.
    :param extension: Whether the Claude Code extension runs it, which passes on what it tells Claude in the
        environment. By name only, so `docker exec` takes the values from its own environment, and they stay out of
        the command line. Your credentials stay out.
    :param container_env: The variables the agent container sets itself, which the extension doesn't change, like
        the ones that keep Claude from reaching other hosts.
    :param claude_code: The Claude Code to run in the container, the latest one by default.
    :return: The command.
    """
    names: list[str] = []
    if extension and env:
        names = sorted(
            name
            for name in env
            if (name.startswith(EXTENSION_ENV_PREFIXES) or name in EXTENSION_ENV)
            and name not in {*container_env, *CLAUDE_CODE_ENV}
            and not EXTENSION_CREDENTIALS_PATTERN.search(name)
        )
    return build_agent_exec_command(
        version, work_dir=work_dir, command=[claude_code, *args], tty=tty, env=env, extra_env=names
    )


def build_agent_exec_command(
    version: str,
    *,
    work_dir: Path,
    command: list[str],
    tty: bool,
    env: Mapping[str, str] | None = None,
    extra_env: Collection[str] = (),
) -> list[str]:
    """Build the `docker exec` command that runs a command in the agent container of a version.

    :param version: The Odoo version, like `19.0`.
    :param work_dir: The folder to run it in.
    :param command: The command, like `bash`.
    :param tty: Whether it runs in a terminal, which passes on what your terminal tells the programs in it.
    :param env: Your environment, for what a terminal passes on.
    :param extra_env: More environment variables, like `KEY=value`, or a name alone to take its value from your
        environment.
    :return: The command.
    """
    run = ["docker", "exec", "--interactive", *(["--tty"] if tty else []), "--workdir", str(work_dir)]
    if tty and env:
        run += [arg for name in TERMINAL_ENV if env.get(name) for arg in ("--env", f"{name}={env[name]}")]
    run += [arg for variable in extra_env for arg in ("--env", variable)]
    return [*run, get_agent_container_name(version), *command]


def ensure_agent_container(version_dir: Path, *, arch: Arch) -> AgentContainerSpec:
    """Make sure the agent container of a version runs, starting, creating or recreating it if needed.

    A stopped container is recreated when it's outdated: created with another specification, on a network that was
    replaced since, like by `otk dev stop --all`, which it can't start on, or from an earlier build of its image, which
    it would keep using, and keep on your machine. Everything of yours is in mounts and volumes. A running one is never
    recreated, since Claude or Odoo may run in it, and you're told.

    :return: Its specification.
    :raises Exit: If it can't run.
    """
    version = version_dir.name
    name = get_agent_container_name(version)
    spec = build_agent_spec(version_dir)
    # Its files can change while it runs, like the instructions for Claude, and a bind mount sees the new content.
    prepare_agent_container(spec)
    command = build_agent_run_command(spec, version=version, arch=arch)
    container = _inspect(name)
    image_id = get_image_id(spec.image)
    if container and _is_outdated(
        container, spec_hash=get_spec_hash(command), image_id=image_id, network_id=get_network_id(spec.network)
    ):
        if container.running:
            print_warning(
                f"The agent container [b]{name}[/b] runs an earlier setup, which is kept while it runs. It's recreated "
                "once nothing runs in it anymore and it stopped, or after [b]otk dev stop[/b].\n"
            )
            return spec
        subprocess.run(["docker", "rm", name], capture_output=True, check=False)
        # Only the container kept its build of the image, gigabytes of it, if that's an earlier one. A build another
        # container uses stays.
        if image_id and container.image_id != image_id:
            subprocess.run(["docker", "image", "rm", container.image_id], capture_output=True, check=False)
        container = None
    if container and container.running:
        return spec
    if container:
        command = ["docker", "start", name]
    with TransientProgress() as progress:
        progress.add_task(f"Starting the agent container of Odoo {version}", total=None)
        result = subprocess.run(command, capture_output=True, text=True, check=False)
    # Another session may have started it at the same time.
    if result.returncode and not ((container := _inspect(name)) and container.running):
        print_error(f"Starting the agent container [b]{name}[/b] failed.", result.stderr.strip())
        raise Exit(1)
    return spec


@dataclass(frozen=True)
class _Container:
    """What `otk` needs to know of an existing container."""

    running: bool
    # The hash of the specification it was created with, if any.
    spec_hash: str | None
    # The ID of the build of its image it was created from.
    image_id: str
    # The IDs of the networks it's on.
    network_ids: frozenset[str]


def _inspect(name: str) -> _Container | None:
    """Get what Docker knows of a container, or None if there is no such container."""
    result = subprocess.run(
        ["docker", "container", "inspect", "--format", "{{json .}}", name], capture_output=True, text=True, check=False
    )
    if result.returncode:
        return None
    try:
        info: dict[str, Any] = json.loads(result.stdout)
        labels: dict[str, str] = info["Config"]["Labels"] or {}
        networks: dict[str, dict[str, Any]] = info["NetworkSettings"]["Networks"] or {}
        return _Container(
            running=info["State"]["Running"] is True,
            spec_hash=labels.get(SPEC_LABEL),
            image_id=str(info["Image"]),
            network_ids=frozenset(str(network["NetworkID"]) for network in networks.values()),
        )
    except (ValueError, KeyError, TypeError, AttributeError):
        return None


def _is_outdated(container: _Container, *, spec_hash: str, image_id: str | None, network_id: str | None) -> bool:
    """Check whether an agent container is outdated.

    :param container: The agent container.
    :param spec_hash: The hash of the specification it would be created with now.
    :param image_id: The ID of the current build of its image, if there is one.
    :param network_id: The ID of its network as it is now, if there is one. Without it, there is none to start it on.
    :return: Whether it was created with another specification, from an earlier build of its image, or on a network
        that was replaced since, like by `otk dev stop --all`.
    """
    return (
        container.spec_hash != spec_hash
        or bool(image_id and container.image_id != image_id)
        or bool(network_id and network_id not in container.network_ids)
    )
