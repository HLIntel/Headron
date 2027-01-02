<!-- AGENTS: run `headron port <file>` (in a clone,
     `python scripts/atlas.py port <file>`), or parse .agent/bootstrap.json. -->
<!-- mcp-name: io.github.HLIntel/headron -->
<div align="center">
  <img src="docs/media/headron-banner.svg"
       alt="Headron Core: one verification layer ending in a receipt."
       width="512">
  <h1>Headron Core</h1>
  <p><strong>Open-source proof for AI-written code.</strong><br>
  Your agent says "done". Headron runs the checks the change owes and<br>
  writes a receipt: what passed, what failed and what never ran.</p>
  <p>
    <a href="https://pypi.org/project/headron/"><img src="https://img.shields.io/badge/dynamic/json?url=https://pypi.org/pypi/headron/json&query=info.version&prefix=v&label=PyPI" alt="PyPI"></a>
    <a href="https://registry.modelcontextprotocol.io/v0/servers?search=io.github.HLIntel/headron"><img src="https://img.shields.io/badge/MCP_Registry-listed-blue" alt="Official MCP Registry"></a>
    <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-blue" alt="MIT License"></a>
  </p>
</div>

Here an agent changed `a + b` to `a - b` and reported success. Headron ran the checks:

```console
$ headron verify --receipt ../verify.json
HEADRON / VERIFY VERIFICATION REFUSED
3 PASS, 0 REUSED, 1 FAIL, 0 NOT RUN of 4 declared gates — NOT done
PASS    formatter:src/calc.py
PASS    compiler_or_typechecker:src/calc.py
FAIL    unit_tests:src/calc.py  FAILED tests/test_calc.py::test_add - assert -1 == 5
```

CI reads the exit code: `0` every required check passed, `1` one failed, `2` one could not run.
A check that never ran is never counted as a pass.

- **Use any coding agent.** Claude Code, Codex, Cursor and [others](docs/HOST-ADAPTERS.md) meet the same checks.
- **Run it yourself.** No account, API key or model call.
- **Check the result.** `headron receipt verify` refuses an edited receipt, offline.

<!-- BEGIN generated: headline (python scripts/atlas.py index --write) -->

<!-- prettier-ignore -->
| On record | Count | What it means |
| :--- | ---: | :--- |
| [Checks](docs/RESULTS.md#field-history) | **41,749** | 26,569 passed, 1,528 reused an earlier pass on the same inputs, 2,096 failed, 11,556 never ran. From our own use, failures included |
| [Planted breaks refused](docs/RESULTS.md) | **31/31** | broken code added on purpose, in the 20 toolchains tested |
| [Kinds of check](atlas.yaml) | **64** | 39 answered by a tool or test, 25 by a person or an outside service. A change owes only the ones that apply |
| [Languages and formats](languages/ATLAS.md) | **40** | each with its own checks and tools |

[Quickstart](#quickstart) · [How it works](#how-it-works) · [Agents and MCP](#agent-entry-points) · [Results](#recorded-results) · [Documentation](docs/INDEX.md)

<!-- END generated: headline -->

## Quickstart

You need Git and [uv](https://docs.astral.sh/uv/).

<!-- BEGIN generated: install (python scripts/atlas.py index --write) -->

```bash
uv tool install headron && headron doctor
```

<!-- END generated: install -->

Start with a clean working tree.

```bash
# In your repository
headron init --dry-run
headron init
# Review the generated files before committing
git add -A && git commit -m "Add Headron"
# Change a file, then check the change
headron verify --receipt ../verify.json
headron receipt verify ../verify.json
```

`NOT RUN` names what is missing: often no configured formatter, or no remote to compare with (add `--base HEAD`).

`headron init --no-wiring` leaves agent settings alone. Keep the receipt outside the repository.
Next: [enforce it in CI](docs/CONSUMING.md).

## How it works

<!-- BEGIN generated: proof-flow (python scripts/atlas.py index --write) -->

<p align="center">
  <img src="docs/media/headron-proof-flow.svg" width="900"
       alt="Contract, named check outcomes, weakening guard, then a receipt you re-verify.">
</p>

<!-- END generated: proof-flow -->

1. **Plan.** `headron intake "<request>"` names the file, the kind of change and the checks it owes. If it cannot tell, it asks.
2. **Run.** `headron verify` runs those checks and flags [ones that were weakened](scripts/weakening.py).
3. **Learn.** `headron failures "<error>"` finds a similar recorded mistake and its guard.
4. **Review.** A teammate can [check the receipt](docs/VERIFY.md) offline. An intact receipt alone
   cannot tell you who ran the checks or whether they cover the bug.

### Whole tasks

A [`.headron` file](docs/HEADRON-LANGUAGE.md) declares the work. `headron head` binds it to a commit.
`headron ron` bundles the results. [Walkthrough](docs/TASK-LIFECYCLE.md)

## Agent entry points

[Connect your coding agent](llms-install.md#clients) · [Other hosts](docs/HOST-ADAPTERS.md) · [Chat without a shell](CHAT.md)

### MCP server

```bash
claude mcp add headron -- uvx --from headron headron-mcp
```

Any client: `{"mcpServers": {"headron": {"command": "uvx", "args": ["--from", "headron", "headron-mcp"]}}}`.

| | Local (stdio) | Hosted: `https://headron.tech/mcp` |
| :--- | :--- | :--- |
| For | your repository, with read-only tools | supplied inputs, no install |
| Access | free, MIT | [Hosted access and plans](https://headron.tech) |

## Design and notes

- [Headronist](integrations/headronist/README.md): design rules, tokens and page checks for UI work.
  After [installation](#quickstart), run `headron design` to list tools or
  `headron design --verify` for static checks. No clone required.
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

## Build on Core

[Embed Core](docs/CONSUMING.md) in your own agent, editor or CI service under [MIT](LICENSE). It is the
open foundation of [Headron](https://headron.tech), whose hosted products are [separate](docs/PRODUCT-STRATEGY.md).

| Part | Where |
| :--- | :--- |
| Contract: every rule, route and check | [`atlas.yaml`](atlas.yaml) |
| Verification engine and CLI | [`scripts/`](docs/MODULES.md) |
| Language packs, each with a runnable example | [`languages/`](languages/ATLAS.md) · [`examples/`](examples/README.md) |
| Receipt checker that needs no Python | [`cmd/headron-verify/`](cmd/headron-verify/main.go) |

To contribute: [CONTRIBUTING.md](CONTRIBUTING.md); agents: [`AGENTS.md`](AGENTS.md).

## Help

[Open an issue](https://github.com/HLIntel/Headron/issues/new/choose) · [support](https://headron.tech/support) ·
[report a vulnerability](SECURITY.md) · [privacy](https://headron.tech/privacy) · [terms](https://headron.tech/terms)

<!-- BEGIN generated: badges (python scripts/atlas.py index --write) -->

**Contract 3.71.0** · MIT · verdicts carry receipts: `headron verify --receipt <file>`

<!-- END generated: badges -->

Built by **HLIntel LLC**, public on purpose ([about](docs/ABOUT.md)). [Versioning](docs/VERSIONING.md).

Updated: contract v3.71.0
