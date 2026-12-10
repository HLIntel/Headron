# EPU and VPU: the execution/verification boundary

Status: proposed at contract 3.65.0. The first slice below waits on the owner's choice; nothing here is built yet.
Source: an outside architecture audit (not published here). Its claims were checked against Core
`origin/main` 9224359d and the execution engine's main branch. Labels: CONFIRMED (measured or read in
code), INFERRED (reasoned from code, not run), UNVERIFIED (not checked).

Both units are software boundaries on ordinary CPUs: not products, not chips.

- **EPU** (Execution Processing Unit) is the execution engine, a separate private repository. It covers
  task understanding, resource allocation, context processing, simulation, adaptive execution and
  procedure learning.
- **VPU** (Verification Processing Unit) is Headron Core, this repository. It covers claim validation,
  evidence processing, policy enforcement, invariant checking, receipt validation and failure detection.

## The rule

**The EPU proposes and learns. Core alone verifies.**

1. The EPU never decides whether its own output passed. It reads the verdicts and receipts Core produced.
2. The EPU learns only from outcomes it can re-verify from Core's receipt bytes. An outcome it cannot
   verify is not evidence.
3. A verifier inside the EPU is a reader of Core's contract, not a second authority. It passes Core's
   conformance fixtures or refuses.
4. Shared vocabulary is defined once, in Core: verdict states, claim labels, effect classes. The EPU
   imports or vendors it, with a drift test.

## VPU: what Core already has

| VPU duty | Core module | Status |
|---|---|---|
| claim validation | `scripts/claims.py`: labels, evidence, `validity_scope`, `rests_on`, transitive `revise` | CONFIRMED |
| evidence processing | `scripts/obligations.py` (obligation bound to proof), `scripts/taskimage.py` (task as a git commit) | CONFIRMED |
| policy enforcement | `scripts/agentpolicy.py` (six verdicts), `scripts/agenteffects.py` (effect kinds) | CONFIRMED. Trust labels on *data* are MISSING. `agentpolicy`'s `provenance` is language-pack provenance. |
| invariant checking | gates and mutation-tested guards behind `headron verify` | CONFIRMED |
| receipt validation | `scripts/receipt.py` (schema 2), `scripts/receiptsign.py`, `scripts/trustbundle.py` | CONFIRMED |
| failure detection | failure ledger (`headron failures`), `scripts/reflex.py` (diff and command classification) | CONFIRMED |
| model measurement | `scripts/judge.py` (Wilson bar, `calibrate`), `scripts/agentbench.py`, `scripts/multimodel_bench.py`, `scripts/model.py` (rules, teacher and student rungs) | CONFIRMED present. No EPU consumer exists (MISSING link). |

## EPU: roles, named by role

Module paths stay in the private repository.

| EPU duty | Counterpart | Status |
|---|---|---|
| task understanding | lane router: routes by role, never by model | CONFIRMED. Outcome ranking is off by default and reads the EPU's own memory store, not Core verdicts. |
| context processing | stdlib context distiller: signatures, types, complexity, security signals | CONFIRMED |
| simulation | relational code index, reactive DAG that marks nodes dirty and recalculates them, drift engine | CONFIRMED parts. A proposed-state overlay is MISSING. |
| adaptive execution | microprogram graph runner; tool gate (allow, ask or deny by command risk class) | CONFIRMED |
| procedure learning | append-only outcome record and memory store | CONFIRMED. No receipt link (MISSING). |
| verification reader | bundled `headron-proof` package: offline receipt verifier and trust-bundle copy | CONFIRMED. Out of date with Core (see overlap 1). |

## Overlaps worth a shared contract

| # | Core | EPU counterpart | Finding | Conformance test to add |
|---|---|---|---|---|
| 1 | `receipt.py` | bundled receipt verifier | **CONFIRMED (cross-run).** Core emits schema 2. The EPU verifier accepts only v1, so it rejects both receipt kinds Core emits today. It also digests NaN and Infinity, which Core refuses at parse and at digest. | Core-owned vectors in `scripts/receiptvectors.py`. Every verifier must answer each vector as labelled. |
| 2 | `trustbundle.py` | bundled trust-bundle copy | **CONFIRMED.** A copy already drifting. AST similarity: `build_trust_bundle` 1.00, `verify_trust_bundle` 0.89, `export_trust_files` 0.24. | One bundle plus its expected verify result in the same fixtures directory. |
| 3 | `claims.py` `LABELS` | EPU claim-label table and outcome `label` | **CONFIRMED.** Core's labels end in `UNCERTAIN`, the EPU's in `UNPROVEN`. A label valid on one side is invalid on the other. | The EPU asserts its labels equal Core's exported `LABELS`, or lists a named mapping. |
| 4 | `reflex.py`, `agenteffects.argv_effects`, `agentpolicy.command_verdict` | EPU command risk classes and tool gate | **CONFIRMED** overlap: three command classifiers with no shared class vocabulary. Disagreement is INFERRED, not measured. | A shared command corpus, each command with its expected effect classes, run by both sides. |
| 5 | `judge.py`, `agentbench.py`, `multimodel_bench.py` | router outcome ranking | **CONFIRMED** missing link: the EPU reads none of these. | After 1: an outcome record carries a receipt id, and ranking uses only records whose receipt verifies. |

