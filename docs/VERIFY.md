# Verification

**The gate names a requirement; the manifest names the tool.** This page used to list commands —
`pyright`, `staticcheck`, `npm test` — and every one of them disagreed with the pack that owns the
role. It was also the canonical verification document for every route while covering four of them.
Both defects have the same cause: a tool name written into prose, where nothing can check it.

So the rule here is narrow and absolute: **this page carries gates and order. Tool names live in
`languages/<route>/tools.yaml`, and nowhere else.**

```bash
python scripts/atlas.py plan path/to/file.ext --task debugging --change source_change --json
```

That answers, for one artifact: the route, the task profile, the tools the pack declares, and the
gates the change class requires. Run it instead of reading a list.

## The gates, the tiers and the severity classes

<!-- BEGIN generated: gate-detail (python scripts/atlas.py index --write) -->
Derived from `atlas.yaml/verification_policy`. The gate names a REQUIREMENT; the tool that
satisfies it is declared per route in `languages/<route>/tools.yaml`, which is the only
place a tool name lives.

| change class | what it requires |
|---|---|
| `source_change` | `formatter` · `compiler_or_typechecker` · `unit_tests` |
| `api_change` | `schema_validation` · `contract_tests` · `endpoint_tests` · `compatibility_check` |
| `dependency_change` | `dependency_graph` · `dependency_review` · `vulnerability_scan` · `tests` |
| `security_sensitive` | `codeql` · `secret_scan` · `static_analysis` · `tests` |
| `concurrency_change` | `race_detection` · `cancellation_tests` · `timeout_tests` · `stress_test` |
| `performance_change` | `benchmark` · `profiler` · `representative_workload` · `regression_threshold` |
| `retrieval_change` | `chunk_boundary_test` · `freshness_stamp` · `hybrid_recall_check` · `citation_check` |

Tiers, cheapest sufficient first — each includes the one before it:

| tier | adds |
|---|---|
| `fast` | `formatter` · `compiler_or_typechecker` · `focused_tests` |
| `standard` | `fast` · `static_analysis` · `applicable_security_and_dependency_checks` |
| `deep` | `standard` · `property_or_fuzz` · `mutation_if_mature` · `performance_if_relevant` |
| `release` | `deep` · `integration_tests` · `artifact_verification` · `supply_chain_verification` |

Severity, and what each one does to a merge:

| class | effect |
|---|---|
| `blocker` | `merge_blocking` |
| `error` | `merge_blocking` |
| `warning` | `non_blocking_but_actionable` |
| `info` | `report_only` |
| `baseline` | `tracked_only_existing_findings` |
<!-- END generated: gate-detail -->

## How to satisfy a gate without knowing the language

Every gate above is a requirement on evidence, not on a command. The pack supplies the command:

1. **Route the artifact.** `atlas.py route <path>` gives the pack, its operating card and its
   manifest, and says which precedence rule resolved it.
2. **Read the manifest's `authority` block** for the role the gate names — `formatter`,
   `compiler_or_runtime`, `test`, `security`, `profiler`. A role reading `none` means no
   established tool exists; that is an answer, not a gap to fill with a guess.
3. **Run it, and judge on the exit code.** Never on a line of output: one harness printed
   "54/54 pass" over seven real failures.
4. **Print the count.** A clean pass and an empty pass must not look identical — a suite that ran
   zero tests exits 0.

## What the repository verifies about itself

| instrument | answers |
|---|---|
| `python scripts/verify.py` | does every gate in `verification_policy/done_set` pass — PASS, FAIL or NOT RUN per gate, exit 0 only when all pass? |
| `python scripts/verify.py --changed [--change <class>]` | fast loop: runs only the gates mapped to the changed files and change class in seconds |
| `python scripts/atlas.py check` | does the tree still satisfy its own contract? |
| `python scripts/atlas_test.py` | does the contract still fail on a seeded defect? |
| `python scripts/astshape.py` | any duplicate AST structures, blobs or over-nesting? |
| `python scripts/exrun.py` | does every example still run and hold its own assertions? |
| `python scripts/packprobe.py --mode smoke` | which declared commands exist and run here? |
| `python scripts/ghaudit.py` | do the live GitHub controls match the declaration? |
| `python scripts/atlas.py doctor` | can this machine run the instruments at all? |

