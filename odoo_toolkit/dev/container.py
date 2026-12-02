"""The specification of the agent container of a version directory: what it runs, what it sees, and where it can go.

The isolation of ADR 0001 lives here, in one place: the container is on a network with no route out except the egress
proxy, sees the multiverse at the same path as your machine, and can't change anything that runs on your machine later.
Building the specification only reads; `prepare_agent_container` writes what it needs before the container starts.
"""

import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from string import Template
from typing import Any, Literal, cast

from odoo_toolkit.multiverse_dirs import WORKTREE_SOURCE_DIR
from odoo_toolkit.mv.config import MULTIVERSE_CONFIG_DIR, get_agent_container_config, get_version_dirs

from .images import DOCKER_REPOSITORY
from .runtime import (
    CLAUDE_DIR,
    DB_HOST,
    DEV_NETWORK,
    DEVCONTAINER_VOLUMES,
    PROXY_URL,
    SMTP_HOST,
    VOLUMES,
    get_odoo_args,
)

INSTRUCTIONS_TEMPLATE = MULTIVERSE_CONFIG_DIR / ".devcontainer" / "CLAUDE.md"
# The instructions of the agent container, where the editor runs on your machine.
AGENT_INSTRUCTIONS_TEMPLATE = Path(__file__).parent / "agent_files" / "CLAUDE.md"

# Where the container gets your Claude Code plugins, as a read-only seed Claude Code loads them from, and where Claude
# Code reads the settings enabling them, which nothing in the container can change.
CLAUDE_PLUGIN_SEED_DIR = "/opt/claude-plugins"
CLAUDE_MANAGED_SETTINGS = "/etc/claude-code/managed-settings.json"

# No capabilities, so nothing in the container can change its network, and no way to gain privileges back.
HARDENING = ("--cap-drop=ALL", "--security-opt=no-new-privileges", "--init")

# Git's settings for the mounted multiverse. Its file system monitor doesn't work on it, so a `core.fsmonitor` of yours
# would only warn, and Git takes no locks it doesn't need, since your machine uses the same repositories.
GIT_ENV = {
    "GIT_CONFIG_COUNT": "3",
    "GIT_CONFIG_KEY_0": "core.checkStat",
    "GIT_CONFIG_VALUE_0": "minimal",
    "GIT_CONFIG_KEY_1": "core.trustctime",
    "GIT_CONFIG_VALUE_1": "false",
    "GIT_CONFIG_KEY_2": "core.fsmonitor",
    "GIT_CONFIG_VALUE_2": "false",
    "GIT_OPTIONAL_LOCKS": "0",
}


@dataclass(frozen=True)
class Mount:
    """A mount of the container, in the syntax both `docker run --mount` and dev containers read."""

    type: Literal["bind", "volume", "tmpfs"]
    # A path of your machine for a bind mount, the name of a volume, or nothing for a tmpfs.
    source: Path | str | None
    target: Path | str
    read_only: bool = False
    # What to create when the source of a bind mount is missing, since a bind mount needs something to mount.
    create: Literal["file", "dir"] | None = None

    def option(self) -> str:
        """Get the mount as an option, like `source=/a,target=/a,type=bind,readonly`."""
        if self.type == "tmpfs":
            # Everyone can write in it, since a tmpfs belongs to root, and the container doesn't run as root.
            return f"type=tmpfs,target={self.target},tmpfs-mode=1777"
        return f"source={self.source},target={self.target},type={self.type}" + (",readonly" if self.read_only else "")


@dataclass(frozen=True)
class AgentContainerSpec:
    """What the agent container of a version directory runs, sees and reaches."""

    image: str
    network: str
    multiverse_dir: Path
    work_dir: Path
    # Every mount except the multiverse, in order.
    mounts: tuple[Mount, ...]
    env: dict[str, str]
    run_options: tuple[str, ...]
    # The `.venv` of your machine, hidden behind an empty one that links to the image's own environment, if there is one.
    venv_dir: Path | None
    # How long it keeps running once nothing runs in it anymore, in seconds, or `0` to keep it running.
    idle_stop: int = 0
    # The files the mounts need, written before the container starts. `None` removes one written earlier.
    files: dict[Path, str | None] = field(default_factory=dict[Path, str | None])

    @property
    def venv_link_command(self) -> str | None:
        """Get the shell command that links the empty `.venv` to the image's own environment, when the container starts.

        A failure in it doesn't fail the commands that follow it.
        """
        if not self.venv_dir:
            return None
        return f'{{ for f in /venv/main/*; do ln -sfn "$f" "{self.venv_dir}/"; done; }} || true'

    @property
    def all_mounts(self) -> tuple[Mount, ...]:
        """Get every mount, starting with the multiverse at the same path as on your machine."""
        return (Mount("bind", self.multiverse_dir, self.multiverse_dir), *self.mounts)


