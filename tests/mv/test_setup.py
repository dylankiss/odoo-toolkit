import json
import subprocess
import tomllib
from pathlib import Path
from typing import Any

import pytest
from typer.testing import CliRunner

from odoo_toolkit.dev import allowed_domains, container, runtime
from odoo_toolkit.git_cli import Git
from odoo_toolkit.main import app
from odoo_toolkit.mv import clone as mv_clone
from odoo_toolkit.mv import config as mv_config
from odoo_toolkit.mv import configure as mv_configure
from odoo_toolkit.mv import setup as mv_setup
from odoo_toolkit.mv.config import KNOWN_REPOS
from odoo_toolkit.mv.repos import Outcome, RepoResult
from tests.mv.conftest import git, make_version_dir, run_setup


def stub_slow_steps(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Stub the Python environment and JavaScript tooling steps, which need the network and take minutes.

    :return: The names of the version directories the Python environment step was called for.
    """
    calls: list[str] = []

    def setup_python_env(version_dir: Path, **_: object) -> RepoResult:
        calls.append(version_dir.name)
        return RepoResult("python", Outcome.UPDATED, "stub")

    def setup_js_tooling(_: Path) -> RepoResult:
        return RepoResult("javascript", Outcome.SKIPPED, "stub")

    monkeypatch.setattr(mv_setup, "setup_python_env", setup_python_env)
    monkeypatch.setattr(mv_setup, "setup_js_tooling", setup_js_tooling)
    return calls


def get_source_dir(tmp_path: Path, repo: str = "odoo") -> Path:
    """Get where the bare clone of a versioned repository goes, in the multiverse of a test."""
    return tmp_path / "mv" / ".worktree-source" / repo


@pytest.fixture
def github(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Create local GitHub-like remotes, and clone from them.

    - `odoo/odoo` has version branches, and staging and forward-port branches that must not be fetched.
    - `odoo/upgrade` is a shared repository.
    - `odoo/odoofin` is a pinned repository with version branches, running on its default branch `18.0`.
    - `odoo/i18n-apps` is a pinned repository on `master`, with modules for Odoo 20.0.
    - `odoo/mobile` is a standalone repository.
    """
    remotes_dir = tmp_path / "remotes"
    seed = tmp_path / "seed"
    remote_branches: list[tuple[str, str, list[str]]] = [
        ("odoo", "odoo", ["master", "19.0", "20.0", "tmp.19.0", "staging.19.0", "saas-19.2-fix-abc-fw"]),
        ("odoo-dev", "odoo", []),
        ("odoo", "upgrade", ["master"]),
        ("odoo", "odoofin", ["master", "18.0", "19.0"]),
        ("odoo", "i18n-apps", ["master"]),
        ("odoo", "mobile", ["master"]),
    ]
    for owner, repo, branches in remote_branches:
        remote = remotes_dir / owner / f"{repo}.git"
        git(tmp_path, "init", "-q", "--bare", str(remote))
        git(remote, "config", "uploadpack.allowFilter", "true")
        if branches:
            git(tmp_path, "init", "-q", str(seed / repo))
            (seed / repo / "requirements.txt").write_text("requests\n")
            if repo == "i18n-apps":
                (seed / repo / "i18n_sync").mkdir()
                (seed / repo / "i18n_sync" / "__manifest__.py").write_text("{'name': 'Sync', 'version': '20.0.1.0'}")
            git(seed / repo, "add", ".")
            git(seed / repo, "commit", "-q", "-m", "init")
            for branch in branches:
                git(seed / repo, "push", "-q", str(remote), f"master:{branch}")
    git(remotes_dir / "odoo" / "odoofin.git", "symbolic-ref", "HEAD", "refs/heads/18.0")
    monkeypatch.setattr(mv_config, "GIT_URL", f"file://{remotes_dir}/{{owner}}/{{repo}}.git")
    return remotes_dir


def test_clone_bare_repo_configures_remotes(tmp_path: Path, github: Path) -> None:
    repo_dir = get_source_dir(tmp_path)

    result = mv_clone.clone_bare_repo(KNOWN_REPOS["odoo"], repo_dir)

    assert result.outcome == Outcome.UPDATED
    bare = repo_dir / ".bare"
    assert git(bare, "config", "--get-all", "remote.origin.fetch").splitlines() == [
        "+refs/heads/master:refs/remotes/origin/master",
    ]
    # Without a branch suffix, your branches are the ones ending with the start of your Git email.
    assert git(bare, "config", "--get-all", "remote.dev.fetch") == "+refs/heads/*-test:refs/remotes/dev/*-test"
    # Only the default branch is cloned as a local branch.
    assert git(bare, "for-each-ref", "--format=%(refname)", "refs/heads") == "refs/heads/master"
    assert git(bare, "remote", "get-url", "dev") == f"file://{github}/odoo-dev/odoo.git"
    assert git(bare, "remote", "get-url", "--push", "origin") == "NO_PUSH_TRY_DEV_REPO"
    assert git(bare, "config", "remote.origin.partialclonefilter") == "blob:none"
    assert (repo_dir / ".git").read_text() == "gitdir: ./.bare\n"
    # Running it again doesn't clone again, and a branch suffix given once is remembered.
    assert mv_clone.clone_bare_repo(KNOWN_REPOS["odoo"], repo_dir, branch_suffix="abcd").outcome == Outcome.UPDATED
    assert mv_clone.clone_bare_repo(KNOWN_REPOS["odoo"], repo_dir).outcome == Outcome.SKIPPED
    assert git(bare, "config", "--get-all", "remote.dev.fetch") == "+refs/heads/*-abcd:refs/remotes/dev/*-abcd"


@pytest.mark.usefixtures("github")
def test_clone_bare_repo_with_full_history(tmp_path: Path) -> None:
    repo_dir = get_source_dir(tmp_path)

    result = mv_clone.clone_bare_repo(KNOWN_REPOS["odoo"], repo_dir, full_history=True)

    assert result == RepoResult("odoo", Outcome.UPDATED, "cloned with its full history")
    bare = repo_dir / ".bare"
    assert git(bare, "config", "--get", "remote.origin.partialclonefilter", check=False) == ""
    assert not git(bare, "rev-list", "--objects", "--all", "--missing=print", "--filter-print-omitted").count("?")


@pytest.mark.usefixtures("github")
def test_clone_bare_repo_completes_a_partial_clone(tmp_path: Path) -> None:
    repo_dir = get_source_dir(tmp_path)
    mv_clone.clone_bare_repo(KNOWN_REPOS["odoo"], repo_dir)
    bare = repo_dir / ".bare"
    assert git(bare, "rev-list", "--objects", "--all", "--missing=print").count("?")

    result = mv_clone.clone_bare_repo(KNOWN_REPOS["odoo"], repo_dir, full_history=True)

    assert result == RepoResult("odoo", Outcome.UPDATED, "downloaded its full history")
    assert git(bare, "config", "--get", "remote.origin.promisor", check=False) == ""
    assert not git(bare, "rev-list", "--objects", "--all", "--missing=print").count("?")
    # Nothing is left to download, so blame works without GitHub.
    git(bare, "remote", "set-url", "origin", "file:///nonexistent")
    assert git(bare, "blame", "-L1,1", "master", "--", "requirements.txt")
    assert mv_clone.clone_bare_repo(KNOWN_REPOS["odoo"], repo_dir, full_history=True).outcome == Outcome.SKIPPED


@pytest.mark.usefixtures("github")
def test_add_worktree_tracks_origin(tmp_path: Path) -> None:
    repo_dir = get_source_dir(tmp_path)
    mv_clone.clone_bare_repo(KNOWN_REPOS["odoo"], repo_dir)
    worktree = tmp_path / "mv" / "19.0" / "odoo"

    result = mv_setup.add_worktree(repo_dir / ".bare", worktree, "19.0")

    assert result == RepoResult("19.0/odoo", Outcome.UPDATED, "added")
    assert git(worktree, "rev-parse", "--abbrev-ref", "HEAD") == "19.0"
    assert git(worktree, "rev-parse", "--abbrev-ref", "@{upstream}") == "origin/19.0"
    assert mv_setup.add_worktree(repo_dir / ".bare", worktree, "19.0").outcome == Outcome.SKIPPED

    # Fetching only updates the branches in use, not the staging, temporary or forward-port branches.
    git(repo_dir / ".bare", "fetch", "-q", "origin")
    fetched = git(repo_dir / ".bare", "for-each-ref", "--format=%(refname:lstrip=3)", "refs/remotes/origin").split()
    assert sorted(set(fetched) - {"HEAD"}) == ["19.0", "master"]

    missing = mv_setup.add_worktree(repo_dir / ".bare", tmp_path / "mv" / "saas-19.2" / "odoo", "saas-19.2")
    assert missing.outcome == Outcome.SKIPPED
    assert "no [b]saas-19.2[/b] branch" in missing.message


def test_write_commit_graph(tmp_path: Path) -> None:
    repo_dir = tmp_path / "repo"
    git(tmp_path, "init", "-q", str(repo_dir))
    git(repo_dir, "commit", "-q", "--allow-empty", "-m", "first")
    chain = repo_dir / ".git" / "objects" / "info" / "commit-graphs" / "commit-graph-chain"

    assert mv_clone.write_commit_graph(Git(repo_dir), "repo") == RepoResult(
        "repo",
        Outcome.UPDATED,
        "commit graph written",
    )
    assert chain.is_file()
    # Without new commits, there's nothing to do.
    assert mv_clone.write_commit_graph(Git(repo_dir), "repo").outcome == Outcome.SKIPPED
    git(repo_dir, "commit", "-q", "--allow-empty", "-m", "second")
    assert mv_clone.write_commit_graph(Git(repo_dir), "repo") == RepoResult(
        "repo",
        Outcome.UPDATED,
        "commit graph updated",
    )


def test_link_repos_uses_relative_links(tmp_path: Path) -> None:
    version_dir = tmp_path / "mv" / "19.0"
    version_dir.mkdir(parents=True)
    (tmp_path / "mv" / "upgrade").mkdir()
    # A regular folder is never replaced by a link.
    (version_dir / "upgrade-util").mkdir()

    result = mv_configure.link_repos(version_dir, ["upgrade", "upgrade-util"])

    assert result.outcome == Outcome.WARNING
    assert "[b]upgrade-util[/b] already exist" in result.message
    assert (version_dir / "upgrade").readlink() == Path("../upgrade")
    assert (version_dir / "upgrade").resolve() == (tmp_path / "mv" / "upgrade").resolve()
    assert not (version_dir / "upgrade-util").is_symlink()
    # A link of your own, to another clone, is kept.
    (version_dir / "upgrade").unlink()
    (version_dir / "upgrade").symlink_to(tmp_path / "elsewhere")
    mv_configure.link_repos(version_dir, ["upgrade"])
    assert (version_dir / "upgrade").readlink() == tmp_path / "elsewhere"


def test_write_ruff_config(tmp_path: Path) -> None:
    version_dir = tmp_path / "19.0"
    version_dir.mkdir()
    config_file = version_dir / "ruff.toml"

    # Without Odoo's own rules to extend, it follows the ones of master in the multiverse directory.
    assert mv_configure.write_ruff_config(version_dir, reset=False).outcome == Outcome.UPDATED
    assert 'extend = "../ruff-odoo.toml"' in config_file.read_text()
    assert mv_configure.write_ruff_config(version_dir, reset=False).outcome == Outcome.SKIPPED

    # With them, it follows the rules of this version.
    (version_dir / "odoo").mkdir()
    (version_dir / "odoo" / "ruff.toml").write_text("")
    assert mv_configure.write_ruff_config(version_dir, reset=True).outcome == Outcome.UPDATED
    assert 'extend = "odoo/ruff.toml"' in config_file.read_text()


def test_write_root_config_follows_odoo_ruff_rules(tmp_path: Path) -> None:
    odoo_ruff_file = tmp_path / "ruff-odoo.toml"
    bundled = (mv_configure.MULTIVERSE_CONFIG_DIR / "ruff-odoo.toml").read_text()

    mv_configure.write_root_config(tmp_path, reset_config=False)

    assert odoo_ruff_file.read_text() == bundled
    assert 'extend = "ruff-odoo.toml"' in (tmp_path / "ruff.toml").read_text()
    # Existing files are kept, unless resetting.
    odoo_ruff_file.write_text("# mine\n")
    mv_configure.write_root_config(tmp_path, reset_config=False)
    assert odoo_ruff_file.read_text() == "# mine\n"
    mv_configure.write_root_config(tmp_path, reset_config=True)
    assert odoo_ruff_file.read_text() == bundled


def test_write_vscode_config(tmp_path: Path) -> None:
    version_dir = tmp_path / "19.0"
    version_dir.mkdir()
    (tmp_path / "upgrade" / ".git").mkdir(parents=True)
    (version_dir / "upgrade").symlink_to(Path("..") / "upgrade")

    result = mv_configure.write_vscode_config(version_dir, reset=False)

    assert result.outcome == Outcome.UPDATED
    settings = json.loads((version_dir / ".vscode" / "settings.json").read_text())
    # The interpreter is the one VS Code finds in `.venv`, so the dev container can use the image's instead.
    assert "python.defaultInterpreterPath" not in settings
    assert settings["git.scanRepositories"] == ["upgrade"]
    # Vendored libraries are left out of searching and watching, but translations stay in, since people work on them.
    assert settings["search.exclude"]["**/static/lib"] is True
    assert settings["files.watcherExclude"]["**/static/lib/**"] is True
    assert "**/i18n/*.po" not in settings["search.exclude"]
    launch = json.loads((version_dir / ".vscode" / "launch.json").read_text())
    tasks = json.loads((version_dir / ".vscode" / "tasks.json").read_text())
    run_and_debug = launch["configurations"][0]
    # F5 runs Odoo with the debugger, and the paths are the same in the container, so no mappings are needed.
    assert run_and_debug["preLaunchTask"] in {task["label"] for task in tasks["tasks"]}
    assert run_and_debug["postDebugTask"] in {task["label"] for task in tasks["tasks"]}
    assert "pathMappings" not in run_and_debug
    # Existing configuration is kept, unless resetting.
    assert mv_configure.write_vscode_config(version_dir, reset=False).outcome == Outcome.SKIPPED
    assert mv_configure.write_vscode_config(version_dir, reset=True).outcome == Outcome.UPDATED


@pytest.mark.usefixtures("github")
def test_cli_reset_config_keeps_shared_repos_of_earlier_setup(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    stub_slow_steps(monkeypatch)
    root = tmp_path / "mv"
    assert run_setup(root, "-b", "19.0", "-r", "odoo", "-r", "upgrade").exit_code == 0

    # Setting up only `odoo` again must not drop the `upgrade` link from the configuration.
    result = run_setup(root, "-b", "19.0", "-r", "odoo", "--reset-config")

    assert result.exit_code == 0, result.output
    assert (root / "19.0" / "upgrade").is_symlink()
    settings = json.loads((root / "19.0" / ".vscode" / "settings.json").read_text())
    assert settings["git.scanRepositories"] == ["upgrade"]


def test_configure_language_server_gives_it_its_paths(tmp_path: Path) -> None:
    version_dir = make_version_dir(tmp_path / "mv")
    (version_dir / "odoo" / "odoo").mkdir(parents=True)
    (version_dir / "odoo" / "odoo" / "release.py").write_text("")
    (version_dir / ".venv" / "bin").mkdir(parents=True)
    (version_dir / ".venv" / "bin" / "python").write_text("")
    (version_dir / "odoo" / "node_modules" / ".bin").mkdir(parents=True)
    (version_dir / "odoo" / "node_modules" / ".bin" / "tsserver").write_text("")

    assert mv_configure.configure_language_server(version_dir).outcome == Outcome.UPDATED

    config = tomllib.loads((version_dir / "odools.toml").read_text())["config"][0]
    # Relative to the workspace folder, so the same file works in a dev container. Enterprise comes first.
    assert config["python_path"] == "${workspaceFolder}/.venv/bin/python"
    assert config["odoo_path"] == "${workspaceFolder}/odoo"
    assert config["addons_paths"] == ["${workspaceFolder}/enterprise", "${workspaceFolder}/odoo/addons"]
    # It only looks for `tsserver` on the `PATH`, so it gets the one of the JavaScript tooling.
    assert config["tsserver_command"] == str(version_dir / "odoo" / "node_modules" / ".bin" / "tsserver")


def test_configure_language_server_leaves_out_what_is_not_there(tmp_path: Path) -> None:
    version_dir = tmp_path / "mv" / "19.0"
    version_dir.mkdir(parents=True)

    mv_configure.configure_language_server(version_dir)

    # An empty list of addons paths would turn the automatic detection off, and a missing `tsserver` the default on.
    assert tomllib.loads((version_dir / "odools.toml").read_text())["config"] == [{}]


def test_write_devcontainer_config(tmp_path: Path) -> None:
    multiverse_dir = tmp_path / "mv"
    version_dir = make_version_dir(multiverse_dir)
    (version_dir / ".vscode").mkdir()

    result = mv_configure.write_devcontainer_config(version_dir, reset=False)

    assert result == RepoResult("devcontainer", Outcome.UPDATED, "wrote [b]devcontainer.json[/b]")
    config_file = version_dir / ".devcontainer" / "devcontainer.json"
    config = json.loads(config_file.read_text())
    assert config["image"] == "dylankiss/odoo-dev:19.0"
    # The multiverse is mounted at the same path, so links and worktrees work, and nothing else of your machine is.
    assert config["workspaceMount"] == f"source={multiverse_dir},target={multiverse_dir},type=bind"
    assert config["workspaceFolder"] == str(version_dir)
    # What runs on your machine later can't be changed from the container, if it exists: there is no `.venv` here.
    read_only = [mount for mount in config["mounts"] if mount.endswith("readonly")]
    assert read_only[:2] == [
        f"source={version_dir / name},target={version_dir / name},type=bind,readonly"
        for name in (".devcontainer", ".vscode")
    ]
    # And the `.git` files of the worktrees, which say where their Git data is (see the test below for the rest).
    assert read_only[2:4] == [
        f"source={path},target={path},type=bind,readonly"
        for path in (version_dir / "enterprise" / ".git", version_dir / "odoo" / ".git")
    ]
    # Claude Code finds the instructions of the container where it reads its own, and they can't be changed from inside.
    instructions_file = version_dir / ".devcontainer" / "CLAUDE.md"
    assert read_only[4:5] == [f"source={instructions_file},target=/home/odoo/.claude/CLAUDE.md,type=bind,readonly"]
    # Claude Code keeps its login in a volume of its own, so you log in once and your own login stays out.
    assert "source=otk-claude,target=/home/odoo/.claude,type=volume" in config["mounts"]
    assert config["containerEnv"]["CLAUDE_CONFIG_DIR"] == "/home/odoo/.claude"
    assert config["containerEnv"]["OTK_MULTIVERSE_DIR"] == str(multiverse_dir)
    extensions = config["customizations"]["vscode"]["extensions"]
    recommended = json.loads((mv_configure.MULTIVERSE_CONFIG_DIR / ".vscode" / "extensions.json").read_text())
    assert extensions == ["anthropic.claude-code", *recommended["recommendations"]]
    assert config["customizations"]["vscode"]["settings"]["python.defaultInterpreterPath"] == "/venv/main/bin/python"
    assert "--cap-drop=ALL" in config["runArgs"]
    assert "--name=otk-19.0-dev" in config["runArgs"]
    # The services are only started when they don't run yet, which is quick to check.
    command = config["initializeCommand"]
    assert command.index("State.Health.Status") < command.index("otk dev db")
    assert "otk-postgres" in command
    assert "otk-mailpit" in command
    # Odoo's Ruff rules can be newer than the Ruff in the image of a version, so the extension brings its own.
    assert config["customizations"]["vscode"]["settings"]["ruff.importStrategy"] == "useBundled"
    assert "--network=otk-dev" in config["runArgs"]
    # Nothing commits in the container, so it doesn't need your Git identity.
    assert "GIT_AUTHOR_NAME" not in config["containerEnv"]
    assert config["containerEnv"]["GIT_OPTIONAL_LOCKS"] == "0"
    assert config["containerEnv"]["GIT_CONFIG_KEY_0"] == "core.checkStat"
    # Git's file system monitor doesn't work on the mounted multiverse, so a `core.fsmonitor` of yours would only warn.
    assert config["containerEnv"]["GIT_CONFIG_KEY_2"] == "core.fsmonitor"
    assert config["containerEnv"]["GIT_CONFIG_VALUE_2"] == "false"
    assert config["containerEnv"]["GIT_CONFIG_COUNT"] == "3"
    assert config["remoteEnv"]["SSH_AUTH_SOCK"] is None
    launch = config["customizations"]["vscode"]["settings"]["launch"]["configurations"][0]
    assert launch["program"] == str(version_dir / "odoo" / "odoo-bin")
    assert launch["args"][0] == f"--addons-path={version_dir / 'enterprise'},{version_dir / 'odoo' / 'addons'}"
    assert launch["args"][-2:] == ["-d", "${workspaceFolderBasename}"]
    # Existing configuration is kept, unless resetting.
    config_file.write_text("{}")
    assert mv_configure.write_devcontainer_config(version_dir, reset=False).outcome == Outcome.SKIPPED
    assert config_file.read_text() == "{}"
    assert mv_configure.write_devcontainer_config(version_dir, reset=True).outcome == Outcome.UPDATED


def test_write_devcontainer_config_protects_what_git_runs(tmp_path: Path) -> None:
    multiverse_dir = tmp_path / "mv"
    version_dir = make_version_dir(multiverse_dir)
    bare_dir = multiverse_dir / ".worktree-source" / "odoo" / ".bare"
    (bare_dir / "worktrees" / "odoo").mkdir(parents=True)
    (bare_dir / "config").write_text("[core]\n\tbare = true\n")
    (bare_dir / "worktrees" / "odoo" / "commondir").write_text("../..\n")
    # A pinned repository is a regular clone in its version directory, and a worktree only has a `.git` file.
    (version_dir / "odoofin" / ".git").mkdir(parents=True)
    (version_dir / "odoo").mkdir(exist_ok=True)
    (version_dir / "odoo" / ".git").write_text("gitdir: ../../.worktree-source/odoo/.bare/worktrees/odoo\n")

    mv_configure.write_devcontainer_config(version_dir, reset=False)

    config = json.loads((version_dir / ".devcontainer" / "devcontainer.json").read_text())
    # The container can commit, but not change what Git runs on your machine later, or where Git finds it.
    worktree_dir = bare_dir / "worktrees" / "odoo"
    pinned_dir = version_dir / "odoofin" / ".git"
    protected = [
        bare_dir / "config",
        bare_dir / "hooks",
        worktree_dir / "commondir",
        worktree_dir / "config.worktree",
        pinned_dir / "config",
        pinned_dir / "hooks",
        version_dir / "enterprise" / ".git",
        version_dir / "odoo" / ".git",
    ]
    read_only = [mount for mount in config["mounts"] if mount.endswith("readonly")]
    assert read_only[1:9] == [f"source={path},target={path},type=bind,readonly" for path in protected]
    # The rest of the Git data can be written, so staging, committing and switching branches work.
    assert f"source={bare_dir},target={bare_dir},type=bind,readonly" not in config["mounts"]
    assert f"source={pinned_dir},target={pinned_dir},type=bind,readonly" not in config["mounts"]
    # What is missing is created empty, since a bind mount needs something to mount, and what's there is left alone.
    assert (bare_dir / "config").read_text() == "[core]\n\tbare = true\n"
    assert (worktree_dir / "config.worktree").read_text() == ""
    assert (pinned_dir / "config").read_text() == ""
    assert (pinned_dir / "hooks").is_dir()


def test_write_devcontainer_config_hides_the_venv_of_your_machine(tmp_path: Path) -> None:
    version_dir = make_version_dir(tmp_path / "mv")
    venv_dir = version_dir / ".venv"
    venv_dir.mkdir()

    mv_configure.write_devcontainer_config(version_dir, reset=False)

    config = json.loads((version_dir / ".devcontainer" / "devcontainer.json").read_text())
    # It can't run here, so the container gets an empty one in memory that links to its own Python environment.
    assert f"type=tmpfs,target={venv_dir},tmpfs-mode=1777" in config["mounts"]
    assert not [mount for mount in config["mounts"] if mount.startswith(f"source={venv_dir}")]
    assert f'ln -sfn "$f" "{venv_dir}/"' in config["postStartCommand"]
    # Linking can fail without stopping the commands that follow it.
    assert config["postStartCommand"].endswith("|| true")
    assert config["postStartCommand"].startswith("git config --global --unset-all credential.helper")

    # Without one, there is nothing to hide, and nothing to create in your version directory.
    venv_dir.rmdir()
    mv_configure.write_devcontainer_config(version_dir, reset=True)
    config = json.loads((version_dir / ".devcontainer" / "devcontainer.json").read_text())
    assert not [mount for mount in config["mounts"] if "tmpfs" in mount]
    assert "/venv/main" not in config["postStartCommand"]


def test_write_devcontainer_config_tells_claude_how_the_container_works(
    tmp_path: Path,
) -> None:
    version_dir = make_version_dir(tmp_path / "mv")

    mv_configure.write_devcontainer_config(version_dir, reset=False)

    instructions = (version_dir / ".devcontainer" / "CLAUDE.md").read_text()
    assert "Odoo 19.0" in instructions
    assert f"`{version_dir / 'odoo' / 'odoo-bin'}`" in instructions
    assert "`enterprise`, `odoo`" in instructions
    assert "otk-postgres" in instructions
    assert "no route out" in instructions
    assert "otk dev egress" in instructions
    # Every placeholder is filled in.
    assert "$" not in instructions


def test_link_skills_reads_the_skills_in_the_repository(tmp_path: Path) -> None:
    version_dir = tmp_path / "mv" / "20.0"
    (version_dir / "odoo" / "skills" / "odoo-review").mkdir(parents=True)
    (version_dir / "odoo" / "skills" / "odoo-review" / "SKILL.md").write_text("---\nname: odoo-review\n---\n")

    assert mv_configure.link_skills(version_dir).outcome == Outcome.UPDATED

    link = version_dir / ".claude" / "skills"
    # A relative link, which Claude Code follows to the repository, so nothing is copied.
    assert link.readlink() == Path("..") / "odoo" / "skills"
    assert (link / "odoo-review" / "SKILL.md").is_file()
    # A skill that is added later is there at once, and linking again changes nothing.
    (version_dir / "odoo" / "skills" / "odoo-git").mkdir()
    assert (link / "odoo-git").is_dir()
    assert mv_configure.link_skills(version_dir).outcome == Outcome.SKIPPED


def test_link_skills_links_older_versions_to_the_newest_skills(tmp_path: Path) -> None:
    multiverse_dir = tmp_path / "mv"
    for name in ("19.0", "20.0", "master"):
        (multiverse_dir / name / "odoo").mkdir(parents=True)
    for name in ("20.0", "master"):
        (multiverse_dir / name / "odoo" / "skills" / "odoo-git").mkdir(parents=True)
    version_dir = multiverse_dir / "19.0"

    assert mv_configure.link_skills(version_dir).outcome == Outcome.UPDATED

    link = version_dir / ".claude" / "skills"
    # `master` is the newest, and the link is relative to the `.claude` folder.
    assert link.readlink() == Path("..") / ".." / "master" / "odoo" / "skills"
    assert (link / "odoo-git").is_dir()
    assert mv_configure.link_skills(version_dir).outcome == Outcome.SKIPPED
    # When the version gets skills of its own, it follows them.
    (version_dir / "odoo" / "skills").mkdir()
    assert mv_configure.link_skills(version_dir).outcome == Outcome.UPDATED
    assert link.readlink() == Path("..") / "odoo" / "skills"


def test_link_skills_leaves_a_multiverse_without_skills_alone(tmp_path: Path) -> None:
    version_dir = tmp_path / "mv" / "17.0"
    (version_dir / "odoo").mkdir(parents=True)

    result = mv_configure.link_skills(version_dir)

    assert result.outcome == Outcome.SKIPPED
    assert not (version_dir / ".claude").exists()


def test_link_skills_keeps_a_link_you_made_yourself(tmp_path: Path) -> None:
    version_dir = tmp_path / "mv" / "20.0"
    (version_dir / "odoo" / "skills").mkdir(parents=True)
    (version_dir / ".claude").mkdir()
    (version_dir / ".claude" / "skills").symlink_to(tmp_path / "my-skills")

    result = mv_configure.link_skills(version_dir)

    assert result.outcome == Outcome.WARNING
    assert (version_dir / ".claude" / "skills").readlink() == tmp_path / "my-skills"


def test_link_skills_keeps_your_own_skills_folder(tmp_path: Path) -> None:
    version_dir = tmp_path / "mv" / "20.0"
    (version_dir / "odoo" / "skills").mkdir(parents=True)
    (version_dir / ".claude" / "skills").mkdir(parents=True)

    result = mv_configure.link_skills(version_dir)

    assert result.outcome == Outcome.WARNING
    assert not (version_dir / ".claude" / "skills").is_symlink()


def test_write_devcontainer_config_adds_the_extras_of_your_multiverse(
    tmp_path: Path,
) -> None:
    version_dir = tmp_path / "mv" / "19.0"
    version_dir.mkdir(parents=True)
    (tmp_path / "mv" / "multiverse.toml").write_text(
        "[devcontainer]\n"
        'extensions = ["streetsidesoftware.code-spell-checker", "odoo.odoo"]\n'
        "[devcontainer.settings]\n"
        '"cSpell.allowCompoundWords" = true\n'
        '"terminal.integrated.defaultProfile.linux" = "bash"\n',
    )

    mv_configure.write_devcontainer_config(version_dir, reset=False)

    config = json.loads((version_dir / ".devcontainer" / "devcontainer.json").read_text())
    vscode = config["customizations"]["vscode"]
    # Your extensions come on top of the standard ones, without duplicates, and your settings win.
    assert vscode["extensions"][-1] == "streetsidesoftware.code-spell-checker"
    assert vscode["extensions"].count("odoo.odoo") == 1
    assert vscode["settings"]["cSpell.allowCompoundWords"] is True
    assert vscode["settings"]["terminal.integrated.defaultProfile.linux"] == "bash"


def test_write_devcontainer_config_mounts_your_claude_folders_read_only(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    claude_dir = tmp_path / "claude"
    (claude_dir / "skills").mkdir(parents=True)
    (claude_dir / "projects").mkdir()
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(claude_dir))
    version_dir = tmp_path / "mv" / "19.0"
    version_dir.mkdir(parents=True)
    # `plugins` doesn't exist on your machine, and `projects` (your conversations) can't be mounted.
    (tmp_path / "mv" / "multiverse.toml").write_text(
        '[devcontainer]\nclaude_mounts = ["skills", "plugins", "projects"]\n'
    )

    mv_configure.write_devcontainer_config(version_dir, reset=False)

    mounts = json.loads((version_dir / ".devcontainer" / "devcontainer.json").read_text())["mounts"]
    assert f"source={claude_dir / 'skills'},target={runtime.CLAUDE_DIR}/skills,type=bind,readonly" in mounts
    assert not [mount for mount in mounts if "plugins" in mount or "projects" in mount]


def test_write_devcontainer_config_mounts_your_claude_folders_unless_you_opt_out(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    (tmp_path / "claude" / "skills").mkdir(parents=True)
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "claude"))
    version_dir = tmp_path / "mv" / "19.0"
    version_dir.mkdir(parents=True)
    config_file = version_dir / ".devcontainer" / "devcontainer.json"

    mv_configure.write_devcontainer_config(version_dir, reset=False)
    assert [mount for mount in json.loads(config_file.read_text())["mounts"] if str(tmp_path / "claude") in mount]

    (tmp_path / "mv" / "multiverse.toml").write_text("[devcontainer]\nclaude_mounts = []\n")
    mv_configure.write_devcontainer_config(version_dir, reset=True)
    assert not [mount for mount in json.loads(config_file.read_text())["mounts"] if str(tmp_path / "claude") in mount]


def test_write_devcontainer_config_enables_your_plugins_from_a_read_only_seed(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    claude_dir = tmp_path / "claude"
    (claude_dir / "plugins").mkdir(parents=True)
    (claude_dir / "settings.json").write_text(
        json.dumps(
            {
                "model": "opus",
                "hooks": {"Stop": []},
                "enabledPlugins": {"on@market": True, "off@market": False},
            },
        ),
    )
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(claude_dir))
    version_dir = tmp_path / "mv" / "19.0"
    version_dir.mkdir(parents=True)
    devcontainer_dir = version_dir / ".devcontainer"

    mv_configure.write_devcontainer_config(version_dir, reset=False)

    config = json.loads((devcontainer_dir / "devcontainer.json").read_text())
    seed = container.CLAUDE_PLUGIN_SEED_DIR
    # The plugins are a read-only seed of Claude Code, not the plugins folder it writes in.
    assert f"source={claude_dir / 'plugins'},target={seed},type=bind,readonly" in config["mounts"]
    assert config["containerEnv"]["CLAUDE_CODE_PLUGIN_SEED_DIR"] == seed
    # Only the plugins you enabled are enabled, and nothing else of your settings gets in.
    managed = devcontainer_dir / "managed-settings.json"
    assert json.loads(managed.read_text()) == {"enabledPlugins": {"on@market": True}}
    managed_mount = f"source={managed},target={container.CLAUDE_MANAGED_SETTINGS},type=bind,readonly"
    assert managed_mount in config["mounts"]

    # Opting out removes all of it, including a file written earlier.
    (tmp_path / "mv" / "multiverse.toml").write_text("[devcontainer]\nclaude_mounts = []\n")
    mv_configure.write_devcontainer_config(version_dir, reset=True)
    config = json.loads((devcontainer_dir / "devcontainer.json").read_text())
    assert not managed.exists()
    assert "CLAUDE_CODE_PLUGIN_SEED_DIR" not in config["containerEnv"]
    assert not [mount for mount in config["mounts"] if str(claude_dir) in mount or "managed-settings" in mount]


@pytest.mark.parametrize(
    ("settings", "enabled"),
    [
        (None, None),
        ("{broken", None),
        ('{"enabledPlugins": ["a@b"]}', None),
        ('{"enabledPlugins": {"a@b": true, "c@d": false, "e@f": "yes"}}', {"a@b": True}),
    ],
)
def test_write_devcontainer_config_enables_only_the_plugins_it_can_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, settings: str | None, enabled: dict[str, bool] | None
) -> None:
    claude_dir = tmp_path / "claude"
    (claude_dir / "plugins").mkdir(parents=True)
    if settings is not None:
        (claude_dir / "settings.json").write_text(settings)
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(claude_dir))
    version_dir = make_version_dir(tmp_path / "mv")

    mv_configure.write_devcontainer_config(version_dir, reset=False)

    managed = version_dir / ".devcontainer" / "managed-settings.json"
    # Settings that are missing, broken or of another shape enable nothing, and a plugin is only enabled by `true`.
    assert (json.loads(managed.read_text()) if managed.exists() else None) == (
        {"enabledPlugins": enabled} if enabled else None
    )


