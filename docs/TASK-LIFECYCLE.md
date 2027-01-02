# A task, start to proof: `.headron`, `.head`, `.ron`

The language is in [HEADRON-LANGUAGE.md](HEADRON-LANGUAGE.md); the bundle format in
[its own section there](HEADRON-LANGUAGE.md#what-a-finished-program-carries-the-ron-bundle).

A `.headron` program is what a person writes. A `.head` is that program opened at one commit, and a `.ron` is the
proof that answers it. Nobody writes either by hand.

```bash
headron plan <file> --change source_change --headron --objective "<done when>" > ../<program>.headron   # write one, outside the tree
headron head ../<program>.headron                       # open it: writes a .head and prints the next commands
headron verify --base <start> --change source_change --receipt ../verify.json   # work committed: `head` printed this line, commit included
headron ron <task>.head --run --receipt ../verify.json  # close it: runs the owed gates and packs a .ron
headron ron <task>.head --run --usage spent.json        # the same, holding what the model host spent to the budget
headron ron <bundle>.ron                                # verify it: does the proof answer the .head inside
headron ron <bundle>.ron --reproduce                    # the same, and run its checks again here
```

| file | holds | asks |
|---|---|---|
| `.head` | the compiled contract, the starting commit, the gates and checks owed, the files to read by digest, the lessons, the Mind route | what must be true when this is done? |
| `.ron` | that `.head`, the changed files, each gate's own output, receipts and other evidence | was it, for exactly this commit? |

Any command that reads a task contract also reads a `.head`: the runner, the sandbox and the obligation ledger. Closing
refuses a dirty tree, a file outside the scope, a gate that fails and a receipt measured on another commit, and then
writes nothing. Verifying refuses a bundle whose own digests all match but which drops an owed gate, closes another
`.head` or offers a record of a different command. A gate no tool can answer, such as reading the diff, is printed as
`no check`: that part is
still a person's.

**What the proof rests on.** An intact bundle is not a correct change, and whoever wrote one can recompute every digest
in it. So each obligation says what kind of evidence it has, strongest first:

| evidence | means |
|---|---|
| `reproduced` | `--reproduce` ran the check again in this checkout, on the bundle's own tree, and it passed |
| `ran` | the bundle holds that command's output, on that tree, with exit code zero, by its writer's word |
| `receipt` | a `headron verify` receipt on the closed commit, under the policy the task was opened with |
| `supplied` | a file someone added; nothing checks that it shows what the obligation states |
| `claimed` | something said (`--claim`), by a model or a person; it proves nothing and is refused as proof |
| `unresolved` | nothing yet |

A signature is reported apart, since it says who and not what: with `--signed-by` and `--trust`, `ran` is that signer's
word. All of a run's checks share the contract's one budget of time, output and commands. Each
record keeps when its check ran, a digest of everything it printed and how it was contained. Reproducing reads what the
change owes from the checkout and not from the bundle, so a writer who left out a
changed file or a gate is found too. It runs the repository's own checks, as reviewing any change does.

**What it cost.** A contract may cap `input_tokens`, `output_tokens` and `cost_microusd`, which the model host spends
and this tree cannot count. `--usage` takes the host's report as a JSON object of those names. Over a ceiling, closing
is refused and nothing is written; within them, the `.ron` keeps the report as `usage`, and verifying holds it to the
`.head`'s budget again. A cap the host said nothing about is listed as not checked. It is the host's word, like a claim, and it proves no obligation. Spent over proven tasks, it
is what one verified task cost.

**A second word.** A signature proves that a key signed, not that anything ran: an agent on the same machine as the key
can sign what it likes. The stronger form is someone else running the checks again and signing what they saw:

```bash
headron ron task.ron --reproduce --attest review.json --key ~/.ssh/reviewer          # the reviewer
headron ron task.ron --attested review.json --signed-by reviewer --trust signers     # anyone
```

The bundle does not change. `review.json` is an [in-toto](https://github.com/in-toto/attestation) Statement with the
public `test-result` predicate: the commit, the digests it was tested against, and what passed. It is refused for any
other bundle, and the reader is told when its key is the bundle's own. Without `--key` it is the plain Statement. Its
signature is an SSH one, so `ssh-keygen -Y verify` checks it and a stock DSSE verifier does not.

**Nothing moves underneath a task.** A `.head` names the digest of the policy its receipts are judged by, and closing
is refused once that policy differs: another release, or an edited `.atlas.yaml`. A `.head` is never rewritten. Progress
is a checkpoint beside it: `headron ron <task>.head` without `--run` packs an open `.ron`, and another agent or machine
goes on from the `evidence/task.head` inside. A `.head` written before policies were recorded still opens and closes.

**What to read, and what changed.** A `.head` carries `reads`: the target's parts, what they call, what calls them and
what the objective's words find, as line ranges and digests. `headron head <task>.head` prints those parts where they
stand now, so whoever takes the task over is not sent to lines that have moved. A closed `.ron` carries `parts`: each
part the change added, changed or removed, and each part it left alone that calls one of them. That is where a reviewer
starts. `--reproduce` works it out again and refuses a bundle whose list differs. A call is matched by name, so one made
through a variable is not listed.

**One compiled graph.** Opening a task compiles its contract into the commands that must run, in order, and what no
command answers; the `.head` carries that plan as `graph`. A task whose contract forbids a command it needs, or allows
fewer than it needs, could never close, so it is not opened. Closing compiles the plan again on the finished files and
runs it, then runs what the other changed files owe on the same budget. The `.ron` keeps that run, and names its plan,
its program (the graph with its file contents) and its evidence by digest. Verifying refuses a run that did not pass,
that is not the one named, or that leaves out something the plan had a command for; `--reproduce` compiles the program
again and refuses another one. A task to create a file has no graph until the file exists.

**A task and its contract stay linked.** A program, its `.head`, its obligation ledger and its `.ron` share one
`contract_id`, worked out from the contract each time, so no stored copy can disagree. Closing is refused when the
`.headron` was edited after it was opened, and a ledger refuses any contract but the one it was bound to. A `.ron` with
no `.head` still verifies, prints `UNLINKED` and exits 3, since nothing in it says what was asked.

**Mind.** `headron mind --micro head.verify <task>.head` tells an agent whether to start: ok, refused (not intact) or
unknown (a guide it names has changed since). `ron.verify` answers the same way for the proof. For the hosted Mind,
the `hosted` entry in a `.head` is ready input for `prepare_task`, and `next_step` in `headron ron --json` is ready input for
`next_step`. Both hold declared names, gate outcomes and a commit, never a path, the objective or code, and nothing
sends them by itself.

**The modules.** A design receipt given with `--receipt` travels in the bundle and is checked by the design module; it
proves no obligation, since it covers a surface and not the change. The Obsidian plugin verifies both files.

## From a program to the graph that runs

```bash
headron compile <program>.headron --graph    # the checked graph, or every reason this program could never finish
```

The contract says what is allowed and what is owed. `--graph` lowers it to `headron.graph/1`, the one program format
[chiplet.py](../scripts/chiplet.py) checks and runs: the scope first, then each command the required gates need, then one step that
holds only when every one passed. A command that answers two gates runs once, and `covers` names both. It runs nothing.

What would fail is refused here instead: a gate whose command, path or effect the contract does not allow, or more
commands than its budget. `open` lists what no step can answer, such as reading the diff; while it is not empty, a graph
that holds has not proved the task.

**One identity.** A contract is named by its task id and `agentpolicy.contract_id`, which stays the same when the
contract is opened at a commit or run. The graph's first step holds both, and a graph handed to another contract is
refused before any gate runs. Approvals and run receipts use `agentpolicy.contract_hash`, which also covers the commit.

**Planned, then run.** `headronir.plan` is the part of the graph a `.head` can hold before the edit: each command and
what it answers, under a digest that does not depend on what the target file says. `graphrun.execute` runs the graph on
the finished tree under one budget and returns the plan's digest, the graph's, one over every answer, and each step. A
task may gain a command on the way, but `headronir.lost` names any it lost. The verdict is `pass` only when every
command answered; one refused, stopped, missing or blocked makes it `incomplete`, which is not `fail` and not a pass.

`ops` gives each step its operation by number. A number never changes meaning. An operation settled at `compile` has no
step in the graph, and one settled at `close` belongs to `headron ron`.

<!-- BEGIN generated: headron-operations (python scripts/atlas.py index --write) -->
| code | operation | settled at | by |
|---|---|---|---|
| `0x01` | `resolve_scope` | run | agentpolicy.scope_verdict |
| `0x02` | `load_contract` | compile | headronlang.load_contract |
| `0x03` | `check_permission` | compile | agentpolicy.command_verdict and agenteffects.effect_verdict |
| `0x04` | `execute_verification` | run | the gate's own command, from gatesteps.steps |
| `0x05` | `compare_state` | run | the chiplet comparisons, check:< to check:> |
| `0x06` | `validate_evidence` | close | ronbundle.verify and taskproof.answers |
| `0x07` | `evaluate_obligation` | close | obligations.standing |
| `0x08` | `route_repair` | run | failurelog.diagnose, on the output of a failed gate |
| `0x09` | `refuse_progression` | run | chiplet.run_program, which blocks every step that needs a failed one |
| `0x0A` | `finalize_receipt` | run | check:all over every step's answer |
| `0x0B` | `hold_invariant` | run | the `change.` microprogram the step names, from the contract's base commit |
| `0x0C` | `read_number` | run | a number in a JSON file this run wrote, or a committed one the change left alone |
| `0x0D` | `compute_value` | run | a domain's routine, from the typed domains part (role `domains`) |

| refusal | means |
|---|---|
| `contract` | the contract itself is not valid; nothing after it was read |
| `target` | the program names no target that is a file here, so no gate has a file to answer for |
| `permission` | a required gate runs a command, reaches a path or has an effect the contract does not allow |
| `budget` | more commands must run than `tool_calls` allows |
<!-- END generated: headron-operations -->
