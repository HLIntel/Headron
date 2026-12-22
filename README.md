<!-- AGENTS: do not read this page breadth-first. Run `headron port <file>` (in a clone,
     `python scripts/atlas.py port <file>`), or parse .agent/bootstrap.json. -->
<!-- mcp-name: io.github.HLIntel/headron -->
<div align="center">
  <img src="https://raw.githubusercontent.com/HLIntel/Headron/main/docs/media/headron-banner.jpg"
       alt="Headron Core: one verification layer ending in a receipt."
       width="512">
  <h1>Headron</h1>
  <p><strong>Verification for agentic software.</strong><br>
  <a href="https://headron.tech">headron.tech</a></p>
  <p>
    <a href="https://github.com/HLIntel/Headron/actions"><img src="https://github.com/HLIntel/Headron/actions/workflows/headron-gate.yml/badge.svg?event=pull_request" alt="Gate Check"></a>
    <a href="https://pypi.org/project/headron/"><img src="https://img.shields.io/badge/dynamic/json?url=https://pypi.org/pypi/headron/json&query=info.version&prefix=v&label=PyPI" alt="PyPI"></a>
    <a href="https://pepy.tech/projects/headron-software"><img src="https://static.pepy.tech/personalized-badge/headron-software?period=total&left_color=BLACK" alt="PyPI Downloads"></a>
    <a href="https://registry.modelcontextprotocol.io/v0/servers?search=io.github.HLIntel/headron"><img src="https://img.shields.io/badge/MCP_Registry-listed-blue" alt="Official MCP Registry"></a>
  </p>
</div>

<!-- BEGIN generated: headline (python scripts/atlas.py index --write) -->

**38,256** recorded checks · **64** verification gates · **40** languages

