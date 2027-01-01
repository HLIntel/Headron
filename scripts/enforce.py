#!/usr/bin/env python3
"""The enforcement step at commit time, for ANY repository and ANY agent: refuse a change whose file fails
its own toolchain's check-only command.

WHY (3.4.0). Headron enforced on itself (its hooks, its CI) and in a consumer's CI (the reusable workflow),
and nowhere at the moment an agent in someone else's repository commits. Read as instructions alone,
Headron is a long system prompt: the agent may skip it. Every agent — Claude, Codex, Cursor, opencode,
Hermes — commits through git, so a git pre-commit hook is the one place all of them pass.

  check <files> | --staged   route each file, run its compiler_or_typechecker command in a scratch
                             directory (so a compiler cannot litter the repository), print
                             PASS / FAIL / SKIP per file; exit 1 on any FAIL
  check --tracked --rest-elsewhere   the same sweep, leaving to `orphans.py --run-rest` the tests it runs
  install                    add a pre-commit hook that runs `check --staged`, chaining any hook already there
  uninstall                  remove it and restore the hook install moved aside
  measure                    plant a syntax break in each example whose toolchain is installed and count
                             how many breaks `check` refuses — the enforcement rate, printed with its K

SKIP IS NOT PASS. A file with no route, a gate declared absent, or a toolchain not installed is SKIP,
counted and printed, never folded into the pass count. WHAT IT DOES NOT PROVE: that the code is right —
only that it parses and type-checks under its own toolchain. Tests stay with CI, where they can be slow.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import threading
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path

import atomicfile
from gaterunner import run as run_process
from localtools import find_tool
from orphans import tests_left
from slot import pool_size

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.dont_write_bytecode = True

from agentpolicy import gate_resolution  # noqa: E402, I001
from gateplace import TEST_NAME, misread, placement, shebang_gate_argv  # noqa: E402, I001
from atlascore import (  # noqa: E402
    text_of,
    resolved_once,
    ROOT,
    atlas,
    diff_names,
    git_run,
    ls_files,
    route_for,
    route_targets,
    shebang_dialect,
    tracked,
    worktree,
)
from verifyinputs import skipped_only, undecided_exit  # noqa: E402 — one reader of each declaration for both runners
from atlasindex import STORE as INDEX_STORE  # noqa: E402

TIMEOUT = 120
REST_ELSEWHERE = "--rest-elsewhere"
RERUNS = 2  # each may spend TIMEOUT on its check and again on its test


class TimedOut(str):
    """A refusal because the limit passed, told apart by type: a test's own output may also say "timed out"."""

    __slots__ = ()


# A break every check-only command must refuse: an unclosed bracket is invalid in every routed language.
BREAK = "\n)(]\n"
# A binary on PATH is not proof its managed runtime is configured. Each entry is intentionally opt-in:
# commands without a portable readiness probe keep their existing check-only invocation.
CAPABILITY_PROBES = {"lean": ["lean", "--version"]}


_CLAIMED: list[Path] = []
_CLAIM_CV = threading.Condition()


def _overlaps(a: Path, b: Path) -> bool:
    """ROOT is listed shallow, so it overlaps only itself; any other two trees overlap when one holds the other."""
    root = resolved_once(ROOT)
    return a == b or (root not in (a, b) and (a in b.parents or b in a.parents))


@contextmanager
def _claim(tree: Path) -> Iterator[None]:
    """A CHECK OWNS ITS TREE WHILE IT RUNS. In a fresh clone `gleam check` (home examples/gleam) wrote build/ while
    the pooled tomllib check of examples/gleam/gleam.toml diffed that folder, and the toml was refused as litter."""
    with _CLAIM_CV:
        _CLAIM_CV.wait_for(lambda: not any(_overlaps(tree, held) for held in _CLAIMED))
        _CLAIMED.append(tree)
    try:
        yield
    finally:
        with _CLAIM_CV:
            _CLAIMED.remove(tree)
            _CLAIM_CV.notify_all()


