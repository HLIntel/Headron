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

## Rejected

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
