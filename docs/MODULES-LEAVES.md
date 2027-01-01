# Module leaves

Part of [MODULES](MODULES.md). What each instrument proves is in [INSTRUMENTS](INSTRUMENTS.md).

<!-- BEGIN generated: module-leaves (python scripts/atlas.py index --write) -->
123 modules that at most one other module imports: 46 entry points that nothing imports, and single-use helpers. The shared ones are in [MODULES.md](MODULES.md); the import diagram is in [MODULES-DIAGRAM.md](MODULES-DIAGRAM.md).

| module | what it is | used by | imports | tested by |
|---|---|---:|---|---|
| ▃ [answercheck](../scripts/answercheck.py) | `headron mind --micro answer.check '<json>'`: the parts of a model's answer a machine can… | 1 | atlasparse, effects, microresult, packmanifest |  |
| ▁ [artifacts](../scripts/artifacts.py) | Artifact adapters: structured records and deterministic checks for office and archive files | 1 |  | [artifacts_test](../scripts/artifacts_test.py) |
| ▃ [atlascheck](../scripts/atlascheck.py) | The repository contract: every declaration check behind `headron check`, `headron invariants`… | 1 | agentpolicy, agreement, atlasgen, atlasinv, cidrift, commands, consumergates, contextcost, dateclaims, decide, declcheck, dirscope, entryglance, gateplace, identity, knowledge, linkcheck, packmanifest, parsegate, roster, safeedit, syntaxfacts, toolpins | [atlas_guards_test](../scripts/atlas_guards_test.py), [atlas_rules_test](../scripts/atlas_rules_test.py) +4 |
| ▃ [cacheinv](../scripts/cacheinv.py) | Refuse cache artifacts in the repository index or unignored source tree | 1 |  | [edge_cases_test](../scripts/edge_cases_test.py) |
| ▃ [changefaults](../scripts/changefaults.py) | `headron mind --micro change.faults [base] [seconds]`: would the tests notice if a line this… | 1 | changeproof, changerules, effects, gaterunner, microresult, mutants | [changefaults_test](../scripts/changefaults_test.py) |
| ▃ [chatskill](../scripts/chatskill.py) | The claude.ai skill: Headron for a chat, with or without a sandbox, generated whole from… | 1 | agentpolicy, entryglance | [agent_test](../scripts/agent_test.py) |
| ▁ [checkrules](../scripts/checkrules.py) | Whether a change stops a check from running: a workflow that no longer starts, a step that can… | 1 | changerules |  |
| ▃ [cilocal](../scripts/cilocal.py) | `headron ci`: run the jobs scripts/cipipeline.py declares, on this machine, as one graph of… | 1 | agents, atomicfile, cievents, cipipeline, crosscache, fieldstats, gaterunner, micrograph, microresult, slot | [agents_test](../scripts/agents_test.py), [atlas_landing_test](../scripts/atlas_landing_test.py) +3 |
| ▃ [closureinv](../scripts/closureinv.py) | The dependency-closure invariant: a dependency count is the CLOSURE an install pulls in | 1 |  | [consumer_test](../scripts/consumer_test.py) |
| ▅ [codexbrief](../scripts/codexbrief.py) | Compact machine context for Codex and other runtimes | 1 | agentpolicy, dirscope |  |
| ▃ [dateclaims](../scripts/dateclaims.py) | Calendar-claim validation, separate from CLI routing and contract orchestration | 1 |  |  |
| ▅ [decide_cli](../scripts/decide_cli.py) | CLI commands for the decision engine and pipeline | 1 | decide, pipeline, reflex |  |
| ▅ [delegate](../scripts/delegate.py) | The brief a delegated agent needs — `headron delegate [--task "..."]` | 1 |  | [atlas_guards_test](../scripts/atlas_guards_test.py) |
| ▃ [doctor](../scripts/doctor.py) | doctor — can THIS machine run each instrument, and what does it cost when one cannot? | 1 | agentpolicy, agreement, githubapp | [atlas_test](../scripts/atlas_test.py), [bounds_test](../scripts/bounds_test.py) |
| ▃ [draftpublish](../scripts/draftpublish.py) | Publish a fast-verified branch as a draft pull request, without a merge operation | 1 |  | [landregen_test](../scripts/landregen_test.py) |
| ▃ [edges](../scripts/edges.py) | The test -> declaration edge: every planted case names the enforcer(s) its plant must trip | 1 | atlascheck, atlasgen, atlasinv, atomicfile, impact, packmanifest, roster, testgroups | [atlas_rules_test](../scripts/atlas_rules_test.py), [atlas_test](../scripts/atlas_test.py) +3 |
| ▃ [enforce](../scripts/enforce.py) | The enforcement step at commit time, for ANY repository and ANY agent: refuse a change whose… | 1 | agentpolicy, atlasindex, atomicfile, gateplace, gaterunner, localtools, orphans, slot, verifyinputs | [atlas_guards_test](../scripts/atlas_guards_test.py), [atlas_rules_test](../scripts/atlas_rules_test.py) +4 |
| ▃ [exrun](../scripts/exrun.py) | exrun — run every example this machine can, and say why it skipped the rest | 1 | atomicfile, contextcost, packmanifest, resilience, slot | [exrun_test](../scripts/exrun_test.py) |
| ▃ [failureledger](../scripts/failureledger.py) | The failure ledger's row-shape rules: the closed key set, and the `signature` regexes `headron… | 1 |  |  |
| ▃ [finance_capital](../scripts/finance_capital.py) | Periodic capital budgeting, with declared timing and no inferred cash flows | 1 |  |  |
| ▃ [finance_catalog](../scripts/finance_catalog.py) | Static instrument identifiers; no prices, trading venue or live ranking is implied | 1 |  | [microprogram_test](../scripts/microprogram_test.py) |
| ▃ [finance_knowledge](../scripts/finance_knowledge.py) | On-demand finance vocabulary; definitions are not project inputs | 1 |  |  |
| ▃ [formula](../scripts/formula.py) | Spreadsheet formulas for the data kit: parsed and evaluated, never executed | 1 |  | [formula_test](../scripts/formula_test.py) |
| ▃ [ghaudit](../scripts/ghaudit.py) | ghaudit — does the LIVE GitHub configuration match config/github-controls.json? | 1 |  | [atlas_rules_test](../scripts/atlas_rules_test.py), [ghaudit_test](../scripts/ghaudit_test.py) |
| ▇ [githubapp](../scripts/githubapp.py) | The Headron GitHub App, one module: every pushed head gets a real "Headron verify" check run | 1 | agentpolicy, dirscope, githubjob, githubreceipt, knowledge, runtime | [githubapp_test](../scripts/githubapp_test.py), [githubjob_test](../scripts/githubjob_test.py) +1 |
| ▇ [githubjob](../scripts/githubjob.py) | The GitHub App's jobs: their wire and check-run shapes, and the durable queue that holds them… | 1 | atomicfile | [githubapp_test](../scripts/githubapp_test.py), [githubjob_test](../scripts/githubjob_test.py) |
| ▅ [graphrun](../scripts/graphrun.py) | A contract's compiled graph, run once under the contract's one budget, with a record of every… | 1 | agentrun, changerules, chiplet, gatesteps, headronir, taskproof | [graphrun_test](../scripts/graphrun_test.py) |
| ▅ [help_cap_auth](../scripts/help_cap_auth.py) | Headron capability authorization matrix and idempotency engine (contract v1) | 1 | capability_catalog | [help_cap_auth_test](../scripts/help_cap_auth_test.py) |
| ▅ [help_intent](../scripts/help_intent.py) | Headron Help model-free intent compiler and slot resolver (contract v1) | 1 | capability_catalog | [help_intent_test](../scripts/help_intent_test.py) |
| ▅ [help_protocol](../scripts/help_protocol.py) | Versioned Help output transport; input length has no declared ceiling | 1 |  | [help_protocol_test](../scripts/help_protocol_test.py) |
| ▅ [help_provenance](../scripts/help_provenance.py) | Headron Help answer provenance and freshness evaluator (contract v1) | 1 |  | [help_provenance_test](../scripts/help_provenance_test.py) |
| ▅ [help_redact](../scripts/help_redact.py) | Headron Help sensitive result redactor (contract v1) | 1 |  | [help_intent_test](../scripts/help_intent_test.py) |
| ▅ [help_tests](../scripts/help_tests.py) | Read-only applicable checks, derived from the existing policy and impact map | 1 | agentpolicy, gateplace, impact | [help_tests_test](../scripts/help_tests_test.py) |
| ▃ [hostgen](../scripts/hostgen.py) | Host manifests rendered from the one declaration in atlas.yaml/mcp_servers | 1 |  |  |
| ▃ [hostshape](../scripts/hostshape.py) | Shapes that break on the operator's HOST, checked from the records the host hands in | 1 |  | [schedtargets_test](../scripts/schedtargets_test.py) |
| ▃ [i18n](../scripts/i18n.py) | Localized entry points with canonical, generated command references | 1 |  |  |
| ▁ [identity](../scripts/identity.py) | Who owns this tree, compared against the declaration — and the rename, as one operation | 1 |  | [identity_test](../scripts/identity_test.py) |
| ▃ [intake](../scripts/intake.py) | A user's prompt, digested into a task — or into the questions that make it one | 1 | agentpolicy, codexbrief, commands, extension, knowledge | [atlas_guards_test](../scripts/atlas_guards_test.py), [atlas_rules_test](../scripts/atlas_rules_test.py) |
| ▃ [intakeinv](../scripts/intakeinv.py) | GitHub intake invariant: what GitHub reads from .github/ is well formed and uses the declared… | 1 |  |  |
| ▃ [landgate](../scripts/landgate.py) | One gate of a land, run in the clean checkout, and why it did not prove the change | 1 | gaterunner, verifyinputs |  |
| ▃ [landregen](../scripts/landregen.py) | Bring a branch onto its base for a land, then regenerate the atlas's derived blocks and commit… | 1 | mergegen, mind_verifier | [landregen_test](../scripts/landregen_test.py) |
| ▃ [langbar](../scripts/langbar.py) | What the language bar will say, computed from the tree rather than predicted | 1 | contextcost |  |
| ▃ [layershape](../scripts/layershape.py) | Another repository's own layers, enforced: no file outside them, no import from a lower layer… | 1 | consumerimpact, dirscope | [consumer_test](../scripts/consumer_test.py) |
| ▁ [liveview](../scripts/liveview.py) | A frame of lines kept live on a terminal: redrawn in place from the first changed line, never… | 1 |  | [liveview_test](../scripts/liveview_test.py) |
| ▇ [mcp_apps](../scripts/mcp_apps.py) | Connected Harness apps offered as MCP tools, read through this machine's paired Connect device | 1 | mind_verifier | [mcp_apps_test](../scripts/mcp_apps_test.py) |
| ▇ [mcp_resources](../scripts/mcp_resources.py) | MCP resources served on demand: atlas sections and the installed Core inventory | 1 |  |  |
| ▃ [mergehold](../scripts/mergehold.py) | Hold a landing until the commit's own cloud runs pass, where the forge would not | 1 | atlasparse | [mergehold_test](../scripts/mergehold_test.py) |
| ▁ [model](../scripts/model.py) | `headron model` — which step answers each typed judgment, read from the attached student bundle | 1 | modelpack | [model_test](../scripts/model_test.py) |
| ▁ [modelpack](../scripts/modelpack.py) | modelpack — the student step's loader: read a verified micro-pack bundle and answer from it | 1 |  | [model_test](../scripts/model_test.py) |
| ▃ [mutants](../scripts/mutants.py) | The mutation runner: each row of a *_mutants.tsv weakens one file, and the table's test must… | 1 | gaterunner | [mutants_test](../scripts/mutants_test.py), [ron_conformance_test](../scripts/ron_conformance_test.py) |
| ▃ [nativetools](../scripts/nativetools.py) | native_agent_tools_are_kept: Headron is ADDED to an agent runtime's layer and never removes a… | 1 |  | [atlas_guards_test](../scripts/atlas_guards_test.py) |
| ▅ [onboard](../scripts/onboard.py) | `headron init`: the first five minutes in a repository, in one command | 1 | atomicfile, consumergates, dirscope, enforce, entryglance, localtools, textguard, verify, verifyinputs | [onboard_test](../scripts/onboard_test.py) |
| ▃ [parsegate](../scripts/parsegate.py) | Every tracked artifact parses: the first thing the contract asks, since nothing after it means… | 1 | headronlang, syntaxfacts, treeformat |  |
| ▃ [pinguard](../scripts/pinguard.py) | A diff that adds or removes a counted case must move a shard pin in the same branch | 1 |  | [pinguard_test](../scripts/pinguard_test.py) |
| ▅ [pipeline](../scripts/pipeline.py) | State-to-action pipeline — finite state machine: INGEST → CLASSIFY → VERIFY → EXIT | 1 | decide, reflex | [pipeline_test](../scripts/pipeline_test.py) |
| ▃ [plantcheck](../scripts/plantcheck.py) | plants_can_still_apply: every mutation anchor in the planted suites still matches the file it… | 1 |  | [atlas_rules_test](../scripts/atlas_rules_test.py) |
| ▅ [port](../scripts/port.py) | port — plug any agent into everything Headron knows about what it is touching: one call, three… | 1 | changerules, commands, contextcost, dirscope, gateplace, importgraph, knowledge, localtools, presentation, sweep, upstream | [atlas_rules_test](../scripts/atlas_rules_test.py), [sweep_test](../scripts/sweep_test.py) +1 |
| ▃ [privacy_guard](../scripts/privacy_guard.py) | Refuse personal data and secrets before they reach a commit, a push, or the shared history | 1 | leaks | [privacy_guard_test](../scripts/privacy_guard_test.py) |
| ▁ [processpolicy](../scripts/processpolicy.py) | Declared workflow records and their stopping conditions | 1 | agentpolicy |  |
| ▇ [receiptexport](../scripts/receiptexport.py) | A verified receipt as an in-toto Statement or a SARIF 2.1.0 log, so attestation and… | 1 | attest, receipt | [receiptexport_test](../scripts/receiptexport_test.py) |
| ▇ [receiptvectors](../scripts/receiptvectors.py) | The conformance vectors of docs/SPEC.md, written to standard output as JSON | 1 | receipt | [goverify_conformance_test](../scripts/goverify_conformance_test.py), [obsidian_conformance_test](../scripts/obsidian_conformance_test.py) +2 |
| ▃ [refusal](../scripts/refusal.py) | Why a gate failed: one line for a person, and a record a tool can act on | 1 | failurelog | [changeproof_test](../scripts/changeproof_test.py), [failurelog_test](../scripts/failurelog_test.py) +1 |
| ▃ [ronbundle](../scripts/ronbundle.py) | A `.ron` bundle: one task's contract, receipts and evidence as a directory that verifies from… | 1 | atomicfile, obligations, receipt, receiptsign, ronformat | [goverify_conformance_test](../scripts/goverify_conformance_test.py), [microprogram_test](../scripts/microprogram_test.py) +3 |
| ▃ [schemainv](../scripts/schemainv.py) | Schema invariants: the frozen JSON shapes in tools/ agree on the words they share | 1 | receipt |  |
| ▃ [scoreboard](../scripts/scoreboard.py) | What the benchmarks measure, as a floor that only rises: one row per metric, simple enough to… | 1 |  |  |
| ▃ [shardtree](../scripts/shardtree.py) | Throwaway worktrees for a mutating gate's shards, so they run at once without planting into… | 1 |  | [timeout_test](../scripts/timeout_test.py) |
| ▁ [shellsplit](../scripts/shellsplit.py) | The shell-string helpers shell_verdict reads: top-level statements, pipeline stages, heredoc… | 1 |  |  |
| ▁ [surfacerules](../scripts/surfacerules.py) | What a change promises to people outside it: the API it publishes, the access it grants, the… | 1 | changerules |  |
| ▅ [sweep](../scripts/sweep.py) | Fast semantic sweep: repo-wide understanding, layers, joint embeddings, edges, pointers,… | 1 | dirscope, graph | [sweep_test](../scripts/sweep_test.py) |
| ▅ [taskattest](../scripts/taskattest.py) | The in-toto Statement a proven `.ron` makes, and the check of one that someone else signed… | 1 | attest, ronformat, taskproof |  |
| ▃ [taskbench](../scripts/taskbench.py) | Does Headron make a model better at work OTHER than routing? Blind against with-Headron, per… | 1 | abtest, agentpolicy, providers |  |
| ▃ [toolchaininv](../scripts/toolchaininv.py) | The toolchain invariant: every typed pin equals the atlas.yaml/toolchain declaration | 1 |  |  |
| ▃ [toolpins](../scripts/toolpins.py) | Drift guard: a tool the done set pins by version is pinned to that one version everywhere | 1 |  |  |
| ▁ [untrusted](../scripts/untrusted.py) | Text someone else wrote, read by an agent: the signs that it is trying to steer that agent,… | 1 |  | [untrusted_test](../scripts/untrusted_test.py) |
| ▅ [workflow_runner](../scripts/workflow_runner.py) | One task through Connect -> Context -> Gates -> Receipt, with every declared gate's verdict as… | 1 | agentpolicy, agentrun, boundedinput, gateplace, obligations, receipt, runtime, verify | [verifyrun_test](../scripts/verifyrun_test.py), [workflow_runner_test](../scripts/workflow_runner_test.py) |
| ▃ [workflowbench](../scripts/workflowbench.py) | Does Headron change what agents DO — alone, and when one hands work to another? Measured, per… | 1 | abtest, agentpolicy, dirscope | [atlas_test](../scripts/atlas_test.py) |
| ▃ [yamlshape](../scripts/yamlshape.py) | yaml_prose_is_quoted: prose inside a YAML flow collection is quoted, so a comma cannot… | 1 |  | [atlas_rules_test](../scripts/atlas_rules_test.py), [edge_cases_test](../scripts/edge_cases_test.py) |
| ▃ [agentcontract](../scripts/agentcontract.py) | `headron agent <contract> [--json]`: does a `headron.agent/1` contract name only what this… | 0 |  | [agentcontract_test](../scripts/agentcontract_test.py) |
| ▃ [astshape](../scripts/astshape.py) | astshape — structural duplicates and code blobs, by AST rather than by text | 0 | importgraph | [importgraph_test](../scripts/importgraph_test.py) |
| ▇ [atlas_cli](../scripts/atlas_cli.py) | Resolve WHICH atlas, then run the contract's CLI against it | 0 | atlas, headron_mcp | [bounds_test](../scripts/bounds_test.py), [cli_test](../scripts/cli_test.py) +1 |
| ▃ [atlasci](../scripts/atlasci.py) | What a consuming repository's pull request requires, resolved against a pinned atlas | 0 | agentpolicy |  |
| ▃ [bench](../scripts/bench.py) | Does using the atlas actually help? Measured where it can be, and REFUSED where it cannot | 0 | agentpolicy | [atlas_test](../scripts/atlas_test.py) |
| ▅ [brainstorm](../scripts/brainstorm.py) | brainstorm — a strategic brainstorm as a record a program can refuse: diverge, pre-mortem,… | 0 |  | [atlas_rules_test](../scripts/atlas_rules_test.py) |
| ▇ [bridge](../scripts/bridge.py) | The interaction bridge: keyless public sources, one declarative manifest each, one engine for… | 0 | atomicfile, mind_verifier, packmanifest, resilience | [bridge_test](../scripts/bridge_test.py) |
| ▅ [cadence](../scripts/cadence.py) | The time-boxed session, declared once and printed as a clock — `headron cadence [--minutes N]` | 0 |  | [atlas_guards_test](../scripts/atlas_guards_test.py) |
| ▃ [ci](../scripts/ci.py) | `headron ci`: run THIS checkout's CI, the jobs its own scripts/cipipeline.py declares | 0 | cievents | [cilocal_test](../scripts/cilocal_test.py) |
| ▇ [claude_hook](../scripts/claude_hook.py) | Claude Code PreToolUse adapter: refuses the pushes and bypasses the repository forbids, before… | 0 | boundedinput, gitobject | [claude_hook_test](../scripts/claude_hook_test.py) |
| ▃ [datakit](../scripts/datakit.py) | Data kit: read tables from data files, check them against a schema, trace a report's numbers | 0 | artifacts, formula | [datakit_test](../scripts/datakit_test.py) |
| ▅ [design](../scripts/design.py) | `headron design`: the design module's tools and checks, through Headron's own command line and… | 0 |  | [design_test](../scripts/design_test.py), [obsidian_conformance_test](../scripts/obsidian_conformance_test.py) +1 |
| ▃ [economic_benchmark](../scripts/economic_benchmark.py) | Economic benchmark: Headron-assisted vs unassisted agents, from the recorded runs only | 0 |  | [economic_benchmark_test](../scripts/economic_benchmark_test.py) |
| ▃ [freshness](../scripts/freshness.py) | Which parts of this tree have not been re-examined lately — measured in CONTRACT VERSIONS | 0 | preflight | [handoff_test](../scripts/handoff_test.py) |
| ▇ [frontpackage](../scripts/frontpackage.py) | Write the build input of `headron`, the short name on the package index, from the root… | 0 |  | [cli_test](../scripts/cli_test.py) |
| ▅ [handoff](../scripts/handoff.py) | A bounded, artifact-specific handoff — route evidence instead of a repository dump | 0 | agentpolicy, gateplace | [handoff_test](../scripts/handoff_test.py) |
| ▇ [headron_edit](../scripts/headron_edit.py) | The MCP route that may EDIT — separate, opt-in, and bounded by the task contract it is started… | 0 | agentaudit, agentpolicy, headron_mcp, safeedit | [atlas_guards_test](../scripts/atlas_guards_test.py), [edit_version_test](../scripts/edit_version_test.py) |
| ▅ [help_dispatch](../scripts/help_dispatch.py) | Headron Help unified query dispatcher (contract v1) | 0 | capability_catalog, help_cap_auth, help_intent, help_protocol, help_provenance, help_redact, help_tests, polyglot, polyglot_boundary, polyglot_plan | [help_dispatch_test](../scripts/help_dispatch_test.py) |
| ▇ [installcheck](../scripts/installcheck.py) | Run the install command the documents give, in a clean home, and judge `headron doctor` by… | 0 |  | [cli_test](../scripts/cli_test.py) |
| ▅ [judge](../scripts/judge.py) | `headron judge` — a small decision asked as a closed question, acted on only above a declared… | 0 | boundedinput, knowledge, model | [judge_test](../scripts/judge_test.py), [model_test](../scripts/model_test.py) |
| ▅ [links](../scripts/links.py) | `headron links`: where this release is, and what each companion reads from it | 0 | commands |  |
| ▇ [mcpsize](../scripts/mcpsize.py) | Measure an MCP `tools/list` dump against the declared per-server token band | 0 | contextcost |  |
| ▃ [mdshape](../scripts/mdshape.py) | mdshape — every Markdown file has a class, and each class has a rule: bounded, preserved, or… | 0 |  | [atlas_rules_test](../scripts/atlas_rules_test.py), [cli_test](../scripts/cli_test.py) +2 |
| ▅ [mindparts](../scripts/mindparts.py) | What the task lifecycle adds to the engine, in one place: its commands, tool, block, option… | 0 | commands | [mindparts_test](../scripts/mindparts_test.py) |
| ▃ [multimodel_bench](../scripts/multimodel_bench.py) | Multi-model cross-evaluation benchmark: Headron lift, tokens, and multi-model collaboration | 0 | abtest, agentbench, providers, resilience, taskbench | [multimodel_bench_test](../scripts/multimodel_bench_test.py) |
| ▇ [observedrun](../scripts/observedrun.py) | `headron run -- <command>`: run any command or agent in this terminal and record what it… | 0 | atomicfile, slot, verifyinputs |  |
| ▇ [opeffects](../scripts/opeffects.py) | What each operation does besides read: run its samples, record every write, process and… | 0 | atlas, atlasgit, capability_catalog, contentcache, effects | [opeffects_test](../scripts/opeffects_test.py) |
| ▇ [operations_file](../scripts/operations_file.py) | Generate tools/operations.json: every CLI verb and MCP tool once, readable without importing… | 0 | capability_catalog, commands, headron_mcp, mcp_bridge, mcp_tools | [polyglot_test](../scripts/polyglot_test.py) |
| ▃ [packprobe](../scripts/packprobe.py) | packprobe — how many of each language pack's DECLARED commands resolve on this machine | 0 | packmanifest |  |
| ▁ [pointers](../scripts/pointers.py) | The pointer table: every name in atlas.yaml that points at something else, in one place, read… | 0 | knowledge, packmanifest | [pointers_test](../scripts/pointers_test.py) |
| ▅ [propose](../scripts/propose.py) | Propose: a loop that reads what Headron believes, drafts the revision, and never lands it | 0 | atomicfile, claims | [propose_test](../scripts/propose_test.py) |
| ▃ [review](../scripts/review.py) | `headron review [--base REF] [--checks RECEIPT \| --verify] [--receipt PATH] [--json]`: may… | 0 | changeproof, receipt, verifyinputs | [review_test](../scripts/review_test.py) |
| ▇ [ronvectors](../scripts/ronvectors.py) | The conformance cases for a `.ron` bundle verifier, written to standard output as JSON | 0 | receipt, receiptvectors, ronformat | [goverify_conformance_test](../scripts/goverify_conformance_test.py), [obsidian_conformance_test](../scripts/obsidian_conformance_test.py) +1 |
| ▅ [sandboxgen](../scripts/sandboxgen.py) | Generate the host sandbox a task contract needs, from config/agent-sandbox.json | 0 | headronlang | [atlas_guards_test](../scripts/atlas_guards_test.py) |
| ▅ [schedtargets](../scripts/schedtargets.py) | Every ACTIVE scheduled job's target must exist on THIS host — `headron schedtargets [--root… | 0 |  | [schedtargets_test](../scripts/schedtargets_test.py) |
| ▅ [seats](../scripts/seats.py) | Attach declared agent, model, chat, and plugin seats on this machine | 0 | atomicfile |  |
| ▃ [secretscan](../scripts/secretscan.py) | Run the pinned gitleaks over the working directory, fetching it by digest when this machine… | 0 | atomicfile | [gatetools_test](../scripts/gatetools_test.py) |
| ▃ [staleness](../scripts/staleness.py) | What was edited longest ago, and which worktrees are hung — computed from git, never typed | 0 |  | [atlas_test](../scripts/atlas_test.py), [vanish_test](../scripts/vanish_test.py) |
| ▃ [surface](../scripts/surface.py) | The published surface only grows: no change may drop or alter a field, a value or an option… | 0 | importgraph, weakening | [surface_test](../scripts/surface_test.py) |
| ▅ [symslice](../scripts/symslice.py) | Cut the smallest whole-statement slice of a Python file that answers for the named symbols | 0 |  | [symslice_test](../scripts/symslice_test.py) |
| ▅ [taskentry](../scripts/taskentry.py) | The entry layer: a `.head` opens a task and a `.ron` closes it, so the proof answers the… | 0 | agenteffects, agentpolicy, agentrun, agentvocab, atlasindex, atomicfile, attest, changeproof, changerules, dirscope, gateplace, graphrun, headronir, headronlang, knowledge, microprogram, mind, obligations, receipt, repomap, ronbundle, taskattest, taskproof, verify | [taskentry_test](../scripts/taskentry_test.py), [taskproof_test](../scripts/taskproof_test.py) |
| ▇ [taskimage](../scripts/taskimage.py) | Task image: one task's contract, gate graph, results, obligations and receipt, kept as a git… | 0 | agentpolicy, agentrun, crosscache, gitobject, headronlang, obligations, privacy_guard | [taskimage_portable_test](../scripts/taskimage_portable_test.py), [taskimage_test](../scripts/taskimage_test.py) |
| ▅ [taskprogram](../scripts/taskprogram.py) | The two microprograms of an opened task: may it be worked from now, and does its bundle prove… | 0 | agentpolicy, effects, microresult, ronformat, ronprogram, taskproof |  |
| ▅ [terminal](../scripts/terminal.py) | Shell completion, generated from the command table so a new command completes without an edit… | 0 | commands |  |
| ▇ [trustbundle](../scripts/trustbundle.py) | An Agent Trust Bundle: distribution and verification of authorized agent keys and pinned policy | 0 | receiptsign | [receiptsign_test](../scripts/receiptsign_test.py) |
| ▅ [worktree](../scripts/worktree.py) | Worktree-based agent isolation — each session gets its own git worktree | 0 |  |  |
<!-- END generated: module-leaves -->
