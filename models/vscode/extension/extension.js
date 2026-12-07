"use strict";

const vscode = require("vscode");

function activate(context) {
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