def build_agent_container_spec(
    version_dir: Path, *, files_dir: Path, instructions_template: Path = INSTRUCTIONS_TEMPLATE
) -> AgentContainerSpec:
    """Build the specification of the agent container of a version directory.

    It only reads: your multiverse, its configuration and your Claude Code configuration.

    :param version_dir: The version directory.
    :param files_dir: Where the files the container mounts are written, outside its reach.
    :param instructions_template: The instructions for Claude Code in the container.
    :return: The specification.
    """
    multiverse_dir = version_dir.parent
    config = get_agent_container_config(multiverse_dir)
    claude_mounts, claude_env, claude_files = _get_claude_config(config.claude_mounts, files_dir)
    protected = _get_protected_editor_mounts(version_dir) + _get_protected_git_mounts(multiverse_dir)
    venv_dir = version_dir / ".venv"
    has_venv = venv_dir.is_dir()
    instructions_file = files_dir / "CLAUDE.md"
    mounts = (
        *(Mount("volume", volume, path) for volume, path in DEVCONTAINER_VOLUMES.items()),
        *protected,
        # The `.venv` of your machine is built for it, so it can't run here, and anything in it would run on your machine
        # later. The container gets an empty one in memory instead.
        *([Mount("tmpfs", None, venv_dir)] if has_venv else []),
        # How the container works, for Claude Code, where it reads its user instructions, which nothing in it can change.
        Mount("bind", instructions_file, f"{CLAUDE_DIR}/CLAUDE.md", read_only=True),
        *claude_mounts,
    )
    env = {
        **claude_env,
        "PYTHONPYCACHEPREFIX": VOLUMES["otk-pycache"],
        "CLAUDE_CONFIG_DIR": CLAUDE_DIR,
        # The terminal shows paths from here, which is `~mv`.
        "OTK_MULTIVERSE_DIR": str(multiverse_dir),
        **_get_proxy_env(),
        **GIT_ENV,
    }
    files: dict[Path, str | None] = {
        instructions_file: _get_instructions(version_dir, instructions_template, odoo_args=get_odoo_args(version_dir)),
        **claude_files,
    }
    return AgentContainerSpec(
        image=f"{DOCKER_REPOSITORY}:{version_dir.name}",
        network=DEV_NETWORK,
        multiverse_dir=multiverse_dir,
        work_dir=version_dir,
        mounts=mounts,
        env=env,
        run_options=HARDENING,
        venv_dir=venv_dir if has_venv else None,
        idle_stop=config.idle_stop,
        files=files,
    )


def prepare_agent_container(spec: AgentContainerSpec) -> None:
    """Write what the mounts of an agent container need: its files, and the bind sources that are missing."""
    for path, content in spec.files.items():
        if content is None:
            path.unlink(missing_ok=True)
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding="utf-8")
    for mount in spec.mounts:
        source = Path(str(mount.source))
        if mount.create and not source.exists():
            if mount.create == "dir":
                source.mkdir()
            else:
                source.touch()


def _get_claude_config(names: list[str], files_dir: Path) -> tuple[list[Mount], dict[str, str], dict[Path, str | None]]:
    """Get what the agent container gets of your Claude Code configuration.

    The folders you want in the container (`claude_mounts` in `multiverse.toml`, all of them by default) are
    mounted read-only, and the ones that don't exist are left out, since a bind mount needs something to mount. Your
    plugins aren't mounted in `~/.claude/plugins` of the container, which keeps its own plugins and their data, but as
    a read-only seed Claude Code loads them from.

    A read-only managed settings file, which nothing in the container can change, enables the plugins enabled on your
    machine. It's all the container gets of your settings.

    :param names: The folders of your Claude Code configuration you want in the container.
    :param files_dir: Where the managed settings file is written.
    :return: The mounts, the environment variables, and the managed settings file with its content, or `None` to
        remove one written earlier.
    """
    config_dir = Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")
    mounts: list[Mount] = []
    env: dict[str, str] = {}
    managed_settings: dict[str, Any] = {}
    for name in names:
        source = config_dir / name
        if not source.is_dir():
            continue
        if name != "plugins":
            mounts.append(Mount("bind", source, f"{CLAUDE_DIR}/{name}", read_only=True))
            continue
        mounts.append(Mount("bind", source, CLAUDE_PLUGIN_SEED_DIR, read_only=True))
        env["CLAUDE_CODE_PLUGIN_SEED_DIR"] = CLAUDE_PLUGIN_SEED_DIR
        if enabled := _get_enabled_plugins(config_dir):
            managed_settings["enabledPlugins"] = enabled
    managed_settings_file = files_dir / "managed-settings.json"
    if not managed_settings:
        return mounts, env, {managed_settings_file: None}
    mounts.append(Mount("bind", managed_settings_file, CLAUDE_MANAGED_SETTINGS, read_only=True))
    return mounts, env, {managed_settings_file: json.dumps(managed_settings, indent=4) + "\n"}


