# The `.headron` surface

A task contract, written the way a person writes one. It compiles to
[`tools/agent-task.schema.json`](../tools/agent-task.schema.json) and to nothing else: the same
record the five path/command/budget/approval/scope verdicts and the effects verdict already refuse
against. There is no second representation and no separate runtime — the fork between the two forms
is one function, `headronlang.load_contract`, and everything downstream of it is unchanged.

```bash
headron plan <path> --task <profile> --change <class> --headron --objective "…"   # a starter program
headron compile <program>.headron                                                 # the contract it becomes
python scripts/agentrun.py <program>.headron                                   # run it under the controls
python scripts/sandboxgen.py docker <program>.headron                          # the host sandbox it needs
```

`--headron` derives the allowances from the gate commands the plan resolved, and the effects from those
allowances, so the program is consistent with its own plan before anyone edits it. It refuses without
`--objective`: that is the one sentence nothing in the tree can derive, and a placeholder would ship a
program that validates and says nothing.

## The whole vocabulary

<!-- BEGIN generated: headron-surface (python scripts/atlas.py index --write) -->
| write | in | becomes, in the contract |
|---|---|---|
| `task <id> { … }` | the whole program | `task_id` |
| `objective <value>` — quoted | the task body | `objective` |
| `target <value>` | the task body | `target` |
| `route <value>` | the task body | `route` |
| `profile <value>` | the task body | `task_profile` |
| `change <value>` | the task body | `change_class` |
| `status <value>` | the task body | `status` |
| `base <value>` | the task body | `base_commit` |
| `model <value>` | the task body | `model` |
| `agent <value>` | the task body | `agent_role` |
| `allow <path>` | `scope { … }` | `allowed_paths` |
| `forbid <path>` | `scope { … }` | `forbidden_paths` |
| `allow <path>` | `commands { … }` | `allowed_commands` |
| `network <value>` | `effects { … }` | `network` |
| `side_effects <value>` | `effects { … }` | `acceptance.side_effects` |
| a bare effect: `delegate`, `deploy`, `execute`, `external`, `money`, `network` | `effects { … }` | `effects` |
| `tool_calls <value>` | `budget { … }` | `budgets.tool_calls` |
| `wall_clock_seconds <value>` | `budget { … }` | `budgets.wall_clock_seconds` |
| `files_changed <value>` | `budget { … }` | `budgets.files_changed` |
| `lines_changed <value>` | `budget { … }` | `budgets.lines_changed` |
| `retries <value>` | `budget { … }` | `budgets.retries` |
| `output_bytes <value>` | `budget { … }` | `budgets.output_bytes` |
| `context_bytes <value>` | `budget { … }` | `budgets.context_bytes` |
| `files_read <value>` | `budget { … }` | `budgets.files_read` |
| `read_bytes <value>` | `budget { … }` | `budgets.read_bytes` |
| `compute_steps <value>` | `budget { … }` | `budgets.compute_steps` |
| `input_tokens <value>` | `budget { … }` | `budgets.input_tokens` |
| `output_tokens <value>` | `budget { … }` | `budgets.output_tokens` |
| `cost_microusd <value>` | `budget { … }` | `budgets.cost_microusd` |
| `tool_calls <value>` | `delegate { … }` | `delegate_budget.tool_calls` |
| `wall_clock_seconds <value>` | `delegate { … }` | `delegate_budget.wall_clock_seconds` |
| `files_changed <value>` | `delegate { … }` | `delegate_budget.files_changed` |
| `lines_changed <value>` | `delegate { … }` | `delegate_budget.lines_changed` |
| `retries <value>` | `delegate { … }` | `delegate_budget.retries` |
| `output_bytes <value>` | `delegate { … }` | `delegate_budget.output_bytes` |
| `context_bytes <value>` | `delegate { … }` | `delegate_budget.context_bytes` |
| `files_read <value>` | `delegate { … }` | `delegate_budget.files_read` |
| `read_bytes <value>` | `delegate { … }` | `delegate_budget.read_bytes` |
| `compute_steps <value>` | `delegate { … }` | `delegate_budget.compute_steps` |
| `input_tokens <value>` | `delegate { … }` | `delegate_budget.input_tokens` |
| `output_tokens <value>` | `delegate { … }` | `delegate_budget.output_tokens` |
| `cost_microusd <value>` | `delegate { … }` | `delegate_budget.cost_microusd` |
| a bare name | `uses { … }` | `uses` |
| a bare name | `skills { … }` | `skills` |
| a bare name | `prove { … }` | `required_gates` |
| a bare name | `accept { … }` | `acceptance.required_checks` |
| a bare name | `risk { … }` | `risk_modifiers` |
| a bare name | `approval { … }` | `approval_required` |
| a bare name | `watch { … }` | `watch` |
| a bare name | `domain { … }` | `domains` |
| a condition | `ensure { … }` | `ensure` |
| `change.<invariant>`: `tests_keep_strength`, `same_under_test`, `errors_stay_visible`, `imports_are_declared`, `callers_follow`, `data_survives`, `api_stays_compatible`, `permissions_hold`, `checks_keep_running`, `accessibility_holds`, `design_tokens_resolve` | `prove { … }` | `invariants` |

