# Proven moves

GENERATED from atlas.yaml/agent_success_patterns.

## name_what_the_change_must_keep

- move: before the edit, name under `prove` the change invariants the work puts at risk, then judge each one from the starting commit and keep its answer as evidence
- when: an edit that touches tests, error handling, shared definitions, styles, access or stored data
- verify: changeproof_test.rule_cases plants each loss beside the nearest correct change
- answers: a_failed_step_shown_as_done, a_style_variable_nobody_defines

## take_the_judge_from_the_trusted_commit

- move: read the checking script, its gate list and what kind of repository this is from the commit the change lands on, run that copy over the change, and answer FAIL, never neutral, when the change alters which judge applies
- when: any check that runs over a change able to edit the check: a CI step, an App, a land script
- verify: githubapp_test.trusted_verifier_case: a head that rewrites verify.py or atlas.yaml is judged by the trusted copy, one that deletes either is refused, and the old head-judges-itself shape is planted and caught
- answers: a_check_edited_by_the_diff_it_checks

## return_the_reasons_with_the_rows

- move: give a table one reader that returns the rows it can use AND the reason for each it cannot; the check reports the reasons and the run-time caller refuses on them, so neither answers from what survived
- when: a check-time validator and a run-time lookup read the same declaration
- verify: decide_test.py: a broken regex beside a matching row, and a row with no risk, each make command_verdict raise TableRefused naming the row; the old skip and the old risk-0 default both fail it
- answers: a_reader_that_drops_what_it_cannot_read

## read_and_parse_through_the_shared_cache

- move: read every file through atlasparse.text_of and parse YAML through atlasparse.strict_yaml, so a lookup repeated per item costs one read and one parse, not one per call
- when: adding an instrument, loader or per-item lookup that reads a tracked file
- verify: edge_cases_test.shared_read_cases: fifty atlas() calls do one disk read, and the guard fails with the stamp cache planted off
- answers: a_lookup_that_reparses_per_call

## key_every_verdict_on_the_tree_it_judged

- move: record a passing full replay under the git tree id and skip it, and the pre-push gate, for a commit whose tree already passed
- when: a landing retry, or any layer that re-judges a tree already judged
- verify: atlas_landing_test.full_replay_cases: a retry on the same tree runs no replay and still pushes and posts; atlas_guards_test.prepush_cases: only the replayed commit skips the gate
- answers: a_passed_verdict_recomputed_on_identical_content

## prove_a_task_plant_fails_before_spending_an_agent

- move: run each benchmark task's tests against its unchanged plant under many hash seeds, and against a reference fix kept outside the task, before any agent run is scored
- when: adding or editing a task under benchmarks/agent/, or running agentbench
- verify: agentbench_test.plant_case: every plant fails by assertion on every seed, every reference fix passes, and planted always-passing and seed-flaky tasks are refused
- answers: a_plant_that_does_not_fail

## refuse_to_rewrite_a_published_lane

- move: push a landing branch without force and reconcile a divergent remote before trying again
- when: a landing helper publishes a branch
- verify: a divergent remote refuses the push and retains its previous tip
- answers: a_landing_command_force_pushes

## cooperative_peer_audit_before_land

- move: verify changes across both a primary and peer review model against declared ground truth contracts before landing
- when: executing multi-model benchmarks, gate plans or complex contract synthesis
- verify: multimodel_bench_test.TestMultiModelBench verifies peer audit and consensus scoring
- answers: a_bad_result_captioned_and_passed

## name_only_verbs_the_parser_has

- move: when a verb or flag is cut, grep entry surfaces for it in spans, fences and prose, and rewrite each step to a verb the parser has
- when: a command, alias or flag is removed or renamed
- verify: agreement.documented_command_errors reports zero on every entry surface
- answers: a_documented_step_names_a_dead_command

## resolve_paths_before_running

- move: resolve each path from the working tree or command output before invoking it; never infer a conventional test or configuration path
- when: a command needs a repository path that was not already observed
- verify: the command names only existing paths, or resolves them inside its own argv
- answers: a_command_handed_over_with_an_assumed_path

## inspect_runtime_with_a_field_limited_query

- move: inspect only the lifecycle or identity fields needed: `launchctl list <label>` rather than `launchctl print`, and `ps -ax -o pid=,comm=` rather than an unrestricted process listing
- when: checking a local service or process from an agent transcript
- verify: `headron shell` refuses the raw forms and allows each field-limited replacement
- answers: a_runtime_inspection_exposes_sensitive_fields

