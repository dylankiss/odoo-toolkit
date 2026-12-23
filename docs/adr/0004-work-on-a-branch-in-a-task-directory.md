# Work on a branch in a task directory, not in the version directory

A version directory has one checkout per repository, so working on a branch meant switching it with `otk mv switch`.
That stashes your changes, makes the language server reindex, leaves the database behind the code, and allows only one
task per version at a time, while agents and reviews often need several at once. So every task gets its own task
directory next to the version directories, named after its branch (like `19.0-fix-pos-rounding-abcd`, whose prefix is
its version). It has worktrees of only the repositories it changes, and links to its version directory for the other
repositories, the `.venv` and the JavaScript tooling. Version directories stay on their version's branch, as reference
copies, and `otk mv switch` goes.

```
<multiverse>/
├── 19.0/                         version directory, on 19.0
├── 19.0-fix-pos-rounding-abcd/   task directory
│   ├── odoo/ enterprise/         worktrees, on the task's branch
│   ├── design-themes -> ../19.0/design-themes
│   ├── .venv -> ../19.0/.venv
│   └── .otk-task.toml            the version, branches and pull requests, and the overrides
└── master-review-12345/
```

- `otk mv task new <branch>` branches `odoo` and `enterprise` from the freshly fetched version branch: `task_repos` in
  `multiverse.toml` changes the default, `-r` adds repositories, and `otk mv task add-repo` turns a link into a worktree
  once you need to change that repository.
- `otk mv task review <pull request>` creates the same kind of task, on the pull request's branch, with the pull
  requests of the other repositories that have a branch of the same name. Fixing something in it is a commit and a push.
- Colleagues don't always name their branches by the convention, so `--version` and `--branch <repo>=<owner>:<branch>`
  override what's derived from the name, and are saved in `.otk-task.toml`, which every command reads.
- `otk mv task list`, `rm`, `prune` and `sync` manage tasks, and both `new` and `review` open the task directory in
  Visual Studio Code.

## Considered options

- **Keep switching in the version directory, with better stashes and databases.** Still one task per version at a time.
- **A worktree of every versioned repository in every task.** Simpler, but about six checkouts per task, most of them
  unchanged.
- **Task directories inside the version directory** (`19.0/tasks/…`). Source Control would find worktrees inside the
  workspace of another, and the Docker mounts and relative links assume every workspace is one level deep.
- **A separate kind for reviews, on a detached HEAD.** Fixing a colleague's pull request would then need a second task.
- **Claude Code's own worktrees** (`claude --worktree`). They cover one repository, while a task spans several.

## Consequences

- A task takes the disk space of the checkouts of its worktrees, and the language server indexes it once. `prune`
  removes the tasks whose pull requests are all closed (the Mergebot closes them, rather than merging them on GitHub)
  and that have nothing unpushed, after asking. Tasks without a pull request are never pruned: `list` shows when they
  were last used.
- `rm` refuses to remove a task with uncommitted changes, stashes or commits that are on no remote, unless forced, and
  asks before dropping its database.
- `otk dev run` works in any version or task directory, and defaults to a database named after it, so switching between
  tasks never leaves a database behind the code. Containers are named after the directory, and take the first free
  ports, so tasks of the same version run side by side.
- A task that changes the requirements or the JavaScript dependencies needs its own environment (`--own-venv`).
- `sync` rebases every worktree of a task on its version branch, one repository at a time with `--autostash`. It stops
  at the first conflict, for you to resolve, can be run again after that, and never pushes.
- `otk mv setup --update-config` also rewrites the generated files of the task directories, like `.vscode` and
  `odools.toml`.
- `otk mv switch` is removed in 7.0.0 without a deprecation first: the toolkit has few users. `setup` and `reset` warn
  when a version directory isn't on its version's branch, and there is no command to turn that work into a task.
