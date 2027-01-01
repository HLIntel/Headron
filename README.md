<!-- AGENTS: run `headron port <file>` (in a clone,
     `python scripts/atlas.py port <file>`), or parse .agent/bootstrap.json. -->
<!-- mcp-name: io.github.HLIntel/headron -->
<div align="center">
  <img src="docs/media/headron-banner.svg"
       alt="Headron Core: one verification layer ending in a receipt."
       width="512">
  <h1>Headron</h1>
  <p><strong>Verification for agentic software.</strong><br>
  Plan the checks before your coding agent starts. When it says "done",<br>
  see what passed, what failed and what never ran.</p>
  <p>
    <a href="https://pypi.org/project/headron/"><img src="https://img.shields.io/badge/dynamic/json?url=https://pypi.org/pypi/headron/json&query=info.version&prefix=v&label=PyPI" alt="PyPI"></a>
    <a href="https://registry.modelcontextprotocol.io/v0/servers?search=io.github.HLIntel/headron"><img src="https://img.shields.io/badge/MCP_Registry-listed-blue" alt="Official MCP Registry"></a>
    <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-blue" alt="MIT License"></a>
  </p>
</div>

<!-- BEGIN generated: headline (python scripts/atlas.py index --write) -->

**40,330** [recorded checks](docs/RESULTS.md#field-history), failures included · **64** verification gates · **40** languages

[Quickstart](#quickstart) · [How it works](#how-it-works) · [Agents and MCP](#agent-entry-points) · [Results](#recorded-results) · [Documentation](docs/INDEX.md)

<!-- END generated: headline -->

**Before the change**, Headron turns a request into named checks, with no model call (output shortened):

```console
$ headron intake "fix the rounding bug in src/calc.py"
file      src/calc.py -> python
gates     compiler_or_typechecker, formatter, unit_tests
next      headron steps src/calc.py --change source_change
```

**After the change**, Core runs those checks. Here an agent changed `a + b` to `a - b` and reported success:

```console
$ headron verify --receipt ../verify.json
HEADRON / VERIFY VERIFICATION REFUSED
3 PASS, 0 REUSED, 1 FAIL, 0 NOT RUN of 4 declared gates — NOT done
PASS    formatter:src/calc.py
PASS    compiler_or_typechecker:src/calc.py
FAIL    unit_tests:src/calc.py  FAILED tests/test_calc.py::test_add - assert -1 == 5
```

It runs your repository's own tools. No account; the exit code is the answer:

| Exit code | Meaning |
| :--- | :--- |
| `0` | every required check ran and passed |
| `1` | a check failed |
| `2` | a check could not run, such as a missing formatter |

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

`headron init --no-wiring` leaves agent settings alone. Keep the receipt outside the repository, where it
is not a change. Next: [enforce it in CI](docs/CONSUMING.md).

## How it works

<!-- BEGIN generated: proof-flow (python scripts/atlas.py index --write) -->

<p align="center">
  <img src="docs/media/headron-proof-flow.svg" width="900"
       alt="Contract, named check outcomes, weakening guard, then a receipt you re-verify.">
</p>

<!-- END generated: proof-flow -->

1. **Plan.** `headron intake "<request>"` names the file, the kind of change and the checks it owes.
2. **Run.** `headron verify` runs those checks and flags [ones that were weakened](scripts/weakening.py).
3. **Learn.** `headron failures "<error>"` finds a similar recorded mistake and its guard.
4. **Prove.** The receipt can be [checked again later](docs/VERIFY.md), offline, by someone else.

### Whole tasks

For larger work, a `.headron` file states the goal, scope, budget and required checks. `headron plan` writes one and
`headron compile` says what is wrong. A `.ron` bundle carries the proof, for others to check. [The language](docs/HEADRON-LANGUAGE.md)

`headron head` opens the task at one commit as a `.head`, and `headron ron` closes it into the `.ron` that answers it.
[Walkthrough](docs/TASK-LIFECYCLE.md)

## Agent entry points

[Set up](llms-install.md#clients) Claude Code, Codex, Gemini CLI, Cursor, VS Code, Windsurf, Cline, Zed, Junie or
Claude Desktop, or see [other hosts](docs/HOST-ADAPTERS.md). For a chat with no shell, use [CHAT.md](docs/CHAT.md).

### MCP server

```bash
claude mcp add headron -- uvx --from headron headron-mcp
```

Any client: `{"mcpServers": {"headron": {"command": "uvx", "args": ["--from", "headron", "headron-mcp"]}}}`.

| | Local (stdio) | Hosted: `https://headron.tech/mcp` |
| :--- | :--- | :--- |
| For | your repository, with read-only tools | supplied inputs, no install |
| Access | free, MIT | Design, docs public; Mind paid, 1 free plan preview a day |

## Design and notes

- [Headronist](integrations/headronist/README.md): design rules, tokens and page checks for UI work.
  `headron design` runs them, from a clone until the next release.
- [Obsidian plugin](integrations/obsidian/README.md): checks tasks, receipts and `.ron` proofs in your vault.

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

Headron's own tests, per model results and run history: [recorded results](docs/RESULTS.md).

<!-- END generated: measured-benefits -->

## What is in this repository

| Part | Where |
| :--- | :--- |
| Contract: every rule, route and check | [`atlas.yaml`](atlas.yaml) |
| Verification engine and CLI | [`scripts/`](docs/MODULES.md) |
| Language packs, each with a runnable example | [`languages/`](languages/ATLAS.md) · [`examples/`](examples/README.md) |
| Receipt checker that needs no Python | [`cmd/headron-verify/`](cmd/headron-verify/main.go) |

To contribute: [CONTRIBUTING.md](CONTRIBUTING.md); agents: [`AGENTS.md`](AGENTS.md).

## Plans

- **Core**: this repository, free and MIT ([boundary](docs/PRODUCT-STRATEGY.md)). Plans, checks and receipts, locally.
- **Headron Mind** is paid and hosted, and goes beyond verification. [Compare plans](https://headron.tech/pricing).
  - **Trust**: Mind API and MCP, pull request plans, and Headron Studio with ready-made agents and chat on your keys.
  - **Pro**: also custom agents in Studio, agent handoffs, shared workflows, and apps such as Linear and Notion.

## Help

[Open an issue](https://github.com/HLIntel/Headron/issues/new/choose) · [support](https://headron.tech/support) ·
[report a vulnerability](SECURITY.md) · [privacy](https://headron.tech/privacy) · [terms](https://headron.tech/terms)

<!-- BEGIN generated: badges (python scripts/atlas.py index --write) -->

**Contract 3.71.0** · MIT · verdicts carry receipts: `headron verify --receipt <file>`

<!-- END generated: badges -->

Built by **HLIntel LLC**, public on purpose ([about](docs/ABOUT.md)). [Versioning](docs/VERSIONING.md).

Updated: contract v3.71.0
