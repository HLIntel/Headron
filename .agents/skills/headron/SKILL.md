---
name: headron
description: Route, gate, verify and search the Headron engineering atlas. Use before editing any file in a Headron checkout, to find which gate proves a change, or to look up a Headron rule, ledger entry or command.
---

# Headron — Engineering Atlas skill

Route first. Load what the route names. If it misses, search the tree by keyword.

## Entry

```bash
python scripts/atlas.py port <file|dir|.> --frame agent --json
```

Returns: route, tier, gates, lessons, next steps. Every other command follows from the port.

```bash
python scripts/atlas.py find <query> [--snippet] [--exact]  # instant autonomous search
python scripts/atlas.py sweep [target] [--line]             # fast semantic sweep of tiers & shards
python scripts/atlas.py gate <path> <gate>                  # cheapest single-gate answer
python scripts/atlas.py plan <path> --task <t> --change <class> --json
python scripts/atlas.py check                               # contract validity; exit code is verdict
python scripts/verify.py                                    # full done-set; exit code is verdict
python scripts/atlas.py doctor --json                       # environment health
python scripts/atlas.py failures                            # mistake ledger
python scripts/branchstate.py --land                        # land a branch (never bare-push)
```

Hooks: shell `headron shell --json "<cmd>"` · edit `headron port <file> --line` · done `headron verify`

## When you only have MCP tools (no shell)

The read-only MCP server answers the same questions as the CLI above. Pair the intent with the tool;
the full tool list and install block live in `llms-install.md`, not here.

| Intent | MCP tool | CLI equivalent |
|---|---|---|
| What does this file need? | `brief_file` (target) | `atlas.py port` |
| Which pack owns this path? | `route_context` (path) | `atlas.py route` |
| What is the one command for gate X? | `get_file_gate` (path, gate) | `atlas.py gate` |
| Ordered plan for this runtime | `plan_file_steps` (path, runtime) | `atlas.py steps` |
| Known mistakes on this task | `search_failures` (for) | `atlas.py failures` |
| Moves that replaced them | `search_practices` (for) | `atlas.py successes` |
| Scope, gates and measured verdicts | `list_file_gates` (path, task, change) | `atlas.py proof` |
| Anything else, by argv | `headron` (argv) | `headron <argv>` |
| Questions about a changed-file set | `classify_changed_files` / `plan_changed_files` / `recommend_agent` | `headron mind` |
| Health, receipts, code search | `get_health` / `list_receipts` / `search_code` | `headron mind` |

The MCP route is **read-only by construction**: it refuses `--write`, `--run`, `--fix` and `proof
--verify`, and offers no instruments. Editing, verification and landing stay on the CLI. An MCP
answer is a plan, never a passing run — run the gate and read its exit code before saying done.

## Rules that fail the build

1. No count typed into prose — generate it or name the instrument that prints it.
2. No calendar date — stamp with contract version.
3. No tool name in prose — tools live in `languages/<route>/tools.yaml`; documents name gates.
4. Refuse rather than invent — `none` is a real answer.
5. Every limit names what would close it — all instruments carry `proves`, `does_not_prove`, `closed_by`.
6. Never raise a cap to fit your code — `code_shape` and `context_policy` limits only fall.
7. A change ends when the artifact parses — every tracked source and JSON file must parse.
8. A control with no enforcer is refused.

## Change classes

`source_change` · `api_change` · `dependency_change` · `security_sensitive` ·
`concurrency_change` · `performance_change` · `retrieval_change`

Pick the class, satisfy its gates, verify on the exit code — never on a line of output.

## Done-set gates

`contract` · `planted_suite` · `agent_controls` · `code_shape` · `examples` · `context_cost` ·
`markdown` · `cli_smoke` · `cidrift` · `index_check` · `invariants` · `lint` · `format` ·
`typecheck` · `own_enforcement` · `secret_scan` · `workflow_lint` · `workflow_audit`

## Where to put what

- Repeated fact: `atlas.yaml` plus a generated block.
- Language tool: its pack's `tools.yaml`.
- New rule: its own `*_errors()` and seeded defect.
- Example: `examples/`, and it must run.

## Intents

Asked to *use / install / open / run / pull / report*? → `llms.txt`, then *When asked to*.
Directed into a role? → `headron role`. Picking up interrupted work? → `headron resume`.
`--json` records are frozen in `tools/atlas-output.schema.json`: depend on those ids.
