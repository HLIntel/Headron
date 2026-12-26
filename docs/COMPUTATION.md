# Computation direction, architecture, and verification runtime

## Goal and current boundary

Turn a structured request into typed input, selective deterministic computation, and a compact result with cryptographic evidence and explicit limits. Version program definitions with the repository; expose approved capabilities through existing agent interfaces. A server process is still required, and a repository link alone does not execute code.

The [microprogram registry](../scripts/microprogram.py) dispatches named operations. [Finance and reconciliation](FINANCE.md) demonstrate decimal calculations, reference lookup, and cross-domain record comparison. The quantitative analysis profile declares expected checks; it does not enforce them. [Verification](VERIFY.md) describes existing gates and their scope. The computational architecture establishes verifiable execution, bounded capacity scheduling, and machine-readable evidence without mandatory cloud dependence.

## The execution pipeline: task to proof

Deterministic change verification coordinates four sequential phases:

1. **Owe (`headron plan <file> --change <kind>`)**
   Extracts semantic requirements from the task description and binds them to matching contracts and gate obligations. The caller learns what checks the change owes before modifying repository state.

2. **Check (`headron verify --receipt verify.json`)**
   Runs required gates across changed surfaces. Verification distinguishes four honest verdicts: `pass`, `fail`, `skip`, and `not run`. Results bind to the repository tree, input digests, and execution policy, writing a verifiable machine-readable receipt.

