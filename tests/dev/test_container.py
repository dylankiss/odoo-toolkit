import json
from pathlib import Path

import pytest

from odoo_toolkit.dev.container import Mount, build_agent_container_spec, prepare_agent_container
from tests.mv.conftest import make_version_dir


def test_the_agent_container_has_no_route_out(tmp_path: Path) -> None:
    multiverse_dir = tmp_path / "mv"
    version_dir = make_version_dir(multiverse_dir)

    spec = build_agent_container_spec(version_dir, files_dir=tmp_path / "files")

    assert spec.image == "dylankiss/odoo-dev:19.0"
    # It's on the network of the services, which only the egress proxy leaves, and everything that honors the proxy
    # variables uses the proxy, except for the services next to it.
    assert spec.network == "otk-dev"
    for name in ("HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy"):
        assert spec.env[name] == "http://otk-egress:3128"
    assert spec.env["NO_PROXY"].split(",")[:2] == ["otk-postgres", "otk-mailpit"]
    # It can't gain privileges, and has none of the capabilities that would let it change its network.
    assert spec.run_options == ("--cap-drop=ALL", "--security-opt=no-new-privileges", "--init")
    # The multiverse is at the same path as on your machine, and nothing else of your machine is mounted writable.
    assert spec.all_mounts[0] == Mount("bind", multiverse_dir, multiverse_dir)
    assert spec.work_dir == version_dir
    writable_binds = [mount for mount in spec.all_mounts if mount.type == "bind" and not mount.read_only]
    assert writable_binds == [spec.all_mounts[0]]


def test_the_agent_container_cannot_change_what_runs_on_your_machine(tmp_path: Path) -> None:
    multiverse_dir = tmp_path / "mv"
    version_dir = make_version_dir(multiverse_dir)
    (version_dir / ".vscode").mkdir()
    (version_dir / "odools.toml").write_text("[[config]]\n")
    other_version_dir = make_version_dir(multiverse_dir, "18.0")
    bare_dir = multiverse_dir / ".worktree-source" / "odoo" / ".bare"
    (bare_dir / "worktrees" / "odoo").mkdir(parents=True)
    (bare_dir / "config").write_text("[core]\n\tbare = true\n")

    spec = build_agent_container_spec(version_dir, files_dir=tmp_path / "files")

    read_only = {mount.source for mount in spec.mounts if mount.read_only}
    # The editor's tasks and settings, and what Git runs or where it finds it: the config and hooks of every
    # repository, the files of the worktrees that lead Git to them, and the `.git` files of the version directory.
    worktree_dir = bare_dir / "worktrees" / "odoo"
    assert {
        version_dir / ".vscode",
        bare_dir / "config",
        bare_dir / "hooks",
        worktree_dir / "commondir",
        worktree_dir / "config.worktree",
        version_dir / "odoo" / ".git",
        version_dir / "enterprise" / ".git",
    } <= read_only
    # What the editor runs on your machine by itself, in every version, since the container sees them all: the tasks
    # and settings, the configuration of the Odoo language server in the version directory and the multiverse, which says
    # what interpreter and `tsserver` it runs, and the JavaScript tooling that it and ESLint run.
    for editor_dir in (version_dir, other_version_dir):
        assert {
            editor_dir / ".vscode",
            editor_dir / "odools.toml",
            editor_dir / "odoo" / "node_modules",
        } <= read_only
    assert multiverse_dir / "odools.toml" in read_only
    # The rest of the Git data can be written, so staging, committing and switching branches work.
    assert bare_dir not in read_only
    # Building only reads: what's missing is only created when the container is prepared.
    assert not (bare_dir / "hooks").exists()
    assert not (tmp_path / "files").exists()

    prepare_agent_container(spec)

    # A bind mount needs something to mount, so what's missing is created empty, and what's there is left alone.
    assert (bare_dir / "hooks").is_dir()
    assert (worktree_dir / "config.worktree").read_text() == ""
    assert (bare_dir / "config").read_text() == "[core]\n\tbare = true\n"
    assert (multiverse_dir / "odools.toml").read_text() == ""
    assert (version_dir / "odools.toml").read_text() == "[[config]]\n"
    assert (other_version_dir / ".vscode").is_dir()
    assert (version_dir / "odoo" / "node_modules").is_dir()
    assert "Odoo 19.0" in (tmp_path / "files" / "CLAUDE.md").read_text()