Refused rather than accepted: `schema`, `atlas_version` — these are DERIVED, from the schema's own `const` and from `VERSION`, and writing either one in a program is a second declaration of a value that already has one. An unknown key, a repeated key, an unclosed block and a bare word where a quoted string belongs are each refused with the line that holds them.
<!-- END generated: headron-surface -->

The grammar, the types, what a refusal means, what stays compatible, and the graph a program compiles to are in
[HEADRON-SPEC.md](HEADRON-SPEC.md).

## The canonical program shape

Every valid program is the same skeleton; the four shipped examples are its
references. `schema` and `atlas_version` are DERIVED (writing either is
refused). What the compiled contract REQUIRES as a declared value:

| write | required because the contract holds |
|---|---|
| `task <id> { … }` | `task_id` |
| `objective <value>` | `objective` — the one sentence nothing in the tree can derive |
| `profile <value>` | `task_profile` |
| `change <value>` | `change_class` |
| `status <value>` | `status` |
| `scope { allow … }` | `allowed_paths` |
| `commands { allow … }` | `allowed_commands` |
| `effects { … }` | `effects` |
| `budget { … }` | `budgets` |
| `accept { … }` | `acceptance` |

Everything else is optional, and enforced when present: `target`, `route`,
`uses`, `model`, `agent`, `base`, `forbid`, the `network`/`side_effects`
lines, `prove`, `risk`, `watch`, and — only where the parent holds more — a
`delegate { … }` that stays inside `budget { … }` on every axis. A
high-impact effect (`delegate`, `deploy`, `money`, `external`) must also be
named in `approval { … }`: an effect with no token to bind is a control
declared and never reached.

## What a budget holds

One object, `agentrun.Budget`, starts every command run for a contract, so all of them spend the same limits:

- `tool_calls` counts each command asked for, a refused one too.
- `wall_clock_seconds` runs from the first; a command still running at the limit is stopped.
- `output_bytes` is counted while a command writes; one that passes the limit is stopped.

A stopped command does not pass, whatever it exited with, and its row says which limit stopped it. What it started
ends with it. A process that detached itself ends too where the kernel gives a process namespace; the outcome's
`containment` says whether this machine did, and lists `processes` as unobserved where it did not.

Three more axes are spent by the model host, not by a command this tree starts: `input_tokens`, `output_tokens` and
`cost_microusd` (millionths of a US dollar). They have no default ceiling, so a contract that names one sets it, and a
`delegate { … }` may hand down no more of it than its parent holds. Nothing here counts them: they are held when the
host reports what it spent (`agenteffects.usage_verdict`), and a report over a ceiling, or with a word where a number
belongs, is refused. A report is the host's word.

**On a hosted service** (not built here) the same names carry over. An account's remaining allowance is one more
ceiling, and the lowest wins, so a hosted limit can only lower a contract's. The outcome's `budgets_used` is the
usage record: `wall_clock_seconds` is run time, `tool_calls` is checks started, `output_bytes` is output to keep.
`files_changed`, `lines_changed` and `retries` limit the change itself and are not usage.

The examples are the shape's four instances: the delegate example (an
orchestrator handing down a smaller ceiling), the deploy example (a command
that derives a `deploy` effect and binds its approval), the review example
(the narrowest program — a role that may not edit, no network, no approval),
and the polyglot example (a boundary: two `uses`, the polyglot profile that
answers for it, and a `route` inside its own spans). All four compile with
`headron compile`, and an example that stops compiling is a bug in the
language, not in the example.

## The lessons a program carries

`watch { <shape> … }` names the `agent_failure_modes` entries this task checks its own steps against.
`headron plan --headron` fills it from `headron failures --for <target>`; `agentvocab.watch_errors` refuses a
shape the ledger does not hold; `agentrun.py` prints each shape's tell, and the move its paired
`agent_success_patterns` entry names, before the gates and records the list in the audit stream. What an agent reads is what it checks its next step against, so the lesson is
part of the task rather than a page read once.

## What a change must keep

`prove` also takes change invariants, such as `change.tests_keep_strength`: what must survive the edit, judged from the
commit the task starts at. [HEADRON-INVARIANTS.md](HEADRON-INVARIANTS.md) lists all ten and what each cannot prove.

## Opening and closing a task: `.head` and `.ron`

A `.headron` program is what a person writes. `headron head` opens it at one commit as a `.head`, and `headron ron`
closes that into a `.ron`, the proof that answers it: [TASK-LIFECYCLE.md](TASK-LIFECYCLE.md).

## What a finished program carries: the `.ron` bundle