def _listing(folder: Path) -> set[str]:
    """Every file under `folder`, recursively: a .pyc written into an EXISTING __pycache__ is litter too."""
    if folder == resolved_once(ROOT):
        return {str(p.name) for p in folder.glob("*") if p.is_file() and p.name != ".DS_Store"}
    # THE SEARCH INDEX IS A SHARED CACHE, NOT LITTER (3.66.1): a fresh CI clone builds .agent/index on its
    # first search, and a concurrent gate did so while `jq empty` checked .agent/bootstrap.json, so the
    # build was blamed on jq. No check writes the store; its writer is atlasindex.build alone.
    store = resolved_once(ROOT) / INDEX_STORE
    return {
        str(p.relative_to(folder))
        for p in folder.rglob("*")
        if p.is_file()
        and ".git" not in p.relative_to(folder).parts
        and p.name != ".DS_Store"
        and not p.is_relative_to(store)
    }


def _capability_problem(argv: list[str]) -> str | None:
    """Return a declared runtime-preflight failure, never mistaking a binary for a usable toolchain."""
    probe = CAPABILITY_PROBES.get(argv[0])
    if not probe:
        return None
    try:
        done = run_process(list(probe), cwd=ROOT, timeout=TIMEOUT)
    except subprocess.TimeoutExpired:
        return f"{argv[0]} capability probe timed out"
    if done.returncode == 0:
        return None
    tail = (done.stderr or done.stdout).strip().splitlines()
    detail = tail[-1][:120] if tail else f"exited {done.returncode}"
    return f"{argv[0]} capability unavailable here: {detail}"


def _project_home(path: Path) -> Path | None:
    """The directory this file's per-project checker runs in, from the one resolver `headron gate` uses."""
    route = route_for(str(path))
    argv = gate_resolution(route, "compiler_or_typechecker").get("argv") if route else None
    return placement(str(path), "compiler_or_typechecker", argv).get("home")


def _planted_failure(path: Path) -> str:
    """The declared reason this file's failure is the ARTIFACT, or "" when it is an ordinary file.

    Read from atlas.yaml/enforcement/planted_failure_paths so the prefix and its reason travel together;
    a prefix list inside this file would age where nobody looks.
    """
    prefixes = (atlas().get("enforcement") or {}).get("planted_failure_paths") or {}
    # RELATIVE TO THE ROOT, ALWAYS. The declared prefixes are repository-relative and callers hand this
    # function both shapes: `--staged` yields relative paths and `--tracked` yields absolute ones, so
    # comparing the raw path silently matched nothing for one of the two and the fixtures came back
    # refused. Measured at 3.32.0: 0 refused on relative paths, 4 on absolute, same tree.
    try:
        text = path.resolve().relative_to(resolved_once(ROOT)).as_posix()
    except ValueError:
        text = path.as_posix()
    return next((str(reason) for prefix, reason in prefixes.items() if text.startswith(str(prefix))), "")


