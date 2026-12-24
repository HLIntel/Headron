<!-- AGENTS: run `headron port <file>` (in a clone,
     `python scripts/atlas.py port <file>`), or parse .agent/bootstrap.json. -->
<!-- mcp-name: io.github.HLIntel/headron -->
<div align="center">
  <img src="https://raw.githubusercontent.com/HLIntel/Headron/main/docs/media/headron-banner.jpg"
       alt="Headron Core: one verification layer ending in a receipt."
       width="512">
  <h1>Headron</h1>
  <p><strong>Verification for agentic software.</strong><br>
  Your coding agent says "done". Headron shows what passed, what failed and what never ran.</p>
  <p>
    <a href="https://github.com/HLIntel/Headron/actions"><img src="https://github.com/HLIntel/Headron/actions/workflows/headron-gate.yml/badge.svg?event=pull_request" alt="Gate Check"></a>
    <a href="https://pypi.org/project/headron/"><img src="https://img.shields.io/badge/dynamic/json?url=https://pypi.org/pypi/headron/json&query=info.version&prefix=v&label=PyPI" alt="PyPI"></a>
    <a href="https://pepy.tech/projects/headron-software"><img src="https://static.pepy.tech/personalized-badge/headron-software?period=total&left_color=BLACK" alt="PyPI Downloads"></a>
    <a href="https://registry.modelcontextprotocol.io/v0/servers?search=io.github.HLIntel/headron"><img src="https://img.shields.io/badge/MCP_Registry-listed-blue" alt="Official MCP Registry"></a>
  </p>
</div>

<!-- BEGIN generated: headline (python scripts/atlas.py index --write) -->

