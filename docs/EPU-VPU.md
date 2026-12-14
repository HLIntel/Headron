# Execution and verification boundary

Headron provides a verification boundary for systems that execute tasks. An executor can propose
changes and collect evidence; Headron evaluates the declared checks and records their results.
The executor must not treat its own claim of success as a verification result.

Receipts record checks and their verdicts. A consumer should verify the receipt and interpret its
scope before using it as evidence. Receipt integrity alone does not establish who ran the checks,
whether the checks cover every relevant risk, or whether an outcome remains valid after inputs change.

The public receipt format and verification requirements are defined in [SPEC.md](SPEC.md). Use the
repository's verification commands to establish which checks actually ran; an unrun check is not a
pass. Independent executors and receipt readers are responsible for checking their own compatibility
with that contract.

## Terms

For example, a person or program changes a parser. Choosing a test is a plan. Running it
produces a result. A reviewer can check the receipt against the expected revision and inputs,
then confirm that the parser test ran and passed. If the parser changes again, rerun the test.
A cached result for the old parser cannot answer the new question.

| Term | Meaning here |
|---|---|
| verifier | Headron Core. It decides pass or fail and owns receipts, their freshness and the evidence they bind. Internal shorthand: VPU. |
| executor | Any system that does the work and proposes a change. It never owns a verdict, a receipt or evidence. Internal shorthand: EPU. |
| System 1 | An executor step that makes no model call: a deterministic program, table or cache lookup. |
| System 2 | An executor step that makes a model call. |
| route depth | Mind's `system_mode`: `reflex` or `deliberate`. A deterministic routing label, not System 1 or System 2. |
| Mind | The executor-side planner (`headron mind`): it plans a change and picks its route depth. Core verifies what it proposes. |
| CLI | `headron`: every command, with the exit code as the verdict. |
| MCP | `headron-mcp`: the same commands as read-only tools over stdio ([`headron_mcp.py`](../scripts/headron_mcp.py)). |
| `.headron` | A task program: what one task may do, checked against [`agent-task.schema.json`](../tools/agent-task.schema.json). See [the language](HEADRON-LANGUAGE.md). |
| `.ron` | A bundle of what one task proved: its contract, receipts and evidence, each named by digest ([`ronbundle.py`](../scripts/ronbundle.py)). |

The verifier is neither System 1 nor System 2: it judges the output of both the same way.
Claim labels (`claims.py` `LABELS`) are defined here once; an executor that uses other names keeps a
named mapping to these and a drift test against them.
