"""The agent container of a version: where Claude Code runs, isolated as ADR 0001 says.

One per Odoo version, named `otk-<version>-agent`, created from the specification of `odoo_toolkit.dev.container` and
shared by every Claude session of that version. Claude Code comes read-only from its volume, with its self-updater off.
"""

from collections.abc import Mapping
from pathlib import Path

from odoo_toolkit.common import get_state_dir

from .claude_code import CLAUDE_CODE_DIR, CLAUDE_CODE_LATEST, CLAUDE_CODE_VOLUME
from .container import AgentContainerSpec, Mount
from .images import Arch
from .runtime import ROLE_LABEL, RUN_LABEL

AGENT_ROLE = "agent"
# Claude Code can't update itself: its volume is read-only, and its download hosts aren't allowed domains.
CLAUDE_CODE_ENV = {"DISABLE_AUTOUPDATER": "1"}
CLAUDE_CODE_COMMAND = CLAUDE_CODE_LATEST
# What a terminal tells the programs in it about itself, like how many colors it shows.
TERMINAL_ENV = ("TERM", "COLORTERM")


def get_agent_container_name(version: str) -> str:
    """Get the name of the agent container of an Odoo version, like `otk-19.0-agent`."""
    return f"otk-{version}-{AGENT_ROLE}"


def get_agent_files_dir(version: str) -> Path:
    """Get the folder of the files the agent container of an Odoo version mounts, outside the multiverse."""
    return get_state_dir() / "agent" / version


def build_agent_run_command(spec: AgentContainerSpec, *, version: str, arch: Arch) -> list[str]:
    """Build the `docker run` command that creates the agent container of a version, in the background.

    :param spec: The specification of the container.
    :param version: The Odoo version, like `19.0`.
    :param arch: The architecture to run, the one of the image.
    :return: The command.
    """
    run = ["docker", "run", "--detach", "--name", get_agent_container_name(version)]
    run += ["--label", f"{RUN_LABEL}={version}", "--label", f"{ROLE_LABEL}={AGENT_ROLE}"]
    run += ["--platform", f"linux/{arch}", "--network", spec.network, "--workdir", str(spec.work_dir)]
    run += list(spec.run_options)
    for mount in (*spec.all_mounts, Mount("volume", CLAUDE_CODE_VOLUME, CLAUDE_CODE_DIR, read_only=True)):
        run += ["--mount", mount.option()]
    for key, value in {**spec.env, **CLAUDE_CODE_ENV}.items():
        run += ["--env", f"{key}={value}"]
    # It keeps running until it's stopped, for the sessions that run in it.
    keep_running = "exec sleep infinity"
    main = f"{spec.venv_link_command}; {keep_running}" if spec.venv_link_command else keep_running
    return [*run, spec.image, "bash", "-c", main]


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
