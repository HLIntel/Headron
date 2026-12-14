# Install Headron as an MCP server

Headron is the verification standard for AI coding agents: a repository's atlas.yaml
declares which commands prove a change, and Headron reports PASS, FAIL, SKIP or
NOT RUN for the checks a change owes. A check that did not run is never a pass.

- Repository: https://github.com/HLIntel/Headron
- Package: headron-software on PyPI (Python; there is no npm package)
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
      "args": ["--from", "headron-software", "headron-mcp"]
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

<a href="https://insiders.vscode.dev/redirect/mcp/install?name=headron&config=%7B%22command%22%3A%22uvx%22%2C%22args%22%3A%5B%22headron-software%22%5D%7D"><img src="https://img.shields.io/badge/VS_Code-Install-0098FF" alt="Install in VS Code"></a>
<a href="https://cursor.com/en/install-mcp?name=headron&config=eyJjb21tYW5kIjoidXZ4IiwiYXJncyI6WyJoZWFkcm9uLXNvZnR3YXJlIl19"><img src="https://img.shields.io/badge/Cursor-Install-000000" alt="Install in Cursor"></a>

```bash
# Claude Code
claude mcp add headron -- uvx headron-software
# Gemini CLI (reads gemini-extension.json; needs the installed CLI below)
gemini extensions install https://github.com/HLIntel/Headron
```

Claude Code plugin, with the `headron` skill and advisory hooks besides the MCP tools:
`/plugin marketplace add HLIntel/Headron`, then `/plugin install headron@headron`.
Windsurf, Cline, Zed and Claude Desktop take the JSON above.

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

## CLI only

<!-- BEGIN generated: install (python scripts/atlas.py index --write) -->
```bash
# install
uv tool install headron-software && headron doctor
# editable, to change Headron itself
git clone --depth 1 --branch v3.67.0 https://github.com/HLIntel/Headron ~/headron && uv tool install --editable ~/headron && headron doctor
```
<!-- END generated: install -->

Then `headron init` in a repository and `headron verify` before landing a change.
