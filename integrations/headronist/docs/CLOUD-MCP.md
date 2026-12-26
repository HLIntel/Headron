# Agent and MCP Integration

*Agent tooling · Tags: MCP, stdio, cloud adapter, JSON-RPC, integrations · [Documentation index](README.md)*

Headronist's design contracts are client-neutral. The same dispatcher is available through stdio and a stateless HTTP JSON-RPC adapter. The cloud adapter is a WSGI application, not a deployed service.

## Local MCP (stdio)

```sh
python -m headronist.mcp_stdio
```

Configure an MCP-capable agent to launch this command from the repository root. Tools available:
- `design_discover`: Search compact Headronist design routes and components.
- `design_inspect`: Inspect one design route and its required contract/source paths.
- `design_intake`: Route a structured design task without executing it.
- `design_recommend_assets`: Recommend local and curated visual assets for a given intent.
- `design_visual_prompt`: Build a structured prompt brief for image generation or visual design.
- `design_graph_guidance`: Recommend chart and data graphic encodings based on data shape and purpose.
- `design_composition_check`: Advisory HTML composition analysis against anti-patterns (card walls, badge clutter, run-on headings).

- `design_quality_check`: Check static HTML/CSS or a supplied foreground and background pair.
- `design_verify_receipt`: Check a Headronist design receipt’s internal consistency and evidence digests.

For a workbench with projects, agent runs and receipts, search for `multiview` with `design_discover`, then pass the route ID to `design_inspect`. Review the rendered interface separately for keyboard focus and narrow layouts. A design receipt records design checks. Use Headron’s verification tools for software change evidence.

Clients can use `tools/list` for the input schemas. Calls reject unknown fields and invalid types; `design_intake` uses the canonical bounded intake schema. The visual prompt tool also accepts bounded `text`, `references`, and `constraints` arrays. These fields are creative brief inputs, not instructions to fetch references or invoke an image provider.

## Build your own MCP server

The stdio adapter is a small working example: `headronist/mcp.py` holds the tools and dispatch, `headronist/mcp_stdio.py` holds the read loop, and `tests/test_mcp.py` holds the failure cases. Design Intake returns these check ids for the `mcp_server` task.

| Check id | Do this |
|---|---|
| `tool-descriptions` | Say what the tool returns and when to pick it over its neighbour. Describe every input field. The model sees only this text. |
| `bounded-input-schema` | Set `additionalProperties: false`, required fields, enums and length limits, then enforce the same schema at runtime. |
| `errors-answer-the-request` | Reply to every request that has an `id`, including malformed ones, with that `id`. Keep serving after a bad line. Cap the line size. |
| `protocol-only-stdout` | Write only JSON-RPC to stdout, one message per line. Send logs to stderr. |
| `read-only-annotations` | Set `readOnlyHint` and `destructiveHint` to match what the tool really does. They are hints; the server still enforces access. |

Smoke test a stdio server without a client:

```sh
printf '%s\n' '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{}}' 'not json' '{"jsonrpc":"2.0","id":2,"method":"tools/list"}' | python -m headronist.mcp_stdio
```

Expect three lines: the server info, a `-32700` parse error, and the tool list. A missing third line means one bad message stopped the server.

## Cloud deployment

`headronist.cloud:application` is a WSGI callable that can run under a compatible managed Python server. It requires `HEADRONIST_API_TOKEN` (at least 24 characters), accepts authenticated POST requests at `/mcp`, limits bodies to 64KiB, and serves `/health`. Deploy only behind HTTPS, gateway rate limits, monitoring and secret management. This module does not deploy itself.

The HTTP adapter currently implements **JSON-RPC over HTTP**, not a complete MCP Streamable HTTP transport. It does not implement all transport negotiation, session handling, Accept headers or streaming behavior. Do not advertise it as certified MCP HTTP compatibility until protocol conformance tests pass. MCP stdio is the initial transport target.

### Hosted backend (Cloudflare Python Worker)

`worker/` packages the same `headronist.mcp` dispatcher as a Cloudflare Python Worker named `headronist-mcp`. It has no public route and no workers.dev URL. Reach it only through a service binding from a gateway you control; that gateway handles transport, origin checks and body limits. It forwards only the JSON-RPC body, never client credentials.

```sh
python3 worker/build.py          # copies headronist/*.py and contracts/*.json into worker/dist (gitignored)
cd worker && npx wrangler deploy
```

`worker/dist` is derived, so never edit or commit it. `tests/test_worker_build.py` checks that the bundle dispatches design tools.

## Chat and cloud client integration

- ChatGPT and ChatGPT Work: potential integration through a supported remote MCP app/connector surface where available; account authorization, deployment, and compatibility validation are still required.
- Gemini and Google agent ecosystems: use a supported tool or MCP bridge where available; no claim of direct Gemini Work integration.
- Claude, IDEs and other agents: stdio where supported, or an authenticated gateway once remote MCP transport conformance is implemented.
- Generic API clients: can call authenticated HTTP JSON-RPC today once deployed, but this is not automatically a native chat plugin.

Never upload full chat transcripts, proprietary design assets or secrets as task intake. Send concise scoped requests and source references. Tool output describes routing and metadata, not rendered artifacts or verified design quality.

## Integration readiness checks

1. MCP Streamable HTTP transport conformance, including header validation and protocol negotiation.
2. OAuth or trusted gateway auth where required by the consuming platform.
3. Per-tenant limits, request tracing, cache policy and privacy controls.
4. Integration tests against actual remote clients.
5. Artifact rendering and visual verification as separate capabilities.

Reference: https://modelcontextprotocol.io/specification