def check_file(path: Path) -> tuple[str, str]:
    """(PASS|FAIL|SKIP, detail) for one file."""
    planted = _planted_failure(path)
    if planted:
        return "SKIP", f"a planted failure by declaration: {planted[:90]}"
    route = route_for(str(path))
    if not route:
        return "SKIP", "no route"
    # A ROUTE IS GUIDANCE; A SUFFIX IS SOURCE. `route_for` resolves a path by its directory too, which
    # is right for "which guide do I read" and wrong for "which compiler runs on it" — so `docs/PYTHON.md`
    # resolved to python and was fed to the AST parser, and `languages/rust/README.md` to rustc. MEASURED
    # at 3.32.0: 22 documents refused for not being source, which is why this step could never be wired
    # into a hook. The suffix map in artifact_routes is the identity, and it excludes exactly 117 routed
    # files — 80 .md, 36 .yaml, 1 .jsonc — and not one source file.
    # A shebang a dialect row names is source identity too: no document starts with `#!/bin/zsh`.
    # A FILENAME IS SOURCE IDENTITY TOO (3.57.0): a Dockerfile has no suffix, so its example was never
    # checked though hadolint refuses a planted break; project_manifests already names it.
    declared_route = (
        shebang_dialect(str(path))[1].get("route")
        or (atlas().get("artifact_routes") or {}).get(path.suffix)
        or (atlas().get("project_manifests") or {}).get(path.name)
    )
    if declared_route != route:
        return "SKIP", (
            f"{path.suffix or 'no suffix'} is not declared source for route {route!r} "
            f"(artifact_routes says {declared_route!r}) — its route is guidance, not a compiler"
        )
    verdict = gate_resolution(route, "compiler_or_typechecker")
    argv = shebang_gate_argv(str(path), "compiler_or_typechecker") or verdict.get("argv")
    if not argv:
        return "SKIP", f"{verdict['state']}: {verdict['why'][:80]}"
    tool = find_tool(argv[0], path)
    if not tool:
        return "SKIP", f"{argv[0]} not installed here"
    if problem := _capability_problem(argv):
        return "SKIP", problem
    placed = placement(str(path), "compiler_or_typechecker", argv)
    if "why" in placed:
        return "SKIP", placed["why"]
    home = placed["home"]
    with _claim(Path(home).resolve() if home else path.resolve().parent):
        before = _listing(path.resolve().parent)
        with tempfile.TemporaryDirectory() as scratch:
            cmd, cwd = ([tool, *argv[1:]], home) if home else ([tool, *argv[1:], str(path.resolve())], scratch)
            try:
                done = run_process(cmd, cwd=cwd, timeout=TIMEOUT)
            except subprocess.TimeoutExpired:
                return "FAIL", TimedOut(f"{' '.join(argv)} timed out after {TIMEOUT}s")
        # A CHECK MAY NOT LITTER (3.4.0): ocamlopt wrote .cmi/.cmx/.o beside the source it was only checking.
        litter = sorted(_listing(path.resolve().parent) - before)
    if litter and not home:
        return "FAIL", f"{' '.join(argv)} wrote {', '.join(litter[:3])} beside the source — a check must not write"
    if done.returncode != 0:
        # COULD NOT DECIDE IS NOT DECIDED NO. This step's own docblock says SKIP IS NOT PASS; the same
        # rule runs the other way, and pytest's exit 5 ("no tests collected") was read as a refusal.
        undecided = undecided_exit(argv[0], done.returncode)
        if undecided:
            return "SKIP", f"{argv[0]} exited {done.returncode} and decided nothing: {undecided[:90]}"
        tail = (done.stderr or done.stdout).strip().splitlines()
        return "FAIL", f"{' '.join(argv)}: {tail[-1][:120] if tail else f'exited {done.returncode}'}"
    return "PASS", " ".join(argv)


def staged() -> list[Path]:
    """NUL-split by diff_names: git quotes a non-ASCII name otherwise, and the hook passed a file it never read.
    Only files the tree lists: a subtree holds another project, judged by its own checks (atlascore.ls_files)."""
    listed = set(ls_files(worktree()))
    return [Path(p) for p in diff_names(Path.cwd(), "--cached", "--diff-filter=ACMR") if p in listed]


def tracked_here() -> list[Path]:
    """Every file the CALLER's repository tracks. `tracked()` lists the atlas's own tree, so a consumer
    running `check --tracked` swept Headron's 401 files and passed (3.42.0) — the landing shape again."""
    tree = worktree()
    if tree == resolved_once(ROOT):
        return sorted(tracked())
    return sorted(tree / p for p in ls_files(tree))