Audit pairs rejected as contracts, so the proposal does not arrive twice:

- **`micrograph.py` vs the EPU graph runner:** both are DAG runners, but their node shapes differ (AST
  similarity 0.36) and they do different jobs. INFERRED low overlap.
- **`reflex.py` vs the EPU's reflex module:** the same name for different jobs (classification vs
  intent mapping). The real overlap is row 4.
- **`calculation.py`, `datakit.py`, `formula.py` vs the EPU compute engine:** data and finance computation
  vs code metrics, with no shared operation. The EPU could adopt `calculation.py`'s refusal contract
  later. Not a P0.
- **`adaptive.py` vs the router:** process selection for Mind vs lane selection. INFERRED already
  separate.
- **`taskimage.py` vs the outcome record:** procedure learning, which is P1.

## The audit's four P0 items, re-scored

The audit's order is kept. Effort is re-scored from the code; the audit scored all four Medium.

| P0 | Re-scored effort | Why |
|---|---|---|
| 1. Shared claim, evidence and dependency protocol | Medium-High | Core's half exists (`claims.py` registry, `revise`). The vocabularies have already split (overlap 3). A label-equality test is small. The full protocol (evidence references, validity and dependents across repositories) needs a schema design. |
| 2. Model capability profiling from verified outcomes | Blocked on 3, then Medium | Core has the measurement. Under the rule, the EPU may learn only from receipts it can verify, and today it can verify none of Core's current receipts. How much paired data exists is UNCERTAIN: `agentbench.py` describes its own arm as the one other benches mark NOT RUN. |
| 3. Consolidate receipt verification authority | Low for the first slice, Medium overall | This is a live correctness break (overlap 1), not a feature. Fixtures first; moving the EPU to v2 is a separate PR in its own repository. |
| 4. Separate trusted instructions from untrusted data | High | No data-provenance labels exist in `agentpolicy`, `agenteffects` or the EPU tool gate. Labels must flow through every data path, and they are enforceable only where Headron mediates execution. |

Build order: **3 → 1 → 2 → 4**.

## First slice, built

This slice is the conformance step of the public verification specification plan, not a parallel lane.

- `scripts/receiptvectors.py` stays the one source of receipt cases: 52 vectors, each labelled intact or
  with the class of rule it breaks, pinned by digest in `receipt_test.py`. Two vectors changed so that each
  breaks only its own rule: an overflowing float (`1e999`) joins the parse vectors, and "invented state" now
  carries counts, verdict and evidence consistent with its checks, so only the state rule refuses it.
  `misanswered(verify)` in the conformance test answers which vectors a verifier gets wrong, so any
  verifier can be scored by it.
- Stored fixture files were tried and dropped: they were a derived artefact that duplicated the pinned
  vectors, and their sha256 digests read as secrets to the commit guard.
- `scripts/receipt_conformance_test.py`: every vector answers as labelled, and 8 computation-receipt cases
  answer as expected: v2 ok, v2 refused and v1 intact; edited after sealing, a verdict the checks contradict,
  a status the verdict contradicts, `NaN` and `1e999` refused. Computation receipts stay outside `SPEC.md`,
  so their cases live in the test. `receipt_test.py` runs it in the planted suite.
- `scripts/receipt_conformance_mutants.tsv`: 13 rows, each weakening `receipt.py` in one way. All 13 turn the
  test red under `mutate.py` (CONFIRMED). `allow_nan=False` has no row: parsing refuses every non-finite
  number, so dropping it changes no verify result (INFERRED).
- Three verifier changes the cases forced:
  - an overflowing float such as `1e999` parsed to infinity and made `verify_bytes` raise from `canonical()`
    instead of returning a finding (CONFIRMED). Parsing now refuses it.
  - a v2 computation receipt's verification verdict and status are re-derived from its checks; before, a
    receipt whose checks failed could claim PASS and status ok.
  - a second check-state test after the shape check could never fire, so a mutant removing the first
    survived. It is gone.

**Follow-up, measured:** scored by `misanswered`, the EPU verifier agrees on 29 of 52 vectors and 5 of 8
computation cases. All 23 vector misses are schema 2 execution receipts: it expects v1 (20), or calls the
optional fields extra (3). It refuses all three intact computation cases: both v2 receipts call
`provenance` an extra field, and the v1 receipt has verification verdict None. Moving the EPU to v2 is the
next slice.

**Not in this slice:** moving the EPU to v2, and the specification prose.

## Not verified here

- The audit's external citations are all UNVERIFIED; none was checked. They are AgentRx, semantic
  entropy, conformal risk control, CaMeL, build-systems research, CEGIS, METR task horizons, and a
  preprint hosted on harness-hub.org.
- The audit labels its 40/25/20/15 workload split hypothetical. Nothing here measured it.
