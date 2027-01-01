"""Run independent planted groups without losing later diagnostics to one failed fixture."""

import ast
import os
import subprocess
import time
from collections.abc import Callable
from pathlib import Path
from types import ModuleType, SimpleNamespace
from typing import TypeVar

import atlascore
import cievents
import impact
from atlascore import ROOT, nodes_of, parsed_python, text_of

CHECKOUT = Path(__file__).resolve().parents[1]  # whose run is live: never atlascore.ROOT, which a fixture moves
# A group is handed the suite module, or the SimpleNamespace fake a standalone run stands in for it.
Harness = TypeVar("Harness", ModuleType, SimpleNamespace)


def scrub_git_env() -> None:
    """Drop git's repository-local variables: a hook exports GIT_DIR, and a fixture's `git -C <tmp>` obeys it over -C."""
    listed = subprocess.run(
        ["git", "rev-parse", "--local-env-vars"], capture_output=True, text=True, timeout=60, check=False
    )
    for name in listed.stdout.split():
        os.environ.pop(name, None)


def scratch_git(where: Path | str, *args: str, check: bool = True) -> str:
    """git in a planted repository, its output stripped: ONE runner, so no fixture forgets a rule another learned.

    A fixed identity, so a commit works on a bare machine; no signing; and no GIT_DIR a hook exported, which git
    obeys over `-C`. `check=False` returns a refused command's output: a planted conflict exits non-zero."""
    own = {k: v for k, v in os.environ.items() if not k.startswith("GIT_") or k.endswith("_DATE")}
    named = ("-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "commit.gpgsign=false")
    command = ["git", "-C", str(where), *named, *args]
    done = subprocess.run(command, capture_output=True, text=True, timeout=600, check=check, env=own)
    return done.stdout.strip()


def repo_settings() -> str:
    """What no fixture may reach: a stray core.bare stops every worktree, a stray user.* misattributes every commit."""
    return subprocess.run(
        ["git", "-C", str(impact.ROOT), "config", "--local", "--get-regexp", r"^(core\.(bare|worktree)|user\.)"],
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    ).stdout


def _group_failed(module: Harness, name: str, detail: str) -> None:
    vars(module).setdefault("SUITE_ERRORS", []).append(f"{name}: {detail}")
    print(f"FAIL group {name}: {detail}; continuing independent groups")
    if isinstance(module, ModuleType):  # the counted suite; a planted group's fake is a SimpleNamespace
        again = "read the group's lines in this unit's log, fix the cause, then run its unit again"
        run, unit = os.environ.get("HEADRON_CI_RUN", ""), os.environ.get("HEADRON_CI_UNIT", "suite")
        cievents.failed(CHECKOUT, run, unit, name, "refused", detail, again)


class SuiteTerminated(SystemExit):
    """A signal ends the suite after fixture cleanup, without becoming a fixture failure."""


def run_group(module: Harness, name: str, run: Callable[[Harness], object]):
    # RECORDED: while the test-impact recorder is armed, every repository file this group loads is
    # its dependency; a passing group is stored on those files' bytes, so the fast loop runs only the
    # groups a change can reach. Unarmed (and before Python 3.12), enter and leave do nothing.
    if silent := silent_skips({name: atlascore.text_of(Path(run.__code__.co_filename))}):
        _group_failed(
            module, name, f"returns on a missing tool with no host_skipped, so its count moves per host: {silent}"
        )
        return
    impact.enter()
    settings, began, ok = repo_settings(), time.perf_counter(), False
    before = counted(module) if name in GUARD_PARTS else 0
    try:
        run(module)
        ok = True
        if name in GUARD_PARTS and (ran := counted(module) - before) != GUARD_PARTS[name]:
            ok = False
            _group_failed(module, name, f'ran {ran} cases, {GUARD_PARTS[name]} pinned; if meant, set "{name}": {ran}')
    except SuiteTerminated:
        raise
    except (Exception, SystemExit) as exc:
        # Do not record a passing CASE for a group that did not finish. The
        # outer harness fails before its successful-case count is evaluated.
        detail = str(exc)
        if isinstance(exc, subprocess.CalledProcessError):
            detail += ": " + str(exc.stderr or exc.stdout or "no diagnostic")[-1000:]
        _group_failed(module, name, detail)
    finally:
        if repo_settings() != settings:
            ok = False
            _group_failed(module, name, "REWROTE THIS REPOSITORY'S core.bare, core.worktree or user.*; restore them")
        impact.leave(name, ok, time.perf_counter() - began)


def run_counted(module: ModuleType, cases: list, runner: Callable[[], object]) -> None:
    """Promote an independently counted suite only after all of its cases passed."""
    cases.clear()
    runner()
    module.CASES.extend(cases)


def split_moved(guards_ran: int | None) -> str | None:
    """Why the whole suite's split disagrees with the guards pin; a total alone only fails later, in a shard job."""
    if guards_ran is None or guards_ran == GUARDS_CASES:
        return None
    return (
        f"SHARD SPLIT MOVED: {guards_ran} guards cases ran, {GUARDS_CASES} pinned — the guards shard would fail at land"
    )


def part_moved(module: ModuleType, part: int, ran: int) -> str | None:
    """Why one guards half's count disagrees with its pin, or None.

    A FAILED GROUP IS NOT A MOVED SPLIT: its cases are never promoted, so the half falls short for a reason
    `finish_suite` names. Reporting the split first hid that reason (a host identity refusal read as a
    moved split), so a half with recorded failures defers to `finish_suite`.
    """
    expected = shard_pin(f"guards-{part}", False)
    if ran == expected or getattr(module, "SUITE_ERRORS", []):
        return None
    return f"SHARD SPLIT MOVED: guards-{part} ran {ran}, expected {expected}"


def host_skipped(module: ModuleType, cases: int, why: str) -> None:
    """Cases this host cannot run (no toolchain): named, counted apart from passes, refused in CI.

    THE PIN MUST NOT DEPEND ON THE MACHINE: a host without `go` ran 4 fewer cases and read as a moved
    split. CI declares every toolchain, so a skip there is a FAIL, never a quieter pin.
    """
    if os.environ.get("CI"):
        raise SystemExit(f"FAIL {cases} cases did not run in CI: {why}")
    vars(module).setdefault("HOST_SKIPS", []).append((cases, why))
    print(f"  skip  {cases} cases not run on this host: {why}")


def silent_skips(sources: dict[str, str]) -> list[str]:
    """`name:line` of each `if shutil.which(tool)` branch that returns, or branch that prints a skip, with no `host_skipped`.

    SECOND OCCURRENCE, MADE A RULE: a host without `go` once ran 4 fewer cases; then cilocal_test's uv case
    returned bare on a runner with no uv, and the hosted check read 315/316 as a moved split while every
    re-pin was measured on a Mac that had uv. A tool is covered when some branch keyed on it, anywhere in
    that module, calls `host_skipped`. `run_group` refuses such a group before it runs.

    THIRD OCCURRENCE: gatetools_test keyed on the gate's NOT RUN verdict, not on `which`, and printed its own
    SKIP line; a runner with no gitleaks ran 284 of 286 guards-0 cases and failed the 3.66.0 release. So a
    branch that prints a skip line is held to the same rule, whatever its condition.
    """

    def prints_skip(body: list[ast.stmt]) -> bool:
        return any(
            isinstance(n, ast.Call)
            and ast.unparse(n.func) == "print"
            and n.args
            and isinstance(n.args[0], ast.Constant | ast.JoinedStr)
            and (ast.unparse(n.args[0]).lstrip("f'\" ").lower().startswith("skip"))
            for stmt in body
            for n in atlascore.walked(stmt)
        )

    def tools(test: ast.expr) -> set[str]:
        return {
            str(n.args[0].value) if n.args and isinstance(n.args[0], ast.Constant) else ast.unparse(n)
            for n in atlascore.walked(test)
            if isinstance(n, ast.Call) and ast.unparse(n.func).endswith("which")
        }

    def reaches(body: list[ast.stmt], kind: tuple[type, ...], call: str = "") -> bool:
        return any(
            isinstance(n, kind) and (not call or ast.unparse(getattr(n, "func", n)).endswith(call))
            for stmt in body
            for n in atlascore.walked(stmt)
        )

    found = []
    for name, text in sources.items():
        tree = atlascore.parsed_python(text, name)
        if tree is None:
            continue
        branches = [n for n in atlascore.walked(tree) if isinstance(n, ast.If) and tools(n.test)]
        covered = {t for n in branches if reaches(n.body, (ast.Call,), "host_skipped") for t in tools(n.test)}
        for n in branches:
            silent = reaches(n.body, (ast.Return, ast.Continue)) and not reaches(n.body, (ast.Call,), "host_skipped")
            if silent and not tools(n.test) <= covered:
                found.append(f"{name}:{n.lineno}")
        for n in atlascore.walked(tree):
            if not isinstance(n, ast.If) or n in branches or reaches(n.body, (ast.Call,), "host_skipped"):
                continue
            if prints_skip(n.body):
                found.append(f"{name}:{n.lineno}")
    return found


Row = tuple[str, object, object]


def judged(module: Harness, group: str, rules: tuple[tuple[Callable[[], list[Row]], str, str], ...]) -> None:
    """One counted case per rule, over its (name, got, want) rows; every row that differs is printed with both sides."""
    for rows_of, proves, catches in rules:
        rows = rows_of()
        wrong = [f"{name}: got {got!r}, want {want!r}" for name, got, want in rows if got != want]
        if wrong or not rows:
            raise SystemExit(f"FAIL {group}: " + ("; ".join(wrong) or f"no rows to judge: {proves}"))
        module.CASES.append((f"{group}: {proves}", catches))
        print(f"  ok    {group}: {proves}")


def planted(module: ModuleType, plant: tuple[str, str, str, str, str, str]) -> None:
    """One break written into atlas.yaml and refused by its enforcer: (old, new, name, kills, needle, enforcer)."""
    old, new, name, kills, needle, enforcer = plant
    with module.mutated("atlas.yaml", lambda text: text.replace(old, new, 1)):
        module.case(name, kills, True, needle, by=enforcer)


def counted(module: Harness) -> int:
    """Cases that passed plus cases this host named as not runnable: what the pins are compared with."""
    return len(module.CASES) + sum(n for n, _ in getattr(module, "HOST_SKIPS", []))


def run_guard_halves(module: ModuleType, run_half: Callable[[int], object]) -> None:
    """Run both guards halves in one process, refusing a half whose count moved for no recorded failure."""
    for part in (0, 1):
        before = counted(module)
        run_half(part)
        if moved := part_moved(module, part, counted(module) - before):
            raise SystemExit(moved)


def pin_to_write(shard: str, off: int) -> str:
    """The literal a moved count asks for. COPYING `ran` WROTE A WRONG PIN: a core run also counts the optional
    jsonschema cross-check, which CORE_CASES leaves out, so 192 ran against a pin of 190 means 191."""
    if shard == "core":
        return f"CORE_CASES = {CORE_CASES + off}"
    if shard in ("guards-0", "guards-1"):
        return f'"{shard}": {GUARD_PARTS[shard] + off} in GUARD_PARTS, unless a group above names its own'
    return "the pin of the shard it runs in, measured alone: ATLAS_SHARD=core, guards-0 or guards-1"


def finish_suite(module: ModuleType, expected: int, guards_ran: int | None = None):
    impact.save()  # every passing group's record, failed or not elsewhere: a failed group's record is dropped
    if failures := getattr(module, "SUITE_ERRORS", []):
        print("\n".join(f"FAIL {failure}" for failure in failures))
        return 1
    if counted(module) != expected:
        raise SystemExit(
            f"CASE COUNT MOVED: {counted(module)} ran, {expected} expected — a harness that silently skips cases prints a "
            f"full pass. If the change is meant, write {pin_to_write(shard_name(), counted(module) - expected)}"
        )
    if moved := split_moved(guards_ran):
        raise SystemExit(moved)
    skips = getattr(module, "HOST_SKIPS", [])
    host = "".join(f"; {n} not run on this host ({why})" for n, why in skips)
    print(f"atlas tests: {len(module.CASES)}/{expected} pass{host}")
    module.edges.coverage(len(module.CASES))
    print("SCOPE: these test the CONTRACT. Whether a declared tool EXISTS and RUNS is")
    print("       `python scripts/packprobe.py --mode smoke`; whether the live GitHub controls")
    print("       match the declaration is `python scripts/ghaudit.py`. Neither is left to prose.")
    return 0


# THE PLANTED SUITE'S SHARDS. ATLAS_SHARD picks which half one process runs; CI runs each half as its own job on its
# own checkout, so their plants never meet. GUARD_PARTS holds what each planted group counts, one sorted row each, so
# two branches adding cases to two groups change two lines, and a moved count names its group. `guards-0` and
# `guards-1` are the cases atlas_guards_test runs itself in that half. Every number is measured, and the sums derive.
SHARDS = ("all", "core", "guards", "guards-0", "guards-1")
CORE_CASES = 198
GUARD_PARTS = {
    "guards-0": 97,
    "guards-1": 98,
    "agentbench_test": 8,
    "agents_test": 29,
    "artifact_edges_test": 2,
    "atomicfile_test": 0,
    "bounds_test": 6,
    "chiplet_test": 3,
    "cilocal_test": 49,
    "claims_test": 11,
    "claude_hook_test": 2,
    "clihelp_test": 8,
    "consumer_test": 8,
    "contentcache_test": 17,
    "decide_test": 37,
    "deps_test": 4,
    "edit_version_test": 1,
    "enforce_test": 7,
    "exrun_test": 5,
    "facts_test": 5,
    "failurelog_test": 5,
    "fetch_test": 4,
    "floor_test": 1,
    "gatesteps_test": 3,
    "gatetools_test": 20,
    "ghaudit_test": 1,
    "githubapp_test": 29,
    "gitobject_test": 1,
    "handoff_test": 13,
    "help_protocol_test": 6,
    "help_tests_test": 4,
    "identity_test": 4,
    "impact_test": 4,
    "importgraph_test": 0,
    "judge_test": 9,
    "landregen_test": 1,
    "localtools_test": 0,
    "microprogram_test": 20,
    "mindparts_test": 1,
    "mind_action_test": 2,
    "model_test": 6,
    "own_checkout_test": 2,
    "pinguard_test": 1,
    "pipeline_test": 15,
    "pointers_test": 4,
    "propose_test": 1,
    "readiness_test": 7,
    "receipt_test": 25,
    "receiptsign_test": 14,
    "reflex_test": 13,
    "refusal_test": 5,
    "repomap_test": 4,
    "runtime_test": 4,
    "schedtargets_test": 23,
    "seats_test": 8,
    "shebang_test": 3,
    "shell_test": 6,
    "signature_test": 6,
    "slot_test": 0,
    "symslice_test": 4,
    "syntaxfacts_test": 4,
    "syntaxtree_test": 6,
    "taskimage_test": 6,
    "timeout_test": 2,
    "upstream_test": 6,
    "vanish_test": 6,
    "verifyrun_test": 16,
    "weakening_test": 34,
}
PLANTED_GROUPS = tuple(name for name in GUARD_PARTS if name.endswith("_test"))
GUARDS_CASES = sum(GUARD_PARTS.values())


def shard_name() -> str:
    name = os.environ.get("ATLAS_SHARD", "all")
    if name not in SHARDS:
        raise SystemExit(f"ATLAS_SHARD={name!r} is not one of {SHARDS}")
    return name


def half_cases(part: int) -> int:
    return sum(GUARD_PARTS[name] for name in (f"guards-{part}", *micro_shreds(PLANTED_GROUPS, part, 2)))


def shard_pin(name: str, cross_checked: bool) -> int:
    base = {
        "all": CORE_CASES + GUARDS_CASES,
        "core": CORE_CASES,
        "guards": GUARDS_CASES,
        "guards-0": half_cases(0),
        "guards-1": half_cases(1),
    }[name]
    return base + int(cross_checked)


def micro_shreds(groups_list: tuple[str, ...] | list[str], slice_index: int, total_slices: int) -> list[str]:
    """Micro-shred a test group list into fine-grained partitions for parallel execution or targeted verification.

    Permits shredding large test lists (e.g. 36 planted groups) into micro-slices,
    spreading execution across workers with deterministic assignment.
    """
    if total_slices < 1 or slice_index < 0 or slice_index >= total_slices:
        raise ValueError(f"invalid micro-shred slice {slice_index}/{total_slices}")
    return [name for idx, name in enumerate(groups_list) if idx % total_slices == slice_index]


def _declared_pin(source: str, suite: str) -> int:
    """Read only supported suite pins; refuse ambiguity rather than report a partial total."""
    import ast as _ast

    tree = parsed_python(source, suite)
    if tree is None:
        raise ValueError(f"{suite}: invalid Python")
    pins = [
        n.value
        for n in nodes_of(tree, _ast.Assign)
        if any(isinstance(t, _ast.Name) and t.id == "expected" for t in n.targets)
    ]
    if len(pins) != 1:
        raise ValueError(f"{suite}: expected exactly one case pin")
    value = pins[0]
    if (
        suite == "atlas_test.py"
        and isinstance(value, _ast.Call)
        and isinstance(value.func, _ast.Name)
        and value.func.id == "shard_pin"
        and not value.keywords
        and len(value.args) == 2
        and all(
            isinstance(arg, _ast.Name) and arg.id == name
            for arg, name in zip(value.args, ("shard", "cross_checked"), strict=True)
        )
    ):
        return shard_pin("all", False)
    if suite == "agent_test.py" and isinstance(value, _ast.Constant) and type(value.value) is int and value.value > 0:
        return value.value
    raise ValueError(f"{suite}: unrecognized case pin")


def declared_case_total() -> int:
    """Sum unconditional suite pins; optional environment-dependent cases are excluded."""
    return sum(_declared_pin(text_of(ROOT / "scripts" / suite), suite) for suite in ("atlas_test.py", "agent_test.py"))