def test_file(path: Path) -> tuple[str, str] | None:
    """Run a staged TEST file under its pack's runner, when that runner takes one file — else None."""
    import re  # noqa: PLC0415

    route = route_for(str(path))
    if not route or not re.search(TEST_NAME, path.name):
        return None
    argv = gate_resolution(route, "unit_tests").get("argv") or []
    spec = (atlas().get("gate_tools") or {}).get("unit_tests") or {}
    tool = find_tool(argv[0], path) if argv else None
    if not tool or argv[0] not in (spec.get("per_file_runners") or []):
        return None
    if why := misread(path, argv[0], spec):
        return "SKIP", why
    # A CHECK MUST NOT WRITE: pytest keeps a .pytest_cache beside the source by default, so a run here
    # left a cache in the tree that the next step then reported as a write. The cache is off for pytest, and
    # only -v says which tests skipped every subtest.
    no_cache = ["-v", "-p", "no:cacheprovider"] if "pytest" in argv else []
    try:
        done = run_process([tool, *argv[1:], *no_cache, str(path)], timeout=TIMEOUT)
    except subprocess.TimeoutExpired:
        return "FAIL", TimedOut(f"{argv[0]} {path} timed out after {TIMEOUT}s")
    tail = (done.stdout + done.stderr).strip().splitlines()
    if done.returncode == 0:
        untested = skipped_only(done.stdout + "\n" + done.stderr)
        return ("SKIP", f"{argv[0]} {path}: {untested}") if untested else ("PASS", f"{argv[0]} {path}")
    # COULD NOT DECIDE IS NOT DECIDED NO, and this is where it bit: six harnesses here are named
    # *_test.py and are standalone programs with their own main, not pytest suites, so pytest collected
    # nothing, exited 5, and the step called every one of them refused. The file's own docblock already
    # said SKIP IS NOT PASS; the rule runs the other way too.
    undecided = undecided_exit(argv[0], done.returncode)
    if undecided:
        return "SKIP", f"{argv[0]} exited {done.returncode} and decided nothing: {undecided[:90]}"
    missing = missing_declared(done.stdout + done.stderr) if done.returncode == 2 else ""
    if missing:
        return "SKIP", f"{argv[0]} runs where declared dependency {missing} is not installed; the locked gate runs it"
    failure = next((line for line in tail if line.startswith("FAILED ")), tail[-1] if tail else str(done.returncode))
    return "FAIL", f"{argv[0]}: {failure[:300]}"


def missing_declared(output: str) -> str:
    """The module a collection error could not import when a tracked requirements file declares it, else "".

    THE RUNNER'S ENVIRONMENT IS NOT THE PROJECT'S. A pytest found on PATH may live in its own isolated
    install (pipx, uv tool) without the project's locked packages, so a test importing one died at
    collection and the step called the TEST refused on a machine where nothing was wrong with it. A
    missing DECLARED dependency is an environment gap and decides nothing; any other missing module, a
    typo or an undeclared import, stays FAIL. The pinned unit gate runs these files with the lock.
    """
    import re  # noqa: PLC0415
    from fnmatch import fnmatch  # noqa: PLC0415

    found = re.search(r"No module named '([\w.]+)'", output)
    if not found:
        return ""
    module = found.group(1).split(".")[0].lower()
    names = set()
    for req in (p for p in tracked() if fnmatch(p.name, "*requirements*.txt")):
        for line in req.read_text(errors="replace").splitlines():
            head = re.match(r"([A-Za-z0-9][A-Za-z0-9._-]*)", line)
            names |= {re.sub(r"[-.]", "_", head.group(1).lower())} if head else set()
    return module if module in names else ""


def _verdict(path: Path, elsewhere: frozenset[Path] = frozenset()) -> tuple[str, str]:
    """One file's verdict: its check, then its test file when the check passed and no other step runs it."""
    state, detail = check_file(path)
    if state == "PASS" and path not in elsewhere:
        state, detail = test_file(path) or (state, detail)
    return state, detail


def rest_tests() -> frozenset[Path]:
    """The tests `orphans.py --run-rest` runs, asked of the function that step asks, so the two cannot disagree.

    EACH RAN TWICE IN ONE JOB: here, then there under the pinned runner. Those 30 modules held 8 of the 12
    slowest test files. Every one is still parsed here. Another repository has no such step, so none is left out.
    """
    if worktree() != resolved_once(ROOT):
        return frozenset()
    left = {f"{name}.py" for name in tests_left()}
    return frozenset(p for p in tracked_here() if p.name in left and p.parent.name == "scripts")