Each one names, in `atlas.yaml/instruments`, what it does **not** prove and who closes that.

## Running CI locally, and what CI skips

`headron ci` (the same as `.github/ci-local.sh`) runs the jobs `scripts/cipipeline.py` declares:
Python steps, each a bounded microprogram, run as one graph in a throwaway virtualenv. No YAML
is translated and no hosted runner starts them; a landing posts the `local-ci` status from this run.

```bash
.github/ci-local.sh                  # fast, exercises, mutation: everything `Contract` waits on
.github/ci-local.sh fast             # lint, format, type check, workflow lint and audit, `atlas.py check`
.github/ci-local.sh --pipeline polyglot   # the example packs; `--pipeline fuzz` runs the atheris campaign
.github/ci-local.sh --plan           # the units a run would start, in order; runs nothing
headron ci --watch                   # beside a run: exit 1 at its first failure while it goes on, 0 when it ends clean
headron ci --watch --board           # the same answer, with every unit drawn live on a terminal
.github/ci-local.sh --install-hook   # opt-in pre-push hook running `fast`; --uninstall-hook removes it
```

The hook is never installed for you. A step whose tool is not on PATH answers unknown with what to do, never PASS.

A landing (`branchstate.py --land`) that a slow or busy machine cut short is run again, and starts only the units
that have not passed on that commit, that base and that interpreter. A check that refuses the commit exits 65 and
needs a fix; one that never finished exits 75 and needs only another landing. `headron ci` by hand keeps nothing.

In CI, `Contract` is the required check. It runs no gate itself: it passes only when `Fast checks`,
`Mutation suite`, `Exercises` and `Edge coverage` all passed. `Fast checks` and `Exercises` start
together, and `Mutation suite` starts only once `Fast checks` passes, so a lint or type error shows
up in about a minute instead of after the mutation suite. Nothing in Atlas CI is
skipped by path. ClusterFuzzLite, which is not required, runs only when a pull request touches
`fuzz/`, `scripts/`, `languages/`, `config/`, `atlas.yaml` or `.clusterfuzzlite/`. Polyglot
examples run on a weekly schedule only.

## The order that makes a failure legible

```text
reproduce -> isolate -> root cause -> fix -> targeted verify -> broader verify -> inspect the diff
```

**Never repair forward through a failing gate.** A fix that makes a symptom move downstream is a
defect with a new address, and the gate that would have caught it is now the one you disabled.

## Glossary

House words, each with its plain meaning. A name in code font is a wire name (a CLI verb, flag,
file or JSON key) and keeps its spelling; the prose around it uses the plain term.