def write_user_config(tmp_path: Path, content: str) -> None:
    config_file = tmp_path / "xdg-config" / "odoo-toolkit" / "config.toml"
    config_file.parent.mkdir(parents=True, exist_ok=True)
    config_file.write_text(content)


def test_write_devcontainer_config_turns_off_what_only_reaches_for_refused_hosts(tmp_path: Path) -> None:
    version_dir = make_version_dir(tmp_path / "mv")

    mv_configure.write_devcontainer_config(version_dir, reset=False)

    config = json.loads((version_dir / ".devcontainer" / "devcontainer.json").read_text())
    settings = config["customizations"]["vscode"]["settings"]
    # Copilot, the AI features of GitLens and telemetry would only try the hosts the proxy refuses.
    assert settings["chat.disableAIFeatures"] is True
    assert settings["telemetry.telemetryLevel"] == "off"
    assert settings["gitlens.ai.enabled"] is False


def test_write_devcontainer_config_sends_the_network_through_the_proxy(tmp_path: Path) -> None:
    version_dir = make_version_dir(tmp_path / "mv")

    mv_configure.write_devcontainer_config(version_dir, reset=False)

    config = json.loads((version_dir / ".devcontainer" / "devcontainer.json").read_text())
    # The container has no route out: it's on the network of the services, which only the proxy leaves, and opening it
    # makes sure the proxy runs.
    assert "--network=otk-dev" in config["runArgs"]
    assert "otk-egress" in config["initializeCommand"]
    # A stopped container on a network that is gone is removed, so it is created again, and a running one isn't.
    assert "docker rm otk-19.0-dev" in config["initializeCommand"]
    assert "docker rm -f" not in config["initializeCommand"]
    env = config["containerEnv"]
    # Everything that honors the proxy variables uses the proxy, and the services next to the container don't need it.
    for name in ("HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy"):
        assert env[name] == "http://otk-egress:3128"
    # Claude Code's telemetry and update checks would only be refused.
    assert env["CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC"] == "1"
    for name in ("NO_PROXY", "no_proxy"):
        assert env[name].split(",")[:2] == ["otk-postgres", "otk-mailpit"]


