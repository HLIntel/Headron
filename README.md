<!-- AGENTS: do not read this page breadth-first. Run `headron port <file>` (in a clone,
     `python scripts/atlas.py port <file>`), or parse .agent/bootstrap.json. -->
<!-- mcp-name: io.github.HLIntel/headron -->
<div align="center">
  <img src="https://raw.githubusercontent.com/HLIntel/Headron/main/docs/media/headron-banner.jpg"
       alt="Headron: CLI, MCP, Mind API and Harness feed one verification layer ending in a receipt."
       width="992">
  <h1>Headron Software</h1>
  <p>
    <a href="https://github.com/HLIntel/Headron/actions"><img src="https://github.com/HLIntel/Headron/actions/workflows/headron-gate.yml/badge.svg?event=pull_request" alt="Gate Check"></a>
    <a href="https://headron.tech/coding-agent-quality-gates.html"><img src="https://headron.tech/assets/gated-by-headron.svg" alt="Gated by Headron"></a>
    <a href="https://pypi.org/project/headron-software/"><img src="https://img.shields.io/pypi/v/headron-software" alt="PyPI"></a>
    <a href="https://registry.modelcontextprotocol.io/v0/servers?search=io.github.HLIntel/headron"><img src="https://img.shields.io/badge/MCP_Registry-listed-blue" alt="Official MCP Registry"></a>
    <a href="docs/OPENSSF.md"><img src="https://img.shields.io/badge/OpenSSF-Scorecard-blue" alt="OpenSSF Scorecard"></a>
  </p>
  <p><strong>The verification standard for AI coding agents.</strong></p>
  <p>Each changed file owes checks; an unrun check never passes.</p>
  <p>
    <a href="#quickstart">Quickstart</a> ·
    <a href="docs/INDEX.md">Docs</a> ·
    <a href="#agent-entry-points">Agents</a> ·
    <a href="docs/CONSUMING.md#any-mcp-client">MCP</a> ·
    <a href="docs/VERIFY.md">Receipts</a> ·
    <a href="docs/CONSUMING.md#hosted-mind-api--mcp">Mind API</a> ·
    <a href="https://headron.tech/harness.html">Workspace</a>
  </p>
</div>

<!-- BEGIN generated: badges (python scripts/atlas.py index --write) -->

**Contract 3.66.1** · MIT · verdicts carry receipts: `headron verify --receipt <file>`

<!-- END generated: badges -->

## What Headron is, and is not

<!-- BEGIN generated: headline (python scripts/atlas.py index --write) -->

- **Is:** a rule contract and CLI mapping changed files to checks. Hooks are optional; `headron verify` runs done gates.
- **Is not:** a coding agent or model. An unrun check reports SKIP or NOT RUN, never a pass; hooks allow missing local tools (override: `--strict`), CI verifies all.
- **`headron init` writes:** AGENTS.md, CLAUDE.md, .mcp.json, .codex/config.toml, .cursor/mcp.json, .git/hooks/pre-commit. `--dry-run` previews; `--no-wiring` skips hooks/config; `headron enforce uninstall` restores hooks.
- **Mind API:** optional hosted verifier at https://headron.tech. CLI and local MCP: offline, free, keyless.