A `.headron` program says what a task may do; a `.ron` bundle carries what it proved. It is a
directory: `manifest.json` names every other file by sha256 and digests itself into a `bundle_id`;
`contract.json` is the task's obligations as the ledger (`scripts/obligations.py`) folded them;
`receipts/` holds the `headron verify --receipt` files, each re-checked; `evidence/` holds the rest;
`signatures/manifest.json.sig` is an optional ssh-keygen signature under the `headron-ron` namespace,
so it never passes as a receipt signature.

```bash
python scripts/ronbundle.py pack <task> auth-refactor.ron --receipt verify.json --evidence pytest.log --key ~/.ssh/id_ed25519
python scripts/ronbundle.py verify auth-refactor.ron --signed-by you@example.com --trust allowed_signers --tree
```

Verify prints INTEGRITY and STANDING apart: an intact bundle is not a finished task. Exit 0 means
intact and every obligation proven on the tree read; 1 means a byte, a receipt or the signature
failed; 3 means the bundle is intact but an obligation is open or its evidence covers another tree.
An agent asks the same question as a microprogram, `headron mind --micro ron.verify <bundle>`: ok,
refused (a finding or an open obligation) or unknown (proven, but on another tree).

[The case generator](../scripts/ronvectors.py) writes the bundle conformance cases, for another verifier
to run:

```bash
python scripts/ronvectors.py > ron.vectors.json
```

Each has a `name`, the bundle in `files` as `{path: base64 of its bytes}`, and `expect`: `intact`, or the
rule that refuses it. A conforming verifier accepts every `intact` case and refuses every other; the rule
name is not required. An intact case also carries `standing`, judged on the bundle's own tree: `proven`
or `open`. A symlink and a real signature are left out, since the file cannot carry them; test both.

## The places a program can work in

Every task contract names `allowed_paths`, so every task already works in terms of PLACES — and
until `directory_scopes` no place declared anything. A program whose paths reach one of these
carries that place's proofs and its forbidden paths, or `agentpolicy.contract_errors` refuses it.
The trap column counts shapes already committed in that directory: the ledger is global, the traps
are local, and an agent editing one place should not have to read all of them.

<!-- BEGIN generated: headron-places (python scripts/atlas.py index --write) -->
| place | label | proves | traps |
|---|---|---|---|
| `.agent/` | `area/agent` | `contract`, `context_cost` | 2 |
| `.agents/` | `area/agent` | `contract` | 1 |
| `.claude/` | `area/agent` | `contract` | 1 |
| `.claude-plugin/` | `area/model` | `contract`, `agent_controls` | 2 |
| `.cursor-plugin/` | `area/model` | `contract` | 1 |
| `.gemini/` | `area/agent` | `contract` | 1 |
| `.githooks/` | `area/ci` | `contract` | 2 |
| `.github/` | `area/ci` | `contract` | 3 |
| `.kilo/` | `area/agent` | `contract` | 1 |
| `.vscode/` | `area/ide` | `contract` | 2 |
| [`benchmarks/`](../benchmarks/HEADRON.md) | `area/atlas` | `contract` | 4 |
| [`cmd/`](../cmd/HEADRON.md) | `area/polyglot` | `contract` | 2 |
| [`config/`](../config/HEADRON.md) | `area/ci` | `contract` | 2 |
| [`docs/`](../docs/HEADRON.md) | `area/docs` | `contract`, `context_cost` | 6 |
| [`examples/`](../examples/HEADRON.md) | `area/polyglot` | `contract`, `examples` | 2 |
| [`fuzz/`](../fuzz/HEADRON.md) | `area/atlas` | `contract` | 2 |
| [`integrations/`](../integrations/HEADRON.md) | `area/mcp` | `contract` | 3 |
| [`internal/`](../internal/HEADRON.md) | `area/polyglot` | `contract` | 2 |
| [`languages/`](../languages/HEADRON.md) | `area/polyglot` | `contract`, `own_enforcement` | 3 |
| [`models/`](../models/HEADRON.md) | `area/model` | `contract`, `context_cost` | 5 |
| [`scripts/`](../scripts/HEADRON.md) | `area/atlas` | `contract`, `planted_suite`, `code_shape`, `lint` | 5 |
| [`skills/`](../skills/HEADRON.md) | `area/agent` | `contract`, `context_cost` | 2 |
| [`tools/`](../tools/HEADRON.md) | `area/agent` | `contract`, `agent_controls` | 2 |
| [`translations/`](../translations/HEADRON.md) | `area/docs` | `contract` | 1 |
<!-- END generated: headron-places -->

## The program that holds the notation to the contract

[`tools/agent-task.example.headron`](../tools/agent-task.example.headron) must compile to
[`tools/agent-task.example.json`](../tools/agent-task.example.json) by contract hash. That is what
keeps this notation from drifting away from the contract it claims to be a surface for: the check is
not that the parser is self-consistent, it is that the parser agrees with the reference contract CI
already runs.

Every tracked program is also asserted to survive its own printer — `parse(render(x)) == x` — because
a key the reader accepts and the printer forgets reads afterwards as a contract that never named it.