# Answers like Docker would, for a dev container created from build `old`, stopped unless `RUNNING` is set.
FAKE_DOCKER = """#!/bin/sh
echo "$*" >> "$DOCKER_LOG"
case "$*" in
    *State.Health.Status*) echo healthy ;;
    *State.Running*) echo true ;;
    "network inspect"*) echo net ;;
    *NetworkSettings*) echo "net " ;;
    "image inspect"*) [ -n "$IMAGE_ID" ] && echo "$IMAGE_ID" || exit 1 ;;
    *.Image*) echo old ;;
    "rm "*) [ -z "$RUNNING" ] ;;
esac
"""


@pytest.mark.parametrize(
    ("image_id", "running", "removed"),
    [
        ("new", "", ["rm otk-19.0-dev", "image rm old"]),
        ("old", "", []),
        ("new", "1", []),
        ("", "", []),
    ],
    ids=["outdated", "current", "running", "image-missing"],
)
def test_opening_a_dev_container_replaces_a_stopped_one_of_an_earlier_build(
    tmp_path: Path, image_id: str, running: str, removed: list[str]
) -> None:
    version_dir = make_version_dir(tmp_path / "mv")
    mv_configure.write_devcontainer_config(version_dir, reset=False)
    command = json.loads((version_dir / ".devcontainer" / "devcontainer.json").read_text())["initializeCommand"]
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    (bin_dir / "docker").write_text(FAKE_DOCKER)
    (bin_dir / "docker").chmod(0o755)
    log = tmp_path / "docker.log"

    subprocess.run(
        ["sh", "-c", command],
        env={"PATH": f"{bin_dir}:/usr/bin:/bin", "DOCKER_LOG": str(log), "IMAGE_ID": image_id, "RUNNING": running},
        check=True,
    )

    calls = log.read_text().splitlines()
    assert "image inspect -f {{.Id}} dylankiss/odoo-dev:19.0" in calls
    # A running container is never forced out, and only the build the removed container used goes with it.
    assert [call for call in calls if call.startswith("image rm")] == [call for call in removed if "image" in call]
    assert all("-f" not in call.split() for call in calls if call.startswith(("rm", "image rm")))
    if removed:
        assert "rm otk-19.0-dev" in calls
    else:
        assert "image rm old" not in calls


