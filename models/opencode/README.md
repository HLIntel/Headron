# OpenCode adapter

Rules: [CLAUDE.md](../../CLAUDE.md), [AGENTS.md](../../AGENTS.md). Runtimes: [MODEL.md](../../docs/MODEL.md).

## How it loads

`AGENTS.md`, generated. OpenCode runs in a terminal workspace, so the instruments are directly
available — there is no reason to describe the repository to it when it can ask.

## Dynamic connectivity & unbreakable discovery

OpenCode provides terminal agent execution and parallelism. To ensure unbreakable connectivity:
- **Dual-path invocation:** Run `headron port <path> --frame agent --json` (or fallback `python scripts/atlas.py port <path> --frame agent --json`).
- **Machine diagnostics:** Run `headron doctor` (`python scripts/atlas.py doctor`) to check available toolchains on this host.
- **Fail-safe verification:** Judge completion strictly on process exit codes.

## What it is routed for

`terminal_parallelism` and `deterministic_repo_edit`. Several sessions in several worktrees is its
advantage — and the branch rules are the constraint that makes it safe:
[docs/wiki/BRANCH-WORKTREES.md](../../docs/wiki/BRANCH-WORKTREES.md).

## Native tools stay

opencode keeps every tool it ships with — file, shell, search, edit, subagent, browser — configured in its own config file, and it may add, replace or drop any of them without asking Headron. Headron is added to this layer, never swapped in for it: its own shell runs the `headron` / `python scripts/atlas.py` commands; git runs the pre-commit hook it already commits through; its MCP client may mount the read-only Headron route beside whatever servers it already has. An install writes only the git hook and never edits this runtime's tool configuration (`atlas.yaml/native_agent_tools`, checked by `nativetools.native_agent_tool_errors`). A task contract narrows commands only inside a run that opted into one.

## The mistake it makes

**Two sessions writing the same worktree.** One mutable writer per worktree; a topic branch merges to the
default branch only, and a topic branch with `ahead=0` is finished and removed by the session that merged
it. Parallelism is in the worktrees, never in the writers.

Official: https://opencode.ai/docs
