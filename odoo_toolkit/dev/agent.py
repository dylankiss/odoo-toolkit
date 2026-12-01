"""The agent container of a version: where Claude Code runs, isolated as ADR 0001 says.

One per Odoo version, named `otk-<version>-agent`, created from the specification of `odoo_toolkit.dev.container` and
shared by every Claude session of that version. Claude Code comes read-only from its volume, with its self-updater off.
"""

import hashlib
import json
import shlex
from collections.abc import Mapping
from dataclasses import replace
from itertools import pairwise
from pathlib import Path

from odoo_toolkit.common import get_state_dir

from .claude_code import CLAUDE_CODE_DIR, CLAUDE_CODE_LATEST, CLAUDE_CODE_VOLUME
from .container import AGENT_INSTRUCTIONS_TEMPLATE, AgentContainerSpec, Mount, build_agent_container_spec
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
    version: str, *, work_dir: Path, args: list[str], tty: bool, env: Mapping[str, str] | None = None
) -> list[str]:
    """Build the `docker exec` command that runs Claude Code in the agent container of a version.

    :param version: The Odoo version, like `19.0`.
    :param work_dir: The folder to run it in, the one you're in.
    :param args: The arguments for Claude Code.
    :param tty: Whether it runs in a terminal.
    :param env: Your environment, for what a terminal passes on, like its colors.
    :return: The command.
    """
    run = ["docker", "exec", "--interactive", *(["--tty"] if tty else []), "--workdir", str(work_dir)]
    if tty and env:
        run += [arg for name in TERMINAL_ENV if env.get(name) for arg in ("--env", f"{name}={env[name]}")]
    return [*run, get_agent_container_name(version), CLAUDE_CODE_COMMAND, *args]