def test_get_allowed_domains_defaults_to_what_claude_code_and_vscode_need() -> None:
    domains = allowed_domains.get_allowed_domains()

    assert domains == list(allowed_domains.DEFAULT_ALLOWED_DOMAINS)
    assert "api.anthropic.com" in domains
    assert "www.odoo.com" in domains
    # Odoo's own hosts, but not the domain of every Odoo Online database, which anyone can create.
    assert "*.odoo.com" not in domains
    assert "*.vo.msecnd.net" not in domains
    # Anything a container can reach is a way to send data out, so the registries and GitHub are yours to add.
    assert not [domain for domain in domains if "github" in domain or "pypi" in domain or "googleapis" in domain]


def test_get_allowed_domains_uses_your_list_without_what_is_not_a_domain(tmp_path: Path) -> None:
    write_user_config(
        tmp_path,
        '[devcontainer]\nallowed_domains = ["PyPI.org", "*.github.com", "pypi.org", "https://bad.example/path", "*", "x"]\n',
    )

    assert allowed_domains.get_allowed_domains() == ["pypi.org", "*.github.com"]


def read_user_config(tmp_path: Path) -> str:
    return (tmp_path / "xdg-config" / "odoo-toolkit" / "config.toml").read_text()


def test_ensure_allowed_domains_configured_creates_the_file_with_the_defaults(tmp_path: Path) -> None:
    assert allowed_domains.ensure_allowed_domains_configured() is True

    config = tomllib.loads(read_user_config(tmp_path))
    assert config["devcontainer"]["allowed_domains"] == list(allowed_domains.DEFAULT_ALLOWED_DOMAINS)
    # Now that it's listed, it's yours: running it again changes nothing.
    content = read_user_config(tmp_path)
    assert allowed_domains.ensure_allowed_domains_configured() is False
    assert read_user_config(tmp_path) == content


