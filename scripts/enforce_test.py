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


def run(module: ModuleType) -> None:
    tree_claim_case(module)
