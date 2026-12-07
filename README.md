<!-- AGENTS: do not read this page breadth-first. Run `headron port <file>` (in a clone,
     `python scripts/atlas.py port <file>`), or parse .agent/bootstrap.json. -->
<!-- mcp-name: io.github.HLIntel/headron -->
<div align="center">
  <img src="https://raw.githubusercontent.com/HLIntel/Headron/main/docs/media/headron-banner.jpg"
       alt="Headron Software: beyond model intelligence. CLI, MCP, Mind API and Harness feed one verification layer (contracts, checks, proof) that ends in an evidence receipt."
       width="992">
  <h1>Headron Software</h1>
  <p>
    <a href="https://glama.ai/mcp/servers/HLIntel/Headron"><img src="https://glama.ai/mcp/servers/HLIntel/Headron/badges/score.svg" alt="Headron MCP server – quality and maintenance score on Glama"></a>
    <a href="https://pypi.org/project/headron-software/"><img src="https://img.shields.io/pypi/v/headron-software" alt="PyPI: headron-software"></a>
  </p>
  <p><strong>The trust layer for agentic software work.</strong></p>
  <p>Contracts, checks, proof and receipts for AI-assisted code changes.</p>
  <p>
    <a href="#quickstart">Quickstart</a> ·
    <a href="docs/INDEX.md">Docs</a> ·
    <a href="#agent-entry-points">Agents</a> ·
    <a href="docs/CONSUMING.md#any-mcp-client">MCP</a> ·
    <a href="docs/VERIFY.md">Receipts</a> ·
    <a href="docs/CONSUMING.md#hosted-mind-api--mcp">Mind API</a> ·
    <a href="https://headron.tech/harness.html">Harness</a> ·
    <a href="llms.txt">llms.txt</a>
  </p>
</div>

<!-- BEGIN generated: badges (python scripts/atlas.py index --write) -->

**Contract 3.65.0** · MIT · verdicts carry receipts: `headron verify --receipt <file>`

<!-- END generated: badges -->

## What Headron is, and is not

<!-- BEGIN generated: headline (python scripts/atlas.py index --write) -->

- **Is:** a rule contract and CLI mapping changed files to checks. Hooks are optional; `headron verify` runs done gates.
- **Is not:** a coding agent or model. An unrun check reports SKIP or NOT RUN, never a pass; hooks allow missing local tools (override: `--strict`), CI verifies all.
- **`headron init` writes:** AGENTS.md, CLAUDE.md, .mcp.json, .codex/config.toml, .cursor/mcp.json, .git/hooks/pre-commit. `--dry-run` previews; `--no-wiring` skips hooks/config; `headron enforce uninstall` restores hooks.
- **Mind API:** optional hosted verifier. CLI and local MCP work 100% offline and free with no key or account.

