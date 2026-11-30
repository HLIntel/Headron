# Change shape — one feature in one place, judged by the base

What it costs to change Headron, measured, and the design that lowers that cost **without
letting a diff lower its own bar**. Every move below carries the line that says how the base
commit still judges it. A move with no such line is rejected, not deferred.

## Measured (main, at v3.64.0)

| measure | value |
|---|---|
| tracked files · flat `scripts/*.py` · of them tests | 649 · 249 · 86 |
| Python lines in `scripts/` | about 74k; docstrings and comments 12% *(measured at v3.64.0)* |
| files within 8 lines of the 1000-line code cap | 8 (`branchstate`, `atlasgen`, `headron_mcp`, five `*_test`) |
| `atlas.yaml` | 6378 lines, about 50 top-level sections; `agent_failure_modes` alone about 1170 *(measured at v3.64.0)* |
| files per commit, last 384 commits | median 4, p90 16 |
| share of those commits touching | README 52% · `.agent/facts.json` 47% · `agreement.lock` 32% · `atlas.yaml` 31% · `testgroups.py` 26% · `MODULES.md` 17% *(measured at v3.64.0)* |
| commits touching at least one generated file | 65% *(measured at v3.64.0)* |
| files one new instrument touched (the weakening gate) | 17 |
| concurrent lanes this week that conflicted | 3 of 5, every conflict on a central registry or a hand-measured pin |

**Diagnosis.** The cost is not in the code. It is in four shared surfaces every change must
edit: central registries (`PLANTED_GROUPS`, the instruments roster, `atlas.yaml`), case pins
measured by hand per shard, generated files carried in every commit, and a line cap met by
squeezing a file under 1000 instead of splitting it along a boundary. Two lanes that never
touch the same code still collide on those four.

## The constraint the obvious fixes break

The naive moves are self-registration (a module registers its own guard) and derived pins (the
suite counts its own cases). Both make an addition touch one place, and both make a removal
silent. Deleting a self-registering module deletes its registration, and no list notices. A pin
the head computes falls with the cases the head deleted. That is the edit the weakening gate (an open lane, not yet
on main) exists to refuse: a diff that drops an enforcer and the check that would have noticed.

## The principle

**Authors declare beside their code. The base's copy computes the inventory and compares it
with the head's.** An addition is free. A removal is a finding, and it passes only with a
`Weakens: <finding> — <reason>` trailer that a reviewer reads. The judge is the base's copy of
the inventory code, run against the head as data. That keeps enforcement where the agent under
review cannot rewrite it, and it removes the shared files that agents collide on.

This is consistent with the evidence read for this page. Repository context files mostly add
cost, while instructions inside them are followed (arXiv 2602.11988), and verified norms beat
prose (2610.07757). So the fix is checked declarations, not more overview text. A deterministic
architecture graph improves agent accuracy and time (2601.10112), so the inventory should be a
graph a tool computes, not a page a person maintains. Cleaner code leaves pass rates unchanged
but cuts tokens and revisits (2605.20049). Agents erode structure over iterations, and guidance
lowers where they start but not how fast they erode (2603.24755). Volume predicts that decay
(2605.02741), and architectural rules need a linter to hold (2512.04273). Erosion is therefore
stopped by a check, not by a better starting state.

## Moves

| # | move | the base still judges it by | hotspot it removes |
|---|---|---|---|
| 1 | **Pin the planted total, derive the split.** Keep one exact `GUARDS_CASES`; drop the per-part `GUARD_PARTS`. `micro_shreds` already deals the groups; the land sums both parts and compares the sum with the total | `pin/` in the weakening gate already sums the tuple, so a lowered total is still a finding. The total stays exact; a `>=` pin would itself be a weakening | `testgroups.py`; every shard-split conflict this week |
| 2 | **Planted groups declare themselves.** A `*_test.py` carries `PLANTED = True`; the group list is the sorted glob, not a 48-name tuple | the base computes the list at both refs; a group present at the base and absent at the head is `group/<name>` | `atlas_guards_test.py` line 22 |
| 3 | **Co-located manifests.** Each domain keeps its failure shapes, instruments and invariants in a manifest beside its code; `atlas.yaml` becomes the generated union | the weakening gate reads the union at both refs, so `row/` and `enforcer/` findings are unchanged | `atlas.yaml` |
| 4 | **Generated files leave the lane.** A lane commits sources only; CI regenerates and fails on a diff (`index --check`); one post-merge commit refreshes the rendered copies | the base's generator runs in CI; a lane that edits a generated file by hand fails the check | the generated-file share above; facts, README blocks, `MODULES.md`, `agreement.lock` |
| 5 | **Domains with an enforced import graph.** `scripts/` becomes bounded packages; `importgraph_test` gets the allowed edges; the line cap stays until the boundaries exist, then becomes the second rule | a new edge across a boundary is a finding computed from the base's allowed-edge table | the eight files squeezed under the cap |
| 6 | **Decision records.** Every gate, guard and land emits one JSON line: input digest, rule, verdict, base ref, reason. "Why was I refused" becomes a query, not a re-run | records are output, never input; a missing record for a gate that ran is NOT RUN | debugging by re-running 20-minute lands |

