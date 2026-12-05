"""The content cache: a hit needs the same program object, version and context, and is a fresh copy of an "ok" result.

Run by microprogram_test.py (run_never_raises_cases). Each planted program counts its real runs, so a hit is seen as a
run that did not happen.
"""

from __future__ import annotations

import os
import sys
import threading
import time
from collections.abc import Mapping
from decimal import Decimal
from pathlib import Path
from typing import Any, NoReturn
from unittest import mock

import effects
import microprogram

NAME = "cache.planted"


class _Counting:
    name = NAME
    version = "1"
    timeout_s = 5.0

    def __init__(self, declared: effects.Declared = effects.PURE, status: str = "ok", sleep: float = 0.0) -> None:
        self.declared, self.status, self.sleep, self.runs = declared, status, sleep, 0

    def run(self, context: Mapping[str, Any]) -> microprogram.MicroResult:
        self.runs += 1
        threading.Event().wait(self.sleep)  # a hung step: nothing ever sets it
        answer = {"seen": repr(sorted(context.items(), key=repr)), "rows": [1, 2]}
        nxt = None if self.status == "ok" else "planted"
        return microprogram.MicroResult(self.name, self.version, self.status, answer, next=nxt)


class _EffectfulRun:
    """Declares write with a content cache policy: validate refuses the pair, so it must never be served
    from the cache. Its answer carries the worker's pid and tick, so a fresh run in its own process is
    told apart from a replay of the first answer — an in-process run counter cannot cross the boundary."""

    name, version, timeout_s = NAME, "1", 5.0
    declared = effects.Declared({"write"}, deterministic=True, cache_policy="content")

    def run(self, context: Mapping[str, Any]) -> microprogram.MicroResult:
        return microprogram.MicroResult(
            self.name, self.version, "ok", {"pid": os.getpid(), "tick": time.monotonic_ns()}
        )


def _fail(what: str) -> NoReturn:
    raise SystemExit(f"FAIL microcache: {what}")


def _runs(program: Any, *contexts: Mapping[Any, Any]) -> list[microprogram.MicroResult]:
    with mock.patch.dict(microprogram.REGISTRY, {NAME: program}):
        return [microprogram.run(NAME, c) for c in contexts]


def run_cases() -> None:
    microprogram.cache_clear()
    try:
        pure = _Counting()
        first, hit = _runs(pure, {"x": 1}, {"x": 1})
        if pure.runs != 1:
            _fail(f"the same context ran {pure.runs} times; a PURE program's second run was not served")
        # The ANSWER must match; the receipt must not: it is the one field that says this run was reused.
        same_answer = {**{k: v for k, v in first.to_dict().items() if k != "receipt"}, "elapsed_ms": 0} == {
            **{k: v for k, v in hit.to_dict().items() if k != "receipt"},
            "elapsed_ms": 0,
        }
        if not same_answer:
            _fail("a hit differs from the miss it reuses")
        if (first.receipt or {}).get("provenance") != "fresh" or (hit.receipt or {}).get("provenance") != "reused":
            _fail("a hit's receipt replays the run that computed it instead of saying reused")
        if not first.receipt or first.receipt["receipt_id"] == (hit.receipt or {}).get("receipt_id"):
            _fail("a reused receipt must carry its own digest, not the fresh record's")
        if hit.receipt is None:
            _fail("a hit carried no receipt of its own")
        if first.receipt["input_digest"] != hit.receipt["input_digest"]:
            _fail("the same context answered with a different input digest")
        hit.output["rows"].append(3)
        if _runs(pure, {"x": 1})[0].output["rows"] != [1, 2]:
            _fail("changing a hit's output changed the next hit")
        _runs(pure, {"x": 2})
        if pure.runs != 2:
            _fail("a different context was served from the cache")
        pure.version = "2"
        _runs(pure, {"x": 1})
        if pure.runs != 3:
            _fail("a new version was served the old version's answer")
        for left, right in (({"x": Decimal("1")}, {"x": "1"}), ({1: "a"}, {"1": "a"}), ({"x": (1,)}, {"x": [1]})):
            fresh = _Counting()
            a, b = _runs(fresh, left, right)
            if fresh.runs != 2 or a.output == b.output:
                _fail(f"{left!r} and {right!r} were merged into one cache entry")
        effectful = _EffectfulRun()
        first_answer, second_answer = _runs(effectful, {"x": 1}, {"x": 1})
        if first_answer.status != "ok" or first_answer.output == second_answer.output:
            _fail("a program declaring effects was served from the cache")
        for program in (_Counting(status="refused"), _Counting(sleep=0.3)):
            program.timeout_s = 0.05
            _runs(program, {"x": 1}, {"x": 1})
            if program.runs != 2:
                _fail(f"a {program.status!r}/timed-out result was served from the cache")
        other = _Counting()
        _runs(other, {"x": 2})
        if other.runs != 1:
            _fail("another program object with the same name and version was served the first one's answer")
    finally:
        microprogram.cache_clear()


if __name__ == "__main__":
    if __package__ is None:  # run as a script: re-enter under the canonical name, or the module-level
        # planted class pickles as __main__._EffectfulRun and the worker cannot resolve it
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        import microcache_test

        microcache_test.run_cases()
    else:
        run_cases()
    print("microcache: PASS")