def check(paths: list[Path], strict: bool = False, elsewhere: frozenset[Path] = frozenset()) -> int:
    counts = {"PASS": 0, "FAIL": 0, "SKIP": 0}
    absent = 0
    # EACH FILE WAITS ON ITS OWN COMPILER, so they run as a pool. `map` keeps input order, and the refusals below
    # print in that order, so the output matches a serial run line for line. HEADRON_ENFORCE_WORKERS=1 is the serial path.
    workers = int(os.environ.get("HEADRON_ENFORCE_WORKERS") or min(8, os.cpu_count() or 2))
    size = pool_size(workers, len(paths))
    if size <= 1:
        verdicts = [_verdict(path, elsewhere) for path in paths]
    else:
        with ThreadPoolExecutor(max_workers=size) as pool:
            verdicts = list(pool.map(lambda path: _verdict(path, elsewhere), paths))
    # A TIMEOUT IN A FULL POOL MAY MEASURE THE POOL. It decided nothing about the file, so the file runs once more
    # with the pool drained, under the same limit. A second timeout refuses, and a decided failure never reruns.
    # More than RERUNS of them refuse as they stand: reruns must not outlast the time verify gives this gate.
    late = [i for i, (_, detail) in enumerate(verdicts) if isinstance(detail, TimedOut)]
    for i in late if len(late) <= RERUNS else ():
        print(f"RETRY {paths[i]}  {verdicts[i][1]}; running it once more alone")
        verdicts[i] = _verdict(paths[i], elsewhere)
    for path, (state, detail) in zip(paths, verdicts, strict=True):
        counts[state] += 1
        absent += (
            1 if state == "SKIP" and ("not installed here" in detail or "capability unavailable here" in detail) else 0
        )
        if state != "PASS":
            print(f"{state:<5} {path}  {detail}")
    if elsewhere:
        print(f"headron enforce: {len(elsewhere)} test file(s) parsed here and run by `orphans.py --run-rest`")
    # THE COVERAGE LINE NAMES ITS OWN BLIND SPOT (3.32.1). A clean pass here was read as a verdict and
    # was not one: this machine has no dotnet, so it SKIPPED an F# script that CI fed to `dotnet build`,
    # which refused it. A skip for an absent toolchain is a question nobody asked, not an answer.
    print(
        f"headron enforce: {counts['PASS']} passed, {counts['FAIL']} refused, {counts['SKIP']} skipped "
        f"of {len(paths)} file(s) — {absent} skipped for a toolchain this machine does not have, so a "
        f"clean pass here is not a clean pass everywhere"
    )
    if strict and (counts["FAIL"] or absent):
        if absent and not counts["FAIL"]:
            print(f"headron enforce: REFUSED under strict mode — {absent} skipped for missing toolchain(s)")
        return 1
    return 1 if counts["FAIL"] else 0


def _git(*args: str) -> str:
    return git_run(None, *args).stdout.strip()


def _hook_text(legacy: Path) -> str:
    """The launcher first, so the repository's own pin decides the version; the path it was installed from second.

    A HOOK THAT NAMES ONLY A PATH DIES WITH IT. The path was a cached release's scripts/, which the launcher prunes
    after an upgrade: every later commit would then fail with "can't open file". With neither way to run the check the
    hook refuses, as an unchecked commit is not a checked one, and says what to do.
    """
    return (
        "#!/bin/sh\n# headron enforce — refuses a commit whose file fails its own toolchain's check\n"
        f'[ -x "{legacy}" ] && {{ "{legacy}" "$@" || exit $?; }}\n'
        "command -v headron >/dev/null 2>&1 && exec headron enforce check --staged\n"
        f'[ -f "{HERE / "enforce.py"}" ] && exec "{sys.executable}" "{HERE / "enforce.py"}" check --staged\n'
        "echo 'headron enforce: NOT RUN: headron is not on PATH, so this commit was not checked. "
        "Install it, or remove this hook.' >&2\n"
        "exit 1\n"
    )


