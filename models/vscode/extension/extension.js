"use strict";

const vscode = require("vscode");

function activate(context) {
  // Open VSX serves VS Code forks, and a fork may lack this API: say so instead of failing activation.
  if (typeof vscode.lm?.registerMcpServerDefinitionProvider !== "function" || !vscode.McpStdioServerDefinition) {
    vscode.window.showWarningMessage(
      "Headron: this editor has no MCP provider API. Add the `headron-mcp` command in its own MCP settings.",
    );
    return;
  }
  const changed = new vscode.EventEmitter();
  const provider = {
    onDidChangeMcpServerDefinitions: changed.event,
    provideMcpServerDefinitions() {
      return (vscode.workspace.workspaceFolders || [])
        .filter((folder) => folder.uri.scheme === "file")
        .map((folder) => {
          const server = new vscode.McpStdioServerDefinition(
            `Headron: ${folder.name} (${folder.index + 1})`,
            "headron-mcp",
            [],
            { HEADRON_CLIENT_DIR: folder.uri.fsPath },
          );
          server.cwd = folder.uri;
          return server;
        });
    },
  };
  context.subscriptions.push(
    changed,
    vscode.workspace.onDidChangeWorkspaceFolders(() => changed.fire()),
    vscode.lm.registerMcpServerDefinitionProvider("headron", provider),
  );
}

module.exports = { activate };
