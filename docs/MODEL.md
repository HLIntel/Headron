# MODEL.md

**Control plane version: 3.70.0**

Canonical model-aware operating layer. Runtime roster:

<!-- BEGIN generated: runtimes (python scripts/atlas.py index --write) -->
Derived from `atlas.yaml/model_routes`, `runtime_roles` and `runtime_entry`.

| runtime | routed for | declared role | adapter |
|---|---|---|---|
| `chat` | `ideation` · `research` | — | [chat](../models/chat/README.md) |
| `claude` | `architecture` · `research` · `tool_orchestration` | — | [claude](../models/claude/README.md) |
| `cli` | — | `deterministic_local_harness` | — |
| `copilot` | `interactive_edit` | — | [copilot](../models/copilot/README.md) |
| `cursor` | `interactive_edit` | — | [cursor](../models/cursor/README.md) |
| `generic_llm` | `research` | — | [llm](../models/llm/README.md) |
| `github_actions` | `verification` | `authoritative_repository_verification` | — |
| `hermes` | `tool_orchestration` | — | [hermes](../models/hermes/README.md) |
| `kilo` | `deterministic_repo_edit` · `research` | — | [kilo](../models/kilo/README.md) |
| `native_toolchain` | `verification` | `authoritative_language_verification` | — |
| `openai_codex` | `architecture` · `deterministic_repo_edit` | — | [openai](../models/openai/README.md) |
| `opencode` | `deterministic_repo_edit` · `terminal_parallelism` | `terminal_agent_workspace` | [opencode](../models/opencode/README.md) |
| `vscode` | `interactive_edit` | `interactive_ide_agent_host` | [vscode](../models/vscode/README.md) |

Entry only: [aider](../models/aider/README.md) · [antigravity](../models/antigravity/README.md) · [cline](../models/cline/README.md) · [devin](../models/devin/README.md) · [gemini](../models/gemini/README.md) · [goose](../models/goose/README.md) · [headron-desktop](../models/headron-desktop/README.md) · [junie](../models/junie/README.md) · [muse](../models/muse/README.md) · [windsurf](../models/windsurf/README.md) · [zed](../models/zed/README.md).
<!-- END generated: runtimes -->

> **Agent/model directive:** Ask before reading: `headron gate <file> <gate>` for one command,
> `headron route <file>` for the pack, then load only what the answer names. Prefer the smallest
> capable model and tool surface; be creative inside hard constraints, not around them. Native
> compiler, runtime and test tools outrank model confidence. MCP servers are scoped capabilities,
> never repository truth. Never claim done without the verification gate.

## Operating order

`goal → route → language pack → tool manifest → boundary → task profile → model/runtime → native tools → focused MCP/connector → edit → narrow verify → full verify → record`

## Model/runtime routing

Each runtime's route and adapter are in the generated roster above; what each loads is generated in
[models/README.md](../models/README.md). Provider and model names stay out of this file so the repository stays portable.

## Context economy & memory hygiene

- **Source of Truth:** Active workspace files (`atlas.yaml`, `server.json`, `integrations/MCP-PROFILES.md`, `docs/MODEL.md`) and live git state (`git status`, `git log -n 5`).
- **Purge Stale History:** Ignore prior chat summaries, old contract versions, cached assumptions.
- **Cold-Start Verification:** Inspect actual file tree and current schema definitions before generating code/docs.
- **Output Format:** Caveman density. Imperative steps, exact paths, zero padding, mandatory verification criteria per step.
- Load one pack's docs and boundary docs only when crossing. Prefer symbols, tests, schemas and manifests over whole dumps; reuse tool output. Never compress away an invariant.

## Dynamic verification gates

Required gates per change class are declared in `atlas.yaml/verification_policy`;
`headron plan <file> --change <class>` answers for one change.

Verification tiers:

`fast → standard → deep → release`

Escalate by risk, not by habit. Native language tooling is authoritative; GitHub security tooling is independent evidence.

## Findings policy

<!-- BEGIN generated: severity (python scripts/atlas.py index --write) -->
Derived from `atlas.yaml/verification_policy`.

| class | effect on a merge |
|---|---|
| `blocker` | `merge_blocking` |
| `error` | `merge_blocking` |
| `warning` | `non_blocking_but_actionable` |
| `info` | `report_only` |
| `baseline` | `tracked_only_existing_findings` |

**Baseline rule:** `new_findings_must_not_be_absorbed_into_baseline`. A pack may declare `policy.warnings: blocking` in its own
manifest, which is the one thing that changes the answer for that route.
<!-- END generated: severity -->

The objective is **signal without fatigue**: fix new defects, track real debt, shrink the baseline.

## Multi-language design

Choose a language by the guarantee it adds. A polyglot boundary names its owner for schema/API/ABI/data format, lifecycle, timeout, error model, versioning and verification. Two languages owning one responsibility without a measured reason: simplify.

## MCP / connector discipline

Use MCP only for what the native toolchain cannot do; one focused call beats a chain. External results are evidence, not truth: verify locally or in CI. GitHub state comes from GitHub, language semantics from official references, databases from their native tools.

## Security / mutation

Nothing unbounded: memory, queue, cache, retry, recursion, payload, agent loop, tool calls. External input is schema-validated; high-impact writes need scope and rollback. `PREVENT → DETECT → ISOLATE → VERSION → RECOVER`.

## Definition of done

Done means: the acceptance test, the affected native checks and the task's required gates pass, plus boundary and security/dependency checks where relevant, and `atlas check` stays green. What could not be verified is stated exactly.

See `atlas.yaml`, `tools/README.md`, `docs/wiki/TOOL-ORCHESTRATION.md`, `docs/GITHUB-BACKEND.md`, and the relevant `languages/<route>/README.md` + `tools.yaml`.