## ship_user_actions_as_user_only_skills

- move: ship an action a person triggers by name as a skill marked disable-model-invocation, never as a file in a directory the runtime loads whole
- when: a plugin gains a slash command, agent or output style, or a directory a runtime scans gains a scope
- verify: plant a commands scope: the plugin probe refuses it; run the land skill: its script flag still answers
- answers: a_generated_page_loaded_as_a_component

## gate_on_the_unpiped_exit_code

- move: run the gate unpiped, or under `set -o pipefail`, and branch on its own exit code; read long output from the log
- when: any check, test or build whose result decides a commit, push, merge or close
- verify: `headron shell "<cmd>"` exits 0, and the step after the gate names the code it read
- answers: a_verdict_printed_and_not_gated

## route_every_read_through_its_owner

- move: give one input one owning reader, route every caller through it, then declare the call as that row's sole_reader so a new private copy fails the contract
- when: a second caller starts reading an input another module already reads — a listing, a source tree, a config dialect
- verify: plant the raw call back into one caller: `atlas.py check` fails naming the file and the owning function
- answers: a_reader_written_once_per_caller

## resolve_every_scheduled_target_on_its_host

- move: sweep every scheduler on the host that runs it — hooks, timers, cron, agent job lists — resolve each script, program, working directory and changed-into path, and fail on a missing one, a path from another platform, or a wrapper that exits zero on a missing target; a paused job warns, an empty list fails
- when: deleting or moving a script or repository, copying jobs to another host, and on every scheduled health run
- verify: the sweep prints its job and target counts, goes red on a planted missing target, and is clean on the real hosts
- answers: a_hook_that_runs_a_deleted_script

## judge_the_payload_not_the_status

- move: judge an answer by the fields it must carry; a 200 or an exit 0 with an empty payload is unanswered, and a zero or false stays a value
- when: reading any API, model or tool result that will be scored or acted on
- verify: the answer path runs through one predicate naming its required fields
- answers: a_success_rendering_read_as_an_answer, a_non_answer_scored_as_wrong

## drive_it_before_calling_it_working

- move: report a capability as working only after one real request went through it end to end; a list entry, a health 200 or a registered bridge is reported as PREREQUISITE SATISFIED
- when: wiring a model, a bridge or a tool, and reporting whether it now works
- verify: the report names the request that was driven through and the answer it returned; every unchecked condition is listed as unproven
- answers: a_prerequisite_reported_as_the_capability

## probe_the_capability_after_every_change

- move: after any update, rebuild or configuration change to a tool or a model, drive one real task through it and check the output before the change counts as landed
- when: a self-update, a package upgrade, a model rebuild or a serving-configuration change
- verify: the change log holds a passing capability probe of the same subject, newer than the change; a presence or version probe is named as not counting
- answers: a_self_update_that_leaves_a_placeholder_binary, a_model_config_change_without_an_eval, a_model_rebuild_that_drops_the_chat_template

## count_the_claimants_before_trusting_the_queue

- move: count running instances of each declared singleton by command line before trusting its queue, and stop the second claimant rather than restarting the first
- when: a control plane, a scheduler or any daemon that claims work, whenever it can be started from more than one surface
- verify: the singleton check reports one instance per declared singleton, and a second copy started by hand is refused or attached
- answers: a_second_claimant_of_a_singleton

## hang_a_kept_answer_on_what_it_came_from

- move: keep a derived answer on the object it was derived from, or derive it through contentcache, and write no key by hand
- when: a second call would repeat a parse, a search or a hash
- verify: contentcache_test refuses a new hand-kept module cache, and an edited source answers afresh in the same process
- answers: a_cache_key_that_leaves_out_an_input

## generate_then_stage_again

- move: generate every count, list and link from its declaration and never type one; stage, `headron check --fix`, stage again
- when: a change that touches a declaration, a tracked file set or a document carrying a generated block
- verify: `headron check` exits 0 on the staged tree, and `headron index` shows no drift
- answers: a_count_typed_into_prose, a_generated_block_whose_input_is_the_index, a_generated_block_carrying_a_relative_link, a_second_declaration_of_one_value, a_derived_roster_written_out_by_hand

## read_the_tree_you_act_on