def test_the_agent_container_hides_the_venv_of_your_machine(tmp_path: Path) -> None:
    version_dir = make_version_dir(tmp_path / "mv")
    venv_dir = version_dir / ".venv"
    venv_dir.mkdir()

    spec = build_agent_container_spec(version_dir, files_dir=tmp_path / "files")

    # It's built for your machine and would run there later, so the container gets an empty one in memory instead.
    assert Mount("tmpfs", None, venv_dir) in spec.mounts
    assert not [mount for mount in spec.mounts if mount.source == venv_dir]
    assert spec.venv_dir == venv_dir

    venv_dir.rmdir()
    spec = build_agent_container_spec(version_dir, files_dir=tmp_path / "files")
    assert not [mount for mount in spec.mounts if mount.type == "tmpfs"]
    assert spec.venv_dir is None


def test_the_agent_container_links_the_hidden_venv_to_its_own_environment(tmp_path: Path) -> None:
    version_dir = make_version_dir(tmp_path / "mv")
    (version_dir / ".venv").mkdir()

    spec = build_agent_container_spec(version_dir, files_dir=tmp_path / "files")

    command = spec.venv_link_command
    assert command is not None
    assert f'ln -sfn "$f" "{version_dir / ".venv"}/"' in command
    assert "/venv/main/" in command
    # Linking can fail without stopping the commands that follow it.
    assert command.endswith("|| true")


def test_the_agent_container_cannot_change_your_claude_configuration(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    claude_dir = tmp_path / "claude"
    for name in ("skills", "agents", "plugins"):
        (claude_dir / name).mkdir(parents=True)
    (claude_dir / "settings.json").write_text('{"enabledPlugins": {"on@market": true}}')
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(claude_dir))
    version_dir = make_version_dir(tmp_path / "mv")
    files_dir = tmp_path / "files"

    spec = build_agent_container_spec(version_dir, files_dir=files_dir)

    # Your folders, the managed settings enabling your plugins, and the instructions are all there, and all read-only.
    claude_mounts = [
        mount
        for mount in spec.mounts
        if mount.type == "bind"
        and (
            mount.source in {claude_dir / "skills", claude_dir / "agents", claude_dir / "plugins"}
            or Path(str(mount.source)).parent == files_dir
        )
    ]
    assert {mount.target for mount in claude_mounts} == {
        "/home/odoo/.claude/skills",
        "/home/odoo/.claude/agents",
        "/opt/claude-plugins",
        "/etc/claude-code/managed-settings.json",
        "/home/odoo/.claude/CLAUDE.md",
    }
    assert all(mount.read_only for mount in claude_mounts)
    # Claude Code's own folder is a volume of the container, so your login and conversations stay out.
    assert Mount("volume", "otk-claude", "/home/odoo/.claude") in spec.mounts


def test_the_agent_container_gets_none_of_your_claude_configuration_when_you_opt_out(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    claude_dir = tmp_path / "claude"
    (claude_dir / "plugins").mkdir(parents=True)
    (claude_dir / "settings.json").write_text('{"enabledPlugins": {"on@market": true}}')
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(claude_dir))
    version_dir = make_version_dir(tmp_path / "mv")
    files_dir = tmp_path / "files"
    prepare_agent_container(build_agent_container_spec(version_dir, files_dir=files_dir))
    assert (files_dir / "managed-settings.json").is_file()

    (tmp_path / "mv" / "multiverse.toml").write_text("[agent_container]\nclaude_mounts = []\n")
    spec = build_agent_container_spec(version_dir, files_dir=files_dir)
    prepare_agent_container(spec)

    # Opting out removes all of it, including the managed settings written earlier.
    assert not (files_dir / "managed-settings.json").exists()
    assert "CLAUDE_CODE_PLUGIN_SEED_DIR" not in spec.env
    assert not [
        mount for mount in spec.mounts if str(claude_dir) in str(mount.source) or "managed" in str(mount.target)
    ]


@pytest.mark.parametrize(
    ("settings", "enabled"),
    [
        (None, None),
        ("{broken", None),
        ('{"enabledPlugins": ["a@b"]}', None),
        ('{"enabledPlugins": {"a@b": true, "c@d": false, "e@f": "yes"}}', {"a@b": True}),
    ],
)
def test_the_agent_container_enables_only_the_plugins_it_can_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, settings: str | None, enabled: dict[str, bool] | None
) -> None:
    claude_dir = tmp_path / "claude"
    (claude_dir / "plugins").mkdir(parents=True)
    if settings is not None:
        (claude_dir / "settings.json").write_text(settings)
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(claude_dir))
    files_dir = tmp_path / "files"

    prepare_agent_container(build_agent_container_spec(make_version_dir(tmp_path / "mv"), files_dir=files_dir))

    managed = files_dir / "managed-settings.json"
    # Settings that are missing, broken or of another shape enable nothing, and a plugin is only enabled by `true`.
    assert (json.loads(managed.read_text()) if managed.exists() else None) == (
        {"enabledPlugins": enabled} if enabled else None
    )
