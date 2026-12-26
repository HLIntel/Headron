# Change shape — one feature in one place, judged by the base

How a change to Headron stays small **without letting a diff lower its own bar**. Every move
below says how the base commit still judges it. A move with no such answer is rejected.

## The problem

Measured at v3.64.0, most of the cost of a change was not in the code. It was in four shared
surfaces that unrelated branches all had to edit: central lists, case counts measured by hand,
generated files carried in every commit, and files squeezed under the line cap instead of split.

The obvious fixes are a module that registers its own guard and a suite that counts its own
cases. Both make an addition touch one place, and both make a removal silent: deleting the module
deletes its registration, and the count falls with the cases the diff deleted.

## The principle

**Authors declare beside their code. The base's copy of the checker compares the inventory at
both commits.** An addition is free. A removal is a finding, and it passes only with a
`Weakens: <finding> — <reason>` trailer that a reviewer reads. `scripts/weakening.py` does this:
it reads both commits as data and never runs the code under review.

The published evidence points the same way:

- Context files mostly add cost, while the instructions inside them are followed (arXiv 2602.11988).
- Verified norms beat prose (2610.07757), and architectural rules need a linter to hold (2512.04273).
- A computed architecture graph improves agent accuracy and time (2601.10112).
- Cleaner code leaves pass rates unchanged but cuts tokens and revisits (2605.20049).
- Agents erode structure over iterations (2603.24755), and code volume predicts it (2605.02741).

So erosion is stopped by a check, not by more overview text or a better starting state.

## In place

| move | how the base still judges it |
|---|---|
| One count per planted group; the totals are derived (`GUARD_PARTS`) | the weakening check sums the rows, so a lowered total is a finding |
| One list of planted groups: the keys of `GUARD_PARTS` | a dropped group lowers the sum |
| Layers with checked imports (`atlas.yaml/layers`), one module per line | an import against the declared order fails the contract check |
| Tests no other step starts are found, not listed (`orphans.py --run-rest`) | a test that nothing runs fails the gate |
| Published names and JSON fields held against the merge-base (`surface.py`) | a removed or redefined name is a finding |

## Proposed

Four of these are adapted from [rea](https://github.com/morluto/rea), an MIT-licensed TypeScript
agent tool whose own rules are machine-checked.

| move | how the base would still judge it |
|---|---|
| **Manifests beside the code.** Each domain keeps its failure shapes, instruments and invariants next to its modules, and `atlas.yaml` becomes the generated union | the weakening check reads the union at both commits, so its findings do not change |
| **Generated files leave the topic branch.** A branch commits sources only, and one commit after the merge refreshes the rendered copies. AGENTS.md, CLAUDE.md and llms.txt stay tracked, without volatile counts, because a clean clone needs them | the base's generator runs in the check; a hand edit to a generated file fails |
| **Decision records.** Every gate, guard and merge emits one JSON line: input digest, rule, verdict, base, reason | records are output, never input; a missing record for a gate that ran is NOT RUN |
| **One file per count (rea).** No two guards share a file, and each file has one serialization | the weakening check reads each file at both commits. rea reads its baseline from the head, so there a diff can raise it |
| **Counted bug shapes with reasons (rea).** A file may not gain copies of a shape; an exemption needs a `# <shape>: <why>` comment on the line. First shape: `except …: pass` with no reason | counts and comments are read with `ast` and tokens, never by running the head |
| **One output envelope (rea).** Every gate prints `{tool, verdict, code, category, retryable, facts}` under `--json`, against one schema | a gate that prints no envelope is NOT RUN |
| **Unknown is not absent (rea).** A value that failed to load stays unknown, never zero, empty or "no rule" | the counted shape above finds the swallowed error |

**Choosing tests is feedback only.** A selector computed by the head would let a diff narrow its
own tests. A selector may give early feedback, and the full suite still decides the merge.

## Rejected

- **Self-registration with no inventory at the base.** It makes deletion silent.
- **Counts the head computes, or `>=` counts.** Either one lets a diff lower its own bar.
- **Raising the 1000-line cap.** Splitting along a boundary is the cure.
- **More overview prose for agents.** The evidence above says it adds cost, not success.
- **A human readiness declaration on each pull request (rea).** The base's verdict already says it.
- **A build-graph lock (rea).** There is no build graph, and the slot queue already serializes merges.
- **A second environment-scrubbing path.** One mechanism pins `HEADRON_ROOT` to the gate's own checkout.

## Open for the maintainer

- Whether a hosted `pull_request_target` workflow runs the base's checker, and whether it is required.
- The refresh commit after a merge is a bot write to the default branch.
