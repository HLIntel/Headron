# Agent contracts

A proof agent says in one small file what it is for and which capabilities it uses. `headron agent <file>`
checks that file against [tools/operations.json](../tools/operations.json), the registry every CLI verb and MCP
tool comes from. It does not run the agent: what the agent does is for its receipts to show.

```yaml
schema: headron.agent/1
name: test-integrity            # lowercase letters, digits and dashes
purpose: find the tests a change weakened
capabilities: [change.review, route.resolve]
read_only: false                # true only where the registry declares every capability read-only
```

`headron capabilities` lists the names. The verdict fails closed, and the exit code is 0, 1 or 2, as verify's:

| verdict | when |
|---|---|
| FAIL | a wrong schema, an unknown or repeated capability, an empty field, or a key the contract does not define |
| NOT RUN | a capability no operation serves, or `read_only: true` over one the registry does not declare read-only |
| PASS | every capability resolves, and every claim the contract makes is one the registry backs |

A capability is declared read-only only when every operation has a read-only MCP route and none declares a conflicting effect. A NOT RUN is a
claim the registry cannot back yet, never a pass. `--json` adds each capability's id, pathway, evidence schema
and operations, so a builder can show what the agent may call before it runs.
