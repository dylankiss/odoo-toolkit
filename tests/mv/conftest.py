import subprocess
from pathlib import Path

import pytest
from typer.testing import CliRunner, Result

from odoo_toolkit.git_cli import Git
from odoo_toolkit.main import app
from odoo_toolkit.mv import config as mv_config
from odoo_toolkit.mv import setup as mv_setup
from odoo_toolkit.mv.remotes import configure_fetching
from odoo_toolkit.mv.repos import Outcome, RepoResult


def git(cwd: Path, *args: str, check: bool = True) -> str:
    return subprocess.run(["git", *args], cwd=cwd, check=check, capture_output=True, text=True).stdout.strip()


def make_version_dir(multiverse_dir: Path, version: str = "19.0") -> Path:
    """Lay out a version directory with Community and Enterprise worktrees that each have a module."""
    version_dir = multiverse_dir / version
    for repo, modules_dir in (("odoo", "addons"), ("enterprise", "")):
        module_dir = version_dir / repo / modules_dir / "some_module"
        module_dir.mkdir(parents=True)
        (module_dir / "__manifest__.py").write_text("{}")
        (version_dir / repo / ".git").write_text("gitdir: elsewhere\n")
    return version_dir


def run_setup(multiverse_dir: Path, *args: str, answers: str | None = None) -> Result:
    """Run `otk mv setup` for a multiverse, with what you type in `answers`."""
    return CliRunner().invoke(app, ["mv", "setup", "-d", str(multiverse_dir), *args], input=answers)


def commit(work_dir: Path, filename: str, content: str = "content") -> str:
    (work_dir / filename).write_text(content)
    git(work_dir, "add", filename)
    git(work_dir, "commit", "-q", "-m", f"add {filename}")
    return git(work_dir, "rev-parse", "HEAD")


@pytest.fixture
def remotes(tmp_path: Path) -> dict[str, Path]:
    """Create an `origin` remote with `master` and `19.0`, and a `dev` remote with feature branches."""
    # Laid out like GitHub, by owner, so remotes can be matched by owner.
    origin = tmp_path / "remotes" / "odoo" / "odoo.git"
    dev = tmp_path / "remotes" / "odoo-dev" / "odoo.git"
    git(tmp_path, "init", "-q", "--bare", str(origin))
    git(tmp_path, "init", "-q", "--bare", str(dev))

    seed = tmp_path / "seed"
    git(tmp_path, "clone", "-q", str(origin), str(seed))
    commit(seed, "base.txt")
    git(seed, "push", "-q", "origin", "master")
    git(seed, "push", "-q", "origin", "master:19.0")
    git(seed, "push", "-q", str(dev), "master:19.0-fix-abc", "master:fix/master", "master:19.0-mine-test")
    return {"origin": origin, "dev": dev, "seed": seed}


@pytest.fixture
def multiverse(tmp_path: Path, remotes: dict[str, Path]) -> Path:
    """Create a multiverse like `otk mv setup` does: a bare repository with worktrees for `master` and `19.0`.

    The `dev` remote only fetches the branches ending with `-test`, like the ones of a user with email `test@...`.
    """
    root = tmp_path / "odoo-mv"
    bare = root / ".worktree-source" / "odoo" / ".bare"
    git(tmp_path, "clone", "-q", "--bare", str(remotes["origin"]), str(bare))
    git(bare, "remote", "add", "dev", str(remotes["dev"]))
    # Start from the configuration of earlier setups, fetching everything, which is narrowed down below.
    git(bare, "config", "remote.origin.fetch", "+refs/heads/*:refs/remotes/origin/*")
    git(bare, "fetch", "-q", "origin")
    for version in ("master", "19.0"):
        (root / version).mkdir(parents=True)
        git(bare, "worktree", "add", "-q", str(root / version / "odoo"), version)
        git(root / version / "odoo", "branch", "--set-upstream-to", f"origin/{version}", version)
    configure_fetching(Git(bare), branch_suffix="test")
    git(bare, "fetch", "-q", "--all")
    return root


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