[Quickstart](#quickstart) · [Documentation](docs/INDEX.md) · [MCP](#mcp-server) · [Evidence](#recorded-results)

<!-- END generated: headline -->

**An agent says "done". Headron shows what was checked.** It names the checks a changed file needs,
runs them and writes a receipt of what passed, failed or never ran. An unrun check is never clean.

## Quickstart

<!-- BEGIN generated: install (python scripts/atlas.py index --write) -->

```bash
# install
uv tool install headron-software && headron doctor
# editable, to change Headron itself
git clone --depth 1 --branch v3.69.0 https://github.com/HLIntel/Headron ~/headron && uv tool install --editable ~/headron && headron doctor
```

<!-- END generated: install -->

```bash
# In your repository
headron init --dry-run
headron init
headron verify --receipt verify.json
headron receipt verify verify.json --expect-verdict PASS
```

Preview before applying; `headron init --no-wiring` leaves agent settings alone.
[Check a trusted policy](docs/VERIFY.md) · [Enforce in CI](docs/CONSUMING.md)

## How it works

<!-- BEGIN generated: proof-flow (python scripts/atlas.py index --write) -->

<p align="center">
  <img src="docs/media/headron-proof-flow.png" width="900"
       alt="Contract, named check outcomes, weakening guard, then a receipt you re-verify.">
</p>

<!-- END generated: proof-flow -->

1. `headron port <file>` shows which checks apply.
2. Run `headron verify --receipt verify.json`. Look for skipped or missing checks first.
3. Review [changes to the checks](scripts/weakening.py) and share a [`.ron` bundle](docs/HEADRON-LANGUAGE.md#what-a-finished-program-carries-the-ron-bundle) (`headron mind --micro ron.verify`).

<!-- BEGIN generated: gate-example (python scripts/atlas.py index --write) -->

```console
$ headron gate scripts/doctor.py
1. formatter: ruff format --check scripts/doctor.py
2. compiler_or_typechecker: python3 -c 'import ast,sys; [ast.parse(open(f, encoding="utf-8").read(), f) for f in sys.argv[1:]]' scripts/doctor.py
3. unit_tests: pytest
```

<!-- END generated: gate-example -->

## MCP server

| | Local (stdio) | Hosted: `https://headron.tech/mcp` |
| :--- | :--- | :--- |
| For | your repository: 17 read-only tools | supplied inputs, no install |
| Access | free, MIT | Design, docs public; Mind on Trust and Pro, 3 free previews a day |

```bash
claude mcp add headron -- uvx --from headron headron-mcp
```

Any client: `{"mcpServers": {"headron": {"command": "uvx", "args": ["--from", "headron", "headron-mcp"]}}}`.

## Agent entry points

Claude Code, Codex, Gemini CLI, Cursor, VS Code, Windsurf, Cline, Zed, Junie and Claude Desktop:
[setup](llms-install.md#clients) · [host adapters](docs/HOST-ADAPTERS.md). Chat-only: [CHAT.md](CHAT.md).

[`AGENTS.md`](AGENTS.md) · [`CLAUDE.md`](CLAUDE.md) · [`.headron` language](docs/HEADRON-LANGUAGE.md) ·
All verbs: `headron commands`.

## Recorded results

Scope: [instrument limits](docs/CERTIFICATION.md#what-the-numbers-do-not-prove).

<!-- BEGIN generated: measured-benefits (python scripts/atlas.py index --write) -->

<!-- prettier-ignore -->
| Controlled experiments | Results within the tested scope |
| :--- | :--- |
| Enforcement | **31/31** introduced breaks refused across 20 tested toolchains · **1003** declared planted cases |
| Routing experiment | 89% fewer prompt tokens than whole-tree; 50% fewer than unassisted, across identified models |
| Task bench, 3 Claude models (contract 2.29.0) | with Headron 137/138; blind 78/138; every task answered by both arms |
| OpenAI screen, 9 lanes (contract 3.66.1, 21 tasks) | both arms answered: Headron 173/174; blind 83/174 |
| Free-model screen, 18 lanes (contract 3.63.0, 22 tasks) | both arms answered: Headron 115/138; blind 58/138 |

Task rows: the repository declares the answers, so they measure delivery, not skill.

<!-- prettier-ignore -->
| Field evidence | Owner-operated history |
| :--- | :--- |
| Recorded checks | **38,256** · 23,925 PASS, 1,506 REUSED, 1,996 FAIL, 10,829 NOT RUN |
| Verification runs | **1,952** · 489 clean, 1,006 failed, 457 incomplete |
| Coverage | 457 stopped with an unrun check. 271 of those runs ran no check. 0 reported clean despite a failed or unrun check |
| Operations | **894** recorded landings · **1,256** refusals |

These records include past failures and incomplete runs. They measure neither current reliability nor customer usage.

Entry context: ~1,646 tokens. Each experiment uses its own contract and task set.
[Verification ledger totals](benchmarks/field-latest.json). [Routing data](benchmarks/ab-latest.json). [Task records](benchmarks/tasks-latest.json), [screens](benchmarks/). [Per model, per record](docs/RESULTS.md).

<!-- END generated: measured-benefits -->

## Plans

- **Core**, free and MIT ([boundary](docs/PRODUCT-STRATEGY.md)): CLI, local MCP, gates, receipts, CI.
- **Trust** and **Pro**: hosted Mind planning with an API key, and Workspace chat with your own model
  provider. Pro adds connected apps. [Compare plans](https://headron.tech/pricing).

## Project

<!-- BEGIN generated: badges (python scripts/atlas.py index --write) -->

**Contract 3.69.0** · MIT · verdicts carry receipts: `headron verify --receipt <file>`

<!-- END generated: badges -->

<a href="https://headron.tech/coding-agent-quality-gates.html"><img src="https://headron.tech/assets/gated-by-headron.svg" alt="Gated by Headron"></a>
<a href="https://www.skillsdirectory.com/skills/hlintel-headron-verification"><img src="https://www.skillsdirectory.com/api/skills/hlintel-headron-verification/badge" alt="Security grade"></a>
<a href="https://glama.ai/mcp/servers/HLIntel/Headron"><img src="https://glama.ai/mcp/servers/HLIntel/Headron/badges/score.svg" alt="Glama"></a>

**Docs:** [index](docs/INDEX.md) · [wiki](docs/wiki/README.md) · [languages](languages/ATLAS.md) · [contributing](CONTRIBUTING.md)

**Help and privacy:** [support](https://headron.tech/support) · [security](SECURITY.md) · [privacy](https://headron.tech/privacy) · [terms](https://headron.tech/terms)

Version tracks the **contract** ([versioning](docs/VERSIONING.md)).
Built by **HLIntel LLC**, public on purpose ([about](ABOUT.md)). [MIT License](LICENSE).

Updated: contract v3.69.0
