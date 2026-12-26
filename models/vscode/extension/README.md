# Headron for VS Code

Connect the local Headron MCP server to a trusted editor workspace. The extension registers a server for each local workspace folder, so relative paths resolve against the right project.

Install [Headron](https://github.com/HLIntel/Headron#quickstart) first and make sure `headron-mcp` is on the extension host's PATH. For remote development, install it in the remote environment. Enable the Headron server and its tools in the editor's MCP controls.

The server runs locally and does not require a Headron account. Virtual workspaces and untrusted workspaces are not supported. Compatibility depends on the editor's MCP extension API and an MCP-capable client; installing this extension alone does not add an AI model. An editor without that API shows one warning and registers nothing; add `headron-mcp` in its own MCP settings instead.

[Documentation](https://github.com/HLIntel/Headron) · [Issues](https://github.com/HLIntel/Headron/issues)