**38,256** [recorded checks](docs/RESULTS.md#field-history), failures included · **64** verification gates · **40** languages

[Quickstart](#quickstart) · [Documentation](docs/INDEX.md) · [MCP](#mcp-server) · [Evidence](#recorded-results)

<!-- END generated: headline -->

An agent changed `a + b` to `a - b` and reported success. This is what you see instead:

```console
$ headron verify --receipt ../verify.json
HEADRON / VERIFY VERIFICATION REFUSED
3 PASS, 0 REUSED, 1 FAIL, 0 NOT RUN of 4 declared gates — NOT done
PASS    formatter:src/calc.py
PASS    compiler_or_typechecker:src/calc.py
FAIL    unit_tests:src/calc.py  FAILED tests/test_calc.py::test_add - assert -1 == 5
```

| Exit code | Meaning |
| :--- | :--- |
| `0` | every required check ran and passed |
| `1` | a check failed |
| `2` | a check could not run, such as formatting in a repository with no formatter set up |

## Quickstart

You need Git and [uv](https://docs.astral.sh/uv/).

<!-- BEGIN generated: install (python scripts/atlas.py index --write) -->

```bash
uv tool install headron && headron doctor
```

<!-- END generated: install -->

```bash
# In your repository
headron init --dry-run
headron init
git add -A && git commit -m "Add Headron"
# Change a file, then check the change
headron verify --receipt ../verify.json
headron receipt verify ../verify.json
```

`headron init --no-wiring` leaves agent settings alone. Keep the receipt outside the repository:
an untracked file counts as a change. Next: [enforce it in CI](docs/CONSUMING.md).

## How it works

<!-- BEGIN generated: proof-flow (python scripts/atlas.py index --write) -->

<p align="center">
  <img src="docs/media/headron-proof-flow.png" width="900"
       alt="Contract, named check outcomes, weakening guard, then a receipt you re-verify.">
</p>

<!-- END generated: proof-flow -->

1. **Pick.** `headron port <file>` names the checks that file needs, from your own toolchain.
2. **Run.** `headron verify` runs them and flags [checks that were weakened](scripts/weakening.py).
3. **Prove.** The receipt can be [checked again later](docs/VERIFY.md), by someone else, offline, or
   shared as a [`.ron` bundle](docs/HEADRON-LANGUAGE.md#what-a-finished-program-carries-the-ron-bundle).

## MCP server

| | Local (stdio) | Hosted: `https://headron.tech/mcp` |
| :--- | :--- | :--- |
| For | your repository: 17 read-only tools | supplied inputs, no install |
| Access | free, MIT | Design, docs public; Mind on Trust and Pro, 1 free plan preview a day |

```bash
claude mcp add headron -- uvx --from headron headron-mcp
```

Any client: `{"mcpServers": {"headron": {"command": "uvx", "args": ["--from", "headron", "headron-mcp"]}}}`.

## Agent entry points

Claude Code, Codex, Gemini CLI, Cursor, VS Code, Windsurf, Cline, Zed, Junie and Claude Desktop:
[setup](llms-install.md#clients) · [host adapters](docs/HOST-ADAPTERS.md). Chat-only: [CHAT.md](docs/CHAT.md).

[`AGENTS.md`](AGENTS.md) · [`CLAUDE.md`](CLAUDE.md) · [`.headron` language](docs/HEADRON-LANGUAGE.md) ·
All verbs: `headron commands`.

## Recorded results

Scope: [instrument limits](docs/CERTIFICATION.md#what-the-numbers-do-not-prove).

<!-- BEGIN generated: measured-benefits (python scripts/atlas.py index --write) -->

**Outside tests**, not scored by Headron's rules:

<!-- prettier-ignore -->
| Test | Headron | Compared with |
| :--- | :--- | :--- |
| Code changes that passed hidden tests (contract 3.64.0) | **11/12** | keyword search 6/12; whole repo 3/12 |
| Tampered receipts refused | **425/425** | valid rejected: 0 |
| HumanEval+ verdicts that matched the tests | **1,148/1,148** | correct code blocked: 0 |
| Changed file in the top five, 300 real fixes | 56% | **keyword search 65%**, about 7x faster |

Other rows: version not recorded. Headron lost file search; if its first answer is wrong, use keyword search.
At 12 changes each, the lead over search could be chance (p = 0.0625).
We ran these; run records are unpublished and nobody has repeated them. [Counts](benchmarks/external-latest.json).

**Headron's own tests**, each on its own contract. Bench and screen rows measure delivery, not skill:
this repo declares the answers, and only tasks both arms answered count.

<!-- prettier-ignore -->
| Experiment | Result |
| :--- | :--- |
| Enforcement | **31/31** introduced breaks refused across 20 tested toolchains · **1020** declared planted cases |
| Routing experiment | 89% fewer prompt tokens than whole-tree; 50% fewer than unassisted |
| Task bench, 3 Claude models (contract 2.29.0) | Headron 137/138; blind 78/138 |
| OpenAI screen, 9 lanes (contract 3.66.1, 21 tasks) | Headron 173/174; blind 83/174 |
| Free-model screen, 18 lanes (contract 3.63.0, 22 tasks) | Headron 115/138; blind 58/138 |

Entry context: ~1,646 tokens. [Records](benchmarks/) · [per model and run history](docs/RESULTS.md).

<!-- END generated: measured-benefits -->

## Plans

- **Core**, free and MIT ([boundary](docs/PRODUCT-STRATEGY.md)): CLI, local MCP, gates, receipts, CI.
- **Trust** and **Pro**: hosted Mind planning with an API key, and Workspace chat with your own model
  provider. Pro adds connected apps. [Compare plans](https://headron.tech/pricing).

## Help and project

**Something wrong or missing?** [Open an issue](https://github.com/HLIntel/Headron/issues/new/choose) ·
[support](https://headron.tech/support) · [report a vulnerability](SECURITY.md)

<!-- BEGIN generated: badges (python scripts/atlas.py index --write) -->

**Contract 3.69.0** · MIT · verdicts carry receipts: `headron verify --receipt <file>`

<!-- END generated: badges -->

<a href="https://headron.tech/coding-agent-quality-gates.html"><img src="https://headron.tech/assets/gated-by-headron.svg" alt="Gated by Headron"></a>
<a href="https://www.skillsdirectory.com/skills/hlintel-headron-verification"><img src="https://www.skillsdirectory.com/api/skills/hlintel-headron-verification/badge" alt="Security grade"></a>
<a href="https://glama.ai/mcp/servers/HLIntel/Headron"><img src="https://glama.ai/mcp/servers/HLIntel/Headron/badges/score.svg" alt="Glama"></a>

**Docs:** [index](docs/INDEX.md) · [wiki](docs/wiki/README.md) · [languages](languages/ATLAS.md) · [contributing](CONTRIBUTING.md)

**Site and terms:** [headron.tech](https://headron.tech) · [privacy](https://headron.tech/privacy) · [terms](https://headron.tech/terms)

Version tracks the **contract** ([versioning](docs/VERSIONING.md)).
Built by **HLIntel LLC**, public on purpose ([about](docs/ABOUT.md)). [MIT License](LICENSE).

Updated: contract v3.69.0
