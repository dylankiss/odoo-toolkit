# odoo-toolkit

Tools to develop Odoo: a multiverse with a version directory per Odoo version, and the Docker environments that run it.

## Language

**Version directory**:
The directory of one Odoo version in the multiverse (like `19.0`), with a worktree of every versioned repository on the
version's branch, and the version's `.venv` and JavaScript tooling. It stays on that branch, as a reference copy.
_Avoid_: Version folder, workspace

**Task**:
A piece of work on one branch name, shared by every repository it changes, like `19.0-fix-pos-rounding-abcd`. The
branch's prefix is its version. A review of a pull request is a task too, on the pull request's branch.
_Avoid_: Feature, ticket, worktree

**Task directory**:
The directory of one task in the multiverse, named after its branch, next to the version directories. It has worktrees
of the repositories the task changes, and links to its version directory for the rest.
_Avoid_: Task folder, worktree (it holds several), workspace

**Odoo container**:
The container of one `otk dev run`, which runs Odoo with full internet access.
_Avoid_: Dev container, agent container (the toolkit no longer isolates agents, see ADR 0003)
