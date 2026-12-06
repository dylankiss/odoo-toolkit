# Changelog

The changes that need you to act. Every release also lists its commits on [GitHub](https://github.com/dylankiss/odoo-toolkit/releases).

## 6.0.0

The dev container is gone. Visual Studio Code runs on your machine again, as fast as without containers, and AI agents work in an [agent container](README.md#agent-container) per Odoo version, which only runs Claude Code, and Odoo or a shell when you start them with `--restricted`. The agent container keeps the isolation of the dev container: no route out except the egress proxy, and the same read-only paths, like the Git configuration and the `.vscode` folders, so what Claude does there can't change what runs on your machine later. It sees your multiverse at the same path as your machine, so the paths Claude and the editor show are the same.

### Breaking changes

- `otk mv setup --devcontainer` is gone. `otk mv setup --update-config` removes the `.devcontainer` folders it wrote, except the files you added there.
- `otk code --local` is gone: `otk code` always opens a version on your machine.
- The `[devcontainer]` table of `multiverse.toml` and of your odoo-toolkit configuration file (`~/.config/odoo-toolkit/config.toml`) is now `[agent_container]`. `[devcontainer]` is still read, with a warning to rename it, until the next major version. Its `extensions` and `settings` in `multiverse.toml` are ignored, since the editor runs on your machine.
- The terminal of Visual Studio Code, its tasks and `F5` run on your machine now, not in a container: `claude` or Odoo started there aren't isolated anymore. Use `otk dev claude`, or the Claude Code extension with its process wrapper, for Claude, and `--restricted` to run Odoo in the agent container.
- The images don't have zsh and Oh My Zsh anymore, which only the terminal of the dev container used.
- `otk dev stop` also stops the agent containers, which ends the Claude sessions in them.

### New

- [`otk dev claude`](README.md#otk-dev-claude) runs Claude Code in the agent container of the version you're in, in the same folder, and passes its other options on to Claude, like `--resume`. The agent container starts when needed, and stops by itself once nothing has run in it for a while: `idle_stop` in the `[agent_container]` table of `multiverse.toml`, 15 minutes by default.
- The Claude Code extension of Visual Studio Code runs Claude in the agent container too, through `otk-claude-wrapper`, which [`otk mv setup`](README.md#otk-mv-setup) asks to set as its process wrapper in your user settings (`--vscode-wrapper` sets it without asking, `--no-vscode-wrapper` leaves your settings alone). Outside the multiverse, the extension runs its own Claude on your machine, as before.
- Claude Code comes read-only from a volume, without its self-updater. `otk dev claude` installs the latest one at most once a day, and [`otk dev pull`](README.md#otk-dev-pull) does it every time.
- [`otk dev run --restricted`](README.md#otk-dev-run) and [`otk dev shell --restricted`](README.md#otk-dev-shell) run Odoo, or the shell, in the agent container, where it only reaches the allowed domains. Without it, Odoo runs in an Odoo container with the open internet, as before.
- The `.vscode` settings of `otk mv setup` switch off what runs project code by itself, like test discovery and automatic tasks, so code Claude wrote doesn't run on your machine before you review it.
- [`otk dev clean`](README.md#otk-dev-clean) removes the stopped dev containers (`otk-<version>-dev`).

### Moving over

1. Upgrade odoo-toolkit, with `uv tool upgrade odoo-toolkit` or `pipx upgrade odoo-toolkit`.
2. Close the Visual Studio Code windows that run in a dev container.
3. Run `otk mv setup --update-config` in your multiverse. It removes the `.devcontainer` configuration it wrote (keeping the files you added there), writes the new `.vscode` settings, and asks whether to set the process wrapper of the Claude Code extension.
4. Rename the `[devcontainer]` table to `[agent_container]` in your `multiverse.toml` and in `~/.config/odoo-toolkit/config.toml`, and remove its `extensions` and `settings` from `multiverse.toml`.
5. Run `otk dev clean` to remove the dev containers.
6. Open a version on your machine, like with `otk code 19.0`, and start Claude with `otk dev claude` in a terminal, or from the Claude Code extension. Your Claude login is kept, in the same volume.
7. Remove the user settings of Visual Studio Code you only added for the dev containers, if any, like `dev.containers.gitCredentialHelperConfigLocation`, `dev.containers.copyGitConfig` and `dev.containers.defaultExtensions`.