def install() -> int:
    """Install the hook WITHOUT displacing one that is already there (3.10.0).

    It refused whenever a foreign hook existed — including on Headron's own repository. Now, as the pre-commit
    framework does: a repository that uses that framework gets the entry to add and nothing is written; a
    tracked core.hooksPath is refused by name, because that directory is the repository's own code; a plain
    foreign hook is MOVED to pre-commit.legacy (never deleted) and runs first, its failure still blocking.
    """
    top = _git("rev-parse", "--show-toplevel")
    if not top:
        # Outside git, the hook path below came back empty and the hook landed in the current directory.
        print("REFUSED: not a git repository; there is no commit to guard here")
        return 1
    os.chdir(top)  # git's hook paths and the config files below are read from the top, whichever directory ran this
    if Path(".pre-commit-config.yaml").exists():
        # NOT RUN HERE: the framework was not installed where this was written, so the entry is the framework's
        # documented `repo: local` shape and nothing more is claimed for it.
        print(
            "this repository uses the pre-commit framework; nothing was written. Add under `repos:`:\n"
            "  - repo: local\n    hooks:\n      - id: headron-enforce\n        name: headron enforce\n"
            "        entry: headron enforce check\n        language: system"
        )
        return 0
    hooks_path = _git("config", "core.hooksPath")
    if hooks_path:
        # THE PATH MUST BE REPOSITORY-RELATIVE. It printed an absolute path, and inside a git worktree
        # that path contains the worktree's own name — a line that stops working the day the worktree is
        # removed, pasted into a file that is tracked forever.
        own = Path("scripts/enforce.py").is_file()  # only Headron's own clone has this file at this path
        wanted = "scripts/enforce.py check --staged" if own else "headron enforce check --staged"
        existing = Path(hooks_path) / "pre-commit"
        if existing.is_file() and wanted in text_of(existing):
            print(f"already installed: {hooks_path}/pre-commit runs `{wanted}`")
            return 0
        line = f"PYTHONPATH=scripts python3 {wanted}" if own else wanted
        print(
            f"REFUSED: core.hooksPath is {hooks_path} — a tracked hooks directory is this repository's "
            f"own code and a program must not rewrite it. Add this line to its pre-commit by hand:\n"
            f"  {line} || exit 1"
        )
        return 1
    hook = Path(_git("rev-parse", "--git-path", "hooks")) / "pre-commit"
    legacy = hook.with_name("pre-commit.legacy")
    if hook.exists() and "headron enforce" not in hook.read_text(errors="ignore"):
        if legacy.exists():
            print(f"REFUSED: {hook} and {legacy} both exist and neither is Headron's — resolve them by hand")
            return 1
        atomicfile.move(hook, legacy)
        print(f"moved the existing hook to {legacy}; it runs first and its failure still blocks the commit")
    text = _hook_text(legacy)
    if hook.exists() and hook.read_text(errors="ignore") == text:
        print(f"already installed: {hook} (unchanged)")
        return 0
    hook.parent.mkdir(parents=True, exist_ok=True)
    hook.write_text(text)
    hook.chmod(0o755)
    print(
        f"installed {hook}: a commit whose file fails its own language's check is refused. "
        "`headron enforce uninstall` removes it."
    )
    return 0


def uninstall() -> int:
    """Remove Headron's hook and put back whatever install moved aside — the move is reversible by design."""
    hook = Path(_git("rev-parse", "--git-path", "hooks")) / "pre-commit"
    legacy = hook.with_name("pre-commit.legacy")
    if hook.exists() and "headron enforce" in hook.read_text(errors="ignore"):
        hook.unlink()
    if legacy.exists():
        atomicfile.move(legacy, hook)
        print(f"restored {hook}")
    return 0


