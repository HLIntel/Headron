# Headron Index

<!-- BEGIN generated: glance (python scripts/atlas.py index --write) -->
**40** languages · **60** extensions · **64** gates · **20** runtimes · **139** failure shapes · **55** success moves · **54** invariants · **96** instruments · **396** agreement edges · **2** dependency
<!-- END generated: glance -->

## Use it

| Goal | Start here |
|---|---|
| Get started | [Install, initialize and verify](../README.md#quickstart) |
| Connect an agent | [Claude, Codex and other runtimes](../README.md#agent-entry-points) · [MCP](../README.md#mcp-server) |
| Enforce in CI | [Repository gates and Actions](CONSUMING.md) |
| Verify evidence | [Receipts and signatures](VERIFY.md) · [Independent implementations](SPEC.md) |
| Explore architecture | [Task to evidence](#task-to-evidence) · [Language packs](../languages/ATLAS.md) |
| Research and benchmarks | [Results](RESULTS.md) · [Scope and limitations](CERTIFICATION.md) |

## Task to evidence

Follow a [task](HEADRON-LANGUAGE.md) through the [contract](../atlas.yaml),
[verification](VERIFY.md), [instrument boundaries](INSTRUMENTS.md), and
[evidence bundle](HEADRON-LANGUAGE.md#what-a-finished-program-carries-the-ron-bundle).
Implementation: [task](../scripts/taskimage.py), [verification](../scripts/verify.py),
[invariants](../scripts/atlasinv.py), [receipt](../scripts/receipt.py).

## Find a guide

| Need | Start |
|---|---|
| install, then wire a repository | [README quickstart](../README.md#quickstart) |
| using this atlas from another repository | [CONSUMING.md](CONSUMING.md) |
| verification: gates, verdicts, receipts | [VERIFY.md](VERIFY.md) · [task to proof](../README.md#how-it-works) |
| checking a receipt in another implementation | [SPEC.md](SPEC.md) · [conformance vectors](../scripts/receiptvectors.py) |
| what each instrument proves | [instruments table](INSTRUMENTS.md) · [certification, per check](CERTIFICATION.md) |
| how the code fits | [module map](MODULES.md) · [pointers](POINTERS.md) · [computation](COMPUTATION.md) |
| reported measurements | [recorded results](../README.md#recorded-results), [polyglot benchmark](BENCHMARK-POLYGLOT.md) |
| the `.headron` task surface | [HEADRON-LANGUAGE.md](HEADRON-LANGUAGE.md) |
| security policy and platform controls | [SECURITY.md](../SECURITY.md) · [github-controls.json](../config/github-controls.json) |
| package architecture and boundaries | [PRODUCT-STRATEGY.md](PRODUCT-STRATEGY.md) |
| version contract | [VERSIONING.md](VERSIONING.md) |

## Agents and integrations

| Need | Start |
|---|---|
| machine-readable entry point | [llms.txt](../llms.txt) · [CLAUDE.md](../CLAUDE.md) · [AGENTS.md](../AGENTS.md) — one body, three conventions, all generated |
| model control/routing | [MODEL.md](../MODEL.md) |
| execution vs verification boundary | [EPU-VPU.md](EPU-VPU.md) |
| agent engineering | [models/agents](../models/agents/README.md) |
| integrations | [integrations](../integrations/HEADRON.md) |
| MCP profiles and language matrix | [MCP-PROFILES.md](../integrations/MCP-PROFILES.md) · [MCP-LANGUAGE-MATRIX.md](../integrations/MCP-LANGUAGE-MATRIX.md) |
| tool orchestration | [TOOL-ORCHESTRATION.md](wiki/TOOL-ORCHESTRATION.md) |
| CLI/harness | [CLI-ENGINEERING.md](CLI-ENGINEERING.md) |

## Languages

| Need | Start |
|---|---|
| language selection | [languages/ATLAS.md](../languages/ATLAS.md) |
| local language tool availability | [pack probe](../scripts/packprobe.py) |
| language packs and their contract | [languages/README.md](../languages/README.md) · [operating cards](../languages/README.md#operating-cards) |
| tool manifest contract | [languages/PACK-TOOLS-SPEC.md](../languages/PACK-TOOLS-SPEC.md) · [tools.schema.json](../tools/tools.schema.json) |
| code-specific routing | [CODE-ROUTING.md](wiki/CODE-ROUTING.md) |
| language operations | [LANGUAGE-OPERATIONS.md](wiki/LANGUAGE-OPERATIONS.md) |
| JSON | [JSON.md](JSON.md) |

## How it is built

| Need | Start |
|---|---|
| systems | [systems](systems/README.md) |
| concepts paired with mechanisms | [ENGINEERING-CONCEPTS.md](ENGINEERING-CONCEPTS.md) |
| consistency | [CONSISTENCY.md](CONSISTENCY.md) |
| dependencies | [DEPENDENCIES.md](DEPENDENCIES.md) |
| encoding and compression | [ENCODING.md](ENCODING.md) |
| Git/worktrees | [GIT-WORKTREES.md](GIT-WORKTREES.md) |
| symlinks/paths | [SYMLINKS-PATHS.md](SYMLINKS-PATHS.md) |
| entry and landing | [ENTRY-PLAN.md](ENTRY-PLAN.md) |
| GitHub backend | [GITHUB-BACKEND.md](GITHUB-BACKEND.md) · [GITHUB-FINALIZATION.md](GITHUB-FINALIZATION.md) · [App implementation](../scripts/githubapp.py) · [offline tests](../scripts/githubapp_test.py); hosting is separate |
| OpenSSF Scorecard | [SCORECARD-IMPROVEMENT.md](SCORECARD-IMPROVEMENT.md) |
| product strategy | [PRODUCT-STRATEGY.md](PRODUCT-STRATEGY.md) |
| what a change costs, and the base-judged design that lowers it | [CHANGE-SHAPE.md](CHANGE-SHAPE.md) |
| retired pages | [DECISIONS.md](DECISIONS.md) · [PACKAGE-CATALOG.md](PACKAGE-CATALOG.md) · [SECURITY-HYGIENE.md](SECURITY-HYGIENE.md) |

## Assurance patterns

One page, nine sections: [PATTERNS.md](PATTERNS.md) — [small parts](PATTERNS.md#small-parts) · [no drift](PATTERNS.md#no-drift) · [controlled change](PATTERNS.md#controlled-change) · [no orphans](PATTERNS.md#no-orphans) · [safe boundaries](PATTERNS.md#safe-boundaries) · [local reasoning](PATTERNS.md#local-reasoning) · [small context](PATTERNS.md#small-context) · [build in order](PATTERNS.md#build-in-order) · [everything bounded](PATTERNS.md#everything-bounded)