| Term | Plain meaning |
|---|---|
| atlas (`atlas.yaml`) | the single machine-readable contract every check reads |
| route | the language or area a file belongs to, resolved from its path |
| pack | one language's guide, operating card and `tools.yaml` |
| operating card (`operating_card`) | the short checklist section of a language guide |
| gate | a required check; a change is not done until its gates pass |
| instrument | a check or measurement declared in the atlas, with what it proves and does not prove |
| receipt | the proof record of one run: every gate's verdict, with the contract version |
| ledger | an append-only log of failures or successes, keyed by id |
| failure shape / success move | a recorded failure mode / a proven fix pattern |
| seeded defect (`planted`) | a fault injected on purpose to prove a check fails when it should (mutation testing) |
| topic branch (`lane`) | a one-task branch in its own worktree |
| land (`branchstate.py --land`) | merge: rebase, run the suite, push, open the pull request, arm auto-merge |
| one-way limit (`ratchet`) | a limit that may only tighten |
| ladder | an ordered list of fallbacks, tried one step at a time |
| guard | a test that enforces one rule |
| mind (`headron mind`) | the orchestration API: classify a change, plan its gates, diagnose and recover a failure |
| change class | the kind of change; each class selects its required gates in the atlas |
| `closed_by` | what closes an instrument's stated limit: the check, or the owner decision, that would prove the rest |
| toolchain probe (`packprobe.py`) | runs each pack's real toolchain to show it exists and executes on this machine |
| example run (`exrun.py`) | the `examples` instrument: runs every example this machine can and says why it skipped the rest |
| self-check (`own_enforcement`) | the commit-time rule (every file passes its own toolchain's check) run on Headron's own tracked files |

## May this branch merge?

`headron review` answers pass, block or inconclusive. It adds no checks of its own: it joins the
[change check](CHANGE-SHAPE.md) (`change.verify`) over the branch and a verify receipt for the same head.

```bash
headron verify --base origin/main --receipt verify.json
headron review --base origin/main --checks verify.json --receipt review.json
```

- **block**: a finding nobody declared in a `Weakens:` trailer, a FAIL check, or a checks receipt that does not verify.
- **pass**: every rule held over every file it read, and the receipt PASSED for this base, this head and these bytes.
- **inconclusive**: anything else. A check that did not run, an unread file, or a receipt for another commit is never a pass.

`--verify` runs the checks itself. The `headron.review/1` record is bound to both commits and the tree's input
digest, and its `evidence_digest` covers every other field: `headron review --audit review.json` refuses
an edited record. The exit code is 0, 1 or 2, as verify's.
A proof agent's own contract is checked against the capability registry the same way: [AGENT-CONTRACT.md](AGENT-CONTRACT.md).

In the [GitHub Action](CONSUMING.md#as-a-github-action), `command: review` does both steps against the pull
request's base and writes one line per reason to the job summary. The checks run the pull request's own code,
so start it from `pull_request`, never `pull_request_target`, with a read-only token and no stored credentials:

```yaml
on: pull_request
permissions:
  contents: read
jobs:
  review:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@<sha>
        with:
          fetch-depth: 0                # the base commit must be here to diff against
          persist-credentials: false
      - uses: HLIntel/Headron@<tag>
        with:
          command: review
```

## Evidence for external executors

Keep the expected receipt ID on a trusted channel separate from the file.
The [standalone checker](../scripts/receipt.py) can require both identity and outcome.

```bash
python scripts/receipt.py verify "$receipt" --expect-id "$expected" --expect-verdict PASS
```

Plain verification accepts intact failure reports. For signer authentication add
`--signed-by "$identity" --trust "$signers"` and, when applicable, `--revoked "$revocations"`.
Check the expected input, policy and required gates against the [contract](SPEC.md).
A signature identifies the signer. Execution still requires an independently trusted runner or replay.

Local ledger events recorded on a topic branch are linked to a task. By default the task is that branch,
hashed with a random salt kept on this machine, and the landing replay of the branch shares it. Events
recorded on a default branch, on a detached checkout or outside a repository get no task.
To track something finer, set `HEADRON_TASK_ID` to a fresh random identifier and keep it across retries
and landing. The ledger hashes it too, without the salt, so avoid names and prompts that can be guessed.
`events_by_task_source` counts `lane` and `declared` events separately.
Use `--receipt` during verification to link the verification event to the portable record.

Read `python scripts/agents.py --field` as [aggregate observations](../scripts/fieldstats.py).
`verify_recent_planted_suite` counts explicit states by timestamp. Only actual passes and failures
enter the failure rate. Check `last_ts` and `executed` before interpreting it.
`verify_task_costs` includes retries of full verification for tasks whose latest full run passed.
Each mean includes only tasks measured on every attempt. CPU covers the process and waited children
where supported. Missing observations remain unknown. Executors can use this history to prioritize
work. It grants no permission to skip a required gate.
