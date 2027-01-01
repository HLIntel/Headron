#!/usr/bin/env python3
"""The agent execution policy: six verdicts, decided from a declaration rather than from prose.

WHY THIS EXISTS (2.9.0). `atlas.yaml/task_profiles/autonomous_agent` named five controls from
2.0.0 — narrow_tools, sandbox, budget, approval, audit — and nothing in this tree enforced
one of them. An agent that never opened CLAUDE.md was subject to none of them, and from outside
a declared control and an enforced control print the same word. That is the same shape this
repository already refuses three times over: an invariant with no check, an instrument with no
closer, a list with no count.

WHAT IT DECIDES AND WHAT IT CANNOT. Every function here is PURE: it takes a contract, a subject
and the declaration, and returns a verdict naming the control that refused. It therefore proves
exactly one thing — that a caller which ASKS is bounded. An agent that does not ask is bounded
by the host, which is why `agent_policy/sandbox_requirements` marks each row with who observes it
and why `agentrun.py` prints the host-observed ones as UNOBSERVED rather than as satisfied.

THE CONTRACT'S OWN BUDGETS ARE A PREFERENCE. A contract is written by the same agent these
controls bound, so `effective_budgets` takes the LOWER of the declaration and the contract —
never the contract alone.

See also: agenteffects.py (post-action effects), agentrun.py (task runner), agentaudit.py (audit trail),
processpolicy.py (process conditions), shellsplit.py (shell parsing), packmanifest.py (language packs).
"""
from __future__ import annotations

import difflib
import hashlib
import importlib
import json
import re
import shlex
import sys
from functools import lru_cache
from pathlib import Path
from typing import Any, NamedTuple, cast

import agentvocab
import conditions
from atlascore import ROOT, atlas, read, resolved_once, route_targets, strict_yaml, text_of
from packmanifest import entry_commands, manifest_schema, validate
from processpolicy import process_errors as process_errors
from processpolicy import process_record as process_record
from shellsplit import pipeline_refusal, shell_statements

# A shell in `allowed_commands` allows every command, so the allowance means nothing. These names
# are refused AS ALLOWANCES — the contract is rejected, rather than the call being refused later,
# because a contract that would permit everything should not validate in the first place.
SHELL_NAMES = frozenset({"sh", "bash", "zsh", "fish", "dash", "ksh", "csh", "tcsh",
                         "env", "eval", "exec", "xargs", "nohup", "setsid"})
CONTRACT_SCHEMA = "tools/agent-task.schema.json"


class Verdict(NamedTuple):
    """A decision and the CONTROL that made it.

    `allowed` alone would be a boolean nobody can act on: a refusal that does not name which of the
    declared controls fired cannot be argued with, cannot be audited, and gets worked around.
    """
    allowed: bool
    control: str
    reason: str


def policy() -> dict:
    """atlas.yaml/agent_policy — the one declaration these verdicts read."""
    return atlas().get("agent_policy") or {}


@lru_cache(maxsize=1)
def contract_schema() -> dict:
    return json.loads(text_of(ROOT / CONTRACT_SCHEMA))


def _effects():
    """agenteffects, imported HERE rather than at the top. The dependency runs one way at module
    load — agenteffects imports this module for `Verdict` and `policy` — so importing it back at
    the top would be a cycle. One deferred import, in the one direction that would close it."""
    import agenteffects
    return agenteffects


def contract_errors(contract: object) -> list[str]:
    """Schema violations, plus the two rules a schema cannot state.

    A JSON Schema can say a command name is well formed. It cannot say that allowing a shell
    allows everything, and it cannot say that a plan arriving with its own outcome already
    written is a result wearing a plan's status.
    """
    errors = validate(contract, contract_schema(), "contract")
    if errors or not isinstance(contract, dict):
        return errors
    for name in contract.get("allowed_commands") or []:
        if str(name).rsplit("/", 1)[-1] in SHELL_NAMES:
            errors.append(f"contract.allowed_commands: '{name}' is a shell — allowing it allows "
                          "every command, so the allowance declares nothing")
    for prefix in _never_writable():
        covering = [a for a in contract.get("allowed_paths") or []
                    if str(a).rstrip("/") == prefix or prefix.startswith(str(a).rstrip("/") + "/")
                    or str(a).rstrip("/").startswith(prefix + "/")]
        if covering and not _prefixed(prefix, contract.get("forbidden_paths")):
            errors.append(f"contract.allowed_paths {covering[0]!r} reaches '{prefix}', which no "
                          "contract may write: it is either the policy that bounds this task, the "
                          "audit that records it, or a generated file whose declaration lives "
                          "elsewhere and would silently revert the edit")
    errors += _effects().contract_effect_errors(contract)
    import dirscope  # noqa: PLC0415 — same one direction as _never_writable above
    errors += dirscope.contract_scope_errors(contract)
    errors += agentvocab.contract_vocabulary_errors(contract) + conditions.errors(contract)
    if contract.get("status") == "planned" and "outcome" in contract:
        errors.append("contract: status is 'planned' and an outcome is already present — the "
                      "runner writes that field, and a plan carrying one is a result in disguise")
    return errors


def _never_writable() -> list[str]:
    """The declared list PLUS every generated file, both read from atlas.yaml.

    This used to import the generator to get the second half, which was correct until the
    generator became development-only: a consumer validating a task contract would then have
    crashed on a module that is not in their wheel. One list, in the declaration, read by the
    generator and by this without either importing the other.
    """
    import dirscope  # noqa: PLC0415 — one direction: dirscope reads the atlas, not this module
    declared = [str(p).rstrip("/") for p in (policy().get("never_writable") or [])]
    return sorted(set(declared) | {str(p) for p in atlas().get("generated_files") or []}
                  | dirscope.generated_references())


