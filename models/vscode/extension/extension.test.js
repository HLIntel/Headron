"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs");
const test = require("node:test");
const vm = require("node:vm");

test("provides workspace-scoped servers and refreshes when folders change", () => {
  let provider, changeFolders, refreshes = 0;
  const vscode = {
    EventEmitter: class { constructor() { this.event = () => {}; } fire() { refreshes++; } },
    McpStdioServerDefinition: class {
      constructor(label, command, args, env) { Object.assign(this, { label, command, args, env }); }
    },
    workspace: {
      workspaceFolders: [],
      onDidChangeWorkspaceFolders(callback) { changeFolders = callback; return {}; },
    },
    lm: { registerMcpServerDefinitionProvider(id, value) { assert.equal(id, "headron"); provider = value; return {}; } },
  };
  const module = { exports: {} };
  vm.runInNewContext(fs.readFileSync(require.resolve("./extension.js"), "utf8"), {
    module, require(name) { assert.equal(name, "vscode"); return vscode; },
  });
  const context = { subscriptions: [] };
  module.exports.activate(context);
  assert.equal(provider.provideMcpServerDefinitions().length, 0);
  vscode.workspace.workspaceFolders = [
    { name: "first", index: 0, uri: { scheme: "file", fsPath: "/work/first" } },
    { name: "second", index: 1, uri: { scheme: "file", fsPath: "/work/second" } },
    { name: "virtual", index: 2, uri: { scheme: "other", fsPath: "/virtual" } },
  ];
  changeFolders();
  assert.equal(refreshes, 1);
  const servers = provider.provideMcpServerDefinitions();
  assert.equal(servers.length, 2);
  for (let i = 0; i < 2; i++) {
    assert.equal(servers[i].command, "headron-mcp");
    assert.equal(servers[i].args.length, 0);
    assert.equal(servers[i].env.HEADRON_CLIENT_DIR, vscode.workspace.workspaceFolders[i].uri.fsPath);
    assert.equal(servers[i].cwd, vscode.workspace.workspaceFolders[i].uri);
  }
  assert.notEqual(servers[0].label, servers[1].label);
  assert.equal(context.subscriptions.length, 3);
});

test("warns and registers nothing when the editor has no MCP provider API", () => {
  for (const lm of [undefined, {}]) {
    const warnings = [];
    const vscode = { lm, window: { showWarningMessage(text) { warnings.push(text); } } };
    const module = { exports: {} };
    vm.runInNewContext(fs.readFileSync(require.resolve("./extension.js"), "utf8"), {
      module, require() { return vscode; },
    });
    const context = { subscriptions: [] };
    module.exports.activate(context);
    assert.equal(warnings.length, 1);
    assert.match(warnings[0], /headron-mcp/);
    assert.equal(context.subscriptions.length, 0);
  }
});
