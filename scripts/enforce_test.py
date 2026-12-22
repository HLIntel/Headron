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

import enforce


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
    slow, bad = enforce.TimedOut("x timed out"), "a test printed: timed out"
    for first, second, want, runs in (
        (("FAIL", slow), ("PASS", "x"), 0, 2),
        (("FAIL", slow), ("FAIL", slow), 1, 2),
        (("FAIL", bad), ("PASS", "x"), 1, 1),
    ):
        answers, said = iter((first, second)), io.StringIO()
        with patch.object(enforce, "_verdict", side_effect=lambda _: next(answers)) as ran:  # noqa: B023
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
    # THE TOOLS ARE PLANTED: with the machine's own, a runner without them skipped both rungs.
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
                raise SystemExit(f"FAIL timeout retry: the {name} rung's timeout is not typed, so it never reruns")
    if reached != 2:  # a rung that skipped never met its guard, and must not pass
        raise SystemExit(f"FAIL timeout retry: {reached} of 2 rungs reached the runner, so the rest went untested")
    module.CASES.append(
        (
            "a check that hits the time limit in a full pool runs once more alone; a second timeout still refuses",
            "own_enforcement refused a healthy test file under load, and the same file passed alone in 34 s",
        )
    )
    print("  ok    a timed-out check reruns once alone and a decided failure never does")


def run(module: ModuleType) -> None:
    timeout_case(module)
    tree_claim_case(module)
    index_store_case(module)
