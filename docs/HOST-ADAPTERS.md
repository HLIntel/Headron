# Host adapters

How an agent host reaches Headron, and how those files are kept from drifting.

## Rule: adapt to a shape, not to a host

Most hosts read one of a few shared surfaces. A new adapter is code only when a host reads a
config shape nothing else does.

| Surface | What it carries | Where it lives here |
|---|---|---|
| CLI and git hook | every gate; needs no host support | `headron`, `headron init` |
| `AGENTS.md` | standing instructions | generated from `atlas.yaml` |
| Agent Skills (`SKILL.md`) | procedures loaded on demand | `skills/`, `.agents/skills/` |
| MCP, stdio or streamable HTTP | read-only tools | `mcp.json`, `https://headron.tech/mcp` |
| Plugin manifest | skills and MCP in one install | `plugin.json`, `.claude-plugin/`, `.cursor-plugin/`, `gemini-extension.json` |

## One declaration

`atlas.yaml` / `mcp_servers` names the servers once. `scripts/hostgen.py` holds one renderer per
shape, and `manifests` says which file takes which. `python scripts/atlas.py index --write` writes
them; `check` fails on a hand edit.

Generated today: `mcp.json`, `gemini-extension.json`.

To add a manifest of a known shape, add a row under `manifests`, the path to `generated_files`, and
a `merge=headron-generated` line in `.gitattributes`. A new shape adds one function in `hostgen.py`.

## Hosts

Read from search results at contract 3.69.0, not tested against the host. "Third party" means no vendor
page confirmed it, so check before shipping a file for that host.

| Host | Reaches Headron through | Config the host reads | Source |
|---|---|---|---|
| Claude Code | plugin, .mcp.json, `CLAUDE.md` | shipped; `headron init` writes it | this repository |
| Codex, ChatGPT desktop coding | `AGENTS.md`, plugin, .codex/config.toml | shipped; `headron init` writes it | this repository |
| Cursor | plugin, .cursor/mcp.json | shipped; `headron init` writes it | this repository |
| Gemini CLI | extension | `gemini-extension.json` | this repository |
| GitHub Copilot CLI | Agent Plugins format | `plugin.json`, `mcp.json`, `skills/` at the plugin root | [plugin reference](https://docs.github.com/en/copilot/reference/copilot-cli-reference/cli-plugin-reference) |
| VS Code | MCP | .vscode/mcp.json, key `servers` | `.vscode/mcp.json.example` |
| Antigravity | `AGENTS.md`, skills, MCP | .agents/mcp_config.json; global ~/.gemini/config/mcp_config.json | [MCP docs](https://antigravity.google/docs/mcp/) |
| OpenCode | `AGENTS.md`, `.agents/skills/`, MCP | opencode.json, key `mcp` (nesting differs by major version) | third party |
| Kilo | instructions, CLI | `.kilo/config.json` | this repository |
| Hermes | CLI, MCP, Agent Plugins | ~/.hermes/config.yaml, key `mcp_servers` | [MCP guide](https://hermesagent.com/docs/user-guide/features/mcp) |
| Grok Build | `AGENTS.md`, skills, MCP, plugins | .grok/config.toml; reported to read .mcp.json and .cursor/mcp.json | [plugin reference](https://docs.grok.com/build/agents-window/reference/plugins), third party |
| Muse Code | `AGENTS.md`, `.agents/skills/`, MCP | MCP location reported as ~/.config/muse/settings.json | [extending](https://dev.meta.ai/docs/muse-code/extending), third party |
| Azure AI Foundry agents | remote MCP only | the hosted URL, set on the agent | [MCP tool](https://learn.microsoft.com/en-us/azure/foundry/agents/how-to/tools/model-context-protocol) |
| ChatGPT apps | remote MCP | the hosted URL, added in the app | not checked here |
| Ghostty and other terminals | nothing to adapt | the CLI runs as is | - |

Likely no new file for Copilot CLI, Grok Build or Hermes: each is reported to read a surface this
repository already ships. That is the first thing to test per host.

## Open items

1. Install and run each host once; replace "third party" with a tested version and date.
2. The local server command is written four ways: `uvx headron-software` (manifests),
   `uvx --from headron-software headron-mcp` (Cursor entry), `headron-mcp` (installed CLI entries),
   and `python3 scripts/headron_mcp.py` (plugin checkout). Each has a reason; move them under
   `mcp_servers` so `headron init` renders from the same declaration.
3. `server.json` repeats the hosted URL and is not yet rendered from the declaration.
4. Personal Agent Protocol ("Poppy") is a draft where a web app publishes
   `/.well-known/poppy.json` and agents call its MCP tools after OAuth
   ([overview](https://workos.com/blog/what-is-poppy-personal-agent-protocol)). It would belong to
   the hosted service, not to this package. Watch it; do not build on a draft.
