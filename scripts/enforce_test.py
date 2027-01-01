#!/usr/bin/env python3
"""Regression case for pooled enforcement: two checks whose trees overlap never run at once."""

from __future__ import annotations

import contextlib
import io
import tempfile
import threading
from pathlib import Path
from types import ModuleType
from unittest.mock import Mock, patch

import callshape
import enforce
import orphans
from atlascore import git_run


def _acquires(tree: Path, wait: float) -> bool:
    """True when a second claim on `tree` gets in within `wait` seconds."""
    got = threading.Event()

    def take() -> None:
        with enforce._claim(tree):
            got.set()

    worker = threading.Thread(target=take, daemon=True)
    worker.start()
    entered = got.wait(wait)
    worker.join(5)
    return entered


def tree_claim_case(module: ModuleType) -> None:
    """A fresh clone refused examples/gleam/gleam.toml as litter: pooled `gleam check` wrote build/ under its diff."""
    with tempfile.TemporaryDirectory() as scratch:
        home = Path(scratch).resolve() / "gleam"
        (home / "src").mkdir(parents=True)
        (Path(scratch).resolve() / "other").mkdir()
        with enforce._claim(home):
            if _acquires(home / "src", 0.3):
                raise SystemExit("FAIL tree claim: a check inside a held tree ran while the holder diffed it")
            if not _acquires(Path(scratch).resolve() / "other", 5):
                raise SystemExit("FAIL tree claim: a disjoint tree waited, so the pool ran serially")
    module.CASES.append(
        (
            "checks whose trees overlap wait for each other; disjoint trees still run in parallel",
            "a fresh clone refused gleam.toml as litter for build/ that the pooled gleam check wrote",
        )
    )
    print("  ok    overlapping enforcement trees never run at once")


def index_store_case(module: ModuleType) -> None:
    """Gate Check refused .agent/bootstrap.json: a concurrent gate built .agent/index while jq checked it."""
    agent = enforce.resolved_once(enforce.ROOT) / ".agent"
    store = enforce.resolved_once(enforce.ROOT) / enforce.INDEX_STORE
    planted = store / "enforce_test.planted"
    before = enforce._listing(agent)
    store.mkdir(parents=True, exist_ok=True)
    try:
        planted.write_text("x")
        if enforce._listing(agent) - before:
            raise SystemExit("FAIL index store: a concurrent search-index build was read as a check's litter")
    finally:
        planted.unlink(missing_ok=True)
    stray = agent / "enforce_test.stray"
    try:
        stray.write_text("x")
        if "enforce_test.stray" not in enforce._listing(agent) - before:
            raise SystemExit("FAIL index store: a stray file beside the source was no longer litter")
    finally:
        stray.unlink(missing_ok=True)
    module.CASES.append(
        (
            "the search-index store is a shared cache, never a check's litter; any other new file still is",
            "Gate Check refused bootstrap.json for .agent/index/chunks.jsonl a concurrent gate built",
        )
    )
    print("  ok    a concurrent search-index build is not a check's litter")