3. **Seal (`python scripts/ronbundle.py pack <task> out.ron --receipt verify.json`)**
   Packs the task specification, artifact changes, execution telemetry, and verification receipt into an immutable digest-addressed [.ron bundle](HEADRON-LANGUAGE.md#what-a-finished-program-carries-the-ron-bundle). Tampering with artifacts or receipts invalidates the bundle hash.

4. **Trust (`python scripts/ronbundle.py verify out.ron`)**
   Downstream systems, automated pull request queues, and secondary agent runtimes act only after validating the cryptographic bundle signature, base commit binding, and required pass verdicts.

## Deterministic computation graph (`compute.compose`)

The registry exposes `compute.compose`, a versioned execution graph whose variance nodes feed reconciliation nodes:

- **Topology validation**: Validates node identifiers, declared dependencies, metrics, currencies, and evaluation intervals prior to execution.
- **Preview and bounds**: Previews referenced variances during validation and refuses inputs exceeding declared operational thresholds.
- **Traceability**: Results preserve intermediates, topological execution order, and caller-supplied source references; unmatched keys remain explicitly unmatched.
- **Contract disclosure**: `compute.contract` returns machine-readable outer request schemas for financial reconciliation, variance calculation, and graph composition.

$$\Delta_{\text{reconciliation}} = \sum_{i \in \text{ledger}} v_i - \sum_{j \in \text{statement}} v_j = 0$$

Conservation invariants must balance to zero variance; non-zero differences fail verification closed and report unlinked items.

## Multimodal artifact ingestion and domain workflows

The verification runtime evaluates heterogeneous artifacts without widening token consumption or risking prompt pollution:

| Domain | Ingestion format | Deterministic check mechanism | Verification output |
|---|---|---|---|
| Engineering & CAD | Vector geometry, parameter tables, STEP/DXF | Bounded bounding box, collision envelope, coordinate invariants | Metric tolerances and geometric checks |
| Numerical & Physics | Mathematical models, formulas, matrix transforms | Unit conservation, dimensional analysis, stability bounds | Invariant proofs and convergence limits |
| Financial & Audit | Spreadsheets, transactional ledgers, reconciliation feeds | Decimal balance checks, double-entry equality, variance limits | Zero-discrepancy receipts |
| Document & Slides | Technical briefs, presentation decks, formatted briefs | Structural hierarchy, style token bounds, reading order | Layout audit metrics and format conformance |
| Medical & Laboratory | Clinical datasets, structured time-series, telemetry | Schema validity, range assertions, anomaly bounds | Bound assertion logs |
| Agent Visual State | Viewport renderings, layout audits at fixed widths (375 px) | Zero horizontal overflow, tap target minima, alt attributes | DOM layout audit JSON |

Visual progression over agent turns is verified by numerical layout audits and DOM geometry checks, avoiding lossy image re-encoding.

## Confidential information protection and authority tiers

Repository contents, external data, and generated agent programs remain untrusted until verified:

| Tier | Passport authority | Permitted scope | Boundary enforcement |
|---|---|---|---|
| Level 1 | Discovery Passport | Read-only MCP, catalog inspection, static guidance | No mutation authority; read-only responses |
| Level 2 | Workspace Passport | Repository hooks, local verify, reversible hygiene | In-repo changes only; out-of-tree writes refused |
| Level 3 | Enforcement Boundary | CI enforcement, sealed .ron execution, merge | Signed cryptographic receipts with zero unrun checks |

- **Level 1 (Discovery Passport)**: Read-only access to contracts, manifests, and documentation. No permission to mutate code or issue plan unlocks.
- **Level 2 (Workspace Passport)**: Local execution of verification gates and reversible hygiene fixes. Out-of-tree writes and unverified credential reads are refused.
- **Level 3 (Enforcement Boundary)**: Cryptographic signing, pull request gate enforcement, and branch merge. Requires verified check passes.

Token redaction, environment scrubbing, and proxy sanitization prevent secrets from escaping the sandbox during execution.

## Memory architecture and continuous learning

Recurring mistakes become automated enforcement guards:

1. **Intake and Ledger Recording**: Every failed gate registers its failure mode and input shape in the repository failure ledger.
2. **Defect Promotion**: A defect observed twice across sessions must receive a dedicated automated guard, proven by a planted defect test that fails when the guard is absent.
3. **Capacity-Aware Execution**: The scheduler prioritizes merge operations over speculative background work, throttling concurrent processes by observed machine capacity and idle cycles rather than static thread counts.
4. **Context Compaction**: Targeted repository routing delivers the obligations a file owes without whole-tree ingestion, reducing agent context requirements while preserving complete evidence.

## Incremental computation: recompute only what moved

Every derived answer in the engine is keyed on the identity of its inputs, never on a name, so an unchanged input costs a lookup and a changed one costs exactly one recompute. Each layer is keyed on what it reads:

| Layer | Key | Where |
|---|---|---|
| file text | stat stamp (mtime, ctime, size, inode), held once the file's clock has moved on | `atlascore.text_of` |
| parsed YAML | blake2b of the text | `atlascore.strict_yaml` |
| what a Python file defines, imports, calls and names | sha256 of the text + the deriving code | `syntaxfacts.facts` |
| gate verdicts | git tree id of a clean checkout + gate argv | `branchstate.clean_checkout_errors` |
| full local-ci replay | git tree id + the replay entry point | `cilocal.replay_once` |

**One contract for a kept answer.** `contentcache` owns how an input is identified and when a kept answer may stand in for work: the key names every input and the code that derives, content decides and never a clock, a doubtful entry is a miss, and a verdict is refused. An answer that comes from an object in memory hangs on that object and has no key at all; `contentcache_test` refuses a module that keeps a cache by hand. `verifyinputs`, `impact`, `atlasindex`, `decide`, `headronlang` and `syntaxfacts` ask it. `verify --fresh` reads no kept fact. Gate verdicts stay in the stores above, which also bind the tool, the environment and the tree.

**The racy window follows the clock.** A stamp only stands for a file's bytes once a later write would get a later stamp. A stamp with sub-second digits comes from a clock no coarser than a kernel tick, so it is held after 50 ms. A whole-second stamp waits the full two seconds (`atlascore.settled_after`). A flat two-second window sized for the coarsest clock made every plant and restore of `atlas.yaml` un-cacheable for two seconds, and one core shard paid 123,961 re-reads for it.

**Every layer that judges a tree reads the same verdict store.** The gate cache once covered the clean-checkout gates but not the full replay behind them, so a push refused after a green 574 s replay re-ran the whole matrix on the identical tree at the retry, and the pre-push hook ran `fast` a third time in the landing worktree's own venv. The replay now keys on the tree, and the hook admits the exact commit the replay passed (`ATLAS_REPLAYED`) without re-gating it (`a_passed_verdict_recomputed_on_identical_content`).

**The rule for a new instrument:** read through `text_of` / `read` and parse through `strict_yaml`. A loader that bypasses them pays items × parse, gives correct output, and stays invisible until a profile shows it (`a_lookup_that_reparses_per_call`). The parse budget (`atlas_guards_test.parse_budget_cases`) and the read budget (`edge_cases_test.shared_read_cases`) each fail with their cache planted off.

## Verification compression (PROPOSED)

Status: direction under review; nothing below is built or measured unless a source line says so.

**Compress the cost of establishing a correct outcome, never the evidence for it.** The objective is minimum sufficient verification: given required obligations O, evidence already held E, and available checks G with cost C(g), choose the cheapest S ⊆ G such that E ∪ E(S) establishes every o ∈ O. The implication relation comes only from explicitly declared, versioned rules; a check is never skipped because another one looks similar or has a similar name. Any required check left out is reported `NOT RUN`, never satisfied.

![A changed source recomputes its verification; unchanged sources reuse theirs; obligation coverage is re-evaluated](media/headron-evidence-reuse.svg)

**One identity foundation.** Reuse today is keyed by several related functions that answer different questions. They should share one typed representation of policy, gate semantics, toolchain identity, dependency closure, inputs and authority, each deriving its own key with a distinct hash domain, so a hardening fix (symlinks, lockfiles, interpreter chains) lands once and reaches all of them:

| Question | Where today |
|---|---|
| what a result establishes | `verify.proof_scope` |
| which environment and inputs ran a gate | `verify.gate_key` |
| which task node can be reused | `crosscache.compute_node_key` |
| what repository content was read | `verifyinputs.input_digest` |
| whether evidence still stands | `claims.standing` |
| what a receipt binds | `receipt.evidence_digest` |

![Only the changed file and its ancestors rehash; unchanged subtrees reuse their digests](media/headron-merkle-rehash.svg)

**Mechanisms, in priority order:**

1. **Canonical evidence identity** across the functions above.
2. **Dependency-scoped invalidation.** `crosscache.dag_invalidation_set` invalidates every passing gate whenever the tree id changes, while `verify.proof_scope` already knows finer declared inputs. Correctness condition: incremental verification of X plus a change equals fresh verification of the changed state, checked by differential tests against clean recomputation.
3. **Content-addressed (Merkle) input identity**, built on git object ids or validated snapshots, never on timestamps alone.
4. **Early cutoff for pure microprograms first:** downstream work reuses its result when an upstream recomputation yields an identical verified output. An unchanged interface does not prove unchanged behaviour, so gates come later, if ever.
5. **Proof subsumption by declared rule:** a receipt may carry a derivation (rule, rule version, source evidence) instead of a duplicate run. Needs a protocol extension and independent validation first.
6. **Sparse retrieval:** BUILT. `atlasindex.search` reads the posting lists of the query's own terms, from segments updated one changed file at a time. Recall at 5 against the TF-IDF scorer it replaced, over questions held out from tuning: recorded failures 0.24 to 0.45, instruments 0.23 to 0.94, commit subjects 0.47 to 0.90. `sweep_test.py` holds the floor and proves an updated index equal to a clean one. `knowledge` ranks the ledgers with the same formula, `bm25`: on held-out questions the right lesson is first 0.32 of the time, from 0.15.
7. **Capability lattice for authority:** effective authority is the intersection of host, project, task and agent grants; delegation only attenuates. The lattice defines authority, a host sandbox enforces it, receipts record observations. `effects.py` states it does not see work on threads or processes a program starts, so the three stay distinct.
8. **Cost-aware ordering** of independent gates by failure likelihood over cost, so a cheap failing check stops expensive ones early.

**Guardrails.** Mutation detection never falls; a consolidation keeps the original planted cases as regression evidence. A child policy or language declaration only adds obligations or refines them explicitly; it never silently weakens the parent. Compactness never justifies weaker verification.

**Checked claims** (against main at the commit that added this section):

- CONFIRMED: receipt states are `PASS`, `FAIL`, `NOT RUN`, `SKIP` (`receipt.STATES`); verify's `REUSED` maps to `PASS` for the same tree (`receipt.check_state`), so semantic standing and execution provenance are already partly separate.
- CONFIRMED: evidence standing is decided in `claims.standing`, not in `obligations.py`.
- CONFIRMED: tree-wide invalidation in `crosscache.dag_invalidation_set`, as described in item 2.
- Module and import counts come from `docs/MODULES.md` (generated); reduce coupling and duplicated semantics, not file count for its own sake.

## Ordered work

| Priority | Mechanism and next implementation | Evidence required to advance |
|---|---|---|
| Active | Finance, reconciliation, and graph share discoverable outer request schemas; operations retain detailed validation. | Nested cross-operation schemas, result schemas, and independent assumption review. |
| Active | The graph composes variance with reconciliation and validates declared dependencies and metadata. Extend only with explicitly typed edges. | Independent end-to-end examples, resource exhaustion, and partial-failure evidence; arbitrary code execution remains refused. |
| Next | Bind evidence and reuse to immutable identities: program, input, operator version, and relevant environment or external data identity. Refuse reuse when freshness is unverified. | Mutation cases for dirty files, changed inputs, and environment drift; compare reused results with clean recomputation. |
| Next | Capacity-aware execution slots: prioritize merge landings ahead of speculative discovery while respecting core budgets. | Measured queue latency, zero deadlocks, and verified slot release across concurrent agent sessions. |
| Measure | Compare retrieval, composition, and scheduling against unassisted baselines on representative tasks. Optimize only after collecting latency and failure metrics. | Repeatable baselines, held-out cases, uncertainty bounds, and regression thresholds. |

## Continuation

Next owner: extend the enforced contract to nested inputs and sealed outputs, then verify compatibility across multimodal artifact schemas. Maintain strict separation between open-source verification, local Harness execution, and hosted Mind services.
