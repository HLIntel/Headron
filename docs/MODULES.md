# Modules

[HEADRON](HEADRON.md) · [Proofs](INSTRUMENTS.md).

<!-- BEGIN generated: module-map (python scripts/atlas.py index --write) -->
186 modules and 587 imports between them, read from the source; 109 test modules are left out of the rows. `atlascore` is left out of the imports column, because 126 modules use it. The import diagram is [MODULES-DIAGRAM.md](MODULES-DIAGRAM.md). These 85 rows are the modules at least 2 others use; the other 101, entry points and single-use helpers, are in [MODULES-LEAVES.md](MODULES-LEAVES.md).

| module | what it is | used by | imports | tested by |
|---|---|---:|---|---|
| [atlascore](../scripts/atlascore.py) | Atlas primitives: the declared rosters, the… | 126 |  | [agent_test](../scripts/agent_test.py), [agentbench_test](../scripts/agentbench_test.py) +19 |
| [agentpolicy](../scripts/agentpolicy.py) | The agent execution policy: six verdicts,… | 33 | agenteffects, agentvocab, dirscope, headronlang, packmanifest, processpolicy, shellsplit | [agent_properties_test](../scripts/agent_properties_test.py), [agent_test](../scripts/agent_test.py) +11 |
| [atomicfile](../scripts/atomicfile.py) | Replace one file whole: a reader sees the… | 21 | resilience | [atomicfile_test](../scripts/atomicfile_test.py), [fetch_test](../scripts/fetch_test.py) +2 |
| [dirscope](../scripts/dirscope.py) | Directory scopes: what a PLACE in this… | 16 | knowledge | [atlas_rules_test](../scripts/atlas_rules_test.py), [cli_test](../scripts/cli_test.py) +1 |
| [knowledge](../scripts/knowledge.py) | Where a fact may live, how it is retrieved,… | 15 | boundedinput | [atlas_landing_test](../scripts/atlas_landing_test.py), [atlas_rules_test](../scripts/atlas_rules_test.py) |
| [receipt](../scripts/receipt.py) | Headron receipt v2: one verify run as a… | 14 | receiptsign, safeedit | [computation_receipt_test](../scripts/computation_receipt_test.py), [compute_compose_test](../scripts/compute_compose_test.py) +9 |
| [resilience](../scripts/resilience.py) | Retry what can succeed, refuse what cannot,… | 12 |  | [agent_test](../scripts/agent_test.py), [atlas_test](../scripts/atlas_test.py) +8 |
| [gateplace](../scripts/gateplace.py) | Where one gate runs for one file, and… | 11 | agentpolicy | [atlas_gate_adoption_test](../scripts/atlas_gate_adoption_test.py), [atlas_guards_test](../scripts/atlas_guards_test.py) +4 |
| [commands](../scripts/commands.py) | What Headron answers, in one place: the… | 10 | presentation | [cli_test](../scripts/cli_test.py), [clihelp_test](../scripts/clihelp_test.py) +2 |
| [contextcost](../scripts/contextcost.py) | What this repository HANDS OVER before it is… | 9 | importgraph, intake | [deps_test](../scripts/deps_test.py) |
| [headronlang](../scripts/headronlang.py) | The surface notation: a `.headron` program… | 8 | agenteffects, agentpolicy, dirscope, knowledge | [agent_test](../scripts/agent_test.py), [atlas_rules_test](../scripts/atlas_rules_test.py) +1 |
| [packmanifest](../scripts/packmanifest.py) | The language tool manifest contract — ONE… | 8 | agentpolicy | [atlas_guards_test](../scripts/atlas_guards_test.py), [atlas_test](../scripts/atlas_test.py) +3 |
| [safeedit](../scripts/safeedit.py) | Edits that cannot fail silently: an anchor… | 8 |  | [atlas_guards_test](../scripts/atlas_guards_test.py), [atlas_landing_test](../scripts/atlas_landing_test.py) +4 |
| [verifyinputs](../scripts/verifyinputs.py) | Content identities for verification evidence | 8 | atomicfile | [verifyrun_test](../scripts/verifyrun_test.py) |
| [importgraph](../scripts/importgraph.py) | One reading of what a Python module imports,… | 7 |  | [importgraph_test](../scripts/importgraph_test.py) |
| [boundedinput](../scripts/boundedinput.py) | Input a command refuses: oversized or… | 6 |  | [readiness_test](../scripts/readiness_test.py) |
| [capability_catalog](../scripts/capability_catalog.py) | Headron permanent numerical capability… | 6 |  | [help_cap_auth_test](../scripts/help_cap_auth_test.py), [help_intent_test](../scripts/help_intent_test.py) +2 |
| [runtime](../scripts/runtime.py) | Which agent runtime produced a change —… | 6 |  | [runtime_test](../scripts/runtime_test.py) |
| [abtest](../scripts/abtest.py) | Does the atlas actually help a model? Three… | 5 | agentbench, agentpolicy, contextcost, providers, resilience, testgroups | [agent_test](../scripts/agent_test.py), [bounds_test](../scripts/bounds_test.py) +1 |
| [agentaudit](../scripts/agentaudit.py) | The audit stream: a hash chain, not a log | 5 |  | [agent_properties_test](../scripts/agent_properties_test.py), [agent_test](../scripts/agent_test.py) +2 |
| [decide](../scripts/decide.py) | Compiled decision table engine — the System… | 5 |  | [decide_test](../scripts/decide_test.py), [reflex_test](../scripts/reflex_test.py) |
| [localtools](../scripts/localtools.py) | The tool a project installed for itself,… | 5 |  | [localtools_test](../scripts/localtools_test.py) |
| [mind_verifier](../scripts/mind_verifier.py) | Optional entitlement verification for… | 5 | atomicfile, githubreceipt, receipt, resilience | [githubapp_test](../scripts/githubapp_test.py), [mcp_apps_test](../scripts/mcp_apps_test.py) +2 |
| [obligations](../scripts/obligations.py) | Task Obligation Ledger: a task's… | 5 | agentpolicy, gateplace, headronlang | [microprogram_test](../scripts/microprogram_test.py), [receiptsign_test](../scripts/receiptsign_test.py) +1 |
| [receiptsign](../scripts/receiptsign.py) | Who wrote a receipt: a detached SSH… | 5 | atomicfile, receipt | [githubapp_test](../scripts/githubapp_test.py), [receiptsign_test](../scripts/receiptsign_test.py) |
| [agents](../scripts/agents.py) | Which agent sessions are live on this… | 4 | agentaudit, atomicfile, fieldstats, runtime | [agents_test](../scripts/agents_test.py), [bounds_test](../scripts/bounds_test.py) +2 |
| [calculation](../scripts/calculation.py) | Shared result and refusal contract for… | 4 | computation_contract, effects, microresult, receipt | [computation_receipt_test](../scripts/computation_receipt_test.py) |
| [consumergates](../scripts/consumergates.py) | Consumer gate discovery, shared by landing… | 4 | consumerimpact, verifyinputs | [atlas_landing_test](../scripts/atlas_landing_test.py), [consumer_test](../scripts/consumer_test.py) |
| [entryglance](../scripts/entryglance.py) | Shared first-glance facts for entry pages… | 4 |  |  |
| [gaterunner](../scripts/gaterunner.py) | Bounded process capture shared by… | 4 |  | [gaterunner_test](../scripts/gaterunner_test.py), [readiness_test](../scripts/readiness_test.py) |
| [graph](../scripts/graph.py) | Knowledge graph module — pointers, links,… | 4 | claims, exrun | [decide_test](../scripts/decide_test.py), [microprogram_test](../scripts/microprogram_test.py) |
| [impact](../scripts/impact.py) | The runtime test-impact map: which… | 4 | atomicfile, importgraph, safeedit, testgroups | [atlas_rules_test](../scripts/atlas_rules_test.py), [impact_test](../scripts/impact_test.py) |
| [microresult](../scripts/microresult.py) | The answer every microprogram step gives:… | 4 |  | [cilocal_test](../scripts/cilocal_test.py) |
| [polyglot_boundary](../scripts/polyglot_boundary.py) | Discover contract artifacts without… | 4 |  | [polyglot_test](../scripts/polyglot_test.py) |
| [presentation](../scripts/presentation.py) | Terminal presentation only | 4 |  |  |
| [verify](../scripts/verify.py) | Run the declared checks and return a verdict… | 4 | agentpolicy, agents, atomicfile, branchstate, consumergates, dirscope, edges, gateplace, impact, localtools, mind_verifier, presentation, receipt, refusal, resilience, runtime, safeedit, shardtree, upstream, verifyinputs | [atlas_guards_test](../scripts/atlas_guards_test.py), [atlas_landing_test](../scripts/atlas_landing_test.py) +11 |
| [agenteffects](../scripts/agenteffects.py) | Effects: what a task may DO, as a kind… | 3 | agentpolicy | [agent_test](../scripts/agent_test.py) |
| [agreement](../scripts/agreement.py) | The agreement graph: which file implements… | 3 | atlasinv, commands, mcp_tools | [atlas_landing_test](../scripts/atlas_landing_test.py), [atlas_rules_test](../scripts/atlas_rules_test.py) +1 |
| [atlas](../scripts/atlas.py) | Atlas router + repository contract | 3 | agentpolicy, agreement, atlasgen, atlasindex, atlasinv, boundedinput, branchstate, capability_catalog, cidrift, commands, consumergates, contextcost, dateclaims, decide, decide_cli, declcheck, dirscope, doctor, entryglance, gateplace, headronlang, identity, knowledge, knowledgecli, linkcheck, microprogram, onboard, packmanifest, parsegate, presentation, roster, safeedit, toolpins, verify, verifyinputs, workflow_runner | [agents_test](../scripts/agents_test.py), [atlas_test](../scripts/atlas_test.py) +6 |
| [atlasgen](../scripts/atlasgen.py) | Every document section and file GENERATED… | 3 | abtest, atomicfile, chatskill, commands, contextcost, dirscope, entryglance, exrun, hostgen, i18n, knowledgecli, mergegen, packmanifest, textguard | [atlas_test](../scripts/atlas_test.py), [edge_cases_test](../scripts/edge_cases_test.py) +2 |
| [atlasindex](../scripts/atlasindex.py) | A retrieval index that obeys the policy this… | 3 | atomicfile, dirscope, graph, sweep | [atlas_guards_test](../scripts/atlas_guards_test.py), [atlas_test](../scripts/atlas_test.py) +3 |
| [atlasinv](../scripts/atlasinv.py) | The hard invariants: one function per… | 3 | agentpolicy, atlasgen, cacheinv, callshape, cidrift, closureinv, contextcost, declcheck, failureledger, knowledge, langbar, leaks, nativetools, orphans, packmanifest, plantcheck, roster, schemainv, scoreboard, toolchaininv, treeformat, yamlshape | [atlas_test](../scripts/atlas_test.py), [edge_cases_test](../scripts/edge_cases_test.py) +2 |
| [cidrift](../scripts/cidrift.py) | Drift guard: every script CI runs is a… | 3 | cipipeline | [cilocal_test](../scripts/cilocal_test.py) |
| [cievents](../scripts/cievents.py) | A CI run's failures as they happen: the… | 3 | resilience | [cilocal_test](../scripts/cilocal_test.py) |
| [cipipeline](../scripts/cipipeline.py) | Headron's CI, declared in Python: every job,… | 3 | micrograph | [cilocal_test](../scripts/cilocal_test.py) |
| [claims](../scripts/claims.py) | Claims: what Headron believes, the evidence… | 3 |  | [claims_test](../scripts/claims_test.py) |
| [crosscache](../scripts/crosscache.py) | Cross-session execution cache and task DAG… | 3 | agentpolicy, atomicfile, localtools, safeedit | [crosscache_test](../scripts/crosscache_test.py) |
| [gitobject](../scripts/gitobject.py) | Git's object identity, computed in this… | 3 |  | [gitobject_test](../scripts/gitobject_test.py) |
| [headron_mcp](../scripts/headron_mcp.py) | Headron as an MCP server: the same commands… | 3 | agents, atlas, commands, gaterunner, mcp_apps, mcp_bridge, mcp_resources, mcp_tools, mind_verifier, resilience | [agents_test](../scripts/agents_test.py), [atlas_guards_test](../scripts/atlas_guards_test.py) +8 |
| [mcp_tools](../scripts/mcp_tools.py) | The typed MCP tool tables: per-file… | 3 |  | [observedrun_test](../scripts/observedrun_test.py), [polyglot_test](../scripts/polyglot_test.py) |
| [mind](../scripts/mind.py) | Headron Mind API — unified orchestration… | 3 | adaptive, agentpolicy, atlasindex, decide, dirscope, graph, knowledge, microprogram, mind_diagnostics, receipt, reflex, safeedit, slot, sweep, verifyinputs | [mcp_test](../scripts/mcp_test.py), [microprogram_test](../scripts/microprogram_test.py) +1 |
| [polyglot_plan](../scripts/polyglot_plan.py) | Headron polyglot capability negotiation and… | 3 | agentpolicy, capability_catalog, gateplace, polyglot_boundary | [polyglot_plan_test](../scripts/polyglot_plan_test.py) |
| [providers](../scripts/providers.py) | Where a measurement may send a prompt:… | 3 | atomicfile, resilience | [agent_test](../scripts/agent_test.py), [multimodel_bench_test](../scripts/multimodel_bench_test.py) |
| [reflex](../scripts/reflex.py) | Command classification primitives —… | 3 | callshape, decide, dirscope, importgraph | [reflex_test](../scripts/reflex_test.py) |
| [roster](../scripts/roster.py) | instrument_roster: which scripts are… | 3 | cidrift, cipipeline, dirscope, importgraph | [atlas_rules_test](../scripts/atlas_rules_test.py) |
| [slot](../scripts/slot.py) | A few heavy suites per MACHINE, across every… | 3 | resilience | [microboundary_test](../scripts/microboundary_test.py), [slot_test](../scripts/slot_test.py) |
| [sweep](../scripts/sweep.py) | Fast semantic sweep: repo-wide… | 3 | dirscope, graph | [sweep_test](../scripts/sweep_test.py) |
| [testgroups](../scripts/testgroups.py) | Run independent planted groups without… | 3 | cievents, impact | [atlas_guards_test](../scripts/atlas_guards_test.py), [atlas_landing_test](../scripts/atlas_landing_test.py) +13 |
| [adaptive](../scripts/adaptive.py) | Deterministic second-stage process selection… | 2 | mind, mind_diagnostics | [adaptive_scheduling_test](../scripts/adaptive_scheduling_test.py) |
| [agentbench](../scripts/agentbench.py) | Does an agent FINISH more real tasks with… | 2 | agentpolicy, gateplace, knowledge | [agentbench_test](../scripts/agentbench_test.py), [multimodel_bench_test](../scripts/multimodel_bench_test.py) |
| [agentrun](../scripts/agentrun.py) | The reference runner: the one caller in this… | 2 | agentaudit, agenteffects, agentpolicy, crosscache, headronlang, knowledge, obligations, runtime | [agent_test](../scripts/agent_test.py), [isolation_test](../scripts/isolation_test.py) +1 |
| [branchstate](../scripts/branchstate.py) | Unpushed work, bounded by what actually… | 2 | atomicfile, cilocal, consumergates, crosscache, dirscope, doctor, gaterunner, ghaudit, landregen, pinguard, verify | [atlas_gate_adoption_test](../scripts/atlas_gate_adoption_test.py), [atlas_guards_test](../scripts/atlas_guards_test.py) +9 |
| [callshape](../scripts/callshape.py) | forbidden_calls_are_refused: "no module… | 2 | agentpolicy | [atlas_rules_test](../scripts/atlas_rules_test.py), [atomicfile_test](../scripts/atomicfile_test.py) +1 |
| [computation_contract](../scripts/computation_contract.py) | Machine-readable and enforced outer… | 2 | calculation, compute_compose | [computation_contract_test](../scripts/computation_contract_test.py) |
| [compute_compose](../scripts/compute_compose.py) | Bounded computation graph for variance… | 2 | calculation, domain_reconcile, finance | [compute_compose_test](../scripts/compute_compose_test.py) |
| [declcheck](../scripts/declcheck.py) | declarations_are_read: a block in atlas.yaml… | 2 | abtest, agentpolicy, commands, delegate, knowledge, workflowbench | [agent_test](../scripts/agent_test.py), [timeout_test](../scripts/timeout_test.py) +2 |
| [doctor](../scripts/doctor.py) | doctor — can THIS machine run each… | 2 | agentpolicy, agreement, githubapp | [atlas_test](../scripts/atlas_test.py), [bounds_test](../scripts/bounds_test.py) |
| [domain_reconcile](../scripts/domain_reconcile.py) | Compare caller-supplied records by declared… | 2 | calculation |  |
| [effects](../scripts/effects.py) | What a microprogram may do besides compute:… | 2 |  | [effects_test](../scripts/effects_test.py), [microboundary_test](../scripts/microboundary_test.py) +1 |
| [exrun](../scripts/exrun.py) | exrun — run every example this machine can,… | 2 | atomicfile, contextcost, resilience | [exrun_test](../scripts/exrun_test.py) |
| [fieldstats](../scripts/fieldstats.py) | Aggregate the local field ledger into public… | 2 | agentaudit |  |
| [finance](../scripts/finance.py) | On-demand, read-only financial equations… | 2 | calculation, finance_capital, finance_catalog, finance_knowledge |  |
| [githubreceipt](../scripts/githubreceipt.py) | Receipt loading, validation, and PR comment… | 2 | receipt, receiptexport, receiptsign | [githubapp_test](../scripts/githubapp_test.py) |
| [knowledgecli](../scripts/knowledgecli.py) | Knowledge commands and hooks | 2 | agentaudit, agentpolicy, agents, agreement, boundedinput, contextcost, gateplace, hostshape, knowledge, linkcheck, port, receipt, runtime, safeedit, verifyinputs | [agents_test](../scripts/agents_test.py), [facts_test](../scripts/facts_test.py) +2 |
| [linkcheck](../scripts/linkcheck.py) | Offline local Markdown link and anchor checks | 2 |  | [shell_test](../scripts/shell_test.py) |
| [mcp_bridge](../scripts/mcp_bridge.py) | The interaction bridge's MCP tools:… | 2 |  |  |
| [mergegen](../scripts/mergegen.py) | Merge generated text by regenerating it,… | 2 |  | [edge_cases_test](../scripts/edge_cases_test.py), [landregen_test](../scripts/landregen_test.py) |
| [micrograph](../scripts/micrograph.py) | A DAG of microprogram steps: run each node… | 2 | microresult | [cilocal_test](../scripts/cilocal_test.py) |
| [microprogram](../scripts/microprogram.py) | The one microprogram contract: a named,… | 2 | claims, computation_contract, compute_compose, domain_reconcile, effects, finance, graph, microresult, mind, obligations, polyglot, polyglot_boundary, polyglot_plan, receipt, resilience, ronbundle | [computation_receipt_test](../scripts/computation_receipt_test.py), [effects_test](../scripts/effects_test.py) +3 |
| [mind_diagnostics](../scripts/mind_diagnostics.py) | Headron Mind API Diagnostics & Recovery —… | 2 | adaptive, knowledge, mind |  |
| [polyglot](../scripts/polyglot.py) | Headron polyglot capability resolver facade… | 2 | capability_catalog, polyglot_boundary, polyglot_plan | [polyglot_test](../scripts/polyglot_test.py) |
| [ronbundle](../scripts/ronbundle.py) | A `.ron` bundle: one task's contract,… | 2 | atomicfile, obligations, receipt, receiptsign | [goverify_conformance_test](../scripts/goverify_conformance_test.py), [microprogram_test](../scripts/microprogram_test.py) +2 |
| [textguard](../scripts/textguard.py) | Characters in tracked text that a reader… | 2 |  | [edge_cases_test](../scripts/edge_cases_test.py) |
| [treeformat](../scripts/treeformat.py) | Working-tree formatting and blame-history… | 2 | gitobject | [cli_test](../scripts/cli_test.py) |
| [upstream](../scripts/upstream.py) | THE UPSTREAM COUNT (3.53.0): commits on the… | 2 |  | [githubapp_test](../scripts/githubapp_test.py), [upstream_test](../scripts/upstream_test.py) |
<!-- END generated: module-map -->