- move: list files with git (the tracked set), never the directory on disk, and resolve the repository a command acts on from the caller, never from the tool
- when: a generator, a sweep, a landing or a check run from another repository
- verify: the command run from a scratch repository names only that repository's files
- answers: a_generator_that_reads_the_disk_not_the_tree, an_agent_landing_that_targets_the_atlas

## prove_on_every_correct_shape_first

- move: before a check refuses anything, run it over a correct example of every shape it claims — dialect, revision, path form, shebang — and state what it does not measure
- when: writing or widening a guard, a validator or a compatibility claim
- verify: `python scripts/enforce.py measure` refuses no correct example, and the instrument prints its scope
- answers: a_check_proven_on_one_shape_of_input, an_instrument_wrong_in_its_scope, a_blanket_rule_over_unlike_things

## pin_the_suite_to_its_own_home

- move: a harness that plants refusals, verifies and sessions points every state directory at a temporary home before its first case
- when: a test suite runs code that writes a ledger, registry or cache under the owner's home
- verify: a planted case refuses when the ledger path resolves under the owner's home
- answers: a_suite_that_writes_the_owners_state

## plant_a_defect_that_differs

- move: plant a defect whose text differs from the original and assert the refusal by its message, never by a literal that later moves
- when: adding a test for a guard
- verify: the plant is refused when it equals the original, and the case asserts a message
- answers: a_fixture_that_names_what_it_could_read

## count_and_refuse_zero

- move: print every list's count and refuse a zero — no targets, no files and no cases are findings, not passes
- when: any glob, list or query a build, scan or campaign iterates
- verify: the run prints `N of M` and exits non-zero on 0
- answers: a_roster_that_resolved_to_nothing, a_gate_that_resolves_to_silence

## parse_first_then_judge

- move: parse every input once, report malformed input as a finding and let every other guard continue; generate YAML values with `safeedit.py quote`, never quote by hand
- when: a checker reading input another checker validates, or any hand edit to YAML
- verify: `headron check` reports the parse error and every other finding in one run
- answers: a_guard_that_crashes_on_another_guards_input, a_flow_value_split_on_a_comma

## adjudicate_every_argument

- move: hand every path a command carries to the same path verdict as its binary, including `--option=value` forms
- when: allowing a binary to an agent, or adding one to an allowance
- verify: `agentpolicy.argument_verdict` refuses a forbidden path passed as an argument
- answers: an_allowed_binary_whose_argument_nothing_adjudicated

## messages_through_a_quoted_heredoc

- move: write every commit message and pull request body through a quoted heredoc (`<<'EOF'`) or `-F <file>`
- when: any commit, tag or body containing backticks, `$` or more than one line
- verify: `headron shell "<cmd>"` exits 0, and `git log -1` shows the message whole
- answers: a_backtick_inside_a_double_quoted_shell_string

## land_in_one_step_close_on_content

- move: land with `branchstate.py --land` — pull, rebase, push, open and arm the merge together — and close or delete a branch only after `headron landed` exits 0
- when: finishing a branch, closing a pull request or deleting a branch
- verify: `headron landed <branch>` exits 0, or the pull request shows auto-merge armed
- answers: a_pushed_lane_nothing_will_merge, a_branch_judged_landed_by_its_file_list, a_rebase_that_runs_before_a_push_that_will_be_refused, a_lane_on_a_replaced_history

## wait_on_a_pid_not_a_pattern

- move: wait on the harness's background-task notification or a PID; if a pattern is unavoidable, bracket its first character (`[s]leep`) so it cannot match the shell running it
- when: any wait, poll or kill that selects processes
- verify: `headron shell "<cmd>"` exits 0
- answers: a_wait_that_matches_itself

## print_a_literal_through_printf

- move: print any literal that can begin with a dash through `printf '%s\n'` or `print -r --`, and open one generated file after changing its generator
- when: a script that writes a fence, a flag-looking value or user text
- verify: the generated file's first line is the literal, and `headron shell` exits 0
- answers: a_leading_dash_argument_read_as_an_option

## ignore_instead_of_untracking

- move: stop a path mattering with .gitignore while it stays tracked; untrack a directory only once every clone holds a copy outside the repository
- when: a tracked directory that should no longer change in git
- verify: `git status` on a second clone after its pull still shows the files
- answers: an_untrack_that_deletes_on_every_other_clone

## pull_by_rebase_abort_on_conflict