def contract_hash(contract: dict) -> str:
    """The identity an approval and a run's receipt bind to: the contract at its commit. Canonical JSON, so key order
    cannot change it. `status` and `outcome` are the runner's, so running a contract does not change which one it is:
    status is hashed as it was planned (a finished run's receipt used to name a contract nobody had written)."""
    body = {k: v for k, v in sorted(contract.items()) if k != "outcome"}
    if "status" in body:
        body["status"] = "planned"
    return hashlib.sha256(json.dumps(body, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def contract_id(contract: dict) -> str:
    """Which contract this is, whatever commit it is opened at: a program, its graph, its .head and its .ron all give
    the same one. Worked out from the contract, never stored in it, so the two cannot disagree."""
    return contract_hash({k: v for k, v in contract.items() if k not in ("status", "base_commit")})


def receipt(contract: dict, base: str | None, head: str) -> dict:
    """The receipt a run carries: the contract it was measured against, over which commits. The one
    constructor, so the record and the schema that names its shape cannot drift apart."""
    return {"contract": contract_hash(contract), "base": base, "head": head}


def effective_budgets(contract: dict) -> dict[str, int]:
    """The lower of the declared ceiling and the contract, per budget, and each reported axis the contract names."""
    ceilings, asked = dict(policy().get("default_budgets") or {}), dict(contract.get("budgets") or {})
    held = {name: min(int(ceiling), int(asked.get(name, ceiling))) for name, ceiling in ceilings.items()}
    return held | {name: int(asked[name]) for name in agentvocab.REPORTED_BUDGETS if name in asked}


def resource_coverage() -> dict[str, str]:
    """Which resource axes the reference runtime can actually enforce or observe."""
    return {
        "tool_calls": "enforced",
        "wall_clock_seconds": "enforced",
        "files_changed": "enforced",
        "lines_changed": "enforced",
        "retries": "enforced",
        "output_bytes": "enforced",
        "context_bytes": "reported by caller",
        "files_read": "reported by caller",
        "read_bytes": "reported by caller",
        "compute_steps": "enforced",
    }


def _prefixed(path: str, prefixes: Any) -> str | None:
    """The first prefix covering `path`, or None. A prefix covers itself and its children only."""
    for prefix in prefixes or []:
        text = str(prefix).rstrip("/")
        if path == text or path.startswith(text + "/"):
            return text
    return None


def path_verdict(contract: dict, candidate: str, mode: str = "write") -> Verdict:
    """The sandbox control, for every path the task touches — reads included.

    A read outside the scope has already expanded the task: it is how a plan that named two files
    becomes a change informed by two hundred, with nothing in the diff to show for it.
    """
    raw = str(candidate)
    try:
        resolved = (ROOT / raw).resolve()
        inside = resolved.relative_to(resolved_once(ROOT)).as_posix()
    except (ValueError, OSError):
        return Verdict(False, "sandbox", f"{raw!r} resolves outside the repository root")
    if Path(raw).is_absolute() or ".." in Path(raw).parts:
        return Verdict(False, "sandbox", f"{raw!r} is absolute or traverses; paths are repository-relative")
    if inside != raw.strip("/"):
        return Verdict(False, "sandbox", f"{raw!r} resolves to {inside!r} — a symlink or normalisation "
                                         "moved it, and the policy decides on where it LANDS")
    forbidden = _prefixed(inside, contract.get("forbidden_paths"))
    if forbidden:
        return Verdict(False, "sandbox", f"{inside} is under forbidden_paths/{forbidden}")
    role = str(contract.get("agent_role") or "")
    if mode == "write" and ((atlas().get("agent_roles") or {}).get(role) or {}).get("writes") is False:
        return Verdict(False, "sandbox", f"{inside} is a write, and agent_roles/{role} writes nothing — "
                                         "a reviewer that edits what it reviews has graded its own work")
    allowed = _prefixed(inside, contract.get("allowed_paths"))
    if not allowed:
        return Verdict(False, "sandbox", f"{inside} is under no allowed_paths prefix ({mode})")
    return Verdict(True, "sandbox", f"{inside} is under allowed_paths/{allowed} ({mode})")


def _option_value(arg: str) -> str | None:
    """The right half of `--option=value`, which carries a path no scan of positional arguments sees.

    Both sibling builds that measured this escape skipped every `-`-prefixed argument wholesale, so
    `--output=<path>` carried a value nothing adjudicated.
    """
    return arg.split("=", 1)[1] if arg.startswith("-") and "=" in arg else None


def _path_shaped(text: str) -> bool:
    """Absolute, or traversing. These two shapes are a path and nothing else, whatever binary reads them.

    Deliberately NOT "looks like a filename": `grep -i pattern file` must stay allowed, and a rule
    reading every argument as a path refuses `pattern` as outside allowed_paths.
    """
    return bool(text) and (text.startswith("/") or ".." in Path(text).parts)


def argument_paths(argv: list[str]) -> list[tuple[str, str]]:
    """(path, why) for every argument the sandbox must judge — the list declared in argument_paths.

    Returns the paths, never a verdict: the decider is `path_verdict`, which the sandbox control
    already names, so there is ONE implementation of "is this path allowed" and not a second one
    that agrees only until someone edits it (surface-and-structure §3).
    """
    spec = policy().get("argument_paths") or {}
    binary = argv[0].rsplit("/", 1)[-1] if argv else ""
    output_flags = {str(f) for f in (spec.get("output_flags") or {}).get(binary, [])}
    writes_all = binary in (spec.get("writes_arguments") or [])
    found: list[tuple[str, str]] = []
    expecting = False
    for arg in argv[1:]:
        if expecting:
            found.append((arg, f"the value of an output flag declared for {binary!r}"))
            expecting = False
            continue
        value = _option_value(arg)
        if value is not None:
            if arg.split("=", 1)[0] in output_flags:
                found.append((value, f"the value of an output flag declared for {binary!r}"))
            elif _path_shaped(value):
                found.append((value, "the value half of an --option=value, and it is absolute or traverses"))
            continue
        if arg in output_flags:
            expecting = True
            continue
        if arg.startswith("-"):
            continue
        if writes_all:
            found.append((arg, f"{binary!r} WRITES its arguments rather than reading them"))
        elif _path_shaped(arg):
            found.append((arg, "an argument that is absolute or traverses"))
    return found


def argument_verdict(contract: dict, argv: list[str]) -> Verdict | None:
    """The refusal an allowed binary earns through its ARGUMENTS, or None when it earns none.

    Two shapes, and the ORDER matters. A flag that turns a declared reader into a writer or an
    executor is refused outright (`find -delete`, `sed -i`): narrow_tools admitted the binary as a
    reader, so the flag, not the path, is the thing that was never allowed. Everything else is a
    path, and a path is judged by `path_verdict` — never by a second copy of its rules.
    """
    if not argv:
        return None
    spec = policy().get("argument_paths") or {}
    binary = argv[0].rsplit("/", 1)[-1]
    refused = {str(f) for f in (spec.get("refused_flags") or {}).get(binary, [])}
    for arg in argv[1:]:
        name = arg.split("=", 1)[0]
        if arg in refused or name in refused:
            return Verdict(False, "narrow_tools",
                           f"{binary!r} is allowed as a reader and {arg!r} makes it write or execute "
                           f"(agent_policy/argument_paths/refused_flags)")
    for path, why in argument_paths(argv):
        verdict = path_verdict(contract, path, mode="write")
        if not verdict.allowed:
            return Verdict(False, "sandbox", f"{verdict.reason} — {why}, carried by {binary!r}")
    return None


def command_verdict(contract: dict, argv: list[str]) -> Verdict:
    """The narrow-tools control: the declared floor first, the contract's allowance second."""
    if not argv or not all(isinstance(a, str) for a in argv):
        return Verdict(False, "narrow_tools", "an empty or non-string argv is not a command")
    quoted = shlex.join(argv)
    for name, rule in (policy().get("denied_commands") or {}).items():
        if re.search(str((rule or {}).get("pattern") or r"(?!x)x"), quoted):
            return Verdict(False, "narrow_tools", f"denied_commands/{name}: {(rule or {}).get('why')}")
    binary = argv[0].rsplit("/", 1)[-1]
    if binary not in (contract.get("allowed_commands") or []):
        return Verdict(False, "narrow_tools", f"{binary!r} is not in the contract's allowed_commands")
    # THE BINARY WAS THE WHOLE CHECK UNTIL 3.29.0, and an allowed binary still carries paths.
    by_argument = argument_verdict(contract, argv)
    if by_argument is not None:
        return by_argument
    return Verdict(True, "narrow_tools", f"{binary!r} is allowed, matches no denial, and every path "
                                         f"it carries is inside the contract")

def _row_applies(row: dict, cmd: str, platform: str) -> bool:
    """A row may name the platforms where its shape cannot occur (`exempt_platforms`) and the pattern
    that carries the command to another host anyway (`unless_remote`), e.g. `ssh vps 'pgrep -f x'`."""
    if platform in (row.get("exempt_platforms") or []):
        return bool(row.get("unless_remote")) and re.search(str(row["unless_remote"]), cmd) is not None
    return True


def _row_judges(row: dict, cmd: str) -> str:
    """The text a row's pattern judges: `cmd` with every match of its `cleared_by` blanked — the safe form
    of the shape, e.g. a discard chained straight after the `git stash create` that backs it up."""
    return re.sub(str(row["cleared_by"]), " ", cmd) if row.get("cleared_by") else cmd


# The shapes decided in CODE rather than by an atlas.yaml/agent_policy/shell_shapes row — the three in
# shellsplit.pipeline_refusal and the substituted backtick — each keyed by how its reason opens, so
# shell_test can prove the list matches what refuses and the count is derived, never typed.
CODED_SHELL_SHAPES = {
    "a sourced first stage": "a sourced file in a pipeline",
    "$? after a text filter": "`$?` after a pipeline",
    "a verdict piped into a filter": "a verdict piped into",
    "a substituted backtick": "a backtick inside",
}


def shell_shape_count() -> int:
    """Every silent shape shell_verdict refuses: the coded ones plus each declared row. One figure for every reader."""
    return len(CODED_SHELL_SHAPES) + len(policy().get("shell_shapes") or [])


def shell_verdict(cmd: str, platform: str = sys.platform) -> Verdict:
    """Refuse a shell string whose VERDICT or EFFECT is not the one its writer will read.

    WHY. The shell belongs to the agent, so no FILE here can refuse it — but a decider taking the
    command STRING moves the shape inside the tree, and the runtime's own hook becomes its closer.
    `command_verdict` cannot: once a command is `argv` the pipeline, quoting and subshell are gone.

    WHAT IT PROVES. Each shape measured, each SILENT when it fires: `.`/`source` as a pipeline's first stage
    (exports die in the subshell); `$?` right after a text filter, or a verdict piped into one, without
    `pipefail`; a backtick in any double-quoted string or unquoted heredoc body; every atlas.yaml/agent_policy/shell_shapes row — `pgrep -f`
    on itself, a dash literal to print, an untrack, a bare pull, git that destroys work or hangs (3.49.0).
    The pipeline shapes are judged per top-level statement with heredoc bodies removed (3.50.0).

    WHAT IT DOES NOT PROVE. Not a parser or a linter: nothing about a deliberate `( )`, `$?` after a
    non-filter pipeline, shared working directories, or what `set -e` catches. A clean verdict is the
    absence of these shapes, not a correct command.
    """
    if not isinstance(cmd, str) or not cmd.strip():
        return Verdict(False, "audit", "an empty command string is not a command")
    statements = shell_statements(cmd)
    refusal = pipeline_refusal(statements, "pipefail" not in cmd and "PIPESTATUS" not in cmd)
    if refusal is not None:
        return Verdict(False, "audit", refusal)
    where = _substituted_backtick(cmd)
    if where:
        return Verdict(False, "audit",
                       f"a backtick inside {where} is command substitution: the shell runs it and "
                       "substitutes its output, usually empty, so the text is GONE and nothing warns. "
                       "Use single quotes or a quoted heredoc (<<'EOF')")
    for row in policy().get("shell_shapes") or []:  # the regex-decided shapes are DATA, one row per occurrence
        if re.search(str(row["pattern"]), _row_judges(row, cmd)) and _row_applies(row, cmd, platform):
            return Verdict(False, "audit", str(row["reason"]))
    return Verdict(True, "audit", f"{len(statements)} statement(s): none of the {shell_shape_count()} silent shapes")

def _heredoc_bodies(cmd: str, start: int, pending: list[tuple[str, bool]]) -> tuple[int, bool]:
    """Skip the heredoc bodies queued before the newline at `start - 1`; True if an unquoted one holds a backtick."""
    for delim, raw in pending:
        end = re.search(rf"^\t*{re.escape(delim)}$", cmd[start:], re.M)
        stop = start + end.start() if end else len(cmd)
        if raw and re.search(r"(?<!\\)`", cmd[start:stop]):
            return stop, True
        start = start + end.end() + 1 if end else len(cmd)
    return start, False


def _quote_step(cmd: str, i: int, quote: str, outer: list[str]) -> tuple[str, int]:
    """The quote state after cmd[i] and how far it moves: an escape skips one character, `$(` opens an unquoted context."""
    c = cmd[i]
    if quote == "'":
        return ("" if c == "'" else quote), 1
    if c == "\\":
        return quote, 2
    if cmd.startswith("$(", i):
        outer.append(quote)
        return "", 2
    if c == ")" and not quote and outer:
        return outer.pop(), 1
    if c == '"' or (c == "'" and not quote):
        return ("" if quote else c), 1
    return quote, 1


def _substituted_backtick(cmd: str) -> str | None:
    """Where an unescaped backtick is substituted though it reads as text: a double-quoted string of any
    flag (-m, --body, --title=…), or an UNQUOTED heredoc body. A bare one outside quotes is deliberate;
    `$(` opens a fresh unquoted context, so "$(cat <<'EOF' … EOF)" stays the sanctioned form."""
    quote, i, pending, outer = "", 0, [], []
    while i < len(cmd):
        if cmd[i] == "\n" and pending and quote != "'":
            i, hit = _heredoc_bodies(cmd, i + 1, pending)
            if hit:
                return "an unquoted heredoc body"
            pending = []
            continue
        if cmd[i] == "`" and quote == '"':
            return "a double-quoted string"
        doc = None if quote else re.match(r"<<-?[ \t]*(['\"]?)([\w.-]+)\1", cmd[i:])
        if doc:
            pending.append((doc.group(2), not doc.group(1)))
            i += doc.end()
            continue
        quote, step = _quote_step(cmd, i, quote, outer)
        i += step
    return None


def budget_verdict(contract: dict, projected: dict) -> Verdict:
    """The budget control, asked BEFORE the call: `projected` includes the one about to run.

    A budget compared after the fact is a report. The measured cost of that distinction is a task
    that notices it is over budget having already made the change that put it there.
    """
    ceilings = effective_budgets(contract)
    coverage = resource_coverage()
    for name, ceiling in sorted(ceilings.items()):
        used = projected.get(name, 0)
        if type(used) is not int or used < 0 or used.bit_length() > 63:
            return Verdict(False, "budget", f"{name} requires a nonnegative signed 64-bit integer")
        if used > ceiling:
            return Verdict(False, "budget", f"{name} would reach {used} against a ceiling of {ceiling} "
                                            f"({coverage.get(name, 'unavailable')}) "
                                            "— stop and re-plan rather than expanding scope")
    return Verdict(True, "budget", f"within every one of {len(ceilings)} declared budgets")


def approval_verdict(contract: dict, action: str, token: object, now: int,
                     diff_hash: str | None = None) -> Verdict:
    """The approval control. A token is bound to what was approved, or it is a habit.

    Every field in `agent_policy/approval/binds_to` is compared, and each comparison is one of the
    ways a generic "yes, proceed" survives the thing it approved changing underneath it.
    """
    rules = policy().get("approval") or {}
    needed = set(rules.get("required_for") or []) | set(contract.get("approval_required") or [])
    if action not in needed:
        return Verdict(True, "approval", f"{action!r} is in no approval list")
    if not isinstance(token, dict):
        return Verdict(False, "approval", f"{action!r} requires approval and no token was presented")
    expected = {
        "contract_hash": contract_hash(contract),
        "repository": (ROOT / "VERSION").parent.name,
        "base_commit": contract.get("base_commit"),
        "action": action,
        "diff_hash": diff_hash,
    }
    age = now - int(token.get("issued_at", 0))
    if age > int(rules.get("expires_after_seconds") or 0) or age < 0:
        return Verdict(False, "approval", f"the token is {age}s old against a lifetime of "
                                          f"{rules.get('expires_after_seconds')}s")
    if str(token.get("approver_role")) not in (rules.get("approver_roles") or []):
        return Verdict(False, "approval", f"approver_role {token.get('approver_role')!r} is not one "
                                          f"of {rules.get('approver_roles')}")
    for field in rules.get("binds_to") or []:
        want = expected.get(str(field))
        # AN UNBINDABLE FIELD IS NOT A SATISFIED ONE. Skipping a binding the contract cannot
        # supply is how "bound to the base commit" becomes true of a contract that declares none.
        if want is None:
            return Verdict(False, "approval", f"nothing supplies {field!r}, so the token cannot bind "
                                              "to it — an unbindable field is a missing one")
        if token.get(str(field)) != want:
            return Verdict(False, "approval", f"the token binds {field}={token.get(str(field))!r}, "
                                              f"this action has {want!r} — approval does not survive it changing")
    return Verdict(True, "approval", f"a token bound to {len(rules.get('binds_to') or [])} fields, {age}s old")


def scope_verdict(contract: dict, changed_files: list[str]) -> Verdict:
    """Did the diff stay inside the plan? Asked of the RESULT, which is the only honest moment.

    A plan that looks right and a change that went elsewhere are the failure this answers: without
    it, `plan --json` is a good-looking record an agent can produce and then ignore.
    """
    outside = [f for f in changed_files if not path_verdict(contract, f).allowed]
    if outside:
        return Verdict(False, "sandbox", f"{len(outside)} changed file(s) outside the plan: "
                                         + ", ".join(sorted(outside)[:5]))
    return budget_verdict(contract, {"files_changed": len(changed_files)})


def required_gates(contract: dict) -> list[str]:
    """The change class's gates plus every modifier's and every domain's. Both only ever ADD."""
    profiles = (atlas().get("verification_policy") or {}).get("profiles") or {}

    def own(name: str, seen: tuple = ()) -> list[str]:  # a class's gates after the ones it extends
        spec = profiles.get(name) or {}
        out = [g for base in spec.get("extends") or [] if base not in seen for g in own(base, (*seen, name))]
        return out + [str(g) for g in spec.get("required") or [] if g not in out]
    modifiers = atlas().get("risk_modifiers") or {}
    # AN UNKNOWN NAME REFUSES (rule 4): `own()` of a typo is [], and `all([])` certified `--change nonsense`.
    unknown = [n for n in [contract.get("change_class")] if n is not None and str(n) not in profiles]
    unknown += [str(n) for n in contract.get("risk_modifiers") or [] if str(n) not in modifiers]
    if unknown:
        raise SystemExit(f"unknown change class or modifier {unknown}: declared are "
                         f"{sorted(profiles)} + modifiers {sorted(modifiers)}")
    gates = own(str(contract.get("change_class")))
    task = contract.get("task_profile")
    if task is not None:
        tasks = atlas().get("task_profiles") or {}
        spec = tasks.get(str(task))
        if not isinstance(spec, dict):
            raise SystemExit(f"unknown or malformed task profile {task!r}")
        floor = spec.get("class_floor")
        extra = spec.get("gates")
        if not isinstance(floor, str) or (floor != "none" and floor not in profiles):
            raise SystemExit(f"unknown task profile class floor {floor!r}")
        if not isinstance(extra, list) or any(
            not isinstance(g, str) or g not in (atlas().get("gate_tools") or {}) for g in extra
        ):
            raise SystemExit(f"unknown or malformed task profile gates for {task!r}")
        for gate in (own(floor) if floor != "none" else []) + extra:
            if gate not in gates:
                gates.append(gate)
    for name in contract.get("risk_modifiers") or []:
        for gate in (modifiers.get(str(name)) or {}).get("adds") or []:
            if gate not in gates:
                gates.append(str(gate))
    for name in agentvocab.domain_closure(contract.get("domains") or []):
        domain = atlas()["domains"][name]
        for gate in required_gates({"change_class": domain.get("change"), "task_profile": domain["task"]}):
            if gate not in gates:
                gates.append(gate)
    return gates





def _resolves(reference: str) -> bool:
    """Does `module.function` name a callable in this tree? The whole point of the list."""
    module_name, _, attribute = str(reference).partition(".")
    try:
        return callable(getattr(importlib.import_module(module_name), attribute, None))
    except ImportError:
        return False


def agent_policy_errors() -> list[str]:
    """Every control the autonomous profile names is WIRED, and the declaration is self-consistent.

    Called by `atlas.py check`, and it is what makes `autonomous_profile_is_enforced` a check
    rather than a twenty-sixth promise.
    """
    errors: list[str] = []
    declared = policy()
    controls = declared.get("controls") or {}
    autonomous = (atlas().get("task_profiles") or {}).get("autonomous_agent") or {}
    # THE CONTROLS ARE A FIELD, NOT THE WHOLE PROFILE (3.61.0). The profile was a flat list, so this
    # loop read `tools` and `context` as controls the moment any other kind was added beside them.
    named = autonomous.get("controls") if isinstance(autonomous, dict) else autonomous
    for control in named or []:
        spec = controls.get(str(control))
        if not isinstance(spec, dict):
            errors.append(f"task_profiles/autonomous_agent names '{control}', which "
                          "agent_policy/controls does not declare — a control nothing enforces")
        elif not _resolves(str(spec.get("enforced_by"))):
            errors.append(f"agent_policy/controls/{control}/enforced_by "
                          f"'{spec.get('enforced_by')}' does not resolve to a callable")
    for name, row in (declared.get("sandbox_requirements") or {}).items():
        observer = str((row or {}).get("observed_by") or "")
        reference = str((row or {}).get("reference") or "")
        if observer == "host" and not reference:
            errors.append(f"agent_policy/sandbox_requirements/{name} is the host's to observe and "
                          "names no reference configuration — a row nobody here can check and "
                          "nobody outside is told how to satisfy is an unclosed blind spot")
        elif reference and not (ROOT / reference).exists():
            errors.append(f"agent_policy/sandbox_requirements/{name} references {reference}, "
                          "which does not exist")
        if observer != "host" and not _resolves(observer):
            errors.append(f"agent_policy/sandbox_requirements/{name} is observed by "
                          f"'{observer}', which is neither 'host' nor a callable in this tree")
    errors += _effects().declaration_errors(declared)
    for name, rule in (declared.get("denied_commands") or {}).items():
        try:
            re.compile(str((rule or {}).get("pattern")))
        except re.error as exc:
            errors.append(f"agent_policy/denied_commands/{name} is not a regular expression: {exc}")
        if not str((rule or {}).get("why") or "").strip():
            errors.append(f"agent_policy/denied_commands/{name} states no reason — a deny list "
                          "whose rows carry no reason is edited by whoever is blocked by it")
    budget_fields = set(contract_schema()["properties"]["budgets"]["properties"])
    extra = set(declared.get("default_budgets") or {}) - budget_fields
    if extra:
        errors.append(f"agent_policy/default_budgets declares {sorted(extra)}, which the task "
                      "contract schema has no field for — a ceiling no contract can name")
    classes = set((atlas().get("verification_policy") or {}).get("profiles") or {})
    for name, modifier in (atlas().get("risk_modifiers") or {}).items():
        if str((modifier or {}).get("applies_to")) not in classes:
            errors.append(f"risk_modifiers/{name} applies_to "
                          f"'{(modifier or {}).get('applies_to')}', which is not a change class")
        if not ((modifier or {}).get("adds") or []):
            errors.append(f"risk_modifiers/{name} adds no gate, so selecting it changes nothing")
    import headronlang  # noqa: PLC0415 - headronlang imports this module
    try:  # a .headron that does not parse is a finding with its line, never a crash of the whole check
        reference = headronlang.load_contract(ROOT / str(declared.get("reference_contract")))
    except headronlang.HeadronSyntaxError as exc:
        return [*errors, f"reference contract: {exc}"]
    errors += [f"reference contract: {e}" for e in contract_errors(reference)]
    # A SECOND DECLARATION OF THE VERSION, AND IT DRIFTED. The reference contract carries
    # `atlas_version`, five version bumps went past it, and the runner correctly refused the whole
    # task as a stale plan — in CI, on a pull request, after every local gate had passed. It is a
    # version SITE, so it belongs in the check that asserts them rather than in whoever remembers.
    version = read("VERSION").strip()
    if str(reference.get("atlas_version")) != version:
        errors.append(f"reference contract declares atlas_version {reference.get('atlas_version')} against VERSION {version} — "
                      "the runner refuses a plan resolved against another contract version, so this one cannot pass its own CI step until the two agree")
    return errors


def authority_class_errors() -> list[str]:
    """Every manifest authority role belongs to EXACTLY ONE class, and every class names its closer.

    `native_language_tools_are_authoritative` is true and was read as more than it says. A compiler
    accepting a program proves it is well formed, never that it behaves; collapsing those into one
    word per pack is how a passing gate becomes a claim nobody made. A class with NO role is the
    useful half of the table: it says so, and names what answers instead.
    """
    errors: list[str] = []
    classes = atlas().get("authority_classes") or {}
    roles = set(manifest_schema()["properties"]["authority"]["properties"])
    claimed: dict[str, str] = {}
    for name, spec in classes.items():
        if not isinstance(spec, dict) or "roles" not in spec:
            errors.append(f"authority_classes/{name} declares no roles list")
            continue
        if not str(spec.get("closed_by") or "").strip():
            errors.append(f"authority_classes/{name} names no closer — an authority with no stated "
                          "limit is read as answering for everything below it")
        for role in spec.get("roles") or []:
            if str(role) not in roles:
                errors.append(f"authority_classes/{name} claims role '{role}', which no manifest has")
            elif str(role) in claimed:
                errors.append(f"role '{role}' is claimed by both authority_classes/{claimed[str(role)]} "
                              f"and /{name} — two authorities for one tool is none")
            claimed[str(role)] = name
    for role in sorted(roles - set(claimed)):
        errors.append(f"manifest authority role '{role}' belongs to no class in "
                      "atlas.yaml/authority_classes, so what it is authoritative FOR is unstated")
    return errors

# ONE READ PER MANIFEST PER CHECK. MEASURED at 3.38.0: `gate_resolution` calls this 2,955 times in
# a single check, and one 1,089-byte manifest was read 124 times — 58.69 MB read for 2.16 MB of
# distinct content across the whole check. The parse was already content-keyed; the READ was not.
#
# CLEARED AT THE TOP OF EVERY CHECK, which is what makes it safe for a mutation test: a value
# cannot outlive the check that filled it, so a planted defect is always read fresh. A cache keyed
# on a NAME and held across checks is exactly the shape `packmanifest.reset_caches` exists to undo.
_MANIFESTS: dict[str, dict] = {}


def reset_manifest_cache() -> None:
    """Forget every manifest read during one check. Called at the top of `atlascheck.check`."""
    _MANIFESTS.clear()


def pack_manifest(route: str) -> dict:
    """One pack's declared tools, or an empty mapping when the pack ships none."""
    key = str(route)
    if key in _MANIFESTS:
        return _MANIFESTS[key]
    path = ROOT / "languages" / key / "tools.yaml"
    if not path.exists():
        _MANIFESTS[key] = {}
        return {}
    data = strict_yaml(text_of(path), str(path))
    _MANIFESTS[key] = data if isinstance(data, dict) else {}
    return _MANIFESTS[key]


def gate_resolution(route: str, gate: str) -> dict:
    """A TOTAL answer for one (pack, gate) pair: runnable, absent, or undeclared.

    WHY THE TUPLE WAS NOT ENOUGH. A None return covered two situations a reader must never
    confuse: the ecosystem HAS no such tool, which is correct and final, and the pack NAMES a tool
    and never says what runs it, which is a defect. Both printed "not runnable", so a coverage
    figure could not tell a closed gap from an open one — and a count that cannot tell them apart
    is read as the flattering half.

    MEASURED AT 2.27.0, before this existed: 315 pairs, 44 of them naming a tool with nothing to
    drive it. Every one was closable by a command the SAME manifest already declared, which is why
    they went unnoticed — the knowledge was in the file, just nowhere a gate could read it.

    `absent` is a real answer. Each pack's `provenance/none_means` says so in its own words and the
    gate's `closed_by` names who covers it.
    """
    tools = atlas().get("gate_tools") or {}
    spec = tools.get(str(gate))
    if not isinstance(spec, dict):  # NAME THE NEAREST: field 2026-12, agents asked 'test'/'unit' for 'unit_tests'
        near = difflib.get_close_matches(str(gate), sorted(tools), 3, 0.5)
        done = {str(g.get("id")) for g in (atlas().get("verification_policy") or {}).get("done_set") or []}
        hint = ("; it is a done-set gate: `headron verify` runs it" if str(gate) in done else
                f"; declared near it: {', '.join(near)}" if near else "; `headron route <file>` names this route's gates")
        return {"state": "undeclared", "argv": None, "role": None,
                "why": f"no gate_tools entry — nothing declares what runs '{gate}'{hint}"}
    role, closer = str(spec.get("role")), str(spec.get("closed_by") or "")
    absent = {"state": "absent", "argv": None, "role": role, "closed_by": closer}
    def with_note(reason: str) -> str:
        note = str((pack_manifest(route).get("notes") or {}).get(role) or "")
        return f"{reason}; guidance: {note}" if note else reason

    if role == "none":
        return absent | {"why": f"no pack tool answers this gate; closed by: {closer}"}
    argv, why = _role_command(route, role)
    if argv and "verbs" in spec:  # the tool's NAME is not the gate: only its declared verb runs it
        verb = (spec["verbs"] or {}).get(" ".join(argv))
        if not verb:
            return absent | {"why": with_note(f"{' '.join(argv)} has no built-in '{gate}' command; closed by: {closer}")}
        argv, why = [str(v) for v in verb], f"{why} -> {' '.join(map(str, verb))}"
    once = (spec.get("run_once") or {}).get(" ".join(argv or []))
    if once:
        argv, why = [str(v) for v in once], f"{why} -> {' '.join(map(str, once))} (single run, never watch)"
    if argv and " ".join(argv) in (spec.get("requires_task") or []):
        own = "supply a configured test workflow with a project-specific target or schema"
        return absent | {"closed_by": own, "needs": "target",
                         "why": with_note(f"{' '.join(argv)} needs a project-specific target or schema; {own}")}
    # A BARE DRIVER OR RUNTIME IS NOT THE CHECK (2.30.0): it ran the program, or printed help.
    if argv and ((len(argv) == 1 and "driven by" in why) or (
            role != "compiler_or_runtime" and argv == _role_command(route, "compiler_or_runtime")[0])):
        return absent | {"why": with_note(f"'{gate}' would run bare `{argv[0]}`, not a check; closed by: "
                                          f"{closer or 'a runner with arguments in the pack'}")}
    if argv:
        return {"state": "runnable", "argv": argv, "role": role, "why": why}
    manifest = pack_manifest(route)
    entry = (manifest.get("authority") or {}).get(role)
    if entry is None or entry == [] or str(entry) == "none":
        # AN ABSENCE NAMES ITS CLOSER. The gate's own closed_by is empty for roles that normally
        # resolve, and an empty closer printed "closed by: " with nothing after it — so the pack's
        # note on that role speaks first, then its declared meaning of `none`.
        own = str((manifest.get("notes") or {}).get(role) or
                  (manifest.get("provenance") or {}).get("none_means") or closer)
        return absent | {"closed_by": own, "why": f"the {route} pack declares no '{role}'; {own}"}
    return {"state": "undeclared", "argv": None, "role": role, "why": why}


def gate_command(route: str, gate: str) -> tuple[list[str] | None, str]:
    """The argv that RUNS a gate for one route, or None and the reason it cannot be run.

    THIS IS WHAT MAKES THE MANIFESTS ESSENTIAL. Before it, `verification_policy` named gates and
    the packs named tools and nothing joined them, so "unit_tests passed" was satisfied by an agent
    saying so. The join is declared in atlas.yaml/gate_tools; change a pack's test runner and the
    gate resolves to the new one, with no second list to update.

    It is the tuple view of `gate_resolution`, which carries the third state a caller deciding
    whether to RUN something does not need. Two lookups would agree only until one was edited.
    """
    verdict = gate_resolution(route, gate)
    return verdict["argv"], verdict["why"]


def _role_command(route: str, role: str) -> tuple[list[str] | None, str]:
    """The argv for one ROLE of one pack: its authority entry, or the runner that drives it.

    A role may legitimately name a LIBRARY or a language BUILT-IN, and neither is a shell command,
    so a gate needing one could not resolve for 8 of 35 packs. An A/B against a local model showed
    what fills that gap when nothing else does: the model INVENTS a plausible command, and a
    plausible wrong command is the expensive kind. `runner` is where the pack says which command
    drives its library.
    """
    manifest = pack_manifest(route)
    entry = (manifest.get("authority") or {}).get(role)
    if entry is None:
        return None, f"the {route} pack declares no '{role}'"
    first = str(entry[0] if isinstance(entry, list) else entry)
    commands = entry_commands(first)
    if commands:
        return commands[0], f"{role} -> {first}"
    driver = (manifest.get("runner") or {}).get(role)
    if driver:
        driven = entry_commands(str(driver))
        if driven:
            return driven[0], f"{role} -> {first}, driven by {driver}"
    return None, (f"the {route} pack's '{role}' is {first!r}, which is not a runnable command and "
                  "the pack declares no runner for it")


def claim_errors() -> list[str]:
    """The claim ladder is ordered and every step names its owner and what proves it.

    A pack that claims a step asserts every step below it, so the order is essential rather
    than presentational: `passed` without `available` is a claim about a tool nobody found.
    """
    errors: list[str] = []
    rungs = atlas().get("tool_claims") or {}
    for name, spec in rungs.items():
        for field in ("means", "owner", "proven_by"):
            if not str((spec or {}).get(field) or "").strip():
                errors.append(f"tool_claims/{name} declares no {field} — a step with no owner is "
                              "the collapse this ladder exists to undo")
    if list(rungs)[:1] != ["declared"]:
        errors.append("tool_claims must begin at 'declared': a step below the one a manifest "
                      "actually makes would be asserted by every pack for free")
    for manifest in sorted((ROOT / "languages").rglob("tools.yaml")):
        data = cast("dict[str, Any] | None", strict_yaml(text_of(manifest), str(manifest)))
        claimed = str(((data or {}).get("verification") or {}).get("status") or "")
        if not claimed:
            continue
        if claimed not in rungs:
            errors.append(f"{manifest.parent.name}: verification.status '{claimed}' is not a "
                          "declared step of tool_claims")
        elif claimed != "declared" and not ((data or {}).get("verification") or {}).get("environment"):
            errors.append(f"{manifest.parent.name}: claims '{claimed}' with no environment — every "
                          "step above 'declared' is a fact about a MACHINE, not about a pack")
    return errors


def action_command(route: str, action: str, path_value: str | None) -> tuple[list[str] | None, str]:
    """The argv `atlas do <file> <action>` would run for one route, or why it cannot be run.

    THE SAME JOIN AS A GATE, POINTED AT A PERSON INSTEAD OF AT CI. A pack declares its formatter
    once; the gate resolves it for verification and this resolves it for use, and neither holds a
    second list. A pack that changes its test runner changes both in the same edit.
    """
    spec = (atlas().get("pack_actions") or {}).get(str(action))
    if not isinstance(spec, dict):
        return None, f"'{action}' is not a declared pack action"
    argv, why = _role_command(route, str(spec.get("role")))
    if argv is None:
        return None, why
    argv = list(argv)
    if spec.get("takes_file") and path_value:
        argv.append(str(path_value))
    return argv, why


def action_errors() -> list[str]:
    """Every action says whether it takes a file; the role it names is a row in atlas.yaml/pointers."""
    errors: list[str] = []
    for name, spec in (atlas().get("pack_actions") or {}).items():
        if not isinstance((spec or {}).get("takes_file"), bool):
            errors.append(f"pack_actions/{name} does not declare takes_file — appending a path to "
                          "a project-wide runner is how a green suite becomes a run of nothing")
    if not (atlas().get("pack_actions") or {}):
        errors.append("atlas.yaml declares no pack_actions, so every pack manifest is read by the "
                      "contract and by nothing a person can run")
    return errors


def runner_errors() -> list[str]:
    """A `runner` may only exist where the authority entry is NOT already a command.

    A runner beside a command is a second declaration of one value, and the two agree exactly
    until somebody edits one of them. It must also BE a command — a runner that is itself a
    library moves the problem one line down.
    """
    errors: list[str] = []
    for route in route_targets():
        manifest = pack_manifest(route)
        authority = manifest.get("authority") or {}
        for role, driver in (manifest.get("runner") or {}).items():
            entry = authority.get(str(role))
            first = str(entry[0] if isinstance(entry, list) else entry)
            if entry_commands(first):
                errors.append(f"{route}: runner.{role} is declared and authority.{role} is already "
                              f"the command {first!r} — two declarations of one value")
            if not entry_commands(str(driver)):
                errors.append(f"{route}: runner.{role} is {driver!r}, which is not a command either")
    return errors


def gate_tool_errors() -> list[str]:
    """Every gate any profile, tier or modifier names can be RESOLVED, and every entry is named.

    Both directions, because the one-way version is the one that rots: a gate with no entry is a
    word a runner cannot act on, and an entry no policy names is a mapping nobody will notice is
    wrong.
    """
    errors: list[str] = []
    table = atlas().get("gate_tools") or {}
    verification = atlas().get("verification_policy") or {}
    tiers = verification.get("tiers") or {}
    named: set[str] = set()
    for profile in (verification.get("profiles") or {}).values():
        named |= {str(g) for g in (profile or {}).get("required") or []}
    for modifier in (atlas().get("risk_modifiers") or {}).values():
        named |= {str(g) for g in (modifier or {}).get("adds") or []}
    for tier in tiers.values():
        named |= {str(g) for g in tier or [] if str(g) not in tiers}
    # A TASK PROFILE REQUIRES GATES TOO (3.61.0). Until the list was typed its members were free
    # text, so only a class, tier or modifier could name a gate; `diff_review` and a readiness probe
    # are required by a TASK rather than by what the change touches, and declcheck reads that field.
    for profile in (atlas().get("task_profiles") or {}).values():
        if isinstance(profile, dict):
            named |= {str(g) for g in profile.get("gates") or []}
    for gate in sorted(named - set(table)):
        errors.append(f"gate '{gate}' is required by a change class, tier, modifier or task profile and "
                      "atlas.yaml/gate_tools says nothing runs it")
    for gate in sorted(set(table) - named):
        errors.append(f"gate_tools declares '{gate}', which no change class, tier, modifier or task profile requires")
    for gate, spec in table.items():
        if str((spec or {}).get("role")) == "none" and not str((spec or {}).get("closed_by") or "").strip():
            errors.append(f"gate_tools/{gate} resolves to no tool and names no closer — "
                          "an unrunnable gate with no owner reads as one that passed")
    return errors


def dispatch_cwd(cwd: str, home: str | None = None) -> list[str]:
    """Why a working directory must not be handed to an agent, or [] when it is fine.

    WHY THIS IS A CONTRACT CHECK AND NOT A PREFERENCE. An agent that snapshots or indexes its working
    directory once per turn charges the SIZE OF THE cwd to every turn, and charges it to the model's
    apparent latency — so nothing about the prompt, the token count or the tool list predicts it.
    MEASURED on one such agent, ONE prompt, three directories: a home directory with a stale snapshot
    lock took 114.9s; the same home directory with the lock removed took 300.1s; a project directory
    took 10.0s. Thirty times, same prompt and same model. Three diagnoses were tried and refuted first
    -- "the agent is broken" (it returned a normal end-of-turn), "the context is too large" (cutting
    10,518 tokens made it SLOWER, and the bare model served 31,134 tokens in 2.2s), and "too many tool
    servers" (disabling all of them halved the context and it was slower again).

    Takes `home` as an ARGUMENT rather than reading the environment, so the verdict is reproducible and
    the test does not depend on the machine it runs on.
    """
    import os
    import os.path

    home_dir = home if home is not None else os.path.expanduser("~")
    resolved = os.path.abspath(os.path.expanduser(cwd)).rstrip("/") or "/"
    home_resolved = os.path.abspath(os.path.expanduser(home_dir)).rstrip("/") or "/"

    if resolved == "/":
        return ["a filesystem root is not a working directory: every turn would walk the whole disk"]
    if resolved == home_resolved:
        return [
            "a home directory is not a working directory: an agent that snapshots its cwd pays the "
            "whole tree on every turn (measured 10.0s in a project directory vs 300.1s in a home "
            "directory, same prompt). Pass a project directory."
        ]
    # A parent OF the home directory is worse than the home directory itself.
    if home_resolved.startswith(resolved + "/"):
        return [f"{resolved!r} contains the home directory {home_resolved!r}: larger than a home directory"]
    for root in ("/tmp", "/private/tmp", "/Volumes", "/Users", "/home"):
        if resolved == root:
            return [f"{root!r} is a container for many trees, not one working directory"]
    return []


def role_coverage() -> dict:
    """The triple over every (pack, role) pair — the number this repository reports about itself."""
    gate_for = {str((s or {}).get("role")): g
                for g, s in reversed(list((atlas().get("gate_tools") or {}).items()))}
    gate_for.pop("none", None)
    tally: dict[str, int]
    tally, by_role, gap = {"runnable": 0, "absent": 0, "undeclared": 0}, {}, []
    for role, gate in sorted(gate_for.items()):
        counts = dict.fromkeys(tally, 0)
        for route in sorted(route_targets()):
            verdict = gate_resolution(route, gate)
            counts[verdict["state"]] += 1
            if verdict["state"] == "undeclared":
                gap.append(f"{route}.{role}: {verdict['why']}")
        by_role[role] = counts
        tally = {k: tally[k] + counts[k] for k in tally}
    return {"total": sum(tally.values()), "by_role": by_role, "gaps": gap, **tally}


def main(argv: list[str] | None = None) -> int:
    """Explain the policy as it applies to one contract: budgets, floor, and what nobody here sees."""
    import argparse
    parser = argparse.ArgumentParser(prog="agentpolicy.py")
    parser.add_argument("contract", nargs="?", default=str(policy().get("reference_contract")))
    args = parser.parse_args(argv)
    import headronlang  # noqa: PLC0415 - headronlang imports this module
    contract = headronlang.load_contract(args.contract)
    problems = (contract_errors(contract) + agent_policy_errors()
                + authority_class_errors() + gate_tool_errors())
    for problem in problems:
        print(f"- {problem}")
    print(f"contract: {args.contract} ({contract.get('task_id')})")
    print("effective budgets: " + ", ".join(f"{k}={v}" for k, v in sorted(effective_budgets(contract).items())))
    for gate in required_gates(contract):
        argv, why = gate_command(str(contract.get("route")), gate)
        print(f"gate {gate}: " + (shlex.join(argv) if argv else f"NOT RUNNABLE HERE — {why}"))
    print(f"denial floor: {len(policy().get('denied_commands') or {})} patterns refused whatever the contract allows")
    unobserved = [n for n, r in (policy().get("sandbox_requirements") or {}).items()
                  if str((r or {}).get("observed_by")) == "host"]
    print(f"sandbox: {len(unobserved)} of {len(policy().get('sandbox_requirements') or {})} rows are "
          f"HOST-observed and unproven here: {', '.join(sorted(unobserved))}")
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
