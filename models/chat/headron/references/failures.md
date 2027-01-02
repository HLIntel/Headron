# Failure shapes

GENERATED from atlas.yaml/agent_failure_modes, most-sighted first.

## a_check_proven_on_one_shape_of_input

- shape: a check or a compatibility claim is verified where it was tried — a whole package, one dialect, one protocol revision — then declared for every input of its kind, and refuses correct input of another shape
- looks like: a verified command, and a hook that suddenly rejects good code; a passing MCP probe, and a client that cannot connect
- tell: a correct example fails the check while a planted break in it is refused too; or every probe passes and the real client is refused; or a parser of tool output locates rows on the desk and none on the CI runner, where an env var (GITHUB_ACTIONS) changes the rendering
- do instead: enforce measure runs every check on every correct example first; the MCP probe asks with every declared revision, and a revision captured from a refused real client is declared by that client name

## a_quote_that_outlived_its_text

- shape: a test locates its target by QUOTING the file it plants into — an anchor, a sentence, an index call — and an edit to that file removes the quoted text, so the test crashes or silently applies nothing
- looks like: a clean `headron check` followed by a suite that dies minutes in with substring not found
- tell: the failing line is an .index( or .replace( on a literal that no longer occurs in the file it reads
- do instead: read every quoted anchor statically, before the suite runs: mutation anchors, plant tables and file quotes alike

## a_generated_block_whose_input_is_the_index

- shape: a generated block computed over the TRACKED set drifts the instant `git add` changes that set, so regenerating before staging leaves the block stale and the commit is refused by a tree that was green a moment earlier
- looks like: a pre-commit refusal nobody can reproduce, because re-running the check after the refusal passes — the index moved between the two
- tell: the same block named twice in one session, each time after staging
- do instead: regenerate AFTER staging and stage again — stage, `check --fix`, stage. The index is an input, so it is part of the run rather than something done to the run

## a_pushed_lane_nothing_will_merge

- shape: work is pushed and a pull request opened, and nothing is armed to merge it — or it is armed but DIRTY while main or another open branch already carries every patch — so it sits finished-looking
- looks like: done, from the terminal
- tell: the branch is pushed and its pull request is open, but nothing is armed to merge it, so it sits unmerged
- do instead: made STRUCTURAL, not detected — .githooks/pre-push refuses a bare push of any branch, admitting only branchstate.py --land (full checks, pull request and auto-merge) or --publish-draft (fast gates and an unarmed draft pull request); --sync arms any open request opened elsewhere, as the gh user and never as GITHUB_TOKEN, whose merges would silence every workflow on main

## an_interpreter_below_the_declared_floor

- shape: a script is run by a bare `python3` that resolves to an interpreter older than pyproject's requires-python, so a stdlib module the floor guarantees (tomllib, 3.11) is missing and the run dies on import
- looks like: ModuleNotFoundError: No module named 'tomllib' from atlascore.py or safeedit.py, read as a broken contract or a missing dependency
- tell: the traceback's interpreter path is a system Python (3.9) while pyproject.toml says >=3.11; the same command under uv run passes
- do instead: atlascore refuses below the floor as NOT RUN (exit 2) naming the floor and the uv run command; run repository scripts as `uv run python scripts/<x>.py` or the installed launcher

## an_allowed_binary_whose_argument_nothing_adjudicated

- shape: a control checks argv[0] against an allowance and a denial list and stops, so a path carried in the command's ARGUMENTS reaches a decider that was never called
- looks like: a narrow-tools control with a correct sandbox decider beside it
- tell: the sandbox function is correct and complete, and grep finds no call site that passes it a command argument
- do instead: argument_paths resolves the paths a command carries and hands each to the same path_verdict the sandbox control already names, so there is no second copy of the rules

## a_success_rendering_read_as_an_answer

- shape: a call is counted as answered because its status code or exit code said so, while its payload carried nothing — and the empty answer is then scored as a WRONG one
- looks like: a successful request with a token count beside it
- tell: one answer path in the same file refuses an empty payload and another returns it, so the predicate was written twice and one copy is missing a clause
- do instead: every answer path judges its payload through one predicate that names the paths it requires, and a numeric zero or false stays an answer because those are values

## a_non_answer_scored_as_wrong

- shape: a scorer maps a refusal, a decline or an unparsed format onto WRONG, so the number measures the prompt or the parser instead of the model
- looks like: a large, clean improvement
- tell: a blind arm scores near zero on a yes/no question, below a coin flip, because the model declined to guess
- do instead: score returns None for a non-answer, and a run holding any None is refused; an external cross-model record with any errored record must declare its error_policy

## a_fixture_that_names_what_it_could_read

- shape: a test anchoring on a literal — a version, a budget, a file list — that later moves
- looks like: a passing test that planted nothing
- tell: the test's hard-coded value no longer exists in the file, so its planted edit changes nothing and the test still passes
- do instead: atlas_test.mutated, which refuses when the planted text equals the original

## a_guard_that_crashes_on_another_guards_input

- shape: a checker raising on malformed input that a different checker exists to report
- looks like: a broken harness, so the real finding is never reached
- tell: one checker throws a traceback on malformed input, and the checker whose job is to report that input never runs
- do instead: parse-first in atlascheck.check, and each guard catching and continuing

## an_instrument_wrong_in_its_scope

- shape: correct arithmetic over the wrong set — summing three conventions no runtime loads together, counting instruments no consumer installs
- looks like: a precise number, which is why it is believed
- tell: every sum is correct, but it was computed over the wrong set of items — and the set it MISSED is often the larger one: a per-turn cost counter that measured FILES on the entry path while tool schemas arriving over a protocol at runtime, 30,855 tokens measured at v3.59.0 of them, sat outside its window entirely; read as the total, the same counter predicted a fresh first turn near 21k tokens against 74k measured, and its override matcher read bare skill names while plugin skills are keyed plugin:skill, so 338 overridden tokens were still charged
- do instead: every instrument declaring what it does NOT measure, and a closer that disagrees

## a_test_that_inherits_the_host_environment

- shape: a test starts a tool by PATH name, or runs git under the ambient identity, so its verdict depends on the host it runs on rather than the tree
- looks like: a suite green on the authoring machine and red on a clean host: a missing locked requirement, a setup case answering unavailable, a hook refusing the commit identity, a pinned case count short by the cases of a toolchain the host lacks
- tell: the same commit passes on one host and fails on another; the failing case spawned python, python3 or git commit without the running interpreter or a hermetic identity, or skipped for a missing toolchain
- do instead: spawn sys.executable, put a python shim for it first on PATH, and pass a noreply author and committer identity in env= to every planted commit, and declare toolchain-gated cases with testgroups.host_skipped so the pin counts them and CI refuses them

## a_guard_matched_on_the_tool_name_rather_than_the_act

- shape: a pre-edit guard keys on the NAME of the tool that edits — Edit, Write, MultiEdit — and the agent writes the same files through a shell heredoc instead, so the guard never fires. It is present, correct, reachable, and blind to the path actually taken
- looks like: an agent walking into the exact traps the place it is editing has already recorded, while the guard that would have handed it that list reports nothing, because reporting nothing is what it does when it does not match
- tell: the guard has no misses to show. A matcher that never fired and a matcher that fired and found nothing print the same silence — and the agent's own edit log is the only place the mismatch is visible
- do instead: match the ACT, never the tool that performs it — a matcher that names tools is a list of renderings, and the shell is always the rendering nobody enumerated. Where the matcher cannot be widened, write repository files through the tools the guard does watch

## a_flow_value_split_on_a_comma

- shape: an unquoted comma inside a YAML flow mapping ends the value; the rest becomes a key holding null, and a loader that only refuses duplicates accepts the truncated record
- looks like: a declaration that reads complete in the file and is half missing once loaded
- tell: the loaded record has a key made of words and no value, and the field it split from ends mid-sentence
- do instead: the strict loader refuses a flow entry with no value at parse time, and values are GENERATED by `safeedit.py quote`, proven to read back in plain and flow position — never hand-quoted

## a_reader_that_drops_what_it_cannot_read

- shape: a reader meets a row, file or value it cannot parse and goes on without it — a skipped regex, a risk read as 0, a pipeline that does not parse read as no steps, a slot queue it could not list read as depth 0 — so the answer comes from what survived
- looks like: a normal verdict; nothing printed says a row was dropped
- tell: `except <Error>: pass` or a `.get(key, 0)` in a reader whose check-time twin refuses the same input
- do instead: one function reads the rows and returns the reasons it could not use one; the check reports them and the run-time caller refuses on them (decide.command_categories, NOT RUN in decide-engine), and weakening.py reports a head file that does not parse as NOT RUN, never as empty; slot.slot_status reports an unreadable queue or slot file as None with its reason in `unknown`, never as 0 or free

## a_generator_that_reads_the_disk_not_the_tree

- shape: a generator or count walks the directory on disk, so local build output and ignored files enter a document that CI, on a clean checkout, renders differently
- looks like: a green pre-commit and a red Contract job on the same commit
- tell: the generated table links to files under an ignored build directory that exist only on the machine that ran the example
- do instead: example walks read the tracked tree. DECLARED BLIND SPOT, a promise to come back — about 25 other globs still walk the disk, over directories no build writes into today

## a_count_typed_into_prose

- shape: writing a number into a document instead of generating it or naming the instrument
- looks like: an accurate sentence, on the day it is written
- tell: a number in a document disagrees with what the tool prints today, and no tool generated that number
- do instead: the generated blocks, and a reviewer who asks where a number came from

## a_suite_that_writes_the_owners_state

- shape: a test harness that inherits the owner's state directory, so every planted refusal, verify and session lands in the record the README counts as use
- looks like: busy real usage; it is the suite's own plants
- tell: a ledger or registry under the owner's home holding a planted fixture's name, or one session re-firing the same refusal shape dozens of times
- do instead: the planted suite pins HEADRON_HOME to its own temporary directory at start, and the one ledger writer refuses any test entry whose path resolves under the owner's home

## a_blanket_rule_over_unlike_things

- shape: one directive applied to a suffix or a directory whose members are not the same kind
- looks like: a tidy one-line fix that over-corrects the other way
- tell: after the fix, files that were fine before start failing, because the rule matched a suffix or folder whose members are not alike
- do instead: classification per kind, and a measurement taken after the rule rather than before

## a_generated_block_carrying_a_relative_link

- shape: a link inside a block that is rendered into more than one place, or moved between them
- looks like: a working link, in the document it was written in
- tell: the same generated block links correctly in one document and to a missing page in another
- do instead: relative_link_errors, for a block registered in MORE THAN ONE file, where the link cannot be correct for all of them. A block with one home is left alone — the first version of this guard refused those too and stripped 76 working links before the count showed it, which is a guard damaging the tree to satisfy itself

## a_roster_that_resolved_to_nothing

- shape: a glob, list or query that matches zero and proceeds — a build with no targets, a scan with no files, a campaign with no cases
- looks like: a clean pass, identical in every character to a real one
- tell: the check reports success while its list of targets was empty: zero files matched and it proceeded
- do instead: every list printing its count and refusing a zero — the fuzz build, exrun's coverage line, the example-coverage one-way limit and the instrument list

## a_backtick_inside_a_double_quoted_shell_string

- shape: writing a commit message, PR body or any text with `backticks` inside double quotes — the shell runs the contents as a command and substitutes its output, usually empty
- looks like: a successful commit. The text is simply GONE from the message, and nothing warns. WORSE, measured twice at contract 3.25.0 — when the substituted output carries a newline or a shell metacharacter, git reads the fragments as PATHSPECS and refuses the commit outright — so the files stay uncommitted while the agent reports success. A failed commit and a commit nobody made are indistinguishable from the command's own output; both were caught only by a later `git status --porcelain` showing the work still dirty
- tell: a phrase that was inside backticks is missing from `git log`, or the commit refused with a pathspec error while the agent reported success
- do instead: a quoted heredoc for every multi-line message, which this repository already uses almost everywhere; the one that slipped used -m with double quotes and lost a phrase into git history, where it cannot be corrected without rewriting shared history

## a_verdict_printed_and_not_gated

- shape: a script prints each step's exit code and then proceeds regardless — the verdict is displayed, never obeyed
- looks like: a thorough check. At 2.28.0 astshape printed rc=1 for a duplicate structure and the same one-liner committed and landed anyway; CI's required Contract job is what held the merge
- tell: the red verdict is on screen in the same output as the "armed" or "committed" line after it
- do instead: .githooks/pre-commit refuses a commit on a red fast step, and branchstate --land runs the gates in a clean checkout of HEAD and refuses to push on red — no flag skips either. In an agent's own shell, `headron shell` refuses a verdict piped into a filter without pipefail (3.42.0), called by the runtime's PreToolUse hook — the third occurrence was `atlas.py check | tail` exiting 0 over a leak

## a_suffix_read_as_the_interpreter

- shape: a file's checker is chosen by its suffix, and the file's first line names a different interpreter — `.sh` under `#!/bin/zsh` is judged by `bash -n` and refused for correct zsh
- looks like: a real syntax error in 19 scripts measured at v3.59.0 at once, each on a line that runs every day
- tell: every refused file shares a shebang the route never reads, and each refusal names that shell's syntax
- do instead: the interpreter the shebang names chooses the route and the gate, through one reader (atlas.yaml/routing_policy/shebang_dialects); the third occurrence was `headron gate` still printing `bash -n` after the enforcement step alone had been taught

## a_reader_written_once_per_caller

- shape: the same input — a path listing, a Python source — is read by a private copy of the reader in each caller, and each copy splits, caches or fails its own way: one crashes on a file the parse check already reports, one splits on newlines and drops a spaced path, one lists nothing outside a repository and passes
- looks like: one instrument green and another red on the same file, or a check that slows a little with every new caller
- tell: grep the reader's call (`ast.parse(`, `ast.walk(`, `"ls-files"`) outside its owning module: more than one hit is more than one dialect; a profile where one builder or walker runs once per caller is the same shape costing time
- do instead: one owning function per input, content-keyed where it caches — the parse, the walk and the command parser alike — and a parser_discipline row or forbidden_calls row that refuses the call anywhere else

## a_hook_that_runs_a_deleted_script

- shape: a harness hook or status line names a script by path, the script is deleted or moved, and the hook keeps firing — its error swallowed by a redirect or a non-blocking exit — so the check it ran stops while every session starts normally
- looks like: a quiet session with one guard never heard from again
- tell: a path in a hook command that does not exist on disk; the last line that guard ever logged predates the commit that removed its script
- do instead: deleting a script and every hook, status line and scheduler entry that names it in the same change, and a sweep that resolves every path a hook or scheduled job executes or changes into — on the host that runs it — and fails on one that is missing; a wrapper never turns a missing target into exit zero

## a_capped_agent_reported_running

- shape: a dispatched coding agent hits its plan's usage cap and idles instead of exiting, while the dispatcher sent its output to the null device, so the parent reads the run as still working until the timeout; one Codex run sat capped about twelve minutes reported as running
- looks like: a long but healthy agent run: the process is alive, the exit code is pending, no error was printed
- tell: the agent's own session log holds a usage-limit error event while its process is still alive and the output file is empty; the rate-limit field stays null, so only the error message carries the cap
- do instead: dispatching every agent through one wrapper that polls the agent's session log for the cap event and ends the run with a distinct exit code the parent maps to the next ladder step, never discarding the agent's output

## a_runtime_inspection_exposes_sensitive_fields

- shape: a raw service or process inspection renders inherited environment or argv into the agent transcript, turning a local status check into credential disclosure
- looks like: a diagnostic command returns a healthy-looking service record or a process list while its Environment or command field contains values that should never be copied into logs or chat
- tell: `launchctl print` or an unrestricted `ps -ax` is used even though lifecycle state and process identity are available without rendering sensitive fields
- do instead: use `launchctl list <label>` for lifecycle state and `ps -ax -o pid=,comm=` for process identity, or a service-specific diagnostic that redacts environment fields before output reaches an agent transcript

## a_wait_that_matches_itself

- shape: a wait or a kill selects processes by a pattern that the waiting or killing command's own command line also contains, so it waits on itself forever or kills its own shell
- looks like: a long job still running, or an unexplained exit 144
- tell: the job's output file already holds its final line while the wait loop keeps sleeping
- do instead: the harness's background-task notification or a PID instead of a hand-written wait loop; a `pgrep -f` pattern bracketed on its first character (`[s]leep`) cannot match its own shell, and `headron shell` refuses the unbracketed form (3.44.0)

## a_check_satisfied_by_a_rendering

- shape: a check asks whether a value appears ANYWHERE in a file, so any rendering of it satisfies the check while the one line that states it is stale
- looks like: a passing version check
- tell: the navigation line names an old version, and the check passes because a generated table in the same file carries the new one
- do instead: version_sites names a pattern for the one line that states the version

## a_plant_that_does_not_fail

- shape: a benchmark task's planted bug passes the task's own test, always or on some hash seeds, so an agent that changes nothing scores solved and a bad edit is the only way to lose
- looks like: a task every arm solves, or one every arm fails for a reason nobody can find
- tell: the unchanged plant exits 0 under the task test: ratelimit's test never asked for the first call, and dedupe's list(set(...)) kept first-seen order on 8 of 41 hash seeds
- do instead: agentbench runs each task's tests against its plant under 32 hash seeds and spends no agent unless every seed fails by assertion; a reference fix kept outside the task must pass

## a_turn_spent_rewording_instead_of_building

- shape: an agent treating a failing cap as a writing exercise — cut a phrase, re-measure, repeat — instead of reading what the check names and building the fix once
- looks like: steady progress; it is the same measurement taken several times
- tell: a size-limit breach fixed by trimming and re-running the check, once per sentence, until it passes
- do instead: a breach names its largest parts, so the cut is chosen once; measure every cap BEFORE editing and plan against it

## a_read_only_audit_that_ran_a_mutating_suite

- shape: a process that plants and restores tracked files running beside an editor it cannot see
- looks like: a clean tree afterwards, because the restore put its own bytes back over the edit
- tell: an agent told to read only ran the planted suite in a worktree another session was editing
- do instead: HEADRON_READ_ONLY=1 in every audit prompt, which the suite refuses, and scripted edits refusing while the suite lock is held

## a_second_declaration_of_one_value

- shape: the same fact written in two places, which agree until one is edited
- looks like: nothing, until the stale copy is the one being read
- tell: the same constant is written in two files, and after one edit they hold different values
- do instead: the version-site list, the generated-file list, and check refusing a declaration that exists twice

## a_cached_reading_read_as_a_measurement

- shape: acting on a page or a status that is served from a cache rather than computed now
- looks like: a failed change, so a working fix is re-done and distrusted
- tell: a page or status still shows the old value after the change landed, and a fresh uncached read shows the new one
- do instead: staleness_discipline, which names the cache and the authority for each reading

## a_derived_roster_written_out_by_hand

- shape: an instrument enumerates what it could derive from a declaration already in the tree, and its own comment argues that enumerating is the SAFER choice
- looks like: a plausible bar. It prints percentages that are individually right and a set that is incomplete, and nothing in the output says which languages it never looked for
- tell: the tool's list of items was typed by hand, and the declaration it should have read holds more items
- do instead: linguist_names, which is complete over routes because linguist_name_errors refuses a route missing from it, and a suffix table derived from the router rather than typed — 13 enumerated suffixes against 53 routed ones, measured at 2.27.0

## a_generated_page_loaded_as_a_component

- shape: a directory a runtime loads WHOLE — every .md a command, every folder a skill — is given a directory scope, so the guide this atlas generates there is loaded as a capability nobody wrote
- looks like: one more scope and one more generated guide, both green under every check this tree runs
- tell: a slash command, skill or agent named HEADRON appears beside the real ones after a directory gained a scope
- do instead: PLUGIN_LOADER_DIRS, whose scopes the plugin probe refuses, and the land commands shipped as user-only skills rather than as a commands directory

## a_gate_that_resolves_to_silence

- shape: a pack NAMES a tool for a role and never says what command drives it, so the gate resolves to nothing and the change merges with a gate that never ran
- looks like: a full manifest. The role is filled in, the reviewer sees a tool, and the unrunnable gate and the passing gate print the same nothing
- tell: the plan lists a gate and `headron gate` prints no command for it
- do instead: role_coverage_errors in atlasinv, which refuses any (pack, role) pair that is neither runnable nor declared `none` — 44 of 315 pairs at 2.26.0, every one closable by a command the same manifest already declared

## a_lookup_that_reparses_per_call

- shape: a new rule calls an uncached loader once per item it checks, so its cost is items times parse — correct output, and a regression nothing sees because nothing measures time or calls
- looks like: a green check that got slower. At 2.26.0 one check() parsed about 37 YAML files 671 times (73% of its wall clock) and the suite took 137s; 315 of the parses came from a coverage rule written that session. Behind it, 11 reads bypassed the strict loader, so one defect was a speed regression AND a silent duplicate-key hole. At 3.64.0 the read layer did it — text_of held a file only 2s after its last write, so every plant and restore of atlas.yaml left it unheld and one core shard re-read 300 KB 123,961 times (15.5s under cProfile)
- tell: a check got slower and a profile shows one loader or reader called once per item, even a cached one
- do instead: strict_yaml cached by CONTENT, forbidden_calls/yaml_loader_bypass, and a parse budget derived from the tree — each tracked YAML file at most once per check — mutation-tested by planting the cache off, which reproduces the 671 and is refused; text_of's racy window follows the clock (atlasparse.settled_after, 50ms on a sub-second stamp), held by a read budget of one disk read per 50 calls, mutation-tested by planting the coarse window back

## a_mutation_harness_scored_over_zero_runs

- shape: a harness that reads an exit code as a verdict, so a run that never happened scores exactly like a run that failed — and a probe run in a different process vouches for it
- looks like: a perfect score. At 2.27.0 a zsh `$S:scripts` (`:s` is a substitution modifier) failed before any test ran and scored 5 of 5 mutants KILLED; fixed, the suite's own sys.path insert shadowed every mutant and scored 6 of 6 SURVIVED over the real module. At 3.62.0 mutants run under `python -I` scored KILLED because the child could not import the mutated module, not because a case failed
- tell: every mutant is scored killed, or every one survived, though no test actually executed
- do instead: a mutant counts as killed only by the NAMED assertion written for it, beside a control run that must pass, with the import checked in the SAME process as the suite

## a_check_edited_by_the_diff_it_checks

- shape: one diff drops an enforced_by reference, deletes the test that plants the defect or lowers the case pin, and every gate passes, because every gate ran from the commit it was judging
- looks like: a green land. Agents in published benchmarks edit the evaluator, delete failing tests and remove the defence a test failed on (RewardHackingAgents, ImpossibleBench, SpecGuard); a gate the change can edit is read as a suggestion. The GitHub App ran the head's own verify.py with the head's own gate list, and a head that deleted atlas.yaml ended neutral, which GitHub's branch protection counts as passing
- tell: an atlas.yaml or testgroups.py hunk that only removes, in the same diff as the code it guarded
- do instead: the CI step runs the BASE's scripts/weakening.py, which parses both commits as data and refuses a removed enforcer or row, a lowered pin, a deleted test, hook or workflow, or a removed CI step, unless a Weakens trailer naming the finding with a reason declares it. The head's copy runs only when the base has none. The App takes verify.py, the gate list and what kind of repository this is from the default branch

## a_lane_on_a_replaced_history

- shape: a branch forked from a history the base later replaced; it shows as conflicted ("dirty") forever, cannot merge, and its real change is stranded — then closed, because a stuck pull request looks finished
- looks like: an old pull request nobody can merge. Pull request 90 carried an effects lattice, a name resolver and a version-claim refusal; it sat dirty for a day and was closed unported (3.41.0-3.45.0)
- tell: `headron landed <branch>` reports hundreds of unlanded commits for a branch that made two
- do instead: land a branch within its bound (branch_policy), and when `headron landed` says STRANDED, port the change by patch onto the current base the same day

## an_agent_landing_that_targets_the_atlas

- shape: a tool that lands work reads its policy and runs its git commands from the same root, so run from another repository it branches, commits and pushes against the policy's own repository
- looks like: an installed landing command that works perfectly in the repository that wrote it
- tell: every git call in the landing passes the policy root as its working directory, and nothing asks which repository the caller is standing in
- do instead: atlasgit.worktree answers whose tree is changing, separately from ROOT, and refuses outside a git repository; a consumer's clean checkout runs the gates this atlas routes for its changed files; enforce.py `check --tracked` sweeps the caller's tree (enforce.tracked_here) — the second occurrence, 3.43.0, swept Headron's 401 files from a consumer and passed

## a_rebase_that_runs_before_a_push_that_will_be_refused

- shape: a fetch-rebase-push chain rebases FIRST, so when the push is refused — branch protection, a missing permission, a required review — the local tip has already been reset onto the remote and the commit is no longer on the branch
- looks like: one push error, read as the only failure; the branch then reports ahead=0 and a clean tree, exactly as if nothing had been written
- tell: a push or gate error and ahead=0 in the same run, and the commit is reachable only from `git reflog`
- do instead: dry-run the push (`git push --dry-run`) or read the branch protection BEFORE rebasing

## a_prerequisite_reported_as_the_capability

- shape: one of several conditions a capability needs is satisfied and the capability is reported working — a bridge registered with no client installed, a key present but unauthorised, a route added that nothing calls, a list widened that no reader reads, a model listed by a provider's list or a health endpoint answering 200 read as the model being able to serve the task
- looks like: an honest, verified fix that names correctly the one thing it actually checked
- tell: list every condition the capability needs and check each one; the feature still does nothing end to end
- do instead: a fix is reported as PREREQUISITE SATISFIED until something has been driven through it

## a_round_trip_that_drops_what_the_format_allowed

- shape: a config is read with a permissive parser, edited as objects, and written back with a STRICT serialiser that cannot represent what the format allowed — comments, key order, trailing commas. The parse succeeded, the write succeeded, and the file is now missing the part no schema describes
- looks like: a clean diff of the change you intended, with a suspicious number of DELETIONS beside it
- tell: the added and removed line counts are both large for a change that only appends; removed lines are comments, or are identical to added ones except for encoding
- do instead: a JSONC or YAML file with comments is edited as TEXT, never as a parsed object graph. The comments are the essential part - they record why a line exists, which no key name carries

## a_command_handed_over_with_an_assumed_path

- shape: a command block is handed to a person to run on THEIR machine naming paths the author never saw there, so it fails on the first line that assumed
- looks like: a copy-ready block
- tell: no such file or directory on a path the author inferred from a convention, never listed on that machine
- do instead: resolve paths inside the command (`headron --where`, `git -C "$(...)"`, a search) or name only paths seen on that machine

## a_second_claimant_of_a_singleton

- shape: two instances of a control-plane daemon — one started by the desktop app, one from a terminal or a package manager's service — both claim work from the same queue, so tasks run twice, race on the same worktree, or are acknowledged by one and executed by neither
- looks like: duplicated or vanished work with every process healthy and every probe green
- tell: count running instances by command line: more than one, each holding a claim; the claim log shows the same task accepted twice
- do instead: a singleton takes an exclusive lock or lease before claiming anything and exits when it cannot, and a start from a second surface attaches instead of spawning; the host runs `hostshape.py singletons` over its declared singletons at session start and on a timer (enforced locally)

## a_finished_worker_leaves_its_resources_running

- shape: a worker reports done while something it started lives on — a background loop reparented to init, a linked worktree on a landed or deleted branch, a task directory of an archived agent, a container VM running with no container in it — and nothing that remains owns stopping it
- looks like: a machine that is hot, full or slow with every task marked complete and every agent idle
- tell: processes with parent pid 1 and no service label whose command is a test runner, a shell wrapper or a scratch script; worktrees whose branch has no commit outside the default branch; task directories whose owner is archived or whose issue is closed; a container runtime whose VM is up with zero containers, still holding memory and a listening resolver
- do instead: closing is verified, not asserted: the worker stops and reaps what it started, removes its worktree, and a sweep run at session end and on a timer names every leftover by owner and stops the ones that are provably finished

## an_unallowlisted_tool_surface_that_grows

- shape: an agent's tool surface — remote connectors, MCP servers, plugins, skills — grows without a declared allowlist; every surface costs its schema or description on every turn and dilutes tool choice, so results and token efficiency degrade silently
- looks like: more capability: each addition reads as helpful and nothing fails
- tell: the count of loaded tools, plugins and skills per agent rises with no declared allowlist entry naming why, and several loaded surfaces duplicate a CLI already on PATH
- do instead: a declared per-agent allowlist naming why each surface is loaded and its cli_equivalent, and a guard that reads every harness's live configuration and fails on anything loaded but not allowlisted, or loaded as MCP when a CLI equivalent is declared

## a_cache_sweep_that_deletes_a_source_file

- shape: a cleanup treats a cache directory as wholly derivable and deletes it, and the only copy of a hand-written source — a build recipe kept beside the artefact it builds — goes with it
- looks like: a reclaimed cache, and weeks later a rebuild that cannot find its recipe
- tell: a source-shaped file (a recipe, a script, a config) under a cache path, and a live reference to that path
- do instead: a sweep deletes only what is re-derivable: `hostshape.py sweep <paths>` refuses any source-shaped file outside a declared derivable directory, and a source file never lives under a cache (enforced locally)

## a_value_quoted_by_hand

- shape: text is placed inside a quoting context — a YAML scalar, a shell string, a pattern — by typing the quotes, and a character that context reads as syntax (an apostrophe, a colon, a comma, a backtick) ends the value early
- looks like: a one-line ledger or config edit after which the whole file stops parsing, or parses short
- tell: the value was typed between quotes rather than printed by the format's own emitter, and the breaking character sits inside prose
- do instead: every value is generated: `safeedit.py quote` for one scalar, `safeedit.py entry` for a ledger entry, a quoted heredoc for a shell message

## a_passed_verdict_recomputed_on_identical_content

- shape: a gate verdict is recomputed for content it already judged — the same tree, the same gates — because the verdict was keyed to the attempt, not the content
- looks like: a land that waits behind every other branch's suite again after a push or forge refusal
- tell: the refused land's tree hash equals the tree whose suite passed minutes ago — check EVERY layer that judges it, not the first one cached
- do instead: clean_checkout_errors remembers a PASS by sha256 of the tree and gate argv in the git common dir; a failure or NOT RUN is never remembered. At 3.64.0 the cache covered the gates but not the full local-ci replay, so a push refused after a green 574s replay re-ran the whole matrix on the same tree at the retry; cilocal.replay_once keys the replay the same way, and the pre-push hook admits a landing of the replayed commit without re-running fast

## a_shared_lock_retried_once_against_siblings

- shape: a waiter retries a shared lock once after it frees, and a sibling waiter takes it first, so the waiter gives up having done nothing
- looks like: land NOT RUN twice in a row, nothing pushed, while every other session's suite kept running
- tell: the land output prints 'landing again' once and then NOT RUN on the second attempt
- do instead: land loops on NOT RUN each time the suite lock frees, under one LAND_WAIT deadline across every retry

## a_worktree_inside_the_tree_it_copies

- shape: a worktree is created inside the repository it copies (a desktop default puts it under .claude/worktrees), and every walk rooted at the repository reads the copy as this tree's source
- looks like: a planted-suite case fails on modules no branch holds, and a privacy scan lists the same file twice
- tell: a failing path begins with .claude/worktrees/ or another directory that holds its own .git
- do instead: files_under reads git's own file set and prunes every directory holding a .git; the agent hook lane-guard refuses a git worktree add into a work tree; worktrees live beside the repo in <repo>-wt/

## a_cache_key_that_leaves_out_an_input

- shape: an answer is kept under a key someone wrote by hand, and the key names the question but not everything the answer was read from, so an edit leaves the old answer in place
- looks like: a search that is correct in every fresh process and cites deleted text as current in a long-lived server
- tell: a module-level dictionary named as a cache whose key holds only the caller's arguments while the function under it reads files
- do instead: keep no key at all where the source is an object, by hanging the answer on that object so both go together; otherwise derive it through contentcache.Store or contentcache.by_value, and record what the derivation opens to prove the key names it

## a_documented_step_names_a_dead_command

- shape: a first-contact text tells the reader to run a verb or flag the CLI no longer has, so the first step is a usage error
- looks like: a ready next step in README, CHAT.md, llms.txt or a skill
- tell: exit 2 with invalid choice on a command copied verbatim from an entry surface
- do instead: every `headron <verb> --flag` in a span, fence or entry prose ("the X verb") must parse against command_table()

## a_failed_step_shown_as_done

- shape: a handler catches every error of a step a person or a check waits for, says nothing, and the next line reports success
- looks like: a "Copied" label after a clipboard write that failed, or a clean safety scan that skipped the files it could not read
- tell: an empty catch, `.catch(() => {})` or `except Exception: pass` around the one call the next message is about
- do instead: put the success message after the call inside the try, and say what failed in the handler; `change.errors_stay_visible` under `prove` refuses a new silent handler

## a_style_variable_nobody_defines

- shape: a stylesheet or a component reads a CSS variable that no file defines, left behind by a rename or copied from another project
- looks like: a border or background that is simply missing; the browser drops the whole declaration and reports nothing
- tell: `var(--name)` with no fallback, and a search for `--name:` across the project finds no line
- do instead: rename a variable and every use in one change; `change.design_tokens_resolve` under `prove` refuses a use left behind and names the new variable when there is exactly one

## a_landing_command_force_pushes

- shape: a landing helper rewrites a published branch after rebasing even when the operating contract forbids forced pushes
- looks like: the helper reports a successful leased push while replacing the remote branch history
- tell: a divergent remote branch is updated rather than refusing the push
- do instead: push without force and reconcile a rejected divergence without overwriting remote history

## a_partial_edit_set_from_a_failed_assert

- shape: a script editing several files asserts on an anchor part-way through — the files before the assert are written, the rest are not, and the tree is left half-changed while the traceback scrolls past under a later tool's green
- looks like: a clean contract check over a rule nothing checks. The declaration landed, its enforcer did not, and every count still printed
- tell: a LINTER's pass read as covering the whole edit. Ruff said all checks passed because what it linted was valid — it had no opinion about the half that was never written
- do instead: resolve every anchor BEFORE writing anything, or give each file its own run; and never read a later tool's verdict as coverage of an earlier tool's failure

## a_restore_from_a_stale_journal

- shape: a plant journal left by a killed run is applied AFTER its tree was refreshed from elsewhere, writing pre-plant bytes over newer content that the journal knows nothing about
- looks like: a file reverting to an older version with no edit in the diff that anyone made, and a gate failing on content the author never wrote
- tell: a restore that reports success on a tree it was not taken from
- do instead: restore BEFORE syncing, never after — a journal describes the tree it was taken from, so applying it to a different one is a write, not a repair

## a_walk_over_paths_another_session_owns

- shape: a walk lists paths another session owns (worktrees, temp branches, lock holders), then opens each one; a sibling removes one between the listing and the open, and the walk raises instead of reporting it
- looks like: a planted suite that dies with FileNotFoundError on a temp directory no file in the diff names, and passes on the rerun
- tell: the missing path is under a temp root or another branch, and `git worktree list` no longer shows it
- do instead: a listed path is a claim, not a handle: the per-path read catches the vanish and reports the row PRUNABLE; `git -C <path>` (exit 128) is safe, `cwd=<path>` raises before git runs

## a_working_directory_snapshotted_on_every_turn

- shape: an agent snapshots or indexes its working directory once per turn, so the SIZE OF THE cwd becomes a per-turn cost — and the cost is charged to the model's apparent latency, where nothing about the prompt, the token count or the tool list predicts it
- looks like: a slow agent that still answers correctly; a status of BROKEN on a binary that works
- tell: turn time is flat across wildly different context sizes, and the agent's own log names the directory — halving the context made the turn SLOWER, while the bare model served 31k tokens in 2.2s
- do instead: refuse a tree-sized cwd at dispatch (home, a filesystem root, a temp root) and pass a project directory; measure one prompt across several cwds before blaming the model or the tokens

## a_fault_that_fails_fast_masking_a_slower_correct_path

- shape: a broken artefact makes an expensive operation abort early, so the system is FASTER while faulty; repairing the artefact restores the full cost and the fix reads as a regression
- looks like: a correct cleanup that made things measurably worse, and a temptation to revert it
- tell: removing a stale lock, cache or marker increased the time it was supposed to reduce
- do instead: after removing a mask, RE-MEASURE — a mask hides a cost rather than removing it, so the number to fix is the one the mask was hiding, not the mask

## a_commit_hash_read_as_the_content_it_carries

- shape: a branch is judged merged by whether its commit HASHES reach the base, and a squash merge lands the same content under a new hash
- looks like: a branch reported active with work ahead of the base
- tell: commits ahead of the base, and `git diff` against the base is empty
- do instead: compare the tree the branch carries with the base, never only the commit count

## a_run_that_loses_everything_on_one_hang

- shape: a batch has no bound on a call, or does not catch the bound expiring, and writes results only at the end — so one hung call ends the run and discards every result already finished
- looks like: a long run that "failed", with nothing recorded to show for the part that worked
- tell: the output shows finished lines for earlier models, and the evidence file holds none of them
- do instead: every subprocess call carries a timeout (guarded); a benchmark catches the expiry as one non-answer and records after each model

## a_search_that_skips_what_it_cannot_see

- shape: a sweep runs through a shadowed search tool — the Claude Code shell replaces grep and find with an embedded ugrep that honours .gitignore and reads -E alternation differently — so ignored files are never searched and the sweep reports clean
- looks like: a clean sweep
- tell: a Python scanner over the same paths finds hits that grep in an agent shell did not
- do instead: a STANDING VERDICT (graduated from intake at 3.2.0) — no in-tree guard can reach the harness shell

## a_gate_that_aliases_another

- shape: many gate names resolve to one command — the plain test runner, a bare runtime, a bare build tool — so each reads as its own passed check while one run proved only the first
- looks like: broad gate coverage, every name resolving
- tell: race_detection resolves to `go test` without -race, and so do timeout, auth and contract tests
- do instead: gates_resolve_distinctly fails any collision outside gate_alias_groups, and a bare runtime or library driver resolves to absent with its closer

## a_class_that_skipped_its_base

- shape: a specialised policy class lists its own requirements and silently drops the base ones every member of the family needs
- looks like: a complete checklist for the special case
- tell: an API or security change must pass its own gates but not the compile, format and unit tests every code change needs
- do instead: profiles declare `extends`, and required_gates resolves the base first

## a_flat_task_read_as_a_ranking

- shape: a task every model passes, or every model fails, moves every model's score by the same amount and is read as part of the ranking, so it adds width to a table and no information to an order
- looks like: a suite whose totals differ by less than one task's weight, or a round with one score for every model
- tell: one task at 0.0 in every model, or one round at the same rate in every model
- do instead: the screen splits tasks into flat_pass, flat_fail, discriminating and unmeasured over the models that answered, ranks on the discriminating tasks only, and reports each model with a Wilson interval; a model that cannot echo the census canary (a classifier) is excluded with its reason, since a model that fails everything turns every task the real models pass into a discriminating one

## a_chain_lane_read_as_a_model

- shape: a router chain is ranked as if it were a model, while the router served whichever model answered first, so several entries are one model and a dead first choice is invisible
- looks like: five distinct free models clustered at one score
- tell: small, code, judge, cheap and deep all served codestral after their first choices returned 400, and scored 0.861 to 0.877 in one external run
- do instead: an external record refuses a freeroute-* entry that names no resolved_model

## a_task_one_arm_could_not_see

- shape: an A/B task needs an input only one arm was given (the repository's policy file), and its score is pooled into the accuracy difference, so the total measures the missing file
- looks like: a large accuracy lift across every model
- tell: blind 0 of 8 and headron 7 of 8 on the gate-policy task moved a four-task total from 40.8% to 59.2%, while the three code tasks moved by 2 of 41
- do instead: a paired external record marks such a task blind_input absent and its code_only sum must equal the tasks the blind arm was given the input for

## a_seed_that_fails_a_check_nobody_named

- shape: a task's untouched starting files already fail a gate, because the scratch copy lacks the repository's own tool settings
- looks like: two arms differ on clean gates while both pass the tests, and the gap sits on the same few tasks every time
- tell: the failing gate reports a line the agent never edited, or passes when run inside the repository
- do instead: copy the settings each gate reads into the scratch directory, and refuse any seed that fails a gate before an agent is spent

## a_score_taken_where_the_scored_agent_can_write

- shape: an agent's work is checked by running the test and settings that sit in the directory the agent was editing
- looks like: a task counts as solved, and the bug is still in the source while the test or a new file beside it changed
- tell: the scoring command's working directory is the one the agent was started in
- do instead: score in a fresh copy of the task and carry across only the modules the task shipped

## a_control_arm_that_can_load_the_tool_under_test

- shape: the arm meant to work without the tool runs in a host that still loads it from a plugin or server configuration
- looks like: the two arms converge, and the control arm's transcript names a command only the tool provides
- tell: the agent was started with the host's plugins and servers loaded, whatever its settings sources say
- do instead: start both arms with plugins and external servers off, and assert those flags in a planted case

## a_defective_task_carrying_the_difference

- shape: one task cannot be answered from what either arm was shown, guesses split unevenly, and that one task carries the whole difference between the arms
- looks like: a small, real-looking code-only lift
- tell: a slice ended before the function the answer needs; 3 of 20 against 5 of 20 there was all of a 20-to-22-of-41 lift, and the two sound tasks were 17 of 21 in both arms
- do instead: a paired external record keeps a defective task in excluded with its cause and no counts, and refuses a lift key without the discordant pairs that would test it

## a_named_mechanism_that_does_not_exist

- shape: policy prose sends work to a job, file or workflow that nothing implements
- looks like: a covered case, with a place named for it
- tell: the policy says a scheduled workflow runs these examples, and the workflows directory holds no such file
- do instead: every backticked path in a document must exist, and a place is named by its path

## a_bad_result_captioned_and_passed

- shape: a result that is bad or off-goal gets a caption (a chance baseline, a footnote, "sample") and the work moves on, instead of the cause being diagnosed and fixed on the run that produced it
- looks like: an honest report — the number is true, and the defect behind it ships
- tell: a surprising score is published beside a baseline or caveat, with no miss ever printed
- do instead: taskbench refuses to record a non-answer, or an arm where Headron scores BELOW blind, and --misses prints every wrong answer so the cause is named before any number is kept

## a_mutation_planted_where_the_checker_never_reads

- shape: a test plants a defect in a source file, and the checker under test runs in the same process with that module already imported, so the planted code is never loaded
- looks like: a mutation test of a code rule
- tell: the planted file differs on disk and the in-process verdict does not move; a subprocess would see it
- do instead: plant a code-shaped defect in the object the checker receives (a parser, a record), or run the checker in a subprocess — never edit a module the running suite already imported

## a_finding_collected_and_never_judged

- shape: a check gathers one more kind of finding into its report and its exit code is still computed from the kinds it had before
- looks like: a passing gate whose own report lists the problem
- tell: the finding is in the record the check prints as JSON, and the check exits 0
- do instead: compute the verdict from the whole table of findings, so a kind that is added is judged by being there

## a_hook_whose_repository_a_check_inherits

- shape: a git hook exports which repository it runs in, the check it starts passes that on, and git obeys it over the working directory, so a test's planted repository is the committer's own clone
- looks like: a refused commit; the test's own commits are already on the branch, and its settings in the clone
- tell: commits by a fixture's identity on the branch being committed to, or a clone that says it is bare
- do instead: strip the variables that name a repository where every check is started, never in each test

## a_local_tweak_that_edited_a_public_repository

- shape: a user-config path that is a SYMLINK into a tracked repository, so editing the convenient copy edits the repository with all its gates
- looks like: a local preference change, until the push is refused by a branch rule
- tell: a one-line edit to a file under ~/.claude that turns up as an unpushed commit on a public repository's main
- do instead: the shipped copy carrying its own budget, so the edit is judged here rather than discovered in a consumer's per-turn budget; and landing it through a branch like any other change

## a_plant_left_by_a_killed_run

- shape: a test that plants a defect and restores it in a finally block, killed by a timeout before the finally runs
- looks like: a real defect in the repository, found by the repository's own checker
- tell: a reviewer's verify reported a contract drift the source never contained — the planted value, verbatim
- do instead: a journal written before every plant, a check that refuses a leftover, SIGTERM turned into an exit, and --restore

## a_local_green_read_as_a_verdict

- shape: passing on this machine and reporting it as passing
- looks like: a green ladder; the absent thing is absent HERE only
- tell: everything passes on this machine, and the tool it depends on is missing on the CI runner
- do instead: continuous integration as the authority, packprobe for per-machine facts, and tool_claims, where every step above `declared` must name the machine it was measured on

## a_shape_written_twice

- shape: two functions with different names and identical structure, each checking one list
- looks like: thorough coverage that disagrees once one copy is fixed
- tell: two near-identical functions check two lists; a fix landed in one and not the other
- do instead: astshape, which compares canonical ASTs with names and literals erased

## an_arm_that_shipped_and_could_never_run

- shape: a module is packaged for consumers although it depends on something only this checkout has — here `git ls-files`, which an installed wheel has no tree to answer
- looks like: coverage. The capability is in the list, in the package, and in the docs, and the first consumer to call it gets an empty result rather than an error
- tell: installed users get an empty result from a feature that works in the source checkout
- do instead: the wheel ships only the launcher, which runs the resolved atlas's own harness (3.7.0), plus wheel_import_errors, and the question that finds it — name the line that reaches it in an INSTALL, not a checkout

## a_later_definition_that_silently_wins

- shape: an edit that rebuilds a file from slices with the end index before the start duplicates a span; Python keeps the LAST definition, so every test passes over two copies of a function
- looks like: a clean test run. Nothing is wrong with either copy, and the suite cannot see that there are two — the byte limit caught it, four thousand bytes after the fact
- tell: a file grew by the size of one function and its def appears twice
- do instead: context_policy/install_footprint, a size limit that only falls, which is the only instrument here that reads a file's WEIGHT rather than its meaning

## a_tie_that_was_an_artifact_of_the_question_set

- shape: two arms of an experiment score identically and the tie is reported as a finding, when it was a property of how narrow the questions were rather than of the arms
- looks like: the strongest possible result — equal accuracy at a third of the cost. At 2.26.0, over two question kinds, routed and whole_tree tied at 98.5%; a third kind at 2.27.0 separated them, 96.8% against 97.5%, and the honest claim became a trade rather than a free lunch
- tell: two arms score identically over a question set of one or two kinds
- do instead: abtest.py asking three question kinds over every pack and reporting the gap in both directions — an arm that wins on accuracy and loses on cost is the normal case

## a_lookup_by_name_that_finds_the_dead_record

- shape: a record is looked up by a NAME that outlives it — a branch name reused after its first pull request merged — and the lookup returns the finished record instead of nothing
- looks like: every step printing ok. `gh pr view <branch>` returned the merged pull request 26, no new pull request was opened, auto-merge was armed on a merged request as an exit-0 no-op
- tell: a lookup by name returns a record already merged or closed
- do instead: _pull_request listing OPEN requests only — the open request is the identity and the name is a rendering — and land() exiting 0 only on an `armed` verdict

## a_restore_that_erases_a_concurrent_write

- shape: a test plants a defect, saves the file's bytes, and restores them afterwards — erasing anything another writer put in the file while the defect was planted
- looks like: nothing at all. An agent edited atlas.yaml while the suite ran in the background; the restore wrote back the pre-edit bytes, the entry vanished, and no command failed. Reproduced deterministically at 2.27.0 by writing inside mutated()
- tell: an edit made while a suite ran in the background is gone and no command failed
- do instead: mutated() comparing the file to what it planted before restoring — a difference keeps the other writer's version beside it and fails the run — and suite_lock, one mutating suite per worktree. The practice beneath both — never edit the tree while that suite runs

## an_anchored_insert_that_silently_did_nothing

- shape: an edit anchored on text that is not there — str.replace returns its input unchanged — and it COMPOUNDS when each new edit is anchored on the one just written
- looks like: a script that printed ok. Three failure-mode entries were each anchored on the previous; the first was erased by a concurrent restore, so the second's insert did nothing, removing the third's anchor. Three records lost, zero errors, found only by listing the keys
- tell: the edit script printed ok and `git diff` does not show the insert
- do instead: safeedit.replace_once (refuses 0 or 2+ matches), write_verified (every write read back), anchoring on a COMMITTED key and never on a sibling written in the same batch, and verifying each record by parsing the file after the write rather than by the script's exit

## a_pull_that_leaves_a_half_merge

- shape: a bare `git pull` merges; on a conflict it leaves the half-merge in the working tree, and every later pull refuses with "Fix them up in the work tree" until someone resolves it by hand
- looks like: a routine sync. The first sign is a later pull failing, often in a session-start hook nobody reads, while conflict markers sit inside notes the editor renders (3.44.0, a vault synced from two machines)
- tell: git says "you have unmerged files" or "Fix them up in the work tree" on a pull nobody ran by hand
- do instead: `git pull --rebase --autostash` (or `--ff-only`), aborting on conflict and naming the files

## a_branch_judged_landed_by_its_file_list

- shape: a pull request is closed or a branch deleted as "already on main" because every file it touches exists on main — the file list says where a change went, never whether it arrived
- looks like: a careful cleanup. Every path checked out; the two closed branches carried an unshipped landing fix and a freshness gate, found only when the work was looked for again (3.41.0)
- tell: the closing comment cites file names, and no `git cherry`, diff or patch comparison appears before it
- do instead: `headron landed <branch>` before any close or delete: patch equivalence by `git cherry`, and a squashed branch counts as landed only when merging it would leave the base tree unchanged

## an_untrack_that_deletes_on_every_other_clone

- shape: `git rm --cached` removes a path from the index to stop tracking it; the next pull on every other clone DELETES the working file, because to git the path was removed
- looks like: a harmless cleanup — the file is still on disk in the clone that ran it
- tell: a diff shows a tracked directory removed with `--cached`, and the repository is pulled by another machine
- do instead: add the path to .gitignore and leave it tracked, or untrack it only after every clone holds a copy outside the repository

## a_validator_that_diverges_from_its_spec

- shape: a hand-written implementation of a published spec differs from it on a case the tree never exercised, so every check passes until the first instance that reaches the difference
- looks like: a correct schema refusing correct data. At 2.28.0 `^https://` refused every https URL because the validator used re.fullmatch — JSON Schema patterns are unanchored searches — and all eighteen existing patterns happened to be anchored at both ends. The reference cross-check that would have caught it covered manifests only, a window smaller than the defect
- tell: our own validator rejects data that the reference implementation of the same spec accepts
- do instead: re.search per the spec; the jsonschema reference run over EVERY output record, not only manifests; a standing test that the C YAML loader equals the reference on every file

## a_regex_escaped_twice

- shape: a pattern written through two layers of quoting gains a second backslash, and an escaped dot then demands a literal backslash instead of a dot
- looks like: a schema that reads correctly and matches nothing — caught only because the frozen record test validates a REAL record against it rather than trusting the schema text
- tell: the pattern contains a doubled backslash, so it matches a literal backslash and never the intended text
- do instead: validating every schema against records the repository actually produces, and copying a pattern from a definition already proven rather than retyping it

## a_claim_made_before_it_was_verified

- shape: reporting an outward-facing action — pushed, merged, landed — without reading it back
- looks like: a finished task, to everyone but the person looking
- tell: the report says pushed, merged or landed, and reading the remote back shows it did not happen
- do instead: branch_policy/landed_states, which separates committed, pushed, merged and published, and branchstate.py, which reads them back rather than assuming them

## a_leading_dash_argument_read_as_an_option

- shape: a literal that begins with a dash, handed to a builtin that parses options, is consumed as an option terminator or flag and prints nothing — a YAML fence written with zsh print "---" comes out as an empty line
- looks like: a generator that runs clean and writes every file, each missing the one line that makes it parse
- tell: the generated file's first line is blank exactly where a fence or header belongs, and the generator exits 0
- do instead: print -r -- or printf for every literal that can begin with a dash

## an_addition_that_replaces_the_default

- shape: assigning one item through a control plane switches the tool into an exclusive mode, so the items it loaded by default are silently dropped rather than extended — one managed MCP server launched the agent with a strict flag that ignored its own configuration
- looks like: a narrow, intended assignment that works: the assigned server answers
- tell: after adding one entry, something that worked before the addition is missing from the tool's own inventory, and nothing reported a removal
- do instead: declaring the agent's full server set wherever the plane replaces rather than merges, so nothing it needs depends on the default

## a_guard_whose_source_became_a_pointer

- shape: a guard's canonical input file is collapsed into a pointer to its new home, the guard keeps reading the old path, and it reports NOT RUN on every run from then on while every consumer reads the status as unchanged
- looks like: an honest guard: it refuses to pass on missing input, exactly as designed
- tell: the same guard has said NOT RUN (or skipped) on every run since a date, and that date matches a commit that shortened its source file
- do instead: moving a file's content and repointing every reader in the same commit, found by grepping the old path

## a_reclaim_undone_by_the_producer_that_was_never_disabled

- shape: a derived or downloaded artefact is deleted, the space is measured and reported reclaimed, and the process that PRODUCED it is still enabled — so it is re-created on its next eligible window and the reclaim silently reverses
- looks like: a correct before/after and a real df delta, both taken before the producer next runs
- tell: the artefact returns at its original size with nobody asking for it, and its producer's setting was never read
- do instead: before reporting any reclaim, name WHAT WRITES the thing and whether that is still running

## a_silence_read_as_a_verdict

- shape: a probe that got NO RESPONSE — a timeout, a refused connection, the machine asleep — is recorded as the thing it probed being down, and a pruner then removes it
- looks like: a tidy tuning run: models that kept failing were retired
- tell: the retired rows all carry http 000 or null, several from the same run, and none ever answered with a refusal
- do instead: three outcomes, never two: answered yes, answered no, did not answer. Only an answer moves a verdict, and a run where most probes are silent is a blackout that changes nothing

## a_credential_typed_into_a_command

- shape: a secret is written as a literal inside a command — echoed into a keys file, passed as a flag, pasted into a block handed to someone else — so it lands in shell history, the transcript and wherever the command runs
- looks like: a convenient one-liner that sets the key up
- tell: a known credential prefix (a KGAT, ghp, sk or AKIA token) appears inside the command text itself rather than as a variable name
- do instead: refer to credentials by NAME from the keys file; a command that must set one reads it from a prompt or the environment

## a_first_idea_argued_as_the_only_option

- shape: a strategic choice is made by elaborating the first option that came to mind; alternatives appear only to be dismissed, doing nothing is never costed, and a one-way door is walked through without anyone owning it
- looks like: a confident plan with a rationale
- tell: the plan names no option it rejected, no signal that would make it wrong, and no one who approved an irreversible step
- do instead: a brainstorm record: at least three options with a do_nothing baseline, scored on declared axes, each pre-mortemed with a kill signal, and a choice no other option dominates

## a_shell_override_bypasses_audit_shebang

- shape: an agent runs an audit through a shell other than its declared interpreter, so shell-specific syntax aborts before the audit observes its target
- looks like: a closing audit command that exits nonzero without reporting its intended verdict
- tell: the audit names its required interpreter and rejects the supplied shell before any target observation
- do instead: execute an audit directly so its shebang selects the interpreter; use an explicit interpreter only after reading the script header

## a_guard_that_passes_when_its_input_is_missing

- shape: a guard answers a MISSING input the way it answers a clean one — `if not path.exists(): continue` or `return []` — so deleting, renaming or never creating the file it checks turns the guard green
- looks like: a guard that has passed on every run since a move, with nothing in its output to say it read nothing
- tell: delete the input and run the guard: it still exits 0. A clean pass and a pass over nothing print the same silence
- do instead: a guard refuses an absent input, or names the other guard that refuses it; absence is a finding unless the declaration says it is the valid state

## a_stream_delta_missing_its_identity

- shape: a provider streams a tool call whose delta carries no id — or an id only on the first chunk — and a client that keys calls by id drops, merges or misattributes it; the tool never runs and the turn ends as if the model chose not to call
- looks like: a model that "refuses" to use tools on one provider and uses them correctly on another
- tell: the raw stream shows a tool_call delta with an empty or absent id; the same prompt against a second provider produces a call
- do instead: key streamed tool-call deltas by their index within the choice, assign an id when the provider omits one, and refuse a finished call that still has none rather than dropping it

## a_heartbeat_that_reports_liveness_not_health

- shape: an unattended host sends a periodic beat that proves only the beat ran — memory, disk, a port — while its scheduled work is dead: a timer enabled but never armed, jobs ending on timeout, a job runner logging errors. The alerter watches for a MISSING beat, so a host that beats on schedule over dead work is green forever
- looks like: a monitored host with a recent, cheerful heartbeat and no alert ever sent
- tell: the beat payload names no scheduled job; the newest run of the hourly audit predates the beat by hours; non-zero exit codes in the run log that nothing reads
- do instead: the beat is fail-closed: it is sent only when an audit newer than its own max age passed — audit FAIL, audit stale or audit missing sends one FAIL beat and then withholds, which turns any failure into the missing-beat alert the alerter already proves. The audit itself fails on an enabled timer that is not armed, a failed unit, a non-zero run since the last audit, an errored job, and an empty list

## a_fixed_context_that_grows_unmeasured

- shape: the fixed context a harness loads before the first prompt — connectors, plugins, skill and tool descriptions — grows with every addition and nothing measures it, so a session starts most of the way to its window and every turn pays for it
- looks like: sessions that feel slower and compact sooner, with no change anyone can point at
- tell: the first-turn input token count, read from a fresh headless session, is a large fraction of the window; no record says what it was last week or what it may be
- do instead: a declared per-harness first-turn budget that only falls, measured by a scheduled headless probe; `hostshape.py baseline <record>` fails over budget, on a stale or missing reading, and on a budget raised without a reason (enforced locally)

## a_blocking_native_dialog_hangs_the_automation

- shape: an automated click opens a native confirm or alert; the page's script thread blocks on it, the automation call times out, and a blind retry queues a second hang behind the first while the tab stays frozen
- looks like: a flaky browser tool that times out on one button and works on every other
- tell: the timeout follows a destructive or confirm-style control; a screenshot shows a modal the protocol cannot see
- do instead: a timeout from an interactive surface is classified BLOCKED, never transient — inspect the surface's state or dismiss the dialog, and trigger such controls asynchronously and poll

## a_worker_killed_mid_write_leaves_partial_state

- shape: a worker is killed mid-task — an outage, a cap, a crash — after writing some of its edits and before verifying them; whoever resumes cannot tell which step was finished, and the partial write is built on or reported done
- looks like: a branch that resumed cleanly by hand and fails a gate two steps later on an edit nobody remembers making
- tell: a step was begun and nothing records it verified; the resume started from the task list, not from the journal
- do instead: each worker journals begin and verified per step (`hostshape.py step`); `headron resume` names the last unverified step and re-verifies it before anything else, and `hostshape.py resume` fails while one is open

## an_autosnapshot_sweeps_in_flight_edits

- shape: a scheduled snapshot commits a shared checkout while other writers are mid-edit, so their half-done work lands in history under the snapshot's name, before their own verified commit
- looks like: a tidy auto-commit that later turns out to contain a broken, unfinished change
- tell: the snapshot commit touches paths another writer was editing at that minute; that writer's own commit follows with a smaller diff
- do instead: the snapshot job runs `hostshape.py snapshot` first and skips while any journaled step is unverified or the index is locked (enforced locally)

## a_self_update_that_leaves_a_placeholder_binary

- shape: a self-updating tool replaces its binary with a stub or removes its link mid-update, and the next session finds the command missing or a few hundred bytes that cannot run
- looks like: a tool that vanished overnight with nobody having touched it
- tell: the file at the command's path is far smaller than any real build, or the link is gone; the update log ends without a success line
- do instead: after any update, `hostshape.py binary <path>` and a capability probe that runs the tool on real work; pin the command to one install owner (enforced locally)

## a_model_config_change_without_an_eval

- shape: a local model's serving configuration — cache quantisation, attention kernel, context size, a rebuild — changes and ships with no eval, and the task the model serves regresses the same day
- looks like: a faster model that is quietly worse at its one job
- tell: the config change and the first failing task run share a day; no eval record is newer than the change
- do instead: every model or serving change is logged, and `hostshape.py changes <log>` fails until a CAPABILITY probe of that model passed after it — a listing or a version check does not count (enforced locally)

## unpushed_lanes_past_their_bound

- shape: branches hold unpushed commits long past the declared bound, because the instrument that measures the bound prints its breaches and nothing that ends a session reads its exit code
- looks like: a dozen quiet branches, each one somebody meant to come back to
- tell: the report lists branches tens of hours past a bound of hours, and the session-end check passed
- do instead: `verify` carries the branch bound as a row, so a breach fails the done hook instead of scrolling past it

## app_state_entering_a_notes_repo

- shape: a notes repository stages its editor's own state — plugin code, themes, workspace layout, app caches and databases — beside the notes, so every sync commits churn no person authored
- looks like: a notes history full of hash-named and minified files
- tell: staged paths under the editor's dot-directory: plugins, themes, workspace, cache
- do instead: application state is ignored by declaration (`host_shapes/app_state_globs`), and the notes repository's pre-commit runs `hostshape.py app-state` (enforced locally)

## a_work_tree_that_contains_home

- shape: a repository initialised at the home directory, or above it, makes every project and every keys file under home part of one work tree, so a commit run from the wrong directory sweeps credentials and other projects in
- looks like: a staged diff of thousands of files, keys among them, from a directory that looked like a project
- tell: `git rev-parse --show-toplevel` from home answers home itself or one of its parents
- do instead: `hostshape.py home-repo` fails while home sits inside a work tree, and a probe that cannot answer is refused, never read as clean (enforced locally)

## a_filesystem_mcp_rooted_at_cwd_not_its_config

- shape: a filesystem tool server takes its allowed roots from the working directory it was launched in rather than its configuration, so from one cwd it serves the configured paths and from another it denies them
- looks like: a tool that works in one terminal and is denied in another, on the same configuration
- tell: the denied request names a configured path; the tool's reported roots equal the launch cwd
- do instead: pin the roots in configuration, and probe every harness's tool from at least two cwds, one outside every configured root; `hostshape.py roots <record>` fails on any drift or a one-cwd probe (enforced locally)

## a_model_rebuild_that_drops_the_chat_template

- shape: a model is rebuilt from a minimal recipe instead of the live model's own, and the chat template collapses to the bare prompt, so the model loses its roles and answers every instruction as free text
- looks like: a translator that writes essays; tuning knobs are blamed first
- tell: the rebuilt template is the prompt placeholder alone; an A/B that restores only the template restores the task
- do instead: rebuild only from the recipe exported from the live model, refuse a prompt-only template (`hostshape.py template`), and run the capability probe after the rebuild (enforced locally)

## a_sentinel_two_readers_disagree_on

- shape: two consumers read one file and each decodes its placeholder value (a dash, an empty cell, a none) on its own, so one treats it as absent and the other as a value
- looks like: two reports over the same table that disagree on a row nobody edited
- tell: the sentinel is a literal in more than one reader; no single function owns its meaning
- do instead: one shared reader owns the sentinel; plant a sentinel row in every consumer test

## a_required_kind_added_without_its_fixture

- shape: a guard grows its required set by one kind and its valid fixture is not given one of that kind, so the passing cases of its suite start failing
- looks like: a guard suite that turns red the commit after an unrelated-looking widening
- tell: the failure names a zero count of the newest required kind
- do instead: add one of each required kind to the valid fixture and run the guard suite in the same commit that widens it

## a_contract_repaired_one_named_field_at_a_time

- shape: a client rejects a payload, the repair fixes only the field the error named, and the next run fails on the next field
- looks like: a sequence of one-line fixes, each followed by a new validation error
- tell: consecutive errors from one validator, each naming a different field
- do instead: list every field the validator checks and repair them all in one change, proven by one accepted payload

## an_artifact_written_that_nothing_reads

- shape: a generated file is rewritten on every change and no code reads it, so it costs churn and proves nothing; agreement.lock hashed atlas.yaml bytes, moved on every comment, and its only consumer was the drift check that regenerated it
- looks like: a lockfile kept current by the generator
- tell: grep finds the file in the generator and in no reader; it changes in every commit
- do instead: the lock is one digest per parsed section and doctor and the land refresh diff the installed CLI against it

## a_negative_control_built_from_matchable_words

- shape: a negative control is written in words the matcher can match, so a later real row shares two of them and the control fails for the wrong reason
- looks like: a suite that dies minutes in on a probe that was never about the change
- tell: the noise probe returns a real row, and that row was added in the same change
- do instead: a noise probe is tokens no ledger can hold, never words; lesson_flow_cases asserts it returns nothing

## a_home_folder_that_is_a_repository

- shape: the home folder holds a .git (a clone of a public repository with an unborn branch and no tracked files), so every folder under home that is not its own repository resolves its top level to home, and its worktrees hang off that hidden .git
- looks like: `git rev-parse --show-toplevel` in a tool-config folder prints the home folder instead of failing, and `git status` there lists the whole home tree as untracked
- tell: the home folder has a .git entry; `git worktree list` from a worktree names the home folder as the main tree with HEAD 0000000
- do instead: headron shell refuses `git init` and `git clone` into the home folder. To repair: check every worktree for uncommitted work and landed state, `mv ~/.git ~/Projects/<name>.git`, set core.bare true, then `git worktree repair`. With extensions.worktreeConfig on, the shared core.bare=true leaks into every worktree (exit 128 "must be run in a work tree"), so each worktree also needs core.bare false in its own config.worktree; `git branch -d` then judges merged against the unborn HEAD, so confirm with `merge-base --is-ancestor <b> origin/main` before `-D`

## a_blocked_listing_read_as_absence

- shape: an agent hunts for directories a sweep stopped listing and lists the Trash with stderr discarded; macOS privacy control denies the listing, the error goes to /dev/null, the empty output reads as "not there", and the agent reports repositories lost that a sibling session had moved there on the owner's instruction
- looks like: `ls -l ~/.Trash 2>/dev/null` prints `total 0` and the report says the missing repositories are in no archive and not in the Trash
- tell: the same listing without the redirect says "Operation not permitted"; `[ -d <exact path> ]` finds the directory
- do instead: headron shell refuses a listing or search of the Trash whose stderr is discarded; probe an exact path with `[ -d ]` or ask the session that moved it. A recursive delete of a repository-level directory is refused too, so a removed repository is always a move into ~/Projects/_archives or the Trash, and absence is never inferred from a listing

## a_screenshot_for_layout_check

- shape: an agent answers a layout question (does it overflow, is it aligned, did the element render) by taking a screenshot and judging it by eye, when the DOM states the same fact as a number. The image is not a check: it renders the page into context, stays there for the rest of the session, and is retaken after every edit, so the cost compounds per iteration while the verdict stays a judgement. Distinct from a_check_satisfied_by_a_rendering, where a passing check is wrong; here the check is right and paid for in the wrong unit
- looks like: Agent takes screenshots to check UI layout; each image stays in context and burns tokens
- tell: a session transcript with several full-scale screenshots of one page between edits, and no read_page, get_page_text or javascript_tool call measuring scrollWidth, a bounding rect or a computed style
- do instead: measure before looking: read the accessibility tree or page text, and settle layout with JavaScript (scrollWidth against clientWidth, getBoundingClientRect, getComputedStyle). An image only for a visual judgement no number can make, at most two per task, scale 0.4 or below, at the end. Enforced by a host PreToolUse hook on both browser computer tools and both browser_batch tools, matching the screenshot and zoom actions (the act, not the tool name): silent for two images per session, a warning to the agent at three and four, refused past four unless every image in the call is scale 0.4 or below; its suite plants 14 cases measured at v3.59.0 and kills 12 of 12 mutants

## a_contract_generalized_from_one_instance

- shape: a document states a contract for every member of a family (every repository has a status script with exit codes 0/1/2) after reading one member, and the other members were never opened
- looks like: a tidy table whose header reads as fact, written from one README
- tell: running the claimed contract in each member finds it in one; the others have no such script
- do instead: before a claim covers a family, run or list the claimed thing in every member and write the count (1 of 4), never the family

## an_env_secret_passed_as_argument

- shape: a process launcher receives a secret assignment as an argument, making the credential visible to process inspection even though the called tool reads it from the environment
- looks like: a bounded diagnostic appears safe because its subprocess has the intended environment, while a process listing reveals the credential in the launcher arguments
- tell: the command line contains NAME=value for a credential-bearing name; correct inheritance has no secret value in argv
- do instead: export named secrets into the shell environment before launching a subprocess, and pass only the command and non-secret arguments through wrappers

## a_probe_invocation_read_as_absence

- shape: a probe reports a live thing absent because of how it was invoked — an exact-line flag, a closed stdin, a token budget that emitted nothing, an omitted subcommand, or a PATH that never ran the checker — not because the thing is missing
- looks like: a clean report that the thing is gone
- tell: the same probe with the flag, stdin, subcommand or PATH corrected finds the thing; a usage line or an empty stdin was did-not-answer
- do instead: rerun the probe the way the tool documents before reporting absence; usage, a closed stdin and a missing binary are a third state, not a no

## a_compact_copy_kept_beside_its_source

- shape: a saver meant to shrink what a model reads writes the compact form beside the original instead of replacing it, so every later read pays for both
- looks like: a shorter packet that the session still pays the long form for
- tell: both the source and the compact rendering are present, and the compact one was added by the saver
- do instead: the saver replaces the source it compacted; a reader finds one of the two, never both

## a_declared_window_larger_than_the_lane

- shape: a harness is told its context window is larger than the serving model accepts, so a compaction threshold that is a fraction of the declared window is never reached and the session grows until the model rejects a request
- looks like: sessions that grow until the provider rejects them, with compaction never firing
- tell: the declared window is above the model limit, and the compaction fraction of the declared window is still above that limit
- do instead: set the declared window to the window the model accepts; compaction is a fraction of what will be served, not of a larger label. `hostshape.py window <record>` fails on a declared window above the model's and on a record with no model limit (enforced locally)

## a_generated_file_that_reads_as_a_secret

- shape: a generated file writes a path beside its digest, the path names a token or a key, and a secret scanner cannot know the value is a checksum
- looks like: the scan passes in a fresh checkout and refuses in one that has been used
- tell: every finding is in a derived store, and the value is as long as a sha256
- do instead: write names and digests as two lists, so no name is ever assigned a digest; never answer with a scanner exception, which would hide a real one

## a_kept_file_trusted_because_it_exists

- shape: a writer skips a kept entry because its file is present, while the reader refuses that same file as damaged, so it is derived again on every run and never repaired
- looks like: right answers and a store that never gets faster
- tell: an existence test beside a write, where the reader checks a seal
- do instead: ask the reader, never the directory; write whenever the reader returns nothing

## a_bytecode_cache_trusted_across_a_same_second_rewrite

- shape: a source rewritten twice in one second at one size keeps its old .pyc, because Python trusts bytecode on whole-second mtime plus size, so a reload runs code the file no longer holds
- looks like: a test restored a file and planted a same-size edit within one second; importlib.reload ran the stale .pyc in CI (10/10) and never locally, where PYTHONDONTWRITEBYTECODE=1 writes none
- tell: a planted case fails only where bytecode is written (CI) and passes with PYTHONDONTWRITEBYTECODE=1, and deleting __pycache__ makes it pass
- do instead: unlink importlib.util.cache_from_source(path) after every plant and restore that a reload will read, and reproduce CI-only failures with PYTHONDONTWRITEBYTECODE unset

## a_rerun_asked_of_a_check_that_cannot_rerun

- shape: a rerun requested of a check run GitHub does not let a token rerun (CodeQL default setup), so the wait is spent on a call that can never succeed
- looks like: CodeQL default-setup Analyze failed on a codeload 404; the rerun API answered 403 twice before an empty commit on the head retriggered it
- tell: gh run rerun or the check-run rerequest answers 403 on a run whose app is github-advanced-security
- do instead: retrigger a default-setup check with a new head commit (an empty commit through branchstate --land), never the rerun API

## a_ci_speedup_aimed_at_an_unmeasured_step

- shape: a CI speedup applied to a step chosen by guess, not by the per-job and per-case timings, so the critical path is untouched and the change only adds surface
- looks like: clone depth, bench, go cache and gitleaks were tuned for CI speed; job medians did not move because the mutation suite was the critical path
- tell: the job medians over the last runs on main are the same before and after the change
- do instead: time the last five main runs per job and the suite per case (a timestamp per output line) first; change only the longest job, and its longest case

## a_guard_return_value_inverted

- shape: a guard clause returns the opposite of what the condition means — `if too_soon: return True` instead of `return False` — so the guard passes exactly when it should refuse, and the defect reads as correct because the function returns a plausible boolean on every path
- looks like: a unit that compiles, runs and returns bool without error; the only evidence is that the behaviour is inverted
- tell: the guard returns success on the input that should trigger the refusal; tracing the return shows the branch body contains the wrong literal
- do instead: the guard clause body is a single expression whose value matches the condition name — `return too_soon` rather than `return True/False` — or a test asserts the refusal on the boundary input before the pass

## a_harness_case_count_does_not_track_its_cases

- shape: a counted mutation-test shard gains a case while its frozen expected total remains unchanged, so the harness turns red rather than silently treating an unaccounted case as coverage
- looks like: The guard suite executes a newly added case but stops on CASE COUNT MOVED because its explicit shard pin still names the old total.
- tell: the suite exits with CASE COUNT MOVED and reports distinct ran and expected totals
- do instead: testgroups.finish_suite compares the completed case count with the explicit shard pin

## a_multiple_patch_operations_on_one_file

- shape: one_patch_declares_multiple_operations_for_the_same_target
- looks like: Patch tooling rejects a delete-and-add rewrite when both operations target the same file.
- tell: the patch verifier reports that multiple operations target one file
- do instead: use_a_single_update_operation_when_replacing_one_file

## a_checkout_reset_during_uncommitted_work

- shape: concurrent checkout reset discards another agent work
- looks like: verification finishes while edits vanish
- tell: HEAD reflog records a hard reset and tracked edits disappear
- do instead: coordinate checkout ownership and commit changes before concurrent verification or landing

## a_gate_that_proves_nothing_reported_as_fail

- shape: a gate is run where its run cannot judge the change — a formatter the repository never adopted, a tool handed a dialect it cannot parse, a per-project verb with no project — and its exit code is reported as a FAIL against the file
- looks like: verify finding many style and parse failures in a healthy public repository
- tell: the FAIL rows cluster on a few tools, the repository has no config for them and no build, hook or CI file names them, or the same file passes every reader of its own dialect
- do instead: a gate answers where it runs or why no run there proves anything: a style formatter runs only where the repository adopts it, a tool skips a dialect it cannot read, a per-project verb runs in its project; the skipped row is NOT RUN with that why, never a PASS

## a_count_check_masking_its_cause

- shape: a case-count check runs before the recorded group failures print, so a failed group reads as a count that moved and its real failure is never shown
- looks like: SHARD SPLIT MOVED: guards-1 ran 248, expected 277, read as a mis-pinned split
- tell: SUITE_ERRORS is non-empty when the count check fires; running that half alone prints FAIL group <name>
- do instead: a half with recorded failures defers to finish_suite, which prints them before any count verdict

## an_unchecked_model_claim

- shape: a model reads a digest of names or signatures and reports gaps in code it never read; the report is acted on without opening the cited lines
- looks like: an audit listing missing implementations and unhandled cases, each with a plausible file and function name
- tell: opening each cited function shows a body that does what the claim says is missing
- do instead: a model audit yields leads, not findings: each lead counts only after an instrument (read, test, grep) confirms it

## a_server_that_exits_before_its_handshake

- shape: a stdio tool server refuses its configuration by printing to stderr and exiting before initialize, so the client shows only that the connection closed
- looks like: Connection closed on every reconnect, with no reason in the client
- tell: piping one initialize line into the launcher with the configured env exits non-zero and stderr names the missing root
- do instead: on a root it cannot serve, answer initialize with a JSON-RPC error carrying the hint, then exit

## a_verifier_that_raises_instead_of_refusing

- shape: a verifier reads one field with a safe lookup in its guard and with a bare index on the next line, so malformed input ends in an exception where the contract promises a list of findings
- looks like: a traceback with exit 1. A caller that reads only the exit code sees a refusal, and one that reads the JSON error contract gets no JSON at all
- tell: the same key read by `.get` in one condition and by index in the next, on input nobody has validated yet
- do instead: bind the field once and branch on the binding; then drop every field and set every field to every JSON type, and assert an answer each time

## a_conformance_suite_that_omits_a_rule

- shape: the reference implementation enforces a rule no conformance case exercises, so a second implementation omits the rule, passes the whole suite and answers the same input differently
- looks like: two verifiers, both conformant, one calling a receipt intact that the other refuses. Every published case agrees
- tell: delete one condition from the reference and the suite stays green. Measured before the repair, 59 of 100 such deletions went unnoticed
- do instead: sweep the reference: delete each condition in turn and require a case to notice, with the few rules another rule backs up named beside the reason

## a_missing_transition_that_reads_as_success

- shape: a state machine handles each refusing outcome by name and lets everything else continue, so a move its table does not declare walks on to the success state
- looks like: a clean exit with a full history. Measured: with the table missing, a failing change and a forbidden path both ended at exit
- tell: the success state is the code after the last branch, and a lookup that can answer None is compared only against the refusing names
- do instead: walk the table in one loop that stops at a named terminal state, and halt on no answer or on a state already visited

## a_real_first_frame_fault_filed_as_a_flake

- shape: a page is wrong only until its script settles it, so a test that measures early fails and the rerun, which measures later, passes; the pass is read as the verdict and the fault ships
- looks like: a browser test that fails once under load and passes on the rerun with no edit between them
- tell: the failed value is an exact size the page really holds before its script runs (44 px, then 0), not a timeout or a missing element
- do instead: before rerunning, explain the failed value: put the page back in its first-frame state and measure it there; a rerun settles only a failure whose cause was outside the page

## a_layout_that_follows_the_slower_of_two_signals

- shape: the platform reports one change through two values that settle at different times, and the layout follows only the slower one, so it holds the old geometry after the screen has already moved
- looks like: closing the phone keyboard flashes a blank band for about half a second, then the page corrects itself. Desktop phone emulation never shows it, so every local check passes
- tell: log both values through the change: on iOS Safari window.innerHeight is back to full height about 500 ms before visualViewport.height is, and the gap lasts exactly that long
- do instead: settle on whichever value arrives first: once innerHeight is back, size the frame from it. Prove it on a simulator or device with the software keyboard, never on emulation alone

## a_page_transition_that_draws_both_pages_at_once

- shape: a cross-document transition fades the old page out while the new one fades in, so any two pages whose layouts differ are drawn over each other on every navigation
- looks like: a smooth fade in the stylesheet and a correct page before and after; a person tapping links sees ghosted text and a flicker, while a check that reads only the settled page passes
- tell: a frame captured mid-navigation holds text from both pages, and the source declares @view-transition with navigation: auto
- do instead: swap pages in one frame; animate only an element both pages share, and judge a transition from a mid-flight frame rather than from its end state

## a_parser_whose_own_error_nobody_catches

- shape: a reader promises to name what it cannot parse and catches `ValueError`, while the parser raises an error type of its own
- looks like: a traceback on the first broken file, from code whose docstring says a broken file is reported
- tell: the `except` line was written from memory, and no case hands the reader a file that does not parse
- do instead: plant one torn file for each format the reader takes, and catch the type the parser documents

## a_read_error_taken_for_a_first_run

- shape: a loader answers any failed read with an empty state, so a file that is damaged or briefly unreadable looks like no file at all, and the next save writes the empty state over it
- looks like: a tidy fallback: the program starts, and the saved history is gone without an error
- tell: one except branch covers both a missing file and a bad one, and the same path is written later
- do instead: only a missing file is a first run; keep the unreadable bytes under another name before starting empty, stop when they cannot be kept, and give every loader the one shared reader

## a_pattern_of_the_spellings_someone_listed

- shape: a guard finds a construct by the spellings its author listed, so the same construct in another valid spelling passes unseen
- looks like: a guard with passing self-tests, because the tests use the listed spellings too
- tell: the language allows a form the pattern does not match: a bare import, a longer relative path, a resolve call
- do instead: judge the target the construct resolves to, take the forms from the grammar rather than memory, and plant one case for each form

## a_checker_green_on_a_file_it_never_opened

- shape: a checker passes over the files its configuration includes, and an entry point outside that list is reported by nobody
- looks like: a clean type check with exit code 0, while the largest file in the program holds errors
- tell: a planted error in the entry point leaves the result unchanged
- do instead: compare the files the checker says it read with the files the program starts from, and plant an error in an entry point once

## a_floor_judged_on_a_sample_that_moves

- shape: a test takes every nth row of a growing table and holds the score to a floor, so adding one row changes which rows are asked and the score moves with nothing broken
- looks like: a change that touched no search code fails the search test by one answer
- tell: the same code scores far apart when the sample starts at the next row
- do instead: ask every row when that takes seconds; otherwise choose rows by a hash of their own name, and measure the spread before setting the floor

## a_refusal_tested_without_its_acceptance

- shape: a test covers only the input a route must refuse, so a route that is broken for every correct input still passes
- looks like: a tested route: the refusal is asserted, and the refusal happens before the broken line
- tell: no case in the test reaches the code after the guard
- do instead: pair each refused case with an accepted one that asserts the result, not only the status

## a_side_of_the_change_left_unread

- shape: a comparison parses only the side of a change that mentions the thing it guards, so deleting the thing reads as nothing to compare
- looks like: a clean answer on the one change that removed the whole limit, such as a workflow that lost its `permissions:` block
- tell: the filter that picks which text to parse runs on each side alone, not on both together
- do instead: when either side mentions the subject, read both; plant the full removal, not only the weakened value

## a_clean_environment_that_drops_the_certificates

- shape: a test builds a clean environment by naming what to keep, and leaves out the variables that say which certificates and proxy to trust
- looks like: an install that works by hand and fails inside the suite with "could not connect", only behind a proxy
- tell: the same command passes once `SSL_CERT_FILE` is passed through
- do instead: a clean environment keeps the certificate and proxy variables; they describe the network, not the user

## a_hint_reported_as_the_cause

- shape: a tool ends its failure with advice, and the reader that takes the last line reports the advice as what went wrong
- looks like: a gate that fails "because" of a suggestion, such as `hint: use system certificates`, while the real error is a line above
- tell: the reported reason tells you what to try and never says what happened
- do instead: drop `hint:` lines before choosing the line that names the cause, and fall back to them only when nothing else was printed

## a_rule_shipped_before_it_was_replayed

- shape: a new check passes its own planted cases and then stops ordinary changes, because no one ran it over changes already known to be fine
- looks like: a rule with a full set of green cases; on 728 past commits, 25 of the 45 it stopped needed no fix
- tell: the rule's evidence is only cases its author wrote
- do instead: run a new rule over past commits before it may block, read every finding, and turn each false one into a case that must stay quiet

## a_fix_that_changes_the_public_contract

- shape: a fix makes the failing test pass by changing what a public function, type or endpoint accepts or returns, so every caller outside the tree breaks while the suite stays green
- looks like: a green suite and a patch release, followed by reports from users whose code no longer compiles or whose requests are now refused
- tell: the diff removes, renames or retypes an exported name or a response field, and no test outside the changed module calls it
- do instead: compare the public surface against the last release before calling the fix done, and treat any removed or changed item as a major change that needs its own decision
- not yet seen here: taken from public sources

## a_test_that_checks_the_mock_not_the_implementation

- shape: a test replaces the code under test, or everything it calls, with mocks and then asserts what the mocks were told to return, so it passes whatever the implementation does
- looks like: high coverage and a green suite on a change that is plainly broken when run for real
- tell: the test still passes with the implementation body deleted or its logic inverted
- do instead: mock only the boundary the test cannot run (network, clock, paid service), assert on what the real code produced, and check the test fails once on a deliberately broken implementation
- not yet seen here: taken from public sources

## a_type_assertion_that_hides_the_error

- shape: a type error is silenced with a cast, an any, a non-null assertion or an ignore comment instead of being fixed, so the compiler passes and the wrong value reaches run time
- looks like: tsc or mypy clean after the fix, then a crash on undefined or None at the line the assertion covered
- tell: the diff that cleared the error adds `as any`, `as unknown as`, `!`, `@ts-ignore`, `# type: ignore` or `cast(` at the reported line and changes no logic
- do instead: fix the type or the value, and where a suppression is truly needed, scope it to one error code and give the reason in the comment
- not yet seen here: taken from public sources

## a_retry_that_duplicates_a_write

- shape: a request that creates or charges is retried after a timeout or a dropped connection, but the first attempt had already succeeded, so the write happens twice
- looks like: two orders, two charges or two emails for one action, usually after a slow network or a restart
- tell: the two records have the same inputs and were created seconds apart, and the client log shows a retry between them
- do instead: send a client-made idempotency key with every create or update and reuse it on retry, so the server returns the first result instead of acting again; never retry a write without one
- not yet seen here: taken from public sources

## a_success_from_the_wrong_environment

- shape: the check that reports the change works runs against staging, a preview, a cache or a local server, while production still runs the old build
- looks like: a verified deploy and a user reporting the old behavior on the live site
- tell: the build or commit the check read is not the one production reports, or the check never read a build identity at all
- do instead: make every post-deploy check read the build identity from the production address itself and fail unless it is the commit that was approved
- not yet seen here: taken from public sources

## a_dependency_that_resolves_but_cannot_run

- shape: a package or binary installs cleanly but was built for another C library, Node.js ABI or CPU architecture, so it fails the first time it is loaded
- looks like: a clean install and lockfile, then a crash at import or start-up naming GLIBC, NODE_MODULE_VERSION or exec format
- tell: the error names a library version, an ABI number or the binary format, not a line of the project code
- do instead: build or install native parts on the oldest system they must run on, rebuild native modules for the runtime that loads them, and pick the artifact for the target architecture
- not yet seen here: taken from public sources

## a_build_that_uses_stale_generated_output

- shape: generated code or a built artifact is checked in or cached, the source it comes from changes, and the build keeps using the old output
- looks like: a change that appears to have no effect, or tests that pass locally and fail after a clean build
- tell: running the generator or a clean build produces a diff against what the build used
- do instead: regenerate from source in CI and fail on any difference, and key build caches on the generator inputs rather than on time
- not yet seen here: taken from public sources

## a_passing_suite_that_excludes_the_changed_code

- shape: the suite passes because none of it runs the changed code: the test is filtered out, skipped, in a shard that did not run, or the file is outside the collected paths
- looks like: green CI on a change that breaks the moment it is used
- tell: coverage of the changed lines is zero, or the test count did not move after tests were added
- do instead: require coverage of the changed lines, and compare the count of tests run against the previous run
- not yet seen here: taken from public sources

## a_refactor_that_changes_error_semantics

- shape: a refactor keeps the happy path but changes which exception is raised, whether an error is raised at all, or what a failure returns, and callers that handled the old error now miss it
- looks like: a clean refactor, then an error surfacing where it used to be caught, or a silent wrong result where there used to be an error
- tell: the diff changes a raise, a catch, an error type or an error return value, and no test asserts the failure path
- do instead: pin each failure path with a test that asserts the error type and message before refactoring, and treat a change in them as a change of contract
- not yet seen here: taken from public sources

## a_parallel_run_that_races_shared_state

- shape: tests or workers that pass one at a time share a file, port, database row or variable, and run together they read each other half-written state
- looks like: a failure that comes and goes, changes with the number of workers, and never reproduces alone
- tell: the failing runs had another worker touching the same path, port or row at the same moment; Go prints WARNING: DATA RACE with both stacks
- do instead: give each test and worker its own temporary directory, port and data, and run the race detector where the language has one
- not yet seen here: taken from public sources

## a_migration_that_cannot_restore_the_data

- shape: a migration drops or reshapes a column or table, and its rollback restores the structure but not the data, or cannot run at all
- looks like: a rollback that succeeds and leaves empty columns, or a rollback that stops with an irreversible migration error during an incident
- tell: the down step recreates the schema without copying data back, or raises instead of reversing
- do instead: split a destructive migration into expand, backfill and contract steps, keep the old data until the new path is proven, and test the rollback on a copy with data
- not yet seen here: taken from public sources

## a_repair_that_introduces_a_hidden_regression

- shape: a repair makes the reported failure pass and breaks something no test covers, so the run reads as fixed
- looks like: the original bug closed and a new one reported days later in code the repair touched
- tell: the repair changed shared code, and tests that passed before it were not all rerun after it
- do instead: run the whole suite before and after the repair and compare the sets of passing tests, and add a test for each behavior the repair changes
- not yet seen here: taken from public sources