- move: pull with `--rebase --autostash` (or `--ff-only`); on a conflict abort and name the files, so the tree is exactly as it was
- when: any pull, above all one a hook or a schedule runs unattended
- verify: `git diff --name-only --diff-filter=U` prints nothing after the pull
- answers: a_pull_that_leaves_a_half_merge

## match_the_act_not_the_tool

- move: key a guard on the ACT — the path about to be written, the commit about to be made — read from every tool's input, the shell's included
- when: writing any pre-action hook or policy check
- verify: the guard fires when the same act arrives through a shell heredoc
- answers: a_guard_matched_on_the_tool_name_rather_than_the_act

## plan_the_cut_from_the_named_parts

- move: when a cap fails, read the largest parts the breach names, plan the whole cut against every cap once, then build
- when: any size, byte or line cap that fails
- verify: one edit brings every cap under, measured before and after
- answers: a_turn_spent_rewording_instead_of_building

## audit_read_only

- move: run an audit with HEADRON_READ_ONLY=1 and never beside an editor; a suite that plants and restores holds the worktree lock
- when: any review, audit or measurement run while someone else edits
- verify: the suite refuses to start under HEADRON_READ_ONLY=1
- answers: a_read_only_audit_that_ran_a_mutating_suite

## read_the_authority_not_the_cache

- move: name the cache a reading comes from and read its authority — the API, git, the file — before acting on a page or a status
- when: acting on a status page, a badge, a dashboard or a remembered number
- verify: the step cites the authority it read and when
- answers: a_cached_reading_read_as_a_measurement

## silence_is_a_third_state

- move: give every probe three outcomes — answered yes, answered no, did not answer — and let only an answer move a verdict
- when: a probe, health check or classifier decides whether something is down, broken, empty or absent
- verify: a run with the network cut prunes, retires and fails nothing; it reports a blackout
- answers: a_silence_read_as_a_verdict, a_probe_invocation_read_as_absence, a_capped_agent_reported_running

## credentials_by_name_never_by_value

- move: refer to a credential by its variable name and load it from the keys file; never write the value into a command, a file or a handed-over block
- when: setting up, testing or rotating any key, token or password
- verify: the command text contains no credential prefix; `headron shell` allows it
- answers: a_credential_typed_into_a_command

## read_every_quoted_anchor_before_the_suite

- move: check every string a test quotes from another file against that file statically, before any planted suite runs
- when: editing a document or source file that tests quote, or adding a test that locates text by quoting it
- verify: `python scripts/plantcheck.py` reports zero findings over all anchors
- answers: a_quote_that_outlived_its_text

## diverge_before_converging

- move: write the choice as a brainstorm record — three options with a do_nothing baseline, axes, pre-mortems, kill signals — and converge only on an undominated option
- when: a strategic or architectural choice, a new route or agent, anything irreversible or expensive to undo
- verify: `headron brainstorm <record>` exits 0
- answers: a_first_idea_argued_as_the_only_option

## splice_new_objects_as_text

- move: insert new keys into a hand-formatted config as TEXT at a known anchor and read the file back; never reserialise the whole file
- when: adding entries to a JSON, JSONC, YAML or TOML file someone formats by hand
- verify: the diff shows only the added lines, and the file still parses
- answers: a_round_trip_that_drops_what_the_format_allowed

## run_a_script_by_its_shebang

- move: run a script as ./x or by the interpreter its first line names, never by its suffix; an rc of 2 from a wrong interpreter is NOT RUN, not FAIL
- when: invoking any test or guard script whose interpreter is not obvious from its name
- verify: the interpreter in the command equals the one on line 1 of the script
- answers: a_suffix_read_as_the_interpreter

## ahead_zero_means_sweep

- move: when a branch reads ahead=0 against its base, remove its worktree, branch and tags in the same step
- when: after a branch lands or is found already merged
- verify: worktree list and branch list no longer name the branch
- answers: a_finished_worker_leaves_its_resources_running

## scope_a_refusal_to_its_pipeline

- move: judge a shell refusal against the one pipeline it concerns, never the whole command line
- when: a hook or gate refuses a compound command
- verify: a planted command whose refused shape sits in a different statement passes
- answers: a_check_proven_on_one_shape_of_input

## generate_every_quoted_value

