# Agent isolation lives outside the toolkit

Supersedes [ADR 0001](0001-dev-containers-have-no-route-out.md) and
[ADR 0002](0002-editor-on-the-host-agents-in-the-agent-container.md).

The dev container, and the agent container meant to replace it, only isolated agents inside the multiverse, but Claude
Code also runs in every other folder the user opens. A separate project,
[claude-sandbox](https://github.com/dylankiss/claude-sandbox), now wraps every Claude Code session in Visual Studio Code
with Anthropic's sandbox runtime, whatever folder it runs in. So the toolkit drops its own isolation: the dev container,
the egress proxy and its allowed domains, and the agent container that was never released. `otk dev run` keeps its Odoo
containers, which are there to run Odoo, not to isolate anyone.

## Considered options

- **Keep the agent container for the multiverse, next to claude-sandbox.** Agents in the multiverse would be isolated
  twice, with two sets of rules to keep in sync, and the toolkit would keep maintaining a Claude Code installer,
  process wrapper, proxy and forwarder that claude-sandbox makes unnecessary.
- **Let the toolkit set up claude-sandbox for the multiverse** (its ports, a broker that starts `otk dev run` for a
  sandboxed Claude). It ties each tool to the other's releases. claude-sandbox gets what it needs from its own
  configuration instead.

## Consequences

- The toolkit knows nothing about claude-sandbox: `otk dev run` and the other commands behave the same whether the user
  or Claude starts them. What a sandboxed Claude may run, reach or read is configured in claude-sandbox.
- Without the network with no route out, PostgreSQL no longer needs its forwarder: the shared PostgreSQL is published
  on the user's machine directly, as before 5.1.0.
- `otk mv setup --update-config` still removes the `.devcontainer` folders that earlier versions generated, so existing
  multiverses don't keep a configuration nothing uses.
- Agents isolated by claude-sandbox still write code that the user later runs with their own rights, in an Odoo
  container with full internet access. Review what they wrote before running it.