Agents: [llms.txt](llms.txt). Chats: [CHAT.md](CHAT.md). [Evidence](#recorded-results).

<!-- END generated: headline -->

## How it works

<!-- BEGIN generated: proof-flow (python scripts/atlas.py index --write) -->

<p align="center">
  <img src="docs/media/headron-proof-flow.svg" width="900"
       alt="CLI, MCP, Mind API and Workspace reach one verification layer: contract, named check outcomes, weakening guard, then an evidence receipt a consumer re-verifies.">
</p>

<!-- END generated: proof-flow -->

1. **Declare obligations:** `headron port <file>` names what a file owes before editing.
2. **Run checks:** `headron verify` reports `PASS`, `FAIL`, `SKIP`, `NOT RUN` or `REUSED`; unrun never counts as pass.
3. **Record results:** `--receipt verify.json` binds checks by digest; [`weakening.py`](scripts/weakening.py) checks diffs against base.
4. **Carry proof forward:** seal a [`.ron` bundle](docs/HEADRON-LANGUAGE.md#what-a-finished-program-carries-the-ron-bundle) (`headron mind --micro ron.verify`). [Task map](docs/INDEX.md#task-to-evidence).

<!-- BEGIN generated: gate-example (python scripts/atlas.py index --write) -->

```console
$ headron gate scripts/doctor.py
1. formatter: ruff format --check scripts/doctor.py
2. compiler_or_typechecker: python3 -c 'import ast,sys; [ast.parse(open(f, encoding="utf-8").read(), f) for f in sys.argv[1:]]' scripts/doctor.py
3. unit_tests: pytest
```

<!-- END generated: gate-example -->

## Quickstart

<!-- BEGIN generated: install (python scripts/atlas.py index --write) -->

```bash
# install
uv tool install headron-software && headron doctor
# editable, to change Headron itself
git clone --depth 1 --branch v3.66.1 https://github.com/HLIntel/Headron ~/headron && uv tool install --editable ~/headron && headron doctor
```

<!-- END generated: install -->

```bash
cd path/to/your-repo && headron init   # wire agents, install hook, run once (--dry-run previews)
headron verify && headron proof <file> --verify   # verdicts, then owed gates and evidence
```

`headron verify --changed` checks modified files; `headron ci` runs the CI gate; [CI & Actions](docs/CONSUMING.md).

## MCP server

```json
{"mcpServers": {"headron": {"command": "headron", "args": ["mcp"]}}}
```

17 read-only tools:

- **File:** `brief_file` · `route_context` · `list_file_gates` · `get_file_gate` · `plan_file_steps`
- **Changes:** `classify_changed_files` · `plan_changed_files` · `recommend_agent`
- **Search:** `search_code` · `search_failures` · `search_practices`
- **Sources:** `search_sources` · `fetch_source` · `read_source`
- **Evidence:** `list_receipts` · `get_health` · `headron`

## Agent entry points

- [`llms.txt`](llms.txt) · [`CHAT.md`](CHAT.md) · [`AGENTS.md`](AGENTS.md) · [`CLAUDE.md`](CLAUDE.md) · [adapters](models/README.md)
- [`.agent/bootstrap.json`](.agent/bootstrap.json) · [`.headron` language](docs/HEADRON-LANGUAGE.md)

<!-- BEGIN generated: port-example (python scripts/atlas.py index --write) -->

```console
$ headron port scripts/doctor.py --line
◉ scripts/doctor.py │ ⠟backend │ python │ ⌂scripts │ ✓5 │ ⚠2 │ → headron gate scripts/doctor.py
$ headron port scripts --line
◎ scripts │ ⠟271 │ ⌂scripts │ → headron brainstorm
$ headron port . --line
○ . │ ⠟299 ⠿3 │ → headron check
```

<!-- END generated: port-example -->

More verbs: `find`, `task`, `mind`, `revise`, `landed`; skill: [`headron`](skills/headron/SKILL.md).

## Recorded results

See the [instrument limits](docs/CERTIFICATION.md#what-the-numbers-do-not-prove) for their scope.

<!-- BEGIN generated: measured-benefits (python scripts/atlas.py index --write) -->

<!-- prettier-ignore -->
| Instrument | Recorded result |
| :--- | :--- |
| Enforcement | 31/31 breaks refused across 20 toolchains; **963** declared planted cases |
| Verification outcomes | 23,267 checks: 11,385 PASS, 1,321 REUSED, 1,608 FAIL, 8,953 NOT RUN. Of 1,217 runs, 220 were clean, 708 failed, and 289 were incomplete. 289 stopped with an unrun check. 0 reported clean despite a failed or unrun check |
| Routing experiment | 89% fewer prompt tokens than whole-tree; 50% fewer than unassisted, across identified models |
| Task bench, 3 Claude models (contract 2.29.0) | with Headron 137/138; blind 78/138; every task answered by both arms |
| Free-model screen, 18 lanes answered (contract 3.63.0, 22 tasks) | on the 138 tasks both arms answered: with Headron 115/138; blind 58/138 |

Entry context: ~1,647 tokens. Each experiment uses its own contract and task set.
[Verification ledger totals](benchmarks/field-latest.json). [Routing data](benchmarks/ab-latest.json). [Task records](benchmarks/tasks-latest.json), [screen](benchmarks/screen-universal.json). [Per model, per record](docs/RESULTS.md).

<!-- END generated: measured-benefits -->

## Product surfaces

Open core ([boundary](docs/PRODUCT-STRATEGY.md)); hosted surfaces are optional:

- **Workspace:** chats, agents and approvals.
- **Mind API:** hosted planning; one key on paid [plans](https://headron.tech/#plans).

## Project

[Wiki](docs/wiki/README.md) · [languages](languages/ATLAS.md) · [harness](docs/systems/AGENT-HARNESS.md) · [instruments](docs/INSTRUMENTS.md) · [security](SECURITY.md) · [OpenSSF](docs/OPENSSF.md) · [Glama](https://glama.ai/mcp/servers/HLIntel/Headron) · [contributing](CONTRIBUTING.md)

Version tracks the **contract** ([versioning](docs/VERSIONING.md)).
Built by **HLIntel LLC**, public on purpose ([about](ABOUT.md)). [MIT License](LICENSE).

Updated: contract v3.66.1