Agents: [llms.txt](llms.txt). Chats: [CHAT.md](CHAT.md). [Evidence](#recorded-results).

<!-- END generated: headline -->

## How it works

<!-- BEGIN generated: proof-flow (python scripts/atlas.py index --write) -->

<p align="center">
  <img src="docs/media/headron-proof-flow.svg" width="900"
       alt="CLI, MCP, Mind API and Harness reach one verification layer: contract, named check outcomes, weakening guard, then an evidence receipt a consumer re-verifies.">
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
git clone --depth 1 --branch v3.65.0 https://github.com/HLIntel/Headron ~/headron && uv tool install --editable ~/headron && headron doctor
```

<!-- END generated: install -->

```bash
cd path/to/your-repo && headron init   # wire agents, install hook, run once (--dry-run previews)
headron verify && headron proof <file> --verify   # verdicts, then owed gates and evidence
```

`headron verify --changed` checks modified files; `headron ci` runs CI locally; [CI & Actions](docs/CONSUMING.md).

## MCP server

Run Headron as a local stdio MCP server:

```json
{"mcpServers": {"headron": {"command": "headron", "args": ["mcp"]}}}
```

## Tools

Read-only MCP tools:

- `headron`: run read-only CLI `argv`
- `port`: pre-edit brief for a file
- `route`: resolve file to language pack and rules
- `gate`: look up gate command and state
- `steps`: ordered edit/check plan for a file
- `failures`: matching failure patterns (`for`/`match`)
- `successes`: proven practices for failures
- `proof`: plan owed gates for a file
- `mind_classify`: classify changed files by risk
- `mind_plan`: plan gates and isolation
- `mind_route`: select agent and model tier
- `mind_health`: cache and receipt telemetry
- `mind_receipts`: read stored receipts
- `mind_search`: search repository code index

## Agent entry points

- [`llms.txt`](llms.txt) · [`CHAT.md`](CHAT.md) · [`AGENTS.md`](AGENTS.md) · [`CLAUDE.md`](CLAUDE.md) · [adapters](models/README.md)
- [`.agent/bootstrap.json`](.agent/bootstrap.json) · [`.headron` language](docs/HEADRON-LANGUAGE.md) · [recorded results](#recorded-results) · [surfaces](#product-surfaces)

<!-- BEGIN generated: port-example (python scripts/atlas.py index --write) -->

```console
$ headron port scripts/doctor.py --line
◉ scripts/doctor.py │ ⠟backend │ python │ ⌂scripts │ ✓5 │ ⚠2 │ → headron gate scripts/doctor.py
$ headron port scripts --line
◎ scripts │ ⠟268 │ ⌂scripts │ → headron brainstorm
$ headron port . --line
○ . │ ⠟296 ⠿3 │ → headron check
```

<!-- END generated: port-example -->

More verbs: `find`, `task`, `mind`, `revise`, `landed`; skill: [`headron`](skills/headron/SKILL.md).

## Recorded results

See the [instrument limits](docs/CERTIFICATION.md#what-the-numbers-do-not-prove) for their scope.

<!-- BEGIN generated: measured-benefits (python scripts/atlas.py index --write) -->

<!-- prettier-ignore -->
| Instrument | Recorded result |
| :--- | :--- |
| Enforcement | 31/31 breaks refused across 20 toolchains; **936** declared planted cases |
| Verification outcomes | 22,571 checks: 10,933 PASS, 1,300 REUSED, 1,550 FAIL, 8,788 NOT RUN. Of 1,185 runs, 218 were clean, 680 failed, and 287 were incomplete. 287 stopped with an unrun check. 0 reported clean despite a failed or unrun check |
| Routing experiment | 89% fewer prompt tokens than whole-tree; 50% fewer than unassisted, across identified models |
| Task bench, 3 Claude models (contract 2.29.0) | with Headron 137/138; blind 78/138; every task answered by both arms |
| Free-model screen, 18 lanes answered (contract 3.63.0, 22 tasks) | on the 138 tasks both arms answered: with Headron 115/138; blind 58/138 |

Entry context: ~1,652 tokens. Each experiment uses its own contract and task set.
[Verification ledger totals](benchmarks/field-latest.json). [Routing data](benchmarks/ab-latest.json). [Task records](benchmarks/tasks-latest.json), [screen](benchmarks/screen-universal.json). [Per model, per record](docs/RESULTS.md).

<!-- END generated: measured-benefits -->

## Product surfaces

Open core ([boundary](docs/PRODUCT-STRATEGY.md)); hosted surfaces are optional:

- **Harness:** multi-agent workspace and verification approvals.
- **Mind API:** optional hosted planning; **Trust · Pro · Team:** [plans](https://headron.tech/#plans).

## Project

[Wiki](docs/wiki/README.md) · [languages](languages/ATLAS.md) · [harness](docs/systems/AGENT-HARNESS.md) · [instruments](docs/INSTRUMENTS.md) · [security](SECURITY.md) · [OpenSSF](docs/OPENSSF.md) · [contributing](CONTRIBUTING.md)

Version tracks the **contract** ([versioning](docs/VERSIONING.md)).
Built by **HLIntel LLC**, public on purpose ([about](ABOUT.md)). [MIT License](LICENSE).

Updated: contract v3.65.0
