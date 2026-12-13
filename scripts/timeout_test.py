#!/usr/bin/env python3
"""Planted case: a gate killed at verify's timeout has no verdict, so it is NOT RUN, never a FAIL or a lesson."""

from __future__ import annotations

from types import ModuleType


def timeout_case(module: ModuleType) -> None:
    """verify said FAIL where branchstate said NOT RUN for the same overrun, and learn() counted it as a cause."""
    import verify

    saved = verify.TIMEOUT
    verify.TIMEOUT = 1
    try:
        slow = verify.run_gate({"id": "t", "argv": ["python", "-c", "import time; time.sleep(5)"]})
    finally:
        verify.TIMEOUT = saved
    if slow["verdict"] != "NOT RUN" or "timed out" not in slow["why"]:
        raise SystemExit(f"FAIL verify read a gate past its timeout as {slow['verdict']}: {slow.get('why')!r}")
    if verify.verdict_code([slow]) != 2:
        raise SystemExit("FAIL a timed-out gate did not hold verify at exit 2 (incomplete is not done)")
    # THE RECORD'S OWN BUDGET: a gate declaring timeout_ms is held to it, not to the runner's default.
    declared = verify.run_gate({"id": "t", "argv": ["python", "-c", "import time; time.sleep(5)"], "timeout_ms": 1000})
    if declared["verdict"] != "NOT RUN" or (
        declared.get("seconds"),
        declared.get("reason_code"),
        declared.get("timeout_ms"),
    ) != (1, "timeout", 1000):
        raise SystemExit(f"FAIL a gate declaring timeout_ms: 1000 was not stopped at 1 s: {declared!r}")
    import declcheck

    for bad in (0, -1, "900", True, 1.5):
        if not declcheck.gate_timeout_errors({"id": "t", "timeout_ms": bad}):
            raise SystemExit(f"FAIL declcheck accepted timeout_ms {bad!r}, which verify would read as its default")
    if declcheck.gate_timeout_errors({"id": "t", "timeout_ms": 1000}) or declcheck.gate_timeout_errors({"id": "t"}):
        raise SystemExit("FAIL declcheck refused a valid or absent timeout_ms")
    module.CASES.append(
        (
            "a gate past verify's timeout is NOT RUN and holds the run at exit 2",
            "a load-induced overrun read as FAIL, blamed on the change and counted as a lesson",
        )
    )
    print("  ok    a timed-out gate is NOT RUN, never a FAIL; a declared timeout_ms is its budget")


def shard_case(module: ModuleType) -> None:
    """A sharded gate: each shard its own process under the gate's budget, one row, PASS only when every shard passed.

    MEASURED at 3.66.1: planted_suite ran 878.6 s of a 900 s budget as one process, a standing NOT RUN under load."""
    import declcheck
    import verify

    nap = ["python", "-c", "import time; time.sleep(0.7)"]
    whole = verify.run_sharded({"id": "t", "argv": nap, "timeout_ms": 1000, "shards": {"S": ["a", "b"]}})
    if whole["verdict"] != "PASS" or whole["seconds"] <= 1 or whole["calls"] != 2:
        raise SystemExit(f"FAIL two 0.7 s shards under a 1 s budget did not each get the whole budget: {whole!r}")
    pick = ["python", "-c", "import os, sys; sys.exit(os.environ['S'] == 'b')"]
    stopped = verify.run_sharded({"id": "t", "argv": pick, "shards": {"S": ["a", "b", "c"]}})
    if stopped["verdict"] != "FAIL" or not stopped["why"].startswith("S=b:") or "not run: c" not in stopped["why"]:
        raise SystemExit(f"FAIL the failing shard or the shards it stopped went unnamed: {stopped!r}")
    if verify.gate_key({"id": "t", "argv": pick}) == verify.gate_key({"id": "t", "argv": pick, "shards": {"S": ["a"]}}):
        raise SystemExit("FAIL a sharded gate shared its reuse key with the whole run")
    bad = ({"S": ["a"]}, {"S": ["a", "a"]}, {"s": ["a", "b"]}, {"S": ["a"], "T": ["b"]}, ["a", "b"], {"S": "ab"})
    for shards in bad:
        if not declcheck.gate_shard_errors({"id": "t", "shards": shards}):
            raise SystemExit(f"FAIL declcheck accepted shards {shards!r}")
    if not declcheck.gate_shard_errors({"id": "t", "env": ["S"], "shards": {"S": ["a", "b"]}}):
        raise SystemExit("FAIL declcheck accepted a shard variable also declared in env")
    if declcheck.gate_shard_errors({"id": "t", "shards": {"S": ["a", "b"]}}) or declcheck.gate_shard_errors(
        {"id": "t"}
    ):
        raise SystemExit("FAIL declcheck refused a valid or absent shards")
    module.CASES.append(
        (
            "a sharded gate runs each shard under its own budget and passes only when all pass",
            "one 878.6 s process under a 900 s budget: a standing NOT RUN, or a raised cap",
        )
    )
    print("  ok    each shard ran under the gate's budget; the first failing shard stopped and named the rest")


def run(module: ModuleType) -> None:
    timeout_case(module)
    shard_case(module)