- move: print every quoted value with the format's own emitter — `safeedit.py quote` for a scalar, `safeedit.py entry` for a whole ledger entry — never type the quotes
- when: adding or editing any YAML value, ledger entry or config scalar that holds prose
- verify: the entry reads back equal to its fields, which safeedit.add_entry refuses otherwise, and `atlas.py check` exits 0
- answers: a_value_quoted_by_hand

## declare_a_surface_before_loading_it

- move: declare each connector, plugin, MCP server or skill in an allowlist with why it loads and its CLI equivalent, before enabling it
- when: adding any tool surface to an agent
- verify: the surface bound check passes with the new entry, and the loaded count equals the declared count
- answers: an_unallowlisted_tool_surface_that_grows

## sweep_only_what_regenerates

- move: sweep a cache only after proving its owner regenerates every target; anything installed or authored is moved, never deleted
- when: purging any cache, tool store or temporary tree
- verify: the sweep check refuses a planted source file in the target, and the purged tools still run after
- answers: a_cache_sweep_that_deletes_a_source_file

## wait_on_a_shared_lock_under_one_deadline

- move: retry a shared lock every time it frees, under one deadline for the whole wait, never a fixed retry count
- when: a step refuses NOT RUN because a sibling process holds a machine-wide lock
- verify: fake two lost races then a pass: land returns 0 after three attempts; a single-retry mutant returns 75
- answers: a_shared_lock_retried_once_against_siblings

## read_the_one_line_that_states_a_value

- move: anchor a freshness check on the one line that states the value, never on any rendering of it in the file
- when: a check verifies a version, count or path is current inside a file that also carries generated copies of it
- verify: a shallow clone or a stale navigation line is refused although a generated table in the same file carries the new value
- answers: a_check_satisfied_by_a_rendering

## put_a_worktree_beside_its_repo

- move: create every worktree beside its repository as <repo>-wt/<name>, and read a tree's files through files_under, which stops at any directory holding its own .git
- when: a branch, a testbed or a session needs a second checkout, or a new reader walks a tree from its root
- verify: plant a nested worktree holding a network import: network_modules still lists only the tree's own leak, in git and outside it
- answers: a_worktree_inside_the_tree_it_copies

## run_the_repo_by_its_declared_interpreter

- move: run a repository's scripts through the interpreter its manifest declares (`uv run python scripts/<x>.py`, or the installed launcher), never a bare `python3` whose version PATH decides
- when: invoking any Python script, test or contract check in a repository whose pyproject.toml declares requires-python
- verify: `uv run python scripts/atlas.py doctor` exits 0, and a bare-interpreter run below the floor exits 2 with NOT RUN instead of a traceback
- answers: an_interpreter_below_the_declared_floor

## replace_what_you_compact

- move: when a saver writes a compact form, it replaces the source in the same write
- when: a mechanism shrinks text a model will read
- verify: the source path no longer holds the long form, and the compact form is the only copy
- answers: a_compact_copy_kept_beside_its_source

## size_the_window_to_the_lane

- move: set the declared context window to the window the serving model accepts before computing a compaction fraction of it
- when: a harness names a context window the provider did not agree to serve
- verify: a request at the compaction threshold is accepted by the model, and a request above the model limit is the one that is rejected
- answers: a_declared_window_larger_than_the_lane

## benchmark_on_clones_before_trusting_a_fail_count

- move: run the change and its base back to back over the same pinned picks on read-only public clones, then sort every FAIL row by tool and cause before calling any of them a defect
- when: a gate, placement or verdict rule changes how many FAILs a consumer sees
- verify: compare.py over the two JSON runs names each row that moved, and every row that left FAIL is NOT RUN with a why, never a PASS
- answers: a_gate_that_proves_nothing_reported_as_fail

## pin_a_test_to_the_tree_not_the_host

- move: spawn the running interpreter, give planted commits a hermetic identity, and declare a toolchain-gated case with testgroups.host_skipped so the pin counts it and CI refuses it
- when: a test starts a tool, commits in a planted repo, or skips for a toolchain the host may lack
- verify: the same commit gives the same verdict on a clean host with a fresh venv from the lock, and a host skip under CI fails
- answers: a_test_that_inherits_the_host_environment

## score_a_mutant_only_by_its_named_assertion

- move: run an unmutated control first and count a mutant killed only when the assertion written for it fails, never by a non-zero exit
- when: a mutation run reports kills or survivors
- verify: a mutant whose child cannot import the module is scored not run, not killed
- answers: a_mutation_harness_scored_over_zero_runs