**Order:** 1, 2, 4, 3, 5, 6, one lane each. Move 1 is first because every open lane touches
`testgroups.py` today. Move 2 removes the next shared line. Move 4 removes most of the
remaining collisions before move 3 moves the large file. Move 5 needs the manifests in place.

## From a reference repository

[rea](https://github.com/morluto/rea) is an MIT-licensed TypeScript agent tool whose own rules
are machine-checked. We read its AGENTS.md, CONTRIBUTING.md, its `scripts/verify` guards, its
testing guide and its error contract, and kept four mechanisms. Each one was adapted so that the
base still judges it.

| # | move | taken from rea | the base still judges it by |
|---|---|---|---|
| 7 | **One file per pin and per counted baseline.** No two guards share a file, and each file has one canonical serialization | rea keeps one `baselines/<key>.json` per guard, so changes to different guards never edit the same file | the weakening gate reads each file at both refs. A Headron pin may only rise; a bug-shape count may only fall. rea reads its baseline from the head, so a diff can raise it, and here that rise is a `baseline/<key>/<path>` finding. This supports move 1 and does not replace it: two lanes that add cases to one group still collide |
| 8 | **Counted bug shapes with reason markers.** A shape with one owner is counted per file. A file may not gain copies. An exemption needs a `# <shape>: <why>` comment on the line | rea counts `?? 0` on optional facts, ad-hoc abort reclassification and fixed ceilings, and exempts an instance only with a reason marker | the counts and markers are read with `ast` and tokens, never by running the head. First shape: a production `except …: pass` with no reason (14 of 19 sites, measured at v3.64.0) |
| 9 | **One output envelope.** Every gate prints `{tool, verdict, code, category, retryable, facts}` under `--json`, against one JSON Schema and one code registry, with a test that every gate-type script emits it | rea's errors carry a tagged code, a category and a retryable flag. Its schema and CSV registry are tracked and checked for freshness, and its tests assert codes, never prose | a gate that prints no envelope is NOT RUN. Coverage today: 59 of 248 scripts take `--json` (measured at v3.64.0) |
| 10 | **Unknown is not absent.** A value that failed to load or parse stays unknown. It is never read as zero, empty or "no rule", and two owners never decide the same thing | rea: "record unknowns explicitly; do not turn them into 'none'" | move 8 counts the swallow. The loader that drops a bad pattern at run time and the check that refuses it at check time become one function. First site: `scripts/decide.py` command patterns. Their cache is also never filled, so every call recompiles them |

**Where Headron is already ahead**, so this section is not a wish list:
- Every production `subprocess.<fn>` call passes a `timeout`. Popen and aliased imports were not
  counted (measured at v3.64.0).
- Each broad `except BaseException` carries a reason.
- YAML loads only through `SafeLoader` subclasses.
- The mutant tables are pinned. rea's stryker run has no break threshold.
- The weakening gate in review reads both commits as data and runs from the base.

**Move 4, sharpened by rea.** rea commits none of its generated catalogs. CI validates them and
keeps them as artifacts. Headron cannot ignore AGENTS.md, CLAUDE.md or llms.txt, because a
clean clone needs them. So the split is by volatility:
- The glance counts and `.agent/facts.json` go to one CI-checked file that no lane commits.
  These are the counts that drifted on every land this week.
- The discovery files stay tracked and lose their volatile counts.

**Test selection: feedback only.** rea selects a pull request's tests from its import graph and
backs that selection with scheduled full sweeps. Here a selector computed by the head would let a
diff narrow its own tests. So a selector may run only from the base's copy, as early feedback,
and the full suite stays the land gate. Land wall time is unmeasured, so no speed gain is claimed.

## Rejected

- **A human readiness declaration on each pull request (rea).** The lanes here are run by agents.
  What a declaration would record is the base's verdict, which move 6 already records.
- **A build-graph lock (rea).** There is no build graph. The slot queue already serializes lands.
- **Self-registration with no base inventory.** It makes deletion silent (see above).
- **Pins the head computes, or `>=` pins.** Either one lets a diff lower its own bar.
- **Raising the 1000-line cap.** The squeezing is the symptom; boundaries are the cure (move 5).
- **More overview prose for agents.** The evidence above says it adds cost, not success.
- **A second environment-scrubbing path in the land.** One mechanism pins `HEADRON_ROOT` to the
  gate's own checkout; a parallel scrub would be a duplicate system.

## Open for the maintainer

- The instrument ratchet: the weakening gate is a 96th instrument against a declared 95. Raise
  it, or name the instrument it replaces.
- Whether a hosted `pull_request_target` workflow runs the base's judge, and whether it is a
  required check.
- Move 4's post-merge refresh commit: it is a bot write to the default branch.