def timeout_case(module: ModuleType) -> None:
    """A loaded machine refused a healthy 34 s test file: a timeout reruns once alone, a decided failure never does."""
    with patch.dict(enforce.os.environ, {"HEADRON_CI_WIDTH": "3", "HEADRON_ENFORCE_WORKERS": "8"}):
        with patch.object(enforce.os, "cpu_count", return_value=8):
            if [enforce.pool_size(8, n) for n in (0, 1, 9)] != [0, 1, 2] or enforce.pool_size(1, 9) != 1:
                raise SystemExit("FAIL nested enforcement exceeded its share of cores or work")
        with (
            patch.object(enforce.os, "cpu_count", return_value=2),
            patch.object(enforce, "ThreadPoolExecutor", side_effect=AssertionError("unexpected pool")),
            patch.object(enforce, "_verdict", return_value=("PASS", "")) as serial,
            contextlib.redirect_stdout(io.StringIO()),
        ):
            paths = [Path("a.py"), Path("b.py")]
            if enforce.check(paths) or [call.args[0] for call in serial.call_args_list] != paths:
                raise SystemExit("FAIL serial enforcement changed file order or coverage")
    slow, bad = enforce.TimedOut("x timed out"), "a test printed: timed out"
    for first, second, want, runs in (
        (("FAIL", slow), ("PASS", "x"), 0, 2),
        (("FAIL", slow), ("FAIL", slow), 1, 2),
        (("FAIL", bad), ("PASS", "x"), 1, 1),
    ):
        answers, said = iter((first, second)), io.StringIO()
        with patch.object(enforce, "_verdict", side_effect=lambda *_: next(answers)) as ran:  # noqa: B023
            with contextlib.redirect_stdout(said):
                code = enforce.check([Path("planted.py")])
        if (bool(code), ran.call_count) != (bool(want), runs):
            raise SystemExit(f"FAIL timeout retry: {first} then {second} gave exit {code} in {ran.call_count} run(s)")
    crowd = [Path(f"planted{n}.py") for n in range(enforce.RERUNS + 1)]
    with (
        patch.object(enforce, "_verdict", return_value=("FAIL", slow)) as ran,
        contextlib.redirect_stdout(io.StringIO()),
    ):
        if not enforce.check(crowd) or ran.call_count != len(crowd):
            raise SystemExit(
                f"FAIL timeout retry: {len(crowd)} timeouts ran {ran.call_count} times, past the gate's own limit"
            )
    # THE TOOLS ARE PLANTED: with the machine's own, a runner without them skipped both steps.
    expired = enforce.subprocess.TimeoutExpired("x", enforce.TIMEOUT)
    planted = {
        "find_tool": lambda *_a, **_k: "planted-tool",
        "_capability_problem": lambda _argv: None,
        "run_process": Mock(side_effect=expired),
    }
    with patch.multiple(enforce, **planted):
        reached = 0
        for name, answer in (("check", enforce.check_file), ("test", enforce.test_file)):
            state, detail = answer(Path(__file__)) or ("", "")
            reached += state == "FAIL"
            if state == "FAIL" and not isinstance(detail, enforce.TimedOut):
                raise SystemExit(f"FAIL timeout retry: the {name} step's timeout is not typed, so it never reruns")
    if reached != 2:  # a step that skipped never met its guard, and must not pass
        raise SystemExit(f"FAIL timeout retry: {reached} of 2 steps reached the runner, so the rest went untested")
    module.CASES.append(
        (
            "a check that hits the time limit in a full pool runs once more alone; a second timeout still refuses",
            "own_enforcement refused a healthy test file under load, and the same file passed alone in 34 s",
        )
    )
    print("  ok    a timed-out check reruns once alone and a decided failure never does")


def node_test_case(module: ModuleType) -> None:
    """A node:test file is never handed to vitest at commit, and a vitest suite still is."""
    ran = Mock(return_value=Mock(returncode=1, stdout="No test suite found", stderr=""))
    planted = {"find_tool": lambda *_a, **_k: "planted-tool", "run_process": ran}
    with tempfile.TemporaryDirectory() as scratch, patch.multiple(enforce, **planted):
        states = []
        for runner in ("node:test", "vitest"):
            path = Path(scratch) / f"{runner[:4]}.test.ts"
            path.write_text(f'import {{ test }} from "{runner}";\n')
            states.append((enforce.test_file(path) or ("", ""))[0])
    if states != ["SKIP", "FAIL"] or ran.call_count != 1:
        raise SystemExit(f"FAIL node:test at commit: {states}, the runner ran {ran.call_count} times")
    module.CASES.append(
        (
            "a node:test file is not for vitest, at commit as in verify",
            "own_enforcement refused a passing node:test file only on machines with a global vitest",
        )
    )
    print("  ok    vitest never judges a node:test file, and still judges its own")