def measure(root: Path, record: bool = False) -> int:
    """Plant BREAK into a copy of each example; count how many the check refuses. K is printed."""
    caught = missed = skipped = misfired = 0
    matrix = {
        route: {"examples": 0, "passed": 0, "skipped": 0, "misfired": 0, "caught": 0, "missed": 0}
        for route in route_targets()
    }
    # THE TRACKED TREE, NOT THE DISK: the first run trialled gleam build output and __pycache__.
    for path in sorted(p for p in tracked() if p.relative_to(root).parts[:1] == ("examples",)):
        route = route_for(str(path))
        if route is not None:
            matrix[route]["examples"] += 1
        first = check_file(path)
        if first[0] == "FAIL":
            # A CORRECT FILE REFUSED IS A MISFIRE, never a skip (3.4.0): wrong flags on clang++, swiftc and
            # go vet refused valid examples, and counting them as "not trialled" hid it.
            misfired += 1
            if route is not None:
                matrix[route]["misfired"] += 1
            print(f"MISFIRE {path}  {first[1]}")
            continue
        if first[0] != "PASS":
            skipped += 1  # no route, no check-only mode, or no toolchain here
            if route is not None:
                matrix[route]["skipped"] += 1
            continue
        with tempfile.TemporaryDirectory() as scratch:
            # A PER-PROJECT TOOL NEEDS ITS PROJECT: copy the directory holding the marker and break the
            # file inside it, or the trial measures "no project found" and reads as a miss.
            home = _project_home(path)
            if home:
                shutil.copytree(home, Path(scratch) / home.name, ignore=shutil.ignore_patterns("build", ".git"))
                broken = Path(scratch) / home.name / path.resolve().relative_to(home)
            else:
                broken = Path(scratch) / path.name
            broken.write_text(text_of(path) + BREAK, encoding="utf-8")
            state, _ = check_file(broken)
        if state == "FAIL":
            caught += 1
            if route is not None:
                matrix[route]["passed"] += 1
                matrix[route]["caught"] += 1
        else:
            missed += 1
            if route is not None:
                matrix[route]["passed"] += 1
                matrix[route]["missed"] += 1
            print(f"MISSED {path}")
    trials = caught + missed
    if record and trials:
        import json

        languages = sorted(
            {
                r
                for q in tracked()
                if q.relative_to(root).parts[:1] == ("examples",) and check_file(q)[0] == "PASS"
                for r in [route_for(str(q))]
                if r is not None
            }
        )
        (root / "benchmarks" / "enforce-latest.json").write_text(
            json.dumps(
                {
                    "_why": "enforce.py measure: planted syntax breaks refused at commit time, per installed toolchain",
                    "measured_at": str(atlas().get("version")),
                    "refused": caught,
                    "planted": trials,
                    "not_trialled": skipped,
                    "languages": languages,
                    "coverage": matrix,
                },
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
    print(
        f"headron enforce measure: refused {caught} of {trials} planted breaks"
        f"{f' ({100 * caught / trials:.0f}%)' if trials else ''}; {skipped} file(s) not trialled "
        "(no route, no check-only mode, or no toolchain here)"
    )
    print(f"headron enforce measure: {misfired} correct file(s) refused (misfires)") if misfired else None
    return 0 if trials and not missed and not misfired else 1


def main(argv: list[str]) -> int:
    strict = "--strict" in argv or os.environ.get("HEADRON_ENFORCE_STRICT") == "1"
    clean_argv = [a for a in argv if a != "--strict"]
    if clean_argv[:1] == ["check"]:
        if clean_argv[1:] == ["--staged"]:
            return check(staged(), strict=strict)  # zero staged files is a real, honest zero
        if clean_argv[1:] == ["--tracked"]:
            return check(tracked_here(), strict=strict)  # the caller's whole tree, which is what a GATE must sweep
        if clean_argv[1:] == ["--tracked", REST_ELSEWHERE]:
            return check(tracked_here(), strict=strict, elsewhere=rest_tests())
        if not clean_argv[1:]:
            # A BARE `check` SWEPT NOTHING AND EXITED 0 — a vacuous pass, and the one shape this
            # repository refuses everywhere else: refusing 0 of 0 and 0 of many print the same 0.
            print(
                "REFUSED: `check` was given no file. Name files, or --staged for a commit, or "
                "--tracked to sweep the whole tree."
            )
            return 2
        return check([Path(p) for p in clean_argv[1:]], strict=strict)
    if clean_argv[:1] == ["install"]:
        return install()
    if clean_argv[:1] == ["uninstall"]:
        return uninstall()
    if clean_argv[:1] == ["measure"]:
        return measure(HERE.parent, record="--record" in clean_argv)
    print((__doc__ or "").split("\n\n", 1)[0])
    print("usage: enforce.py check <files>|--staged|--tracked [--strict] · install · uninstall · measure")
    return 2


if __name__ == "__main__":
    if {"-h", "--help"} & set(sys.argv[1:]):  # a script with no parser would RUN on --help
        print((__doc__ or sys.argv[0]).strip())
        sys.exit(0)
    raise SystemExit(main(sys.argv[1:]))
