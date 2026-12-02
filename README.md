# 🧰 Odoo Toolkit

This toolkit contains a few useful tools for Odoo development. The tools are primarily aimed at Odoo employees.

The quickest way to get started is to install the tools using either [pipx](https://pipx.pypa.io/stable/), [uv](https://docs.astral.sh/uv/) or any other package manager to install them in an isolated environment.

You can install the package from [PyPI](https://pypi.org/project/odoo-toolkit/):
```console
$ pipx install odoo-toolkit
```
```console
$ uv tool install odoo-toolkit
```
or from the [GitHub repository](https://github.com/dylankiss/odoo-toolkit) directly:
```console
$ pipx install --force git+https://github.com/dylankiss/odoo-toolkit.git
```
```console
$ uv tool install --force git+https://github.com/dylankiss/odoo-toolkit.git
```

> [!TIP]
> You can run any command with the `--help` option to find out all options you can use.

> [!NOTE]
> At most once a day, in the background, the toolkit checks [PyPI](https://pypi.org/project/odoo-toolkit/) for a new version and tells you after the command has run. It doesn't check in scripts, in CI, or when the toolkit isn't installed from PyPI, like a linked development version. Set `OTK_NO_UPDATE_CHECK` to any value to turn it off.

> [!TIP]
> Anywhere you can provide modules as arguments or options, you can also use [glob patterns](https://docs.python.org/3/library/fnmatch.html) to match multiple similar ones.

**Usage**:

```console
$ otk [OPTIONS] COMMAND [ARGS]...
```

**Options**:

* `--install-completion`: Install completion for the current shell.
* `--show-completion`: Show completion for the current shell, to copy it or customize the installation.
* `--version`: Show the version and exit.
* `--help`: Show this message and exit.


## Table of Contents

### [Odoo Translation Files (`otk po`)](#odoo-translation-files-otk-po-1)

| Command                           | Purpose                                                                             |
| --------------------------------- | ----------------------------------------------------------------------------------- |
| [`otk po export`](#otk-po-export) | Export Odoo translation files (.pot) to each module's i18n folder.                  |
| [`otk po create`](#otk-po-create) | Create Odoo translation files (.po) according to their .pot files.                  |
| [`otk po update`](#otk-po-update) | Update Odoo translation files (.po) according to a new version of their .pot files. |

### [Odoo Development Server (`otk dev`)](#odoo-development-server-otk-dev-1)

| Command                                 | Purpose                                                                              |
| --------------------------------------- | ------------------------------------------------------------------------------------ |
| [`otk dev run`](#otk-dev-run)     | Run Odoo for the current Odoo Multiverse version directory, in Docker.              |
| [`otk dev shell`](#otk-dev-shell) | Open a shell in the Odoo container of the current Odoo Multiverse version directory. |
| [`otk dev claude`](#otk-dev-claude) | Run Claude Code in the agent container of the current Odoo Multiverse version directory. |
| [`otk dev stop`](#otk-dev-stop)   | Stop the Odoo containers started with `otk dev run`, and the agent containers.       |
| [`otk dev db`](#otk-dev-db)       | Start PostgreSQL and Mailpit, the services Odoo uses, without starting Odoo.        |
| [`otk dev egress`](#otk-dev-egress) | Apply the allowed domains of the dev containers, and show what they were refused.  |
| [`otk dev pull`](#otk-dev-pull)   | Pull the newer builds of the Docker images of this toolkit you have.                 |
| [`otk dev clean`](#otk-dev-clean) | Remove the Docker containers and images of this toolkit that only take space.       |

### [Odoo Weblate (`otk wl`)](#odoo-weblate-otk-wl-1)

| Command                                                 | Purpose                                                                                     |
| ------------------------------------------------------- | ------------------------------------------------------------------------------------------- |
| [`otk wl authors`](#otk-wl-authors)                     | List the translators you can upload translations for.                                       |
| [`otk wl config`](#otk-wl-config)                       | Update modules in the Weblate config file.                                                  |
| [`otk wl config-odoo`](#otk-wl-config-odoo)             | Generate the standard Odoo Weblate config profile for a version.                            |
| [`otk wl copy`](#otk-wl-copy)                           | Copy translations between languages, components, and/or projects.                           |
| [`otk wl download`](#otk-wl-download)                   | Download specific PO files from Weblate.                                                    |
| [`otk wl update-teams`](#otk-wl-update-teams)           | Update Weblate teams permissions.                                                           |
| [`otk wl upload`](#otk-wl-upload)                       | Upload specific PO files to Weblate.                                                        |

### [Odoo Multiverse (`otk mv`)](#odoo-multiverse-otk-mv-1)

| Command                           | Purpose                                                                                        |
| --------------------------------- | ---------------------------------------------------------------------------------------------- |
| [`otk mv setup`](#otk-mv-setup)   | Set up an Odoo Multiverse environment, having different versions checked out at the same time. |
| [`otk mv reset`](#otk-mv-reset)   | Reset the repositories inside an Odoo Multiverse version directory.                            |
| [`otk mv switch`](#otk-mv-switch) | Switch branches inside an Odoo Multiverse version directory.                                   |
| [`otk mv link`](#otk-mv-link)     | Link a shared or pinned repository into the current Odoo Multiverse version directory.            |
| [`otk mv unlink`](#otk-mv-unlink) | Unlink a shared or pinned repository from the current Odoo Multiverse version directory.          |
| [`otk mv cleanup`](#otk-mv-cleanup) | Remove the branches the Odoo Multiverse repositories don't need, and reclaim their disk space. |
| [`otk code`](#otk-code)           | Open an Odoo Multiverse version directory in Visual Studio Code.                               |


## Odoo Translation Files (`otk po`)

**Work with Odoo Translation Files (`.po` and `.pot` files).**

The following commands allow you to export `.pot` files for Odoo modules, and create or update `.po` files according to their (updated) `.pot` files.

Inside an [Odoo Multiverse](#odoo-multiverse-otk-mv) version directory (like `19.0`), they use its `odoo` and `enterprise` repositories, wherever you are in it.


## `otk po export`

**Export Odoo translation files (`.pot`) to each module's `i18n` folder.**

This command can autonomously start separate Odoo servers to export translatable terms for one or more modules. A separate server is started for Community, Enterprise, localizations, and custom modules, with only the modules to export installed, and all (indirect) dependent modules that might contribute terms to them.

Inside an [Odoo Multiverse](#odoo-multiverse-otk-mv) version directory, the servers run in that version's Docker image, like [`otk dev run`](#otk-dev-run), with the PostgreSQL of `otk dev`. Use `--local` to run them with Python on this machine instead.

You can also export terms from your own running server using the `--own-server` option and optionally passing the correct arguments to reach your Odoo server.

> [!NOTE]
> Outside a multiverse, the command is supposed to run from within the parent directory where your `odoo` and `enterprise` repositories are checked out with these names. Your database is supposed to run on `localhost` using port `5432`, accessible without a password using your current user.
>
> Of course, all of this can be tweaked with the available options. 😉

### Usage

```console
$ otk po export [OPTIONS] MODULES...
```
e.g.

```console
$ otk po export "account_*" mrp sale
$ otk po export --local --db-username odoo "account_*" mrp sale
```

### Arguments

* `MODULES...`: Export `.pot` files for these Odoo modules (supports glob patterns), or either `all`, `community`, `enterprise`, `community-l10n`, or `enterprise-l10n`.  **[required]**

### Options

* `-x, --exclude <list[str]>`: Exclude these modules from being installed and exported, or `default` for localizations, themes, hardware and tests.
* `-f, --path-filter <list[Path]>`: Only include modules within these paths.
* `--help`: Show this message and exit.

**Odoo Server Options**:

* `--start-server / --own-server`: Start an Odoo server automatically or connect to your own server.  [default: `start-server`]
* `--keep-db`: Keep the database after exporting the `.pot` files.
* `--full-install`: Install every available Odoo module in Community and Enterprise.
* `--quick-install`: Install only the modules to export.
* `--local`: Run the Odoo servers with Python on this machine, instead of in the Docker image of the Odoo Multiverse version directory you're in.
* `--build`: Build the Docker image on your machine instead of pulling it.
* `-c, --com-path <path>`: Specify the path to your Odoo Community repository.  [default: `odoo`]
* `-e, --ent-path <path>`: Specify the path to your Odoo Enterprise repository.  [default: `enterprise`]
* `-a, --addons-path <list[Path]>`: Specify extra addons paths if your modules are not in Community or Enterprise.
* `-u, --username <str>`: Specify the username to log in to Odoo, on your own server or before Odoo saas-18.4.  [default: `admin`]
* `--password <str>`: Specify the password to log in to Odoo, on your own server or before Odoo saas-18.4.  [default: `admin`]
* `--host <str>`: Specify the hostname of your Odoo server.  [default: `localhost`]
* `--port <int>`: Specify the port of your Odoo server. When starting servers, they use the first free ports from it.  [default: `8069`]

**Database Options**:

* `-d, --database <str>`: Specify the PostgreSQL database name used by Odoo.  [default: `export_pot_db_{port}`]
* `--db-host <str>`: Specify the PostgreSQL server's hostname. The database options don't apply to servers in Docker, which use the PostgreSQL of `otk dev`.  [default: `localhost`]
* `--db-port <int>`: Specify the PostgreSQL server's port.  [default: `5432`]
* `--db-username <str>`: Specify the PostgreSQL server's username.
* `--db-password <str>`: Specify the PostgreSQL user's password.

## `otk po create`

**Create Odoo translation files (`.po`) according to their `.pot` files.**

> [!NOTE]
> Uses the gettext `msginit` command if available. Either way, the plural rules are the ones Weblate uses.

This command will provide you with a clean `.po` file per language you specified for the given modules. It basically copies all entries from the `.pot` file in the module and completes the metadata with the right language information. All generated `.po` files will be saved in the respective modules' `i18n` directories.

> [!NOTE]
> Without any options specified, the command is supposed to run from within the parent directory where your `odoo` and `enterprise` repositories are checked out with these names.

### Usage

```console
$ otk po create [OPTIONS] MODULES...
```
e.g.

```console
$ otk po create -l nl -l fr -l de l10n_be l10n_be_reports
```

### Arguments

* `MODULES...`: Create `.po` files for these Odoo modules, or either `all`, `community`, `enterprise`, `community-l10n`, or `enterprise-l10n`.  **[required]**

### Options

* `-l, --language <list[str]>`: Create `.po` files for these language codes, or `all` available languages in Odoo.  **[required]**
* `-x, --exclude <list[str]>`: Exclude these modules from being created, or `default` for localizations, themes, hardware and tests.
* `-f, --path-filter <list[Path]>`: Only include modules within these paths.
* `-c, --com-path <path>`: Specify the path to your Odoo Community repository.  [default: `odoo`]
* `-e, --ent-path <path>`: Specify the path to your Odoo Enterprise repository.  [default: `enterprise`]
* `-a, --addons-path <list[Path]>`: Specify extra addons paths if your modules are not in Community or Enterprise.
* `--help`: Show this message and exit.


## `otk po update`

**Update Odoo translation files (`.po`) according to a new version of their `.pot` files.**

> [!NOTE]
> Uses the gettext `msgmerge` and `msgattrib` commands if available.

This command will update the `.po` files for the provided modules according to a new `.pot` file you might have exported in their `i18n` directory.

> [!NOTE]
> Without any options specified, the command is supposed to run from within the parent directory where your `odoo` and `enterprise` repositories are checked out with these names.

### Usage

```console
$ otk po update [OPTIONS] MODULES...
```
e.g.
```console
$ otk po update -l nl -l fr account account_accountant
```

### Arguments

* `MODULES...`: Update `.po` files for these Odoo modules, or either `all`, `community`, `enterprise`, `community-l10n`, or `enterprise-l10n`.  **[required]**

### Options

* `-l, --language <list[str]>`: Update `.po` files for these language codes, or `all`.  [default: `all`]
* `-t, --only-translated`: Only keep translated terms in the updated `.po` files, removing all untranslated terms.
* `-x, --exclude <list[str]>`: Exclude these modules from being updated, or `default` for localizations, themes, hardware and tests.
* `-f, --path-filter <list[Path]>`: Only include modules within these paths.
* `-c, --com-path <path>`: Specify the path to your Odoo Community repository.  [default: `odoo`]
* `-e, --ent-path <path>`: Specify the path to your Odoo Enterprise repository.  [default: `enterprise`]
* `-a, --addons-path <list[Path]>`: Specify extra addons paths if your modules are not in Community or Enterprise.
* `--help`: Show this message and exit.


## Odoo Development Server (`otk dev`)

**Run Odoo in Docker, in the same environment as Runbot.**

Run these commands inside an [Odoo Multiverse](#odoo-multiverse-otk-mv) version directory (like `19.0`). They require [Docker](https://docs.docker.com/get-started/get-docker/).

Odoo runs in a new container for every `otk dev run`, removed when Odoo stops. The containers use the images in [`dylankiss/odoo-dev`](https://hub.docker.com/r/dylankiss/odoo-dev), one per Odoo version (like `dylankiss/odoo-dev:19.0`), built for `amd64` and `arm64` (where Paper Muncher, which only exists for amd64, is left out) from [Runbot's Dockerfiles](https://runbot.odoo.com/runbot/versions), with Git, SSH and the debugger added. Next to them run shared containers for PostgreSQL 18 (`localhost:5432`, user `odoo`, no password needed, and `postgres` as its superuser, since Odoo refuses to connect as one) and [Mailpit](https://mailpit.axllent.org/) (`http://localhost:8025`), which catches all emails Odoo sends.

The multiverse directory is mounted at the same path as on your machine, so the links between repositories and the Git worktrees work in the container, the debugger needs no path mappings, and the paths in tracebacks are the ones of your machine. All ports are only reachable from your machine.

What stays between runs:
- your databases, in the `otk-postgres-data` volume,
- the filestores, in the `otk-filestore` volume.

Your SSH agent (the one in `SSH_AUTH_SOCK`, like Bitwarden's or 1Password's) is available in the container, for Odoo modules that run Git commands. Your keys never leave your machine.

With [OrbStack](https://orbstack.dev), which provides its own agent forwarding, an agent like Bitwarden's needs an `IdentityAgent` line in your `~/.ssh/config`. Add it below any `Include` lines, then restart OrbStack:

```
Host *
    IdentityAgent "~/Library/Containers/com.bitwarden.desktop/Data/.bitwarden-ssh-agent.sock"
```

Use the socket in your `SSH_AUTH_SOCK` for the path, which is different for other agents, like 1Password's.

On Linux, the container runs as your user, so the files Odoo writes are yours. The images on Docker Hub run as user ID 1000, the first user on most Linux machines. With another user ID, build the image on your machine once with `--build`.

> [!TIP]
> In Visual Studio Code, `F5` runs Odoo with the debugger and attaches to it, and stopping the debugger stops Odoo. The configuration comes with [`otk mv setup`](#otk-mv-setup).

## `otk dev run`

**Run Odoo for the current Odoo Multiverse version directory, in Docker.**

It starts PostgreSQL and Mailpit if needed, and runs Odoo with:
- the addons path containing every repository of the version directory with modules in it, like `enterprise`, `odoo/addons`, `design-themes`, and linked repositories like `odoofin`,
- the database and mail server set up,
- no time limits, so requests don't stop while you're paused in the debugger.

Use `--community` to only load Odoo Community, or `--exclude` to leave out repositories, like `-x enterprise`. Use `--volume` and `--env` to give the container files and settings of your machine, like the configuration of a linked repository. Pass any other Odoo options after `--`. Stop Odoo with `Ctrl+C`.

### Usage

```console
$ otk dev run [OPTIONS] [-- ODOO OPTIONS]
```
e.g.
```console
$ otk dev run -- -d mydb -i sale
$ otk dev run --port 8070 --debug -- -d mydb
$ otk dev run --community -- -d community-db
$ otk dev run -v ~/etc-odoo:/etc/odoo:ro -e KEY=value -- -d mydb
$ otk dev run --restricted --debug -- -d mydb
```

### Options

* `-p, --port <int>`: The port to reach Odoo on, on your machine.  [default: `8069`]
* `--debug`: Start Odoo under the debugger, waiting for Visual Studio Code to attach.
* `--debug-port <int>`: The port of the debugger, on your machine.  [default: `5678`]
* `--upgrade`: Add the upgrade scripts of `upgrade` and `upgrade-util` to the upgrade path.
* `--community`: Only load the modules of Odoo Community (`odoo/addons`).
* `-x, --exclude <list[str]>`: Leave these repositories out of the addons path, like `enterprise` or `odoofin,design-themes`.
* `-v, --volume <list[str]>`: Mount a file or folder of your machine in the container, like `~/etc-odoo:/etc/odoo:ro`. Can be used several times. A path starting with `~` or `.` is made absolute, and the path must exist.
* `-e, --env <list[str]>`: Set an environment variable in the container, like `REQUESTS_CA_BUNDLE=/etc/ca.pem`. Can be used several times.
* `--build`: Build the image on your machine instead of pulling it.
* `--pull`: Pull the latest image, even if you have one already.
* `--db-port <int>`: The port to reach PostgreSQL on, on your machine. Defaults to the one it runs on, or `5432`. Changing it interrupts the connections to PostgreSQL for a moment.
* `--platform <amd64|arm64>`: Run the image of this architecture. On Apple Silicon, `amd64` runs emulated and slower, but has what only exists for amd64, like Paper Muncher. Defaults to the architecture of this machine.
* `--restricted`: Run Odoo in the agent container of the version instead, where it only reaches the allowed domains, through the egress proxy. This is the isolation of the agent container, not Claude Code's sandbox. Odoo and the debugger are published on `127.0.0.1`.
* `--help`: Show this message and exit.

Run several versions at the same time by giving them different ports, like `otk dev run --port 8070` in another version directory.

With `--restricted`, Odoo runs in the [agent container](#otk-dev-claude) of the version (which is started if needed), with the same options, instead of an Odoo container with the open internet. So it only reaches the [allowed domains](#otk-dev-egress), like Claude. Since Docker can't publish more ports of a running container, a small forwarder (`otk-<version>-forward-<port>`) publishes Odoo, and the debugger with `--debug`, on `127.0.0.1` of your machine, and is removed when Odoo stops. The debugger listens on the same port in the container, so the **Odoo: attach to the debugger** launch configuration works without path mappings. `--volume` and another `--platform` can't be used there, since the agent container runs already, for the architecture of this machine. Your SSH agent and Git identity stay out.


## `otk dev shell`

**Open a shell in the Odoo container of the current Odoo Multiverse version directory.**

If Odoo is running for this version, the shell opens in its container. Otherwise it opens in a new container with the same environment, removed when you exit the shell.

### Usage

```console
$ otk dev shell [OPTIONS]
```

### Options

* `--build`: Build the image on your machine instead of pulling it.
* `--pull`: Pull the latest image, even if you have one already.
* `--platform <amd64|arm64>`: Use the image of this architecture. Defaults to the architecture of this machine.
* `--restricted`: Open the shell in the agent container of the version instead, where it only reaches the allowed domains, through the egress proxy. This is the isolation of the agent container, not Claude Code's sandbox.
* `--help`: Show this message and exit.


## `otk dev claude`

**Run Claude Code in the agent container of the current Odoo Multiverse version directory.**

Run this command anywhere inside your multiverse. Claude runs in the same folder, in the agent container of the version (`otk-<version>-agent`), which only reaches the allowed domains, and can't change what runs on your machine later. The container is created if needed, with the shared services, and the Claude sessions of a version share it. At the root of the multiverse, it uses the newest version, or the one you choose with `--version`. Outside the multiverse, it fails: there is no agent container to isolate Claude there.

Claude Code comes read-only from the `otk-claude-code` volume, and doesn't update itself. This command installs the latest one at most once a day, and [`otk dev pull`](#otk-dev-pull) does it every time. Its instructions for the container are written by `otk` in its state folder (`~/.local/state/odoo-toolkit`, or in `$XDG_STATE_HOME`), and mounted read-only.

What Claude writes is in the files Visual Studio Code opens on your machine. So what the editor runs by itself is read-only in every agent container, for every version, and created empty first when it's missing:

- the Git config and hooks of every repository,
- the `.vscode` folders,
- the `odools.toml` files of the Odoo language server, in the version directories and the multiverse, which say what Python and TypeScript server (`tsserver`) it runs,
- `odoo/node_modules`, which has that TypeScript server and the ESLint the ESLint extension loads.

The `.vscode` settings of [`otk mv setup`](#otk-mv-setup) switch off what would run project code by itself: test discovery and automatic tasks. They also stop the XML extension from downloading what a file refers to, which could carry data out. Run `otk mv setup --update-config` to get these settings in a multiverse you set up before.

The other recommended extensions only run what the agent container can't change: Ruff and Python use the `.venv` of your machine, which is hidden in the container, and GitLens runs Git. One thing still runs repository code: the ESLint extension runs the ESLint configuration of a repository (like an `.eslintrc.js` in any folder) when you open or type in a JavaScript file, once you've allowed it to. Review changes to the ESLint configuration before you open JavaScript files, or turn the extension off (`"eslint.enable": false`). What you start yourself, like tests, `F5` or a task, runs with your rights: review it first.

The agent container stops by itself once nothing has run in it for 15 minutes, like after you closed the last Claude session, or the last Visual Studio Code window that uses it. A Claude conversation that waits for you counts as running. [`otk dev stop`](#otk-dev-stop) stops it right away. When it starts again, it's recreated if it's outdated: when its specification changed (like your `claude_mounts`), after the shared network was replaced, or after a newer image was pulled, whose earlier build is then removed. A running one is never recreated, and you're told it will be once it stopped. Everything of yours is in mounts and volumes.

Configure the agent containers of a multiverse in the `[agent_container]` table of its `multiverse.toml`:

```toml
[agent_container]
# The folders of your Claude Code configuration mounted read-only, all of them by default.
claude_mounts = ["skills", "plugins"]
# How long it keeps running once nothing runs in it anymore, like "90s" or "1h30m", "15m" by default. 0 keeps it running.
idle_stop = "30m"
```

Before 6.0.0, this table was called `[devcontainer]`, which is still read, with a warning to rename it. Its `extensions` and `settings` are ignored, since the editor runs on your machine.

The Claude Code extension of Visual Studio Code runs Claude in the agent container as well, through `otk-claude-wrapper`, which `odoo-toolkit` installs next to `otk`. The extension only reads its process wrapper from your Visual Studio Code user settings. [`otk mv setup`](#otk-mv-setup) asks once whether to set it there, and only writes that one key. When it can't rewrite the file without losing anything, like comments, it prints the line to add yourself instead:

```json
"claudeCode.claudeProcessWrapper": "/path/to/otk-claude-wrapper"
```

In a window inside your multiverse, Claude then runs in the agent container of the window's version, or of the newest version at the root of the multiverse, with the extension's own version of Claude Code, installed first if the volume doesn't have it. It passes on what the extension tells Claude in the environment (`CLAUDE_CODE_*`, `CLAUDE_AGENT_*` and `MCP_CONNECTION_NONBLOCKING`), except your credentials, and what the agent container sets itself. The selection, @-mentions, diffs and opening files keep working. In a window outside the multiverse, the extension's own Claude runs on your machine, as before.

### Usage

```console
$ otk dev claude [OPTIONS] [CLAUDE OPTIONS]
$ otk dev claude --resume
$ otk dev claude --version 18.0 -- --help
```

### Options

* `--version <str>`: Run Claude in the agent container of this version, like `19.0`. Defaults to the version directory you are in, or the newest version of the multiverse at its root.
* `--help`: Show this message and exit.

Pass any other options on to Claude, like `--resume`, or after `--`, like `-- --help`.


## `otk dev stop`

**Stop the Odoo containers started with `otk dev run`, and the agent containers.**

Inside a multiverse version directory, this stops the Odoo and agent containers of that version. Elsewhere, it stops all of them. Stopping an agent container ends the Claude sessions in it. Your shells and `otk po export` servers keep running. Your databases and filestores stay.

### Usage

```console
$ otk dev stop [OPTIONS]
```

### Options

* `-p, --port <int>`: Only stop the Odoo running on this port, on your machine.
* `--all`: Stop every container of this toolkit, including shells and `otk po export` servers, and PostgreSQL, Mailpit and pgAdmin as well.
* `--help`: Show this message and exit.


## `otk dev db`

**Start PostgreSQL and Mailpit, the services Odoo uses, without starting Odoo.**

`otk dev run` starts them by itself. Use this command to connect to the databases with your own tools, to run an Odoo directly on your machine (with `--db_host=localhost --db_user=odoo`), or to use pgAdmin. Note that an Odoo on your machine keeps its filestore in its own data directory, not in the containers' `otk-filestore` volume.

> [!TIP]
> To connect without any options, from an Odoo on your machine as well as from tools like `psql`, `pg_dump` and [`otk po export`](#otk-po-export), add this to your shell profile (like `~/.zshrc`):
> ```bash
> export PGHOST=localhost PGUSER=odoo
> ```
> Odoo leaves the connection settings you don't pass to PostgreSQL's client library, which reads these variables. If you also run another PostgreSQL on your machine, the tools then connect to this one by default.

> [!NOTE]
> Images are pulled once and then kept, so a rebuilt image goes unnoticed. At most once a day per image, `otk dev run`, `otk dev shell` and `otk dev db` compare your Odoo image and the images of these services with Docker Hub, and tell you when there is a newer build, with the command to get it (`--pull`). [`otk dev pull`](#otk-dev-pull) gets the newer builds of all your images at once. A dev container keeps using the image it was created from, so rebuild it after pulling. Images you built yourself are skipped, and nothing is checked in scripts, in CI, or with `OTK_NO_UPDATE_CHECK` set.

### Usage

```console
$ otk dev db [OPTIONS]
```

### Options

* `-p, --port <int>`: The port to reach PostgreSQL on, on your machine. Defaults to the one it runs on, or `5432`. Changing it interrupts the connections to PostgreSQL for a moment.
* `--pgadmin`: Start pgAdmin as well, on `http://localhost:5050`.
* `--pull`: Pull newer builds of the images first. A service whose image changed is recreated, which keeps its data.
* `--help`: Show this message and exit.


## `otk dev egress`

**Apply the allowed domains of the dev containers, and show what they were refused.**

The [dev containers](#dev-container) have no route out, except through a proxy that only lets the domains in `allowed_domains` in the `[devcontainer]` table of your odoo-toolkit configuration file (`~/.config/odoo-toolkit/config.toml`, or in `$XDG_CONFIG_HOME`) through. It replaces the default list, which this command writes into the file the first time, for you to edit. Run this command after changing it: the dev containers pick it up right away. `otk dev db` applies it as well. With `--check`, it also tries to reach the internet from the network of the dev containers, directly and through the proxy, to prove that nothing gets out that shouldn't.

### Usage

```console
$ otk dev egress [OPTIONS]
```

### Options

* `--start`: Start the shared services if the proxy isn't running.
* `--check`: Check that the network of the dev containers has no route out except the proxy, and that the proxy only lets the allowed domains through, with a throwaway container.
* `--help`: Show this message and exit.


## `otk dev pull`

**Pull the newer builds of the Docker images of this toolkit you have.**

That's the Odoo image of every version you used, and the images of the shared services. The services that are running are recreated from their new image, which keeps their data. The earlier builds are removed, unless a container still uses them. Images you built yourself (with `--build`) stay as they are.

It also installs the latest Claude Code for the agent containers.

Odoo servers that are running and dev containers keep the image they started from: restart them, and rebuild the dev containers, to use the new one.

### Usage

```console
$ otk dev pull [OPTIONS]
```

### Options

* `--help`: Show this message and exit.

## `otk dev clean`

**Remove the Docker containers and images of this toolkit that only take space.**

That's the stopped dev containers, which Visual Studio Code creates again when you open their version, and the earlier builds of the Odoo images that nothing uses anymore. Running containers, the current images, and your databases, filestores and logins, which are in volumes, stay. It shows what it found and its size, and asks before removing anything.

Pulling a newer image with `--pull` or `otk dev pull` already removes the earlier build, unless a container still uses it. A stopped dev container that does is removed with that build when you open its version again, so it gets the newer image. Run this command now and then to remove what's left.

### Usage

```console
$ otk dev clean [OPTIONS]
```

### Options

* `-y, --yes`: Remove them without asking.
* `--help`: Show this message and exit.

## Odoo Weblate (`otk wl`)

**Work with Odoo translations on Weblate.**

The following commands allow you to perform operations related to Weblate.

In order to connect to the Weblate server, you need to have an API key available in the `WEBLATE_API_TOKEN` variable in
your environment. You can do this either by providing the variable in front of the command each time, like:
```console
WEBLATE_API_TOKEN=wlu_XXXXXX... otk wl ...
```
or make the variable available to your execution environment by putting it in your `.bashrc`, `.zshrc` or equivalent
configuration file for your shell.


## `otk wl authors`

**List the translators you can upload translations for, with `--author`.**

Configure them once in your odoo-toolkit configuration file (`~/.config/odoo-toolkit/config.toml`, or in `$XDG_CONFIG_HOME`), by a short name:

```toml
[weblate.authors]
alice = { name = "Alice Martin", email = "alice.martin@example.com" }
bob = { name = "Bob Jones", email = "bob.jones@example.com" }
```

Then `otk wl copy --author alice` or `otk wl upload --author alice` credits Alice Martin. With shell completion installed (`otk --install-completion`), `--author <Tab>` completes the short names.

Weblate finds the author's account by the email, and keeps that account's name. Only for a new email, it creates an account with the name you configured.

### Usage

```console
$ otk wl authors [OPTIONS]
```


## `otk wl config`

**Update modules in the Weblate config file.**

This command will add, update, or remove module entries in `.weblate.json` files. The `.weblate.json` files need to be located at the provided addons paths' roots. If not, a new file will be created.

A localization module gets the languages of its country, from the list that ships with the toolkit ([`l10n_languages.toml`](odoo_toolkit/wl/l10n_languages.toml)), or the languages of its `.po` files if it isn't listed. Without `-l`, you can add or change them for yourself in your odoo-toolkit configuration file (`~/.config/odoo-toolkit/config.toml`, or in `$XDG_CONFIG_HOME`). Your patterns are matched first, and the first match wins. An empty list makes the module follow the languages of the Weblate project.

```toml
[weblate.l10n_languages]
"*l10n_xx*" = ["fr", "nl"]
```

For `odoo` and `enterprise`, the project slug follows the format `odoo-18` for major versions and `odoo-s18-1` for SaaS versions. Other repos have their own project slugs. Check the Weblate URLs to find the right project slug.

### Usage

```console
$ otk wl config [OPTIONS] MODULES...
```
e.g.

```console
$ otk wl config all -p odoo-18 -x "l10n_*,test_*,*_test"
$ otk wl config l10n_be -p odoo-18-l10n -l nl,fr,de
```

### Arguments

* `MODULES...`: Include these Odoo modules (supports glob patterns) in `.weblate.json`, or either `all`, `community`, `enterprise`, `community-l10n`, or `enterprise-l10n`.  **[required]**

### Options

* `-p, --project <str>`: Specify the Weblate project slug.  **[required]**
* `-x, --exclude <list[str]>`: Exclude these modules from being added or updated.
* `--path-filter <list[Path]>`: Only add or update modules within these paths.
* `-l, --language <list[str]>`: Define specific language codes for this component. Mostly used for localizations. If none are given, it follows the default languages on Weblate. If you want the specific PO file languages added as a filter, use `filter`.
* `--reset`: Reset the config file for the given project and only add the given modules.
* `--com-path <path>`: Specify the path to your Odoo Community repository.  [default: `odoo`]
* `--ent-path <path>`: Specify the path to your Odoo Enterprise repository.  [default: `enterprise`]
* `--addons-path <list[Path]>`: Specify extra addons paths if your modules are not in Community or Enterprise.
* `--help`: Show this message and exit.


## `otk wl config-odoo`

**Generate the standard Odoo Weblate config profile for a version.**

This is a shorthand for generating the main Odoo Weblate project, including the l10n modules, with the default exclude list used internally.

If you do not provide an Odoo version explicitly, the command tries to detect it from the Community path (or one of its parent folders) by looking for a folder named like `18.0`, `saas-18.2`, or `master`.

### Usage

```console
$ otk wl config-odoo [OPTIONS]
```
e.g.

```console
$ otk wl config-odoo
$ otk wl config-odoo -v saas-18.2
```

### Options

* `-v, --odoo-version <str>`: The Odoo branch/version to configure, like `18.0`, `18`, `saas-18.2`, `18.2`, `s18-2`, or `master`. If omitted, it is detected from the Community path (or one of its parent folders).
* `--com-path <path>`: Specify the path to your Odoo Community repository.  [default: `odoo`]
* `--ent-path <path>`: Specify the path to your Odoo Enterprise repository.  [default: `enterprise`]
* `--addons-path <list[Path]>`: Specify extra addons paths if your modules are not in Community or Enterprise.
* `--help`: Show this message and exit.


## `otk wl copy`

**Copy translations between languages, components, and/or projects.**

This command allows you to copy existing translations of components in Weblate to either another language, another component, and/or another project. Technically it downloads the PO files from the source and uploads them to the destination.

If you don't define a destination project, it will copy inside the same project.
If you don't define a destination language, it will copy to the same language(s).
If you don't define any source components, it will copy all components that are both in the source and destination projects.
If you don't define a target component, it will copy to the same component(s) in the target project.

### Usage

```console
$ otk wl copy [OPTIONS]
```
e.g.

```console
$ otk wl copy -p odoo-18 -l pt_BR -L pt -m translate
$ otk wl copy -p odoo-18 -P odoo-19 -c l10n_be -l nl,fr,de
```

### Options

* `-p, --src-project <str>`: The Weblate project to copy translations from.  **[required]**
* `-l, --src-language <list[str]>`: The language codes to copy translations from.  **[required]**
* `-P, --dest-project <list[str]>`: The Weblate projects to copy translations to.
* `-L, --dest-language <str>`: The language code to copy translations to.
* `-c, --src-component <list[str]>`: The Weblate components to copy translations from.
* `-C, --dest-component <str>`: The Weblate component to copy translations to.
* `-q, --query <str>`: Specify which strings need to be copied over by using a Weblate search string. Copies all translated strings if not specified.
* `-a, --author <str>`: The author of the uploaded translations: the short name of a translator in your configuration file (see `otk wl authors`), or a full name. If not set, the user of the API token is the author.
* `-e, --email <str>`: The author's email, for an author that isn't in your configuration file. Weblate finds the author's account by it.
* `-m, --method <translate|approve|suggest|fuzzy>`: Upload the translations as reviewed strings (`approve`), non-reviewed strings (`translate`), suggestions (`suggest`), or strings that need editing (`fuzzy`).  [default: `translate`]
* `-o, --overwrite <ignore|replace-translated|replace-approved>`: Don't overwrite existing translations (`ignore`), overwrite only non-reviewed translations (`replace-translated`), or overwrite even approved translations (`replace-approved`).  [default: `ignore`]
* `--help`: Show this message and exit.


## `otk wl download`

**Download specific PO files from Weblate.**

This command can be useful to bulk download specific PO files from Weblate, and filtering the strings using a Weblate query. The files will be saved in the current working directory with the name pattern `<project>-<component>-<language>.po`.

### Usage

```console
$ otk wl download [OPTIONS]
```
e.g.

```console
$ otk wl download -p odoo-19 -l fr -q "state:<translated"
```

### Options

* `-p, --project <str>`: The Weblate project to download translations from.  **[required]**
* `-l, --language <list[str]>`: The languages to download translations for. At least one language must be specified.  **[required]**
* `-c, --component <list[str]>`: The Weblate components to download translations from. You can use glob patterns. Downloads all components if none are specified.
* `-i, --ignore-component <list[str]>`: The Weblate components to ignore when downloading translations. You can use glob patterns.
* `-q, --query <str>`: A Weblate query to filter strings. Files without any matching string aren't saved.
* `--help`: Show this message and exit.

Components that don't have the language, like localization modules of other countries, are skipped.


## `otk wl update-teams`

**Update Weblate teams permissions.**

This command will update the languages, projects, and/or roles associated with one or more teams in Weblate.

Adding or removing specific languages or projects only applies to teams that use their own list of them. A team with access to all languages or projects is left as is, and reported. Teams defined by a project are skipped. If a project or role doesn't exist, nothing is changed.

### Usage

```console
$ otk wl update-teams [OPTIONS] TEAMS...
```
e.g.

```console
$ otk wl update-teams "Translators:*" -p -odoo-16,+odoo-19 -r "+Add suggestion"
```

### Arguments

* `TEAMS...`: Names of the teams to update. Use glob patterns to match multiple teams with one string.  **[required]**

### Options

* `-l, --language <list[str]>`: The language codes to add or remove from the teams, or `all`. To add a language, prefix the code with `+`. To remove a language, prefix the code with `-`.
* `-p, --project <list[str]>`: The project slugs to add or remove from the teams, or `all`, `public`, or `protected`. Only existing Weblate projects can be used. To add a project, prefix it with `+`. To remove a project, prefix it with `-`.
* `-r, --role <list[str]>`: The roles to add or remove from the teams. The names need to match exactly with Weblate. To add a role, prefix it with `+`. To remove a role, prefix it with `-`.
* `--help`: Show this message and exit.


## `otk wl upload`

**Upload specific PO files to Weblate.**

This command can be useful to bulk upload specific PO files to Weblate. The files need to be in the current working directory, named `<project>-<component>-<language>.po`, like the ones [`otk wl download`](#otk-wl-download) saves.

### Usage

```console
$ otk wl upload [OPTIONS]
```
e.g.

```console
$ otk wl upload -p odoo-19 -l fr -m suggest
```

### Options

* `-p, --project <str>`: The Weblate project to upload translations to.  **[required]**
* `-l, --language <list[str]>`: The languages to upload translations for. At least one language must be specified.  **[required]**
* `-c, --component <list[str]>`: The Weblate components to upload translations to. You can use glob patterns. Uploads all matching files if none are specified.
* `-a, --author <str>`: The author of the uploaded translations: the short name of a translator in your configuration file (see `otk wl authors`), or a full name. If not set, the user of the API token is the author.
* `-e, --email <str>`: The author's email, for an author that isn't in your configuration file. Weblate finds the author's account by it.
* `-m, --method <translate|approve|suggest|fuzzy>`: Upload the translations as reviewed strings (`approve`), non-reviewed strings (`translate`), suggestions (`suggest`), or strings that need editing (`fuzzy`).  [default: `translate`]
* `-o, --overwrite <ignore|replace-translated|replace-approved>`: Don't overwrite existing translations (`ignore`), overwrite only non-reviewed translations (`replace-translated`), or overwrite even approved translations (`replace-approved`).  [default: `ignore`]
* `-f, --fuzzy <ignore|process|approve>`: Ignore fuzzy translations (`ignore`), mark them as "Needs editing" (`process`), or add them as regular translations (`approve`).  [default: `process`]
* `--help`: Show this message and exit.

The author is only used if your API key's user may set it (the "Define author of uploaded translation" permission).


## Odoo Multiverse (`otk mv`)

**Work with an Odoo Multiverse environment.**

The following commands allow you to set up an Odoo Multiverse environment and perform several useful actions inside the environment.

> [!WARNING]
> **Upgrading from 3.x:** version 4.0 changes how the multiverse is laid out and fetched. The easiest way to upgrade is to set up a new multiverse. If you keep your existing one:
> - `odoofin` is now a pinned repository: it moves into the version it runs on. Use `otk mv link odoofin` to link it elsewhere.
> - The repositories only fetch the branches you use from now on. Run `otk mv cleanup` to remove the others and reclaim disk space.
> - `otk dev start` is now `otk dev run`, which runs Odoo directly instead of opening a shell (use `otk dev shell` for that). It uses PostgreSQL 18 with new, empty databases. Stop the old containers with `docker compose --project-name odoo-dev down`.

## `otk mv setup`

**Set up an Odoo Multiverse environment, having different versions checked out at the same time.**

This way you can easily work on tasks in different versions without having to switch branches, or easily compare behaviors in different versions.

Every version gets its own directory (like `19.0`), which is a complete workspace you can open in your editor. The setup makes use of the [`git worktree`](https://git-scm.com/docs/git-worktree) feature to prevent having multiple full clones of the repositories for each version. The `git` history is only downloaded once, and the only extra data you have per version are the actual source files.

The easiest way to set this up is by creating a directory for your multiverse setup and then run this command from that directory.

> [!IMPORTANT]
> Make sure you have set up your GitHub SSH key beforehand in order to clone the repositories, and installed [`uv`](https://docs.astral.sh/uv/getting-started/installation/) and `npm`.

You can run the command as many times as you want. It only adds what's missing and keeps the files it generates up to date (like `odools.toml` and the JavaScript tooling), without touching your own files. Pass `--update-config` to overwrite the configuration files with the latest ones, or `--reset-config` to recreate the Python environments as well. Without `-b` or `-r`, it updates the versions and repositories that are already set up.

### Repositories

Every repository is one of four kinds:

| Kind | Examples | Where it lives |
|---|---|---|
| **Versioned** | `odoo`, `enterprise`, `design-themes`, `documentation`, `industry`, `o-spreadsheet` | A worktree in every version directory, on the version's branch. |
| **Shared** | `upgrade`, `upgrade-util` | One clone in the multiverse directory, on its default branch, linked into every version directory. |
| **Pinned** | `odoofin`, `iap-apps`, `internal` | One clone in the version directory of the Odoo version it runs on, on its default branch, linked from the multiverse directory. |
| **Standalone** | `mobile` | One clone in the multiverse directory, on its default branch, not linked into any version directory. |

You can set up any repository, also from another GitHub owner (like `-r odoo-ps/psbe-internal`). A repository that's already set up keeps its kind and owner. For new repositories that aren't known Odoo repositories, whatever isn't configured in `multiverse.toml` is detected: they're versioned if they have branches for several Odoo versions (like `18.0` and `19.0`), and shared otherwise, and their `odoo-dev` fork is added as the `dev` remote if you have access to it. Pinned and standalone repositories need their `kind` in `multiverse.toml`.

Shared, pinned and standalone repositories follow their default branch on GitHub: when it changes, the next setup switches to it, unless you're on another branch or have uncommitted changes.

A pinned repository runs on the Odoo version of the branch it's on (like `18.0`, or `19.0` for `19.0-fix-something`), or, if that's not a version, on the version of its modules' manifests (like `20.0` for `20.0.1.0`). `internal` runs on the version odoo.com runs on, which is looked up on odoo.com every time you run the setup. It lives in that version's directory, and is linked from the multiverse directory, so it's reachable at the same place as the other repositories. Use [`otk mv link`](#otk-mv-link) to also link it into another version while you work on code that interacts with it.

Describe pinned repositories and exceptions in a `multiverse.toml` file in the multiverse directory. Its repositories are set up by default:

```toml
[repos.i18n-apps]        # A pinned repository that isn't a known Odoo repository
kind = "pinned"          # versioned, shared, pinned or standalone
runs_on = "20.0"         # Optional: the Odoo version it runs on if it can't be detected, or "odoo.com"

[repos.odoofin]
also_in = ["19.0"]       # Always link it into these versions as well

[repos.runbot]
versions = ["17.0", "19.0"]   # Only add worktrees of a versioned repository in these versions

[repos.psbe-internal]
owner = "odoo-ps"        # The GitHub owner, if not `odoo`
dev_remote = false       # Whether it has a fork on `odoo-dev`
```

### Inner Workings

The command will basically do the following:

1. Clone the versioned repositories as [bare repositories](https://git-scm.com/docs/git-clone#Documentation/git-clone.txt-code--barecode) to a `.worktree-source/<repository>` folder. The clones are partial (`--filter=blob:none`): file contents are only downloaded when a version needs them. We add the remote `origin` (`git@github.com:odoo/<repository>.git`) for all repositories, and the remote `dev` (`git@github.com:odoo-dev/<repository>.git`) for the ones that have a fork there. Pushing to `origin` is disabled when there is a `dev` remote.

   To keep the repositories small and fast, every remote only fetches the branches your local branches track: the versions you set up, and the branches you switched to with [`otk mv switch`](#otk-mv-switch), as long as they exist on GitHub. On top of that, `origin` fetches its default branch, and `dev` fetches your own branches: the ones ending with `-<branch suffix>`, which defaults to the part of your Git email before the `@` (a suffix given with `--branch-suffix` is remembered). Other branches, like the `staging.*` and `tmp.*` branches or other people's branches, are only fetched on demand. Existing repositories are configured the same way; run [`otk mv cleanup`](#otk-mv-cleanup) to remove the branches they don't need anymore.

2. Clone the other repositories to the root of your multiverse directory, on their default branch. Pinned repositories then move into the version directory they run on, with a link at the root, so editors and language servers (like the Odoo one) see a regular folder. When the version a pinned repository runs on changes, the next setup moves it.

3. Create a directory per version, and add a worktree of every versioned repository in it, tracking the version's branch on `origin`. Then write the commit graph of every repository, which makes `git log` and `git blame` fast on repositories as large as Odoo.

4. Link each shared repository into each version directory, and each pinned repository into the versions in its `also_in` setting (using relative links).

5. Set up a Python virtual environment in the `.venv` directory of each version with [`uv`](https://docs.astral.sh/uv/), using the same Python version as [Runbot](https://runbot.odoo.com/runbot/versions). It contains all requirements of `odoo`, `documentation` and the linked repositories, the ones they need but don't pin (like a `setuptools` that still has the `pkg_resources` the documentation's Sphinx imports), and the recommended ones in [`requirements.txt`](odoo_toolkit/multiverse_config/requirements.txt). Requirements that fail to build on your machine are reported, but don't fail the setup, since Odoo runs in Docker.
   *You can use this environment from the version directory using `source .venv/bin/activate`.*

6. Set up the JavaScript tooling for `odoo` and `enterprise` (located in the `tooling` directory inside the `web` module).

   It also installs `typescript@6` (not saved in Odoo's `package.json`), because the Odoo language server needs `tsserver` for JavaScript and only looks for it on the `PATH`. TypeScript 7 has no `tsserver` anymore, so it stays on 6.

   Then write `odools.toml`, the configuration of the Odoo language server: the `.venv` interpreter, the paths of `odoo` and every addons repository (relative to the workspace folder, so it works in a dev container too, and the server doesn't have to search the version directory for them), and the `tsserver` that was just installed.

7. Write a `ruff.toml` that extends the rules of `odoo` for the other repositories, and link Odoo's [skills](#otk-mv-setup) into `.claude/skills`.

8. Write the [Visual Studio Code configuration](odoo_toolkit/multiverse_config/.vscode) in each version's `.vscode` directory: recommended extensions, settings using the version's `.venv`, and tasks and debug configurations to run Odoo with [`otk dev run`](#otk-dev-run), where `F5` runs it with the debugger. With `--devcontainer`, also write the [dev container](#dev-container) configuration.

9. Ask whether to set `otk-claude-wrapper` as the process wrapper of the Claude Code extension in your Visual Studio Code user settings (`~/Library/Application Support/Code/User/settings.json` on macOS, `$XDG_CONFIG_HOME/Code/User/settings.json` on Linux, which defaults to `~/.config/Code/User/settings.json`, and `%APPDATA%\Code\User\settings.json` on Windows), so the extension [runs Claude in the agent container](#otk-dev-claude) in your multiverse. It's only asked when Visual Studio Code is set up on your machine and the wrapper isn't set yet, and at the start, before the slow steps above, so you don't have to wait for it. Only that key is written, with the rest of the file kept, its indentation, line endings and permissions, and a linked settings file stays a link. If the file has comments, trailing commas or a key written twice, which rewriting it would lose, or can't be written, the line to add is printed instead, as it is when there's no terminal to ask in. Once that line is in the file, it isn't asked again. `--vscode-wrapper` sets it without asking, and `--no-vscode-wrapper` leaves your settings alone.

After all that is done, your directory structure should look like this with the default repositories selected:

```
<multiverse-folder>
├── .worktree-source
│   ├── odoo (bare)
│   ├── enterprise (bare)
│   └── design-themes (bare)
├── 18.0
│   └── ...
├── 19.0
│   ├── .venv (Python virtual environment)
│   ├── .vscode (Visual Studio Code configuration)
│   ├── ruff.toml (extends the one of odoo, for the other repositories)
│   ├── odoo (19.0)
│   ├── enterprise (19.0)
│   ├── design-themes (19.0)
│   ├── upgrade (link to ../upgrade)
│   ├── upgrade-util (link to ../upgrade-util)
│   └── odools.toml
├── ...
├── master
│   └── ...
├── upgrade (master)
├── upgrade-util (master)
├── requirements.txt
├── ruff-odoo.toml (Odoo's Ruff rules of master)
└── ruff.toml (extends ruff-odoo.toml)
```

Open a version directory (like `code <multiverse-folder>/19.0`) in your editor to work on that version.

### Dev Container

With `--devcontainer`, every version directory gets a [dev container](https://containers.dev) configuration. Open the version in Visual Studio Code and run **Dev Containers: Reopen in Container**. The window, its extensions and any AI agent in it then only see your multiverse directory (mounted at the same path as on your machine): not your home folder, SSH keys or Git credentials.

- Opening the container starts the shared services (`otk dev db`), since it joins their network. If the container is stopped and was created from an earlier build of its image, opening it creates it again from the current one and removes the earlier build. What you changed outside the multiverse and the volumes, like what you installed with `pip install --user`, goes with it. Odoo starts from the **Odoo (container): run and debug** launch configuration, because `otk dev run` needs Docker.
- The terminal is zsh with [Oh My Zsh](https://ohmyz.sh). To keep bash, set `"terminal.integrated.defaultProfile.linux" = "bash"` under `[devcontainer.settings]` in `multiverse.toml`, as shown below.
- Git works in the container, Source Control included: you can stage, commit, stash and switch branches. It can't fetch, pull or push, since it has no credentials and no route to your Git hosts: do those from your machine.
- The `.devcontainer` and `.vscode` folders are read-only in the container, because they hold what runs on your machine later (like tasks and the dev container's own configuration). The `.venv` of your machine is hidden: it is built for your machine, so it can't run in the container, and anything in it would run on your machine later. The container has an empty one in memory instead, which links to the image's own Python environment (`/venv/main`), so tools that look for `.venv` find a working interpreter. So is what Git runs and where it finds it, in every repository, since a Git hook, alias or `core.fsmonitor` setting would run the next time you use Git on your machine: the config and the hooks of the bare repositories in `.worktree-source`, which the worktrees of all versions share, and of the `.git` folders of the other repositories, and the files that lead Git to them (the `.git` file of a worktree, and `commondir` and `config.worktree` in its Git data). So `git config`, `git remote add` and setting an upstream fail in the container: run them on your machine. The container keeps seeing a config file as it was when it started, until it restarts, since Git replaces the file when it changes it. Change all of these from your machine, for example with `otk mv setup --update-config`, which also covers repositories you add later.
- Everything else in the multiverse can be read and changed in the container, and it can reach the databases of `otk dev`. PostgreSQL itself has no route out, because its superuser (`postgres`, which anything that reaches it can connect as) can make it run programs: it is only on networks without one, and a small forwarder (`otk-postgres-forward`) publishes it on your machine and on the open network, so Odoo containers, pgAdmin and your tools connect as before. Don't keep secrets or data you can't share in your multiverse or those databases if you use AI agents.
- Claude Code in the container gets instructions on how it works (the source layout, how to start Odoo, the services, and the limits above) from a read-only `CLAUDE.md` that `--update-config` writes in the `.devcontainer` folder. Your own `CLAUDE.md` in the repositories still applies. Its own permission prompts still apply: don't run it in a mode that skips them.
- The dev container has no route out. It is on a network (`otk-dev`) that only PostgreSQL, Mailpit and a proxy are on, and the proxy (`otk-egress`, a Squid in the shared services) is the only one that also reaches the internet, and only for the domains you allow. This limits everything in the container, Claude Code, Odoo started there and the terminal alike, and what ignores the proxy settings (like a tool that doesn't read `HTTPS_PROXY`) gets no connection at all, and no DNS either. Odoo containers of [`otk dev run`](#otk-dev-run) don't use this network and keep full access, so run Odoo with internet there, and debug it from a window on your machine (`F5` with `otk dev run`), not from the dev container.
- The domains are `allowed_domains` in a `[devcontainer]` table of your odoo-toolkit configuration file (`~/.config/odoo-toolkit/config.toml`, or in `$XDG_CONFIG_HOME`), which every dev container of yours shares. The first time `otk dev db` or `otk dev egress` runs, it writes the default list into this file for you to edit, unless it already has one. odoo-toolkit doesn't change it afterwards, so add any host it starts to need yourself. The list replaces the default one: Anthropic's hosts for Claude Code, what Visual Studio Code needs to install its server and extensions, and Odoo's own hosts for its documentation and services (like `www.odoo.com` and `iap.odoo.com`, but not `*.odoo.com`, which includes every Odoo Online database, and anyone can create one). Only HTTPS goes through. The dev container also turns off what would only try to reach hosts the proxy refuses anyway: the built-in Copilot features (`chat.disableAIFeatures`), GitLens' AI features and telemetry. Add what you need, like PyPI or GitHub, then run [`otk dev egress`](#otk-dev-egress), which applies the list right away and shows the domains the proxy recently refused, so you know what to add. `otk dev egress --check` proves the container is closed: from a throwaway container on the same network, it tries to reach the internet directly (which must fail, DNS included) and through the proxy (refused domains must fail, allowed ones must work), and that PostgreSQL can't reach the internet from inside its own container. `*.github.com` allows `github.com` and its subdomains. Removing a domain restarts the proxy, which cuts the connections open to it, and the proxy never tunnels to a private address (like another container or your own network), whatever an allowed name resolves to. Names that aren't domains are left out, and a configuration file with a syntax error allows no domain at all, so a mistake never allows more than you meant.

  ```toml
  [devcontainer]
  allowed_domains = ["api.anthropic.com", "claude.ai", "platform.claude.com", "pypi.org", "files.pythonhosted.org"]
  ```
- Anything a container can reach is a way to send data out: be careful with hosts anyone can publish on, like GitHub or cloud storage. And no network rule covers code that Claude wrote and you run elsewhere, like an Odoo started with `otk dev run`: review it first. Claude Code's own connection to Anthropic carries what it reads.
- Odoo's skills (the `skills/` folder of the Odoo repository: guidelines, review, security and git conventions) are linked into `.claude/skills` of every version directory by `otk mv setup`, so Claude Code finds them there, natively or in a dev container. It is a link to the repository, so they are the ones of the checked out branch, and nothing is copied. Only the newest versions have a `skills/` folder, so an older version links to the skills of the newest version that has them, until it has its own.
- Only windows opened in the container are isolated, not agents you start from a terminal on your machine.
- Visual Studio Code shares your Git config and credential helper with every dev container, which a project can't turn off. Add `"dev.containers.gitCredentialHelperConfigLocation": "none"` to your user settings to keep your GitHub login out. Add `"dev.containers.copyGitConfig": false` as well, unless you've checked that your `~/.gitconfig` holds no secrets, like a token in `url.*.insteadOf` or `http.extraHeader`, which the container could use to reach GitHub.
- Extensions you want in every dev container go in the `dev.containers.defaultExtensions` user setting. The `extensions` and `settings` of a `[devcontainer]` table in `multiverse.toml` are ignored.
- Your Claude Code skills, agents, commands, output styles and plugins are available in the container, read-only: it can use them but not change them. `--update-config` mounts the ones that exist in your Claude Code configuration folder (`~/.claude`, or `CLAUDE_CONFIG_DIR`). Your plugins are a read-only [seed](https://code.claude.com/docs/en/plugins/org.md#seed-containers-and-ci) the container's own plugins folder is kept apart from, and the plugins you enabled in your user settings are enabled in the container through a read-only managed settings file in the `.devcontainer` folder. That is all the container gets of your settings: not the rest of them, your hooks, login or conversations. Plugins, and the hooks or MCP servers they bring, run in the container. To mount fewer, list them in `claude_mounts` in the `[agent_container]` table of `multiverse.toml`, like `claude_mounts = ["skills"]`, or use `claude_mounts = []` for none.
- Claude Code is installed, but your login on your machine stays out. Log in once in the container: it's kept in the `otk-claude` volume, which all your dev containers share, so it survives rebuilds.

### Usage

```console
$ otk mv setup [OPTIONS]
```
e.g.
```console
$ otk mv setup -b 18.0 -b 19.0 -b master -r odoo -r enterprise -r upgrade -r upgrade-util
```

### Options

* `-b, --branches <list[str]>`: The Odoo versions to set up, like `19.0` or `saas-19.2`. Defaults to the ones already set up, or every supported version for a new multiverse.
* `-r, --repositories <list[str]>`: The repositories to set up, like `odoo`, or `odoo-ps/psbe-internal` for another GitHub owner. Defaults to the ones already set up, or `odoo`, `enterprise`, `design-themes`, `upgrade` and `upgrade-util` for a new multiverse, plus the ones in `multiverse.toml`. A repository the toolkit doesn't know, like the one above, is only set up again later if it has a `[repos.<name>]` table there.
* `-d, --multiverse-dir <path>`: The directory to set up the multiverse in. Defaults to this directory.
* `--update-config`: Overwrite the configuration files of every version, like the Visual Studio Code and dev container ones, to get the latest from the toolkit. The Python virtual environments are kept.
* `--reset-config`: Recreate the Python virtual environments as well as overwriting the configuration files of every version.
* `--vscode / --no-vscode`: Write the Visual Studio Code configuration in each version directory.  [default: `vscode`]
* `--devcontainer / --no-devcontainer`: Write a dev container configuration in each version directory, to open it in Visual Studio Code in a container that only sees your multiverse, for example to keep AI agents away from the rest of your machine. Versions that already have one keep it up to date, unless you pass `--no-devcontainer`.
* `--vscode-wrapper / --no-vscode-wrapper`: Set `otk-claude-wrapper` as the process wrapper of the Claude Code extension in your Visual Studio Code user settings, so the extension runs Claude in the agent container in your multiverse. Asks first by default. `--no-vscode-wrapper` leaves your settings alone.
* `--branch-suffix <str>`: The suffix of your own branches on the `dev` remote, like `abcd` for `master-fix-xyz-abcd`. It's remembered for later commands. Defaults to the remembered one, or else the part of your Git email before the `@`.
* `--full-history`: Download the file contents of the whole history of the versioned repositories, so `git blame` works offline, like in a dev container. It needs several gigabytes more disk space and time than the default partial clones. Repositories that are partial already are completed, which only downloads what they miss with Git 2.49 or newer, and everything again with older versions.
* `--help`: Show this message and exit.

## `otk mv reset`

**Reset the repositories inside an Odoo Multiverse version directory.**

Run this command anywhere inside one of the multiverse version directories (like `19.0`). Every versioned repository is checked out on the version's branch and reset to the latest state on `origin`, so you start with a clean slate.

Uncommitted changes are stashed with a label telling where they came from (like `otk: 19.0/odoo before reset to 19.0`), and the command to restore them is shown afterwards. Commits on the version's branch that only exist on your machine are listed first, and only discarded if you confirm. They're reported with the commit to recover them from. Leftover `__pycache__` folders of deleted or moved modules are removed as well.

### Usage

```console
$ otk mv reset [OPTIONS]
```

### Options

* `--all`: Reset all repositories in the version directory, including the linked ones (like `upgrade` or `odoofin`), which are reset to their default branch. Other versions use them too, so this affects them as well.
* `-y, --yes`: Don't ask before discarding commits that only exist on your machine.
* `--help`: Show this message and exit.


## `otk mv switch`

**Switch branches inside an Odoo Multiverse version directory.**

Run this command anywhere inside one of the multiverse version directories (like `19.0`). Every repository that has the given branch on one of its remotes (`origin` first) or locally is switched to it and fast-forwarded. The other repositories stay on their current branch, which is fast-forwarded to its upstream.

A common use-case is to switch to a specific task's branches. Branches the remotes don't fetch by default, like your colleagues' `dev` branches, are fetched on demand, and keep being fetched from then on.

Uncommitted changes are stashed with a label telling where they came from, so you can restore them later. Local commits are never discarded: if a branch has diverged from its remote, it is left as is and reported.

### Usage

```console
$ otk mv switch [OPTIONS] BRANCH
```
e.g.
```console
$ otk mv switch odoo-dev:master-fix-xyz
```

### Arguments

* `BRANCH`: Switch to this branch for all repositories having the branch on their remote. The branch can be prefixed with its GitHub owner, like `odoo-dev:master-fix-xyz`, to only look for it on the remotes of that owner.  **[required]**

### Options

* `--all`: Switch all repositories in the version directory, including the linked ones (like `upgrade` or `odoofin`). Other versions use them too, so this affects them as well.
* `--help`: Show this message and exit.


## `otk mv link`

**Link a shared or pinned repository into the current Odoo Multiverse version directory.**

Pinned repositories live in the version they run on. Link them into another version when you work on code that interacts with them, and unlink them again with [`otk mv unlink`](#otk-mv-unlink) when you're done. To always link a pinned repository into a version, add the version to its `also_in` setting in `multiverse.toml`.

### Usage

```console
$ otk mv link [OPTIONS] REPO
```
e.g.
```console
$ cd ~/code/odoo/18.0 && otk mv link odoofin
```


## `otk mv unlink`

**Unlink a shared or pinned repository from the current Odoo Multiverse version directory.**

Only the link is removed: the repository itself stays, and other versions keep using it.

### Usage

```console
$ otk mv unlink [OPTIONS] REPO
```


## `otk mv cleanup`

**Remove the branches the Odoo Multiverse repositories don't need, and reclaim their disk space.**

This removes:
- local branches that aren't checked out in any version, and whose commits all exist on GitHub,
- the copies of branches the remotes don't fetch anymore, like other people's `dev` branches.

Nothing that only exists on your machine is removed: branches with local commits are kept, and everything removed can be fetched again from GitHub. The command shows what it will remove and asks for confirmation. Afterwards, Git's garbage collection reclaims the disk space, which can take a few minutes for large repositories.

### Usage

```console
$ otk mv cleanup [OPTIONS]
```

### Options

* `-d, --multiverse-dir <path>`: The multiverse directory. Defaults to the one containing the current directory.
* `--branch-suffix <str>`: The suffix of your own branches on the `dev` remote, like `abcd` for `master-fix-xyz-abcd`. Defaults to the one given to `otk mv setup`, or else the part of your Git email before the `@`.
* `-y, --yes`: Don't ask for confirmation.
* `--help`: Show this message and exit.

## `otk code`

Open a version directory of your multiverse in Visual Studio Code, like `otk code 19.0`.

Run it anywhere inside your multiverse. Without a version, it opens the version directory you are in. If the version has a [dev container](#otk-mv-setup) (from `otk mv setup --devcontainer`), it opens in it. With a [profile](https://code.visualstudio.com/docs/configure/profiles), the window always has your extensions and settings for Odoo, so you don't have to associate every version directory with it in Visual Studio Code. Set it once in `multiverse.toml` to use it every time:

```toml
[code]
profile = "Odoo"
```

It needs the `code` command: run **Shell Command: Install 'code' command in PATH** in Visual Studio Code.

### Usage

```console
$ otk code [OPTIONS] [VERSION]
```

### Arguments

* `[VERSION]`: The version to open, like `19.0`. Defaults to the version directory you are in.

### Options

* `-p, --profile <str>`: The Visual Studio Code profile to open it with, like `Odoo`. Defaults to `profile` in the `[code]` table of `multiverse.toml`. A profile that doesn't exist yet is created empty.
* `--local`: Open it on your machine, even if it has a dev container.
* `--help`: Show this message and exit.

## License

Odoo Toolkit is licensed under the [MIT License](LICENSE).

It includes files of other projects, which keep their own licenses: the Unicode CLDR data in `odoo_toolkit/po/cldr-common-48.2` (see [its license](odoo_toolkit/po/cldr-common-48.2/LICENSE)), and the Runbot Dockerfiles in `odoo_toolkit/docker/runbot` and the Ruff configuration in `odoo_toolkit/multiverse_config/ruff-odoo.toml`, which come from Odoo and are under the [LGPL v3](LICENSES/LGPL-3.0.txt), which builds on the [GPL v3](LICENSES/GPL-3.0.txt).
