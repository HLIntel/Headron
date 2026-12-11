#!/usr/bin/env python3
"""Regression case for pooled enforcement: two checks whose trees overlap never run at once."""

from __future__ import annotations

import tempfile
import threading
from pathlib import Path
from types import ModuleType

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


def run(module: ModuleType) -> None:
    tree_claim_case(module)
    index_store_case(module)