def _get_enabled_plugins(config_dir: Path) -> dict[str, bool]:
    """Get the plugins enabled in the settings of your Claude Code configuration, like `{"plugin@marketplace": True}`."""
    try:
        with (config_dir / "settings.json").open(encoding="utf-8") as file:
            settings = json.load(file)
    except (OSError, ValueError):
        return {}
    plugins = cast("dict[str, Any]", settings).get("enabledPlugins") if isinstance(settings, dict) else None
    if not isinstance(plugins, dict):
        return {}
    return {
        name: True
        for name, enabled in cast("dict[Any, Any]", plugins).items()
        if isinstance(name, str) and enabled is True
    }


def _get_proxy_env() -> dict[str, str]:
    """Get the environment variables that send what the container does on the network through the egress proxy."""
    no_proxy = f"{DB_HOST},{SMTP_HOST},localhost,127.0.0.1,::1"
    return {
        # Telemetry and update checks would only be refused, and show up as noise.
        "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1",
        "HTTP_PROXY": PROXY_URL,
        "HTTPS_PROXY": PROXY_URL,
        "http_proxy": PROXY_URL,
        "https_proxy": PROXY_URL,
        "NO_PROXY": no_proxy,
        "no_proxy": no_proxy,
    }


def _get_instructions(version_dir: Path, template: Path, *, odoo_args: list[str]) -> str:
    """Get the instructions for Claude Code in the agent container of a version directory."""
    repos = sorted(path.name for path in version_dir.iterdir() if (path / ".git").exists())
    return Template(template.read_text(encoding="utf-8")).safe_substitute(
        version=version_dir.name,
        multiverse_dir=version_dir.parent,
        version_dir=version_dir,
        repos=", ".join(f"`{repo}`" for repo in repos) or "`odoo`",
        odoo_bin=version_dir / "odoo" / "odoo-bin",
        odoo_args=" ".join(odoo_args),
        db_host=DB_HOST,
        smtp_host=SMTP_HOST,
    )


def _get_protected_editor_mounts(version_dir: Path) -> list[Mount]:
    """Get the read-only mounts of what the editor runs on your machine by itself, in every version of the multiverse.

    That's the tasks and settings of Visual Studio Code, which switch off what would run project code by itself, and
    what the Odoo language server runs when a window opens: the interpreter and `tsserver` of the `odools.toml` files it
    reads in the version directory and every folder above it, of which the container only sees the multiverse, and the
    JavaScript tooling of Community, which has that `tsserver` and the ESLint that the ESLint extension loads. And the
    dev container configuration of a version that still has one. Every container sees all the versions, so the versions
    that aren't its own are protected as well.
    """
    multiverse_dir = version_dir.parent
    mounts = [_protect(multiverse_dir / "odools.toml")]
    for editor_dir in sorted({version_dir, *get_version_dirs(multiverse_dir)}):
        if (editor_dir / ".devcontainer").is_dir():
            mounts.append(_protect(editor_dir / ".devcontainer", "dir"))
        mounts += [_protect(editor_dir / ".vscode", "dir"), _protect(editor_dir / "odools.toml")]
        if (editor_dir / "odoo").is_dir():
            mounts.append(_protect(editor_dir / "odoo" / "node_modules", "dir"))
    return mounts


def _protect(path: Path, create: Literal["file", "dir"] = "file") -> Mount:
    """Get the read-only mount of a path at the same path in the container.

    What's missing is created empty when the container is prepared, since a bind mount needs something to mount, and
    one created in the container could be written.
    """
    return Mount("bind", path, path, read_only=True, create=create)


def _get_protected_git_mounts(multiverse_dir: Path) -> list[Mount]:
    """Get the read-only mounts of the Git files of every repository in the multiverse.

    The container can stage, commit and switch branches, but not change what Git runs, or where it finds what it runs,
    since that would run the next time you use Git on your machine: the config, with its aliases and settings like
    `core.fsmonitor`, and the hooks of every repository, and the files that lead Git to them. Every container sees all
    the repositories, since the worktrees of all versions share the bare ones, and the other repositories, like the
    pinned ones, have a `.git` folder in their version directory.
    """
    git_dirs = sorted((multiverse_dir / WORKTREE_SOURCE_DIR).glob("*/.bare"))
    git_dirs += sorted(path for path in multiverse_dir.glob("*/*/.git") if path.is_dir() and not path.is_symlink())

    mounts: list[Mount] = []
    for git_dir in git_dirs:
        mounts += [_protect(git_dir / "config"), _protect(git_dir / "hooks", "dir")]
        # A worktree finds the shared Git data through `commondir`, and has a config of its own once
        # `extensions.worktreeConfig` is on, which `git sparse-checkout` turns on.
        for worktree_dir in sorted(path for path in git_dir.glob("worktrees/*") if path.is_dir()):
            mounts += [_protect(worktree_dir / "commondir"), _protect(worktree_dir / "config.worktree")]
    # The `.git` file of a worktree says where its Git data is.
    mounts += [
        _protect(path) for path in sorted(multiverse_dir.glob("*/*/.git")) if path.is_file() and not path.is_symlink()
    ]
    return mounts