def test_ensure_allowed_domains_configured_keeps_the_rest_of_your_file(tmp_path: Path) -> None:
    original = '# mine\n[weblate.authors]\nalice = { name = "Alice", email = "a@example.com" }'
    write_user_config(tmp_path, original)

    assert allowed_domains.ensure_allowed_domains_configured() is True

    content = read_user_config(tmp_path)
    assert content.startswith(original)
    config = tomllib.loads(content)
    assert config["weblate"]["authors"]["alice"]["name"] == "Alice"
    assert config["devcontainer"]["allowed_domains"] == list(allowed_domains.DEFAULT_ALLOWED_DOMAINS)


def test_ensure_allowed_domains_configured_adds_the_list_to_your_devcontainer_table(tmp_path: Path) -> None:
    write_user_config(tmp_path, "[devcontainer] # mine\nother = 1\n\n[weblate]\nx = 2\n")

    assert allowed_domains.ensure_allowed_domains_configured() is True

    config = tomllib.loads(read_user_config(tmp_path))
    assert config["devcontainer"]["other"] == 1
    assert config["devcontainer"]["allowed_domains"] == list(allowed_domains.DEFAULT_ALLOWED_DOMAINS)
    assert config["weblate"] == {"x": 2}


def test_ensure_allowed_domains_configured_does_not_write_what_does_not_read_back_as_the_defaults(
    tmp_path: Path,
) -> None:
    # `[devcontainer]` is in the text of a string, which the key would land in, instead of in a table.
    content = "devcontainer.other = 1\nnote = '''\n[devcontainer]\n'''\n"
    write_user_config(tmp_path, content)

    assert allowed_domains.ensure_allowed_domains_configured() is False
    assert read_user_config(tmp_path) == content


