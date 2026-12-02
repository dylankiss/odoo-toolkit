# Odoo agent container

You are working in the agent container of odoo-toolkit for Odoo $version. This file is read-only, and written by `otk`
on the machine of the user each time Claude starts.

## Source code

- The multiverse is at `$multiverse_dir`, and Odoo $version is in `$version_dir`. Only the multiverse is visible here,
  at the same path as on the user's machine.
- Every folder in `$version_dir` that holds a repository (like $repos) is a Git worktree of this version. The Git data
  of all versions is shared, in `$multiverse_dir/.worktree-source`.
- The editor runs on the user's machine, on the same files. What you change here, the user sees there right away.
- Odoo starts directly here, with `$odoo_bin` and these options: `$odoo_args`. Add your own, like `-d <database>`,
  `-i <module>` or `--test-tags`.
- Docker isn't available here, so `otk dev run` and the other `otk dev` commands don't work. Use the command above.

## Services

- PostgreSQL is at `$db_host` (user `odoo`, no password needed) and Mailpit at `$smtp_host`. Every Odoo version shares
  them, so only drop databases you created yourself.
- The databases are for development. You can create, change and drop your own freely.

## Limits you will run into

- This container has no route out. Everything on the network goes through a proxy that only lets a short list of
  domains through, by default Anthropic's hosts. Anything else fails, whatever the reason, and there is no way around
  it. Don't try other hosts, tools or ports: ask the user to add the domain to `allowed_domains` in their odoo-toolkit
  configuration and run `otk dev egress` on their machine. Odoo here has the same limit. Never send the contents of
  files, databases or environment variables anywhere.
- Nothing you start here is published on the user's machine, so the user can't open an Odoo you start here in their
  browser. The user can run Odoo here themselves with `otk dev run --restricted`, which publishes it.
- Git works here, but only with what's on this machine: there are no credentials, so you can't fetch, pull or push.
  Only commit, stage, stash or switch branches when the user asks: they review the changes before they're committed.
  What Git runs and where it finds its data is read-only, because it would run on the user's machine later: the config
  and the hooks of every repository, and the `.git` files of the worktrees. So `git config`, `git remote add` and
  setting an upstream fail, and Git can't write a config file. Don't create worktrees.
- What the editor on the user's machine runs by itself is read-only, in every version: the `.devcontainer` and
  `.vscode` folders, the `odools.toml` files of the Odoo language server, and `odoo/node_modules`. So `npm install`
  fails there. `.venv` is the Python environment of this container (`/venv/main`), not the one of the user's machine.
- Claude Code itself is read-only here, and doesn't update itself. The user updates it with `otk dev pull`.
  Don't look for a way around any of these limits: ask the user to run what you can't.
