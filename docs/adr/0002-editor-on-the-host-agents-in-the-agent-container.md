# The editor runs on the user's machine, only the agents run in the agent container

Superseded by [ADR 0003](0003-agent-isolation-lives-outside-the-toolkit.md): agent isolation lives in
[claude-sandbox](https://github.com/dylankiss/claude-sandbox), outside the toolkit.

Visual Studio Code in the dev container was too slow, so the dev container is gone. The editor runs on the user's
machine, and an agent container per Odoo version runs only Claude Code, and Odoo when it is started with
`--restricted`. The isolation of ADR 0001 stays as it was: the agent container has the same mounts, read-only paths and
network as the dev container had, so where the editor runs changes nothing for the agents.

## Considered options

- **One container with only Claude, which runs Odoo in offline runner containers per version.** One Claude for the whole
  multiverse, but it needs a way to run commands in another container (SSH or a service on the user's machine), and
  Claude has to remember to use it for anything that imports Odoo. Every container already sees the whole multiverse
  and shares Claude's configuration, so it bought nothing.
- **Claude Code's own sandbox on the user's machine.** Rejected in ADR 0001, for the same reasons.
- **Odoo in the agent container by default.** One container per version instead of two while testing, but Odoo would
  lose the open internet by default. The user chose the internet: `otk dev run` keeps the Odoo container, and
  `--restricted` runs Odoo in the agent container.

## Consequences

- Claude Code isn't in the images. A short-lived installer container on the open network installs it into a volume
  that the agent containers mount read-only, with their self-updater off: allowing its download host would let anything
  in the container upload to any bucket there, and Claude could change its own binary.
- Code agents write is in the files the editor opens on the user's machine. The generated `.vscode` settings, which
  agents can't change, switch off what runs project code by itself, like test discovery. What the user starts still
  runs with their rights: review first, as ADR 0001 says.
- An agent container can't publish ports, since it has no route out, so the shared forwarder of PostgreSQL also
  publishes the Odoo and debugger ports of a restricted Odoo, on `127.0.0.1` only.
- The Claude Code extension starts Claude through a process wrapper, a setting VS Code only takes from the user's own
  settings, so one wrapper serves every window. It picks the agent container from the window's folder, and runs the
  extension's own Claude on the user's machine outside the multiverse, which the agent containers don't cover. The
  Claude in the agent container has the extension's version, since the extension relies on its flags.
- The extension keeps a spare Claude process per window, which looks the same as a conversation, so an open window
  keeps its agent container running. It stops a while after the window closes.
- GitHub Copilot in Visual Studio Code runs in the editor, so it can't be isolated this way. Its CLI could run in the
  agent container later, but needs GitHub's hosts, which let data out.