def test_ensure_allowed_domains_configured_does_not_write_invalid_toml(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    write_user_config(tmp_path, "[weblate]\nx = 1\n")
    loads = tomllib.loads

    def fail_for_the_result(text: str) -> dict[str, Any]:
        if "allowed_domains" in text:
            msg = "invalid"
            raise tomllib.TOMLDecodeError(msg, text, 0)
        return loads(text)

    monkeypatch.setattr(allowed_domains.tomllib, "loads", fail_for_the_result)

    assert allowed_domains.ensure_allowed_domains_configured() is False
    assert read_user_config(tmp_path) == "[weblate]\nx = 1\n"


@pytest.mark.parametrize(
    "content",
    [
        '[devcontainer]\nallowed_domains = ["pypi.org"]\n',
        "[devcontainer]\nallowed_domains = []\n",
        "[devcontainer\nbroken = ",
        "devcontainer = { other = 1 }\n",
        "devcontainer = 3\n",
    ],
)
def test_ensure_allowed_domains_configured_leaves_your_file_alone_when_it_can_not_add_to_it(
    tmp_path: Path, content: str
) -> None:
    write_user_config(tmp_path, content)

    assert allowed_domains.ensure_allowed_domains_configured() is False
    assert read_user_config(tmp_path) == content


@pytest.mark.parametrize(
    "content",
    ["[devcontainer\nallowed_domains = ", "[devcontainer]\nallowed_domains = 3\n"],
)
def test_get_allowed_domains_allows_nothing_when_your_config_is_broken(tmp_path: Path, content: str) -> None:
    write_user_config(tmp_path, content)

    assert allowed_domains.get_allowed_domains() == []


def test_write_devcontainer_config_refuses_a_multiverse_the_container_needs(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def check_mountable(_multiverse_dir: Path) -> str:
        return "The multiverse can't be here."

    monkeypatch.setattr(mv_configure, "check_mountable", check_mountable)
    version_dir = tmp_path / "mv" / "19.0"
    version_dir.mkdir(parents=True)

    result = mv_configure.write_devcontainer_config(version_dir, reset=False)

    assert result == RepoResult("devcontainer", Outcome.WARNING, "The multiverse can't be here.")
    assert not (version_dir / ".devcontainer").exists()


@pytest.mark.usefixtures("github")
def test_cli_setup_keeps_the_branch_suffix_you_gave(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    stub_slow_steps(monkeypatch)
    root = tmp_path / "mv"
    setup = ["mv", "setup", "-d", str(root), "-b", "19.0", "-r", "odoo"]
    runner = CliRunner()

    assert runner.invoke(app, [*setup, "--branch-suffix", "abcd"]).exit_code == 0
    assert runner.invoke(app, setup).exit_code == 0

    # Without the option, the remembered suffix stays, instead of the one of your Git email.
    assert git(root / ".worktree-source" / "odoo" / ".bare", "config", "otk.branchSuffix") == "abcd"


@pytest.mark.usefixtures("github")
def test_cli_setup_devcontainer_is_opt_in(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    stub_slow_steps(monkeypatch)
    root = tmp_path / "mv"
    runner = CliRunner()

    assert run_setup(root, "-b", "19.0", "-r", "odoo").exit_code == 0
    assert not (root / "19.0" / ".devcontainer").exists()

    result = run_setup(root, "-b", "19.0", "-r", "odoo", "--devcontainer")

    assert result.exit_code == 0, result.output
    assert (root / "19.0" / ".devcontainer" / "devcontainer.json").is_file()
    # The settings only you can change are explained.
    assert "dev.containers.copyGitConfig" in result.output

    # A version that has one keeps it without the option, and it's only overwritten when asked to.
    setup = ["mv", "setup", "-d", str(root), "-b", "19.0", "-r", "odoo"]
    config_file = root / "19.0" / ".devcontainer" / "devcontainer.json"
    config_file.write_text("{}")
    assert runner.invoke(app, setup).exit_code == 0
    assert config_file.read_text() == "{}"
    assert runner.invoke(app, [*setup, "--update-config"]).exit_code == 0
    assert "image" in json.loads(config_file.read_text())
    # Unless you opt out.
    config_file.write_text("{}")
    assert runner.invoke(app, [*setup, "--update-config", "--no-devcontainer"]).exit_code == 0
    assert config_file.read_text() == "{}"


def test_parse_requirements(tmp_path: Path) -> None:
    odoo = tmp_path / "odoo.txt"
    odoo.write_text(
        "# comment\n"
        "-r other.txt\n"
        "Babel==2.10.3 ; python_version < '3.11'  # min version = 2.6.0 (Focal with security backports)\n"
        "requests\n"
        "\n",
    )
    extra = tmp_path / "extra.txt"
    # Odoo's pins of a package win over the ones of later files, also written differently.
    extra.write_text("requests==2.0\ndebugpy\nbabel==2.9.1\n")

    assert mv_configure.parse_requirements([odoo, extra]) == [
        "Babel==2.10.3 ; python_version < '3.11'",
        "requests",
        "debugpy",
    ]


def test_compat_requirements_keep_pkg_resources() -> None:
    # Sphinx 4.3.2, which every version's documentation pins, imports `pkg_resources`.
    assert mv_configure.parse_requirements([mv_configure.COMPAT_REQUIREMENTS_FILE]) == ["setuptools<82"]


def test_get_venv_python(tmp_path: Path) -> None:
    (tmp_path / "pyvenv.cfg").write_text("home = /usr/bin\nimplementation = CPython\nversion_info = 3.12.8\n")
    assert mv_configure.get_venv_python(tmp_path) == "3.12"
    assert mv_configure.get_venv_python(tmp_path / "missing") is None


@pytest.mark.usefixtures("github")
def test_cli_setup(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    calls = stub_slow_steps(monkeypatch)
    root = tmp_path / "mv"

    result = run_setup(root, "-b", "19.0,master", "-r", "odoo", "-r", "upgrade")

    assert result.exit_code == 0, result.output
    assert git(root / "19.0" / "odoo", "rev-parse", "--abbrev-ref", "HEAD") == "19.0"
    assert git(root / "master" / "odoo", "rev-parse", "--abbrev-ref", "HEAD") == "master"
    assert (root / "19.0" / "upgrade").readlink() == Path("../upgrade")
    assert (root / "19.0" / ".vscode" / "settings.json").is_file()
    assert (root / "ruff.toml").is_file()
    assert (root / "19.0" / "ruff.toml").is_file()
    assert sorted(calls) == ["19.0", "master"]
    # Every repository gets a commit graph: the bare repository of a versioned one, and the clone of the others.
    graph_chain = Path("objects") / "info" / "commit-graphs" / "commit-graph-chain"
    assert (root / ".worktree-source" / "odoo" / ".bare" / graph_chain).is_file()
    assert (root / "upgrade" / ".git" / graph_chain).is_file()
    # Running it again changes nothing and still succeeds.
    assert run_setup(root, "-b", "19.0", "-r", "odoo").exit_code == 0


@pytest.mark.usefixtures("github")
def test_cli_setup_only_adds_worktrees_in_the_configured_versions(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    stub_slow_steps(monkeypatch)
    root = tmp_path / "mv"
    root.mkdir()
    (root / "multiverse.toml").write_text('[repos.odoo]\nversions = ["19.0"]\n')

    result = run_setup(root, "-b", "19.0,master", "-r", "odoo")

    assert result.exit_code == 0, result.output
    assert (root / "19.0" / "odoo" / ".git").is_file()
    assert not (root / "master" / "odoo").exists()


@pytest.mark.usefixtures("github")
def test_cli_setup_places_pinned_repos_in_the_version_they_run_on(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    stub_slow_steps(monkeypatch)
    root = tmp_path / "mv"
    root.mkdir()
    (root / "multiverse.toml").write_text('[repos.i18n-apps]\nkind = "pinned"\n')

    result = run_setup(root, "-b", "19.0,20.0", "-r", "odoo,upgrade,odoofin,i18n-apps,mobile")

    assert result.exit_code == 0, result.output
    # i18n-apps runs on 20.0, detected from its manifests. It lives there, and is linked from the multiverse directory.
    assert (root / "20.0" / "i18n-apps" / ".git").is_dir()
    assert (root / "i18n-apps").readlink() == Path("20.0/i18n-apps")
    assert not (root / "19.0" / "i18n-apps").exists()
    # odoofin runs on its default branch, 18.0, which isn't set up, so it stays in the multiverse directory.
    assert git(root / "odoofin", "branch", "--show-current") == "18.0"
    assert "runs on 18.0, which isn't set up" in result.output
    assert (root / "odoofin" / ".git").is_dir()
    assert not (root / "19.0" / "odoofin").exists()
    # Standalone repositories aren't linked anywhere.
    assert (root / "mobile" / ".git").is_dir()
    assert not (root / "19.0" / "mobile").exists()
    assert not (root / "20.0" / "mobile").exists()
    # Shared repositories are in every version.
    assert (root / "19.0" / "upgrade").is_symlink()
    assert (root / "20.0" / "upgrade").is_symlink()
    # Running it again without `-r` keeps everything that is set up.
    result = run_setup(root, "-b", "19.0,20.0")
    assert result.exit_code == 0, result.output
    assert (root / "20.0" / "i18n-apps" / ".git").is_dir()

    # When it runs on another version, it moves there, and the versions in `also_in` link to it.
    (root / "multiverse.toml").write_text('[repos.i18n-apps]\nkind = "pinned"\nruns_on = "19.0"\nalso_in = ["20.0"]\n')
    result = run_setup(root, "-b", "19.0,20.0")
    assert result.exit_code == 0, result.output
    assert (root / "19.0" / "i18n-apps" / ".git").is_dir()
    assert (root / "i18n-apps").readlink() == Path("19.0/i18n-apps")
    assert (root / "20.0" / "i18n-apps").readlink() == Path("../i18n-apps")
    assert git(root / "20.0" / "i18n-apps", "branch", "--show-current") == "master"


def test_place_pinned_repo(tmp_path: Path) -> None:
    (tmp_path / "odoofin" / ".git").mkdir(parents=True)
    (tmp_path / "19.0").mkdir()
    # Linked into the version by an older setup.
    (tmp_path / "19.0" / "odoofin").symlink_to(Path("..") / "odoofin")

    assert mv_configure.place_pinned_repo(tmp_path, "odoofin", "19.0").outcome == Outcome.UPDATED
    assert (tmp_path / "19.0" / "odoofin" / ".git").is_dir()
    assert (tmp_path / "odoofin").readlink() == Path("19.0/odoofin")
    assert mv_configure.place_pinned_repo(tmp_path, "odoofin", "19.0").outcome == Outcome.SKIPPED

    # A regular folder in the way is never replaced.
    (tmp_path / "20.0" / "odoofin").mkdir(parents=True)
    result = mv_configure.place_pinned_repo(tmp_path, "odoofin", "20.0")
    assert result.outcome == Outcome.WARNING
    assert (tmp_path / "19.0" / "odoofin" / ".git").is_dir()
    assert (tmp_path / "odoofin").readlink() == Path("19.0/odoofin")


def test_follow_default_branch(tmp_path: Path, github: Path) -> None:
    clone_dir = tmp_path / "mv" / "odoofin"
    result = mv_clone.clone_repo(KNOWN_REPOS["odoofin"], clone_dir)
    assert result.message == "cloned on [b]18.0[/b]"
    repo = Git(clone_dir)
    # `origin` fetches its default branch, not `master`. Without a `dev` remote, it also fetches your own branches.
    assert repo("config", "--get-all", "remote.origin.fetch").splitlines() == [
        "+refs/heads/18.0:refs/remotes/origin/18.0",
        "+refs/heads/*-test:refs/remotes/origin/*-test",
    ]
    assert mv_clone.follow_default_branch(repo, "odoofin").outcome == Outcome.SKIPPED

    git(github / "odoo" / "odoofin.git", "symbolic-ref", "HEAD", "refs/heads/19.0")
    result = mv_clone.follow_default_branch(repo, "odoofin")

    assert result.outcome == Outcome.UPDATED
    assert repo.current_branch() == "19.0"
    assert repo.upstream() == ("origin", "19.0")


def test_follow_default_branch_leaves_your_work_alone(tmp_path: Path, github: Path) -> None:
    clone_dir = tmp_path / "mv" / "odoofin"
    mv_clone.clone_repo(KNOWN_REPOS["odoofin"], clone_dir)
    repo = Git(clone_dir)
    (clone_dir / "requirements.txt").write_text("changed")
    git(github / "odoo" / "odoofin.git", "symbolic-ref", "HEAD", "refs/heads/19.0")

    result = mv_clone.follow_default_branch(repo, "odoofin")

    assert result.outcome == Outcome.WARNING
    assert "uncommitted changes" in result.message
    assert repo.current_branch() == "18.0"


def test_existing_versions_are_the_default(tmp_path: Path) -> None:
    for name in ("master", "19.0", "18.0", "not-a-version"):
        (tmp_path / name).mkdir()

    assert mv_setup.get_existing_versions(tmp_path) == ["18.0", "19.0", "master"]
    assert mv_setup.get_existing_versions(tmp_path / "new") == []


def test_setup_js_tooling_installs_typescript_without_saving_it(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    version_dir = tmp_path / "mv" / "19.0"
    tooling_dir = version_dir / "odoo" / "addons" / "web" / "tooling"
    tooling_dir.mkdir(parents=True)
    for name in mv_configure.JS_TOOLING_FILES:
        (tooling_dir / name).write_text("{}")
    commands: list[tuple[list[str], Path | None]] = []

    def which(_: str) -> str:
        return "/usr/bin/npm"

    def run(cmd: list[str], cwd: Path | None = None) -> None:
        commands.append((cmd, cwd))

    monkeypatch.setattr(mv_configure.shutil, "which", which)
    monkeypatch.setattr(mv_configure, "_run", run)

    assert mv_configure.setup_js_tooling(version_dir).outcome == Outcome.UPDATED

    # Odoo's tooling has no TypeScript, which the Odoo language server needs. Not saved in Odoo's `package.json`, and
    # not version 7, which has no `tsserver`.
    assert commands == [
        (["npm", "install", "--silent"], version_dir / "odoo"),
        (["npm", "install", "--silent", "--no-save", "typescript@6"], version_dir / "odoo"),
    ]


def test_install_requirements_tries_pip_for_what_uv_can_not_install(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    requirements = tmp_path / "requirements.txt"
    requirements.write_text("good\nold-archive\nbroken\n")
    installed: list[tuple[str, str]] = []

    def run(cmd: list[str], cwd: Path | None = None) -> None:  # noqa: ARG001
        tool, requirement = cmd[0], cmd[-1]
        at_once = "good" in cmd and requirement != "good"
        # Installing everything at once fails, uv can't read the old archive, and nothing can install the broken one.
        if at_once or requirement == "broken" or (tool == "uv" and requirement == "old-archive"):
            raise subprocess.CalledProcessError(1, cmd)
        installed.append((Path(tool).name, requirement))

    monkeypatch.setattr(mv_configure, "_run", run)

    assert mv_configure.install_requirements(tmp_path / "python", [requirements]) == ["broken"]
    assert installed == [("uv", "good"), ("python", "old-archive")]


@pytest.mark.usefixtures("github")
@pytest.mark.parametrize("git_version", [(2, 39), (2, 49)])
def test_complete_clone_works_with_and_without_backfill(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    git_version: tuple[int, int],
) -> None:
    repo_dir = get_source_dir(tmp_path)
    mv_clone.clone_bare_repo(KNOWN_REPOS["odoo"], repo_dir)
    monkeypatch.setattr(mv_clone, "get_git_version", lambda: git_version)
    bare = Git(repo_dir / ".bare")

    progress: list[str] = []

    assert mv_clone.complete_clone(bare, lambda stage, _current, _total: progress.append(stage))

    # Both ways report what they download.
    assert any("objects" in stage or "batch" in stage for stage in progress)
    assert not git(repo_dir / ".bare", "rev-list", "--objects", "--all", "--missing=print").count("?")
    assert not mv_clone.complete_clone(bare)
