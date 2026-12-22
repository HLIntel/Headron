# Install Headron as an MCP server

Headron is the verification standard for AI coding agents: a repository's atlas.yaml
declares which commands prove a change, and Headron reports PASS, FAIL, SKIP or
NOT RUN for the checks a change owes. A check that did not run is never a pass.

- Repository: https://github.com/HLIntel/Headron
- Package: headron on PyPI (Python; there is no npm package). It installs headron-software, which holds the code
- Registry: io.github.HLIntel/headron in the official MCP Registry
- Docs: https://headron.tech/docs.html · Full agent reference: https://headron.tech/llms-full.txt

## Local server (stdio, read-only)

On first use, the installed server can download the atlas for its release and cache it.
To use an existing atlas checkout, set the optional `HEADRON_ROOT` to its directory.

```json
{
  "mcpServers": {
    "headron": {
      "command": "uvx",
      "args": ["--from", "headron", "headron-mcp"]
    }
  }
}
```

Toolchain notes: Python ≥ 3.11, managed by uv — never a system Python change.
Homebrew is optional (language packs only); do not set
`HOMEBREW_NO_INSTALL_FROM_API=1`, which forces a multi-gigabyte tap clone, and
expect source builds (slow) on macOS releases that do not have bottles yet.

Call `tools/list` to see the available tools and their input schemas. Call `route_context`
with the path of an existing source file to confirm the server can resolve its
language pack. Use `list_file_gates` to plan verification. Its planned record carries exit
code 2 until checks run. Run the checks in the CLI to produce verification evidence.

## Clients

<a href="https://insiders.vscode.dev/redirect/mcp/install?name=headron&config=%7B%22command%22%3A%22uvx%22%2C%22args%22%3A%5B%22--from%22%2C%22headron%22%2C%22headron-mcp%22%5D%7D"><img src="https://img.shields.io/badge/VS_Code-Install-0098FF" alt="Install in VS Code"></a>
<a href="https://cursor.com/en/install-mcp?name=headron&config=eyJjb21tYW5kIjoidXZ4IiwiYXJncyI6WyItLWZyb20iLCJoZWFkcm9uIiwiaGVhZHJvbi1tY3AiXX0="><img src="https://img.shields.io/badge/Cursor-Install-000000" alt="Install in Cursor"></a>

```bash
# Claude Code
claude mcp add headron -- uvx --from headron headron-mcp
# Gemini CLI: the local server through uvx, and the hosted endpoint
gemini extensions install https://github.com/HLIntel/Headron
# Codex: the plugin, with its skills and both servers
codex plugin marketplace add HLIntel/Headron && codex plugin add headron@headron
```

Claude Code plugin, with the `headron` skill and advisory hooks besides the MCP tools:
`/plugin marketplace add HLIntel/Headron`, then `/plugin install headron@headron`.
Windsurf, Cline, Junie and Claude Desktop take the JSON above. Zed takes the same entry under
`"context_servers"`.

The read-only tools:

- **File:** `brief_file` · `route_context` · `list_file_gates` · `get_file_gate` · `plan_file_steps`
- **Changes:** `classify_changed_files` · `plan_changed_files` · `recommend_agent`
- **Search:** `search_code` · `search_failures` · `search_practices`
- **Sources:** `search_sources` · `fetch_source` · `read_source`
- **Evidence:** `list_receipts` · `get_health` · `headron`

## Hosted endpoint (no install)

Connect to https://headron.tech/mcp using Streamable HTTP. Use `tools/list` to
discover the current catalog. Public documentation and Headronist design guidance
are available there. Follow the endpoint's authorization instructions for protected
operations. In a workbench, keep design findings alongside the software verification
receipt so a reviewer can see which checks ran and what each result covers.

<a href="https://vscode.dev/redirect/mcp/install?name=headron-hosted&amp;config=%7B%22type%22%3A%22http%22%2C%22url%22%3A%22https%3A%2F%2Fheadron.tech%2Fmcp%22%7D"><img src="https://img.shields.io/badge/VS_Code-Install_hosted-0098FF" alt="Install the hosted endpoint in VS Code"></a>
<a href="https://cursor.com/en/install-mcp?name=headron-hosted&amp;config=eyJ1cmwiOiJodHRwczovL2hlYWRyb24udGVjaC9tY3AifQ%3D%3D"><img src="https://img.shields.io/badge/Cursor-Install_hosted-000000" alt="Install the hosted endpoint in Cursor"></a>
<a href="https://goose-docs.ai/extension/?url=https%3A%2F%2Fheadron.tech%2Fmcp&amp;type=streamable_http&amp;id=headron-hosted&amp;name=Headron&amp;description=Checks+a+change+owes%2C+from+headron.tech"><img src="https://img.shields.io/badge/Goose-Install_hosted-5A5A5A" alt="Install the hosted endpoint in Goose"></a>

```bash
# Claude Code
claude mcp add --transport http headron-hosted https://headron.tech/mcp
# OpenCode 2
opencode mcp add headron-hosted --url https://headron.tech/mcp
```

Each client names the same endpoint its own way. The key that holds the servers comes first:

| Client | File | Entry |
| :--- | :--- | :--- |
| Claude Code | `<your repo>/.mcp.json` | `mcpServers` → `{"type": "http", "url": "https://headron.tech/mcp"}` |
| Cursor | `<your repo>/.cursor/mcp.json` | `mcpServers` → `{"url": "https://headron.tech/mcp"}` |
| Junie | `<your repo>/.junie/mcp/mcp.json` | `mcpServers` → `{"url": "https://headron.tech/mcp"}` |
| VS Code | `<your repo>/.vscode/mcp.json` | `servers` → `{"type": "http", "url": "https://headron.tech/mcp"}` |
| Zed | its settings file | `"context_servers"` → `{"url": "https://headron.tech/mcp"}` |
| Devin Desktop, Windsurf | `~/.config/devin/mcp_config.json` | `mcpServers` → `{"url": "https://headron.tech/mcp", "transport": "http"}` |
| Antigravity | its MCP config | `mcpServers` → `{"serverUrl": "https://headron.tech/mcp"}` |
| Gemini CLI | `<your repo>/.gemini/settings.json` | `mcpServers` → `{"httpUrl": "https://headron.tech/mcp"}` |
| OpenCode 2 | `opencode.jsonc` | `mcp.servers` → `{"type": "remote", "url": "https://headron.tech/mcp"}` |

Claude Code reads an entry without `type` as a local command and skips it.

Continue takes a file of its own, `<your repo>/.continue/mcpServers/headron.yaml`:

```yaml
name: Headron
version: 0.0.1
schema: v1
mcpServers:
  - name: headron-hosted
    type: streamable-http
    url: https://headron.tech/mcp
```

Trae opens this address, pasted into a browser:

```text
trae://trae.ai-ide/mcp-import?type=http&name=headron-hosted&config=eyJ1cmwiOiJodHRwczovL2hlYWRyb24udGVjaC9tY3AifQ%3D%3D
```

## CLI only

<!-- BEGIN generated: install (python scripts/atlas.py index --write) -->
```bash
# install
uv tool install headron && headron doctor
# editable, to change Headron itself
git clone --depth 1 --branch v3.69.0 https://github.com/HLIntel/Headron ~/headron && uv tool install --editable ~/headron && headron doctor
```
<!-- END generated: install -->

Then `headron init` in a repository and `headron verify` before landing a change.