def staged_names_case(module: ModuleType) -> None:
    """The commit hook reads every staged file: a non-ASCII name, a space, and an edited rename included."""
    accented = f"caf{chr(233)}.py"
    with tempfile.TemporaryDirectory() as scratch, contextlib.chdir(scratch):
        root = Path(scratch)
        for args in (("init", "-q"), ("config", "user.name", "plant"), ("config", "user.email", "p@example.invalid")):
            git_run(root, *args)
        (root / "before.py").write_text("x = 1\n" * 20)
        git_run(root, "add", "-A")
        git_run(root, "-c", "commit.gpgsign=false", "commit", "-qm", "base")
        git_run(root, "mv", "before.py", "after.py")
        (root / "after.py").write_text("x = 1\n" * 20 + "y = 2\n")
        for name in (accented, "a b.py"):
            (root / name).write_text("z = 3\n")
        git_run(root, "add", "-A")
        seen = {str(path) for path in enforce.staged()}
    if seen != {"after.py", "a b.py", accented}:
        raise SystemExit(f"FAIL staged names: the hook would check {sorted(seen)}")
    module.CASES.append(
        (
            "the commit hook checks a staged file with a non-ASCII name or a space, and an edited rename",
            "git's quoted name read as a path that does not exist, or a rename left out, and passed unread",
        )
    )
    print("  ok    every staged file reaches the hook, whatever its name")


def quoted_names_case(module: ModuleType) -> None:
    """One rule over every git call, in place of a planted file name per caller."""
    plain = 'run("diff", "--name-' + 'only", "HEAD")'
    listed = f'run(["git", {plain[4:-1]}])'
    refused = [callshape.quoted_name_errors(source, "x.py") for source in (plain, listed)]
    clean = [
        callshape.quoted_name_errors(source, "x.py")
        for source in (
            plain.replace('"HEAD"', '"-z"'),
            listed.replace('"HEAD"', '"-z"'),
            'run("ls-tree", "--name-only")',
        )
    ]
    if not all(refused) or any(clean):
        raise SystemExit(f"FAIL quoted names: refused {refused}, clean {clean}")
    module.CASES.append(
        (
            "a git call that lists file names without -z is refused, in either argv shape",
            "a guard, a hook and a landing that each skipped a file whose name git had quoted",
        )
    )
    print("  ok    a git call that lists names git would quote is refused")


def rest_elsewhere_case(module: ModuleType) -> None:
    """A test left to `orphans.py --run-rest` is one that step runs; it is still parsed, and a break still refuses."""
    left = enforce.rest_tests()
    names = {path.stem for path in left}
    if not names or names != set(orphans.tests_left()):
        raise SystemExit(f"FAIL rest elsewhere: left {len(names)} test(s), the rest step runs another set")
    with patch.object(enforce, "worktree", return_value=Path("/elsewhere")):
        if enforce.rest_tests():
            raise SystemExit("FAIL rest elsewhere: another repository has no rest step, and tests were left to it")
    one, ran = sorted(left)[0], []
    for state, want in (("PASS", 0), ("FAIL", 1)):
        with (
            patch.object(enforce, "check_file", return_value=(state, "planted")),
            patch.object(enforce, "test_file", side_effect=lambda path: ran.append(path) or ("PASS", "ran")),
            contextlib.redirect_stdout(io.StringIO()),
        ):
            if enforce.check([one], elsewhere=left) != want or ran:
                raise SystemExit(f"FAIL rest elsewhere: a {state} file answered wrong, or its test ran twice")
            if state == "PASS" and (enforce.check([one]) or ran.pop() != one):
                raise SystemExit("FAIL rest elsewhere: a plain sweep left a test out")
    module.CASES.append(
        (
            "a test left to the rest step is exactly one that step runs, and it is still parsed here",
            "30 test modules ran twice in one job, and the job timed out on a busy machine",
        )
    )
    print("  ok    tests left to the rest step are the ones it runs; each is still parsed")


def run(module: ModuleType) -> None:
    for case in (
        rest_elsewhere_case,
        quoted_names_case,
        staged_names_case,
        timeout_case,
        node_test_case,
        tree_claim_case,
        index_store_case,
    ):
        case(module)
