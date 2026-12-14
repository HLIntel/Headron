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
    <a href="https://glama.ai/mcp/servers/HLIntel/Headron"><img src="https://glama.ai/mcp/servers/HLIntel/Headron/badges/score.svg" alt="Glama"></a>
  </p>
  <p><strong>Check code changes from people, scripts, or AI agents.</strong></p>
  <p>Headron picks checks for the files you changed and records what passed, failed, or never ran.</p>
  <p>
    <a href="#quickstart">Quickstart</a> ·
    <a href="docs/INDEX.md">Docs</a> ·
    <a href="#agent-entry-points">Agents</a> ·
    <a href="https://github.com/mcp/HLIntel/headron">MCP</a> ·
    <a href="docs/VERIFY.md">Receipts</a> ·
    <a href="docs/CONSUMING.md#hosted-mind-api--mcp">Mind API</a> ·
    <a href="https://headron.tech/">Website</a> ·
    <a href="https://codespaces.new/HLIntel/Headron">Codespaces</a>
  </p>
</div>

<!-- BEGIN generated: badges (python scripts/atlas.py index --write) -->

**Contract 3.66.1** · MIT · verdicts carry receipts: `headron verify --receipt <file>`

<!-- END generated: badges -->

## What Headron is, and is not

<!-- BEGIN generated: headline (python scripts/atlas.py index --write) -->

- Headron picks checks for the files you change. Run `headron verify` to see which passed, failed or could not run.
- A skipped check never counts as a pass. Use `--strict` to require local tools in hooks.
- Preview files and hooks with `headron init --dry-run`. Use `--no-wiring` to leave project settings alone.
- Run checks locally without an account. Hosted verification is optional at https://headron.tech.

Agents: [llms.txt](llms.txt). Chats: [CHAT.md](CHAT.md). [Evidence](#recorded-results).

<!-- END generated: headline -->

## How it works

<!-- BEGIN generated: proof-flow (python scripts/atlas.py index --write) -->

<p align="center">
  <img src="docs/media/headron-proof-flow.svg" width="900"
       alt="CLI, MCP, Mind API and Workspace reach one verification layer: contract, named check outcomes, weakening guard, then an evidence receipt a consumer re-verifies.">
</p>

<!-- END generated: proof-flow -->

1. Run `headron port <file>` to see which checks apply.
2. Run `headron verify --receipt verify.json` to save the results. Look for skipped or missing checks before relying on a pass.
3. Review [changes to the checks](scripts/weakening.py) and share a [`.ron` bundle](docs/HEADRON-LANGUAGE.md#what-a-finished-program-carries-the-ron-bundle) (`headron mind --micro ron.verify`). [Task map](docs/INDEX.md#task-to-evidence).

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
uvx --from headron-software headron port .
cd path/to/your-repo && headron init   # wire agents, install hook, run once (--dry-run previews)
headron verify && headron proof <file> --verify   # verdicts, then owed gates and evidence
```

`headron verify --changed` checks modified files; `headron ci` runs the CI gate; [CI & Actions](docs/CONSUMING.md).

[Browse releases](https://github.com/HLIntel/Headron/releases) · [Read the receipt format](tools/receipt.schema.json) · [Report a security issue](SECURITY.md)

## MCP server

```json
{"mcpServers": {"headron": {"command": "headron-mcp", "args": []}}}
```

Hosted: `https://headron.tech/mcp`.

17 read-only tools:

- **File:** `brief_file` · `route_context` · `list_file_gates` · `get_file_gate` · `plan_file_steps`
- **Changes:** `classify_changed_files` · `plan_changed_files` · `recommend_agent`
- **Search:** `search_code` · `search_failures` · `search_practices`
- **Sources:** `search_sources` · `fetch_source` · `read_source`
- **Evidence:** `list_receipts` · `get_health` · `headron`

## Agent entry points

- [`AGENTS.md`](AGENTS.md) · [`CLAUDE.md`](CLAUDE.md) · [adapters](models/README.md)
- [`.agent/bootstrap.json`](.agent/bootstrap.json) · [`.headron` language](docs/HEADRON-LANGUAGE.md)

<!-- BEGIN generated: port-example (python scripts/atlas.py index --write) -->

```console
$ headron port scripts/doctor.py --line
◉ scripts/doctor.py │ ⠟backend │ python │ ⌂scripts │ ✓5 │ ⚠2 │ → headron gate scripts/doctor.py
$ headron port scripts --line
◎ scripts │ ⠟275 │ ⌂scripts │ → headron brainstorm
$ headron port . --line
○ . │ ⠟303 ⠿3 │ → headron check
```

<!-- END generated: port-example -->

More verbs: `find`, `task`, `mind`, `revise`, `landed`; skill: [`headron`](skills/headron/SKILL.md).

## Recorded results

See the [instrument limits](docs/CERTIFICATION.md#what-the-numbers-do-not-prove) for their scope.

<!-- BEGIN generated: measured-benefits (python scripts/atlas.py index --write) -->

<!-- prettier-ignore -->
| Instrument | Recorded result |
| :--- | :--- |
| Enforcement | 31/31 breaks refused across 20 toolchains; **968** declared planted cases |
| Verification outcomes | 34,602 checks: 21,121 PASS, 1,464 REUSED, 1,933 FAIL, 10,084 NOT RUN. Of 1,691 runs, 413 were clean, 965 failed, and 313 were incomplete. 313 stopped with an unrun check. 0 reported clean despite a failed or unrun check |
| Routing experiment | 89% fewer prompt tokens than whole-tree; 50% fewer than unassisted, across identified models |
| Task bench, 3 Claude models (contract 2.29.0) | with Headron 137/138; blind 78/138; every task answered by both arms |
| Free-model screen, 18 lanes answered (contract 3.63.0, 22 tasks) | on the 138 tasks both arms answered: with Headron 115/138; blind 58/138 |

Entry context: ~1,635 tokens. Each experiment uses its own contract and task set.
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
