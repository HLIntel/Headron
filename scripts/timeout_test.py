#!/usr/bin/env python3
"""Planted case: a gate killed at verify's timeout has no verdict, so it is NOT RUN, never a FAIL or a lesson."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import ModuleType

import edges
import shardtree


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
    whole = verify.run_sharded({"id": "t", "argv": nap, "timeout_ms": 2000, "shards": {"S": ["a", "b"]}})
    if whole["verdict"] != "PASS" or whole["calls"] != 2:
        raise SystemExit(f"FAIL two 0.7 s shards under a 2 s budget did not each pass: {whole!r}")
    # SHARDS RUN AT ONCE (3.67.0: three in a row were 341.5 s of a 401 s Gate). A barrier, not a stopwatch:
    # each shard waits for all three to arrive, so one-after-another times out and FAILs on any machine.
    with tempfile.TemporaryDirectory() as barrier:
        meet = (
            f"import os, pathlib, sys, time; d = pathlib.Path({barrier!r}); (d / os.environ['S']).touch(); "
            "end = time.monotonic() + 10\nwhile len(list(d.iterdir())) < 3 and time.monotonic() < end: time.sleep(0.05)\n"
            "sys.exit(len(list(d.iterdir())) < 3)"
        )
        met = verify.run_sharded({"id": "t", "argv": ["python", "-c", meet], "shards": {"S": ["a", "b", "c"]}})
    if met["verdict"] != "PASS":
        raise SystemExit(f"FAIL the shards of one gate ran one after another, not at once: {met!r}")
    pick = ["python", "-c", "import os, sys; sys.exit(os.environ['S'] in 'bc')"]
    failed = verify.run_sharded({"id": "t", "argv": pick, "shards": {"S": ["a", "b", "c"]}})
    if failed["verdict"] != "FAIL" or not failed["why"].startswith("S=b:") or "S=c:" not in failed["why"]:
        raise SystemExit(f"FAIL every failing shard was not run and named: {failed!r}")
    _isolated_shards(verify)
    _ledgers_home()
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
            "a sharded gate runs every shard at once, each under its own budget and a mutating one in its own tree",
            "one 878.6 s process under a 900 s budget, then three shards in a row: 341.5 s of a 401 s Gate",
        )
    )
    print("  ok    shards ran at once under the gate's budget, mutating ones apart; every failing shard named")


def run(module: ModuleType) -> None:
    timeout_case(module)
    shard_case(module)


def _isolated_shards(verify: ModuleType) -> None:
    """A mutating gate's shards run at once, so each plants only into its own worktree of the tree AS IT STANDS."""
    seen = Path(tempfile.mkdtemp(prefix="shard-seen-"))
    probe = verify.ROOT / f".shard-probe-{os.getpid()}"  # untracked: the snapshot must carry it
    plant = (  # sys.path[1] is PYTHONPATH's first entry under -c: the shard's own scripts, never the root's
        "import os, pathlib, sys; here = pathlib.Path.cwd().resolve(); (here / ('planted-' + os.environ['S'])).touch(); "
        f"(pathlib.Path({str(seen)!r}) / os.environ['S']).write_text(str(here)); "
        f"sys.exit(here == pathlib.Path({str(verify.ROOT)!r}).resolve() "
        f"or pathlib.Path(sys.path[1]).resolve() != here / 'scripts' or not (here / {probe.name!r}).is_file())"
    )
    probe.write_text("x", encoding="utf-8")
    try:
        gate = {"id": "t", "argv": ["python", "-c", plant], "mutates": True, "shards": {"S": ["a", "b"]}}
        apart = verify.run_sharded(gate)
    finally:
        probe.unlink(missing_ok=True)
    left = sorted(p.name for p in verify.ROOT.glob("planted-*"))
    ran = sorted(f.read_text(encoding="utf-8") for f in seen.iterdir())
    shutil.rmtree(seen, ignore_errors=True)
    listed = _worktrees(verify.ROOT)  # only the trees these shards ran in: other runs add and drop their own
    stayed = [tree for tree in ran if Path(tree).exists() or tree in listed]
    if apart["verdict"] != "PASS" or left or len(set(ran)) != 2 or stayed:
        raise SystemExit(
            f"FAIL mutating shards shared the tree, missed its edits or left worktrees: {apart!r} {left} {ran} {stayed}"
        )


def _ledgers_home() -> None:
    """Shards at once must not lose rows: edges written in a shard's worktree come home, and writers race safely."""
    repo = Path(tempfile.mkdtemp(prefix="shard-home-"))
    try:
        ident = ["-c", "user.name=t", "-c", "user.email=", "-c", "commit.gpgsign=false"]
        for args in (["init", "-q"], ["commit", "-q", "--allow-empty", "-m", "x"]):
            subprocess.run(["git", *ident, *args], cwd=repo, capture_output=True, check=True, timeout=600)
        trees = shardtree.shard_trees(repo, 2)
        try:
            for n, tree in enumerate(trees):
                edges.absorb(edges.ledger_path(tree), {f"case-{n}": ["e"]})
        finally:
            shardtree.drop_trees(repo, trees)
        home = edges.ledger_path(repo)
        with ThreadPoolExecutor(max_workers=8) as pool:  # read-only shards share one clone's ledger
            list(pool.map(lambda k: edges.absorb(home, {f"race-{k}": ["e"]}), range(200)))
        rows = json.loads(home.read_text(encoding="utf-8"))
    finally:
        shutil.rmtree(repo, ignore_errors=True)
    lost = sorted({"case-0", "case-1", *(f"race-{k}" for k in range(200))} - set(rows))
    if lost:
        raise SystemExit(f"FAIL shards at once lost {len(lost)} edge row(s): {lost[:5]}")


def _worktrees(root: object) -> str:
    """Every worktree path git lists, resolved, as one text to search."""
    git = ["git", "worktree", "list", "--porcelain"]
    out = subprocess.run(git, cwd=root, capture_output=True, text=True, check=True, timeout=600).stdout
    return "\n".join(str(Path(line[9:]).resolve()) for line in out.splitlines() if line.startswith("worktree "))
