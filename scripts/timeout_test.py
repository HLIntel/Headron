#!/usr/bin/env python3
"""Planted case: a gate killed at verify's timeout has no verdict, so it is NOT RUN, never a FAIL or a lesson."""

from __future__ import annotations

import contextlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import ModuleType
from unittest.mock import patch

import edges
import shardtree
from testgroups import scratch_git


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
        met = verify.run_sharded(
            {"id": "t", "argv": ["python", "-c", meet], "shards": {"S": ["a", "b", "c"]}}, workers=3
        )
    if met["verdict"] != "PASS":
        raise SystemExit(f"FAIL the shards of one gate ran one after another, not at once: {met!r}")
    pick = ["python", "-c", "import os, sys; sys.exit(os.environ['S'] in 'bc')"]
    failed = verify.run_sharded({"id": "t", "argv": pick, "shards": {"S": ["a", "b", "c"]}})
    if failed["verdict"] != "FAIL" or not failed["why"].startswith("S=b:") or "S=c:" not in failed["why"]:
        raise SystemExit(f"FAIL every failing shard was not run and named: {failed!r}")
    _isolated_shards(verify)
    _ledgers_home()
    _added_file_is_tracked()
    _worktrees_take_turns()
    _dead_owner_swept()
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
    infrastructure_case()


def infrastructure_case() -> None:
    import verify

    gate = {
        "id": "test",
        "argv": ["python", "-c", "import os; print('SCOPE',os.environ['HEADRON_HOME'])"],
        "shards": {"S": ["a", "b"]},
    }
    rows = verify.run_sharded(gate, workers=1)["shard_rows"]
    if len({r["self_report"][0] for r in rows}) != 2:
        raise SystemExit("FAIL shards shared an evidence home")
    with patch.object(shardtree, "shard_trees", side_effect=OSError("setup")):
        result = verify.run_sharded(gate | {"mutates": True})
        if [r["verdict"] for r in result["shard_rows"]] != ["NOT RUN"] * 2:
            raise SystemExit("FAIL setup failure lost shard outcomes")

    def attempt(tree: Path, value: str) -> dict:
        if value == "a":
            raise RuntimeError(value)
        return {"verdict": "PASS"}

    with patch.object(shardtree, "ThreadPoolExecutor", side_effect=AssertionError("serial shard started a pool")):
        rows = shardtree.fan_out(Path.cwd(), ["a", "b"], False, attempt, 1, time.monotonic() + 10)
        assert shardtree.fan_out(Path.cwd(), ["b"], False, attempt, 4, time.monotonic() + 10)[0]["verdict"] == "PASS"
    if [r["verdict"] for r in rows] != ["NOT RUN", "PASS"]:
        raise SystemExit("FAIL shard exception interrupted aggregation")
    with patch.object(shardtree, "drop_trees", side_effect=OSError("orphan")):
        if verify.run_sharded(gate)["verdict"] != "NOT RUN":
            raise SystemExit("FAIL cleanup failure hidden")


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
        (repo / ".gitattributes").write_text("probe text eol=lf\n")
        (repo / "probe").write_bytes(b"line\r\n")
        (repo / ".venv").mkdir()
        before = _objects(repo)
        with patch.dict(os.environ, {"GIT_DIR": "invalid", "GIT_WORK_TREE": "invalid", "HEADRON_ROOT": "invalid"}):
            trees = shardtree.shard_trees(repo, 2)
        try:
            if any(not (o := shardtree.OWNED.match(tree.name)) or int(o[1]) != os.getpid() for tree in trees):
                raise SystemExit(f"FAIL a shard tree does not name the process that owns it: {trees}")
            for n, tree in enumerate(trees):
                if (
                    (tree / "probe").read_bytes() != b"line\r\n"
                    or (tree / ".venv").is_symlink()
                    or _objects(repo) != before
                ):
                    raise SystemExit("FAIL shard snapshot changed bytes, linked dependencies or created objects")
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


def _added_file_is_tracked() -> None:
    """A shard's index is the source's: an added file is tracked, a removed one is not, an untracked one stays so."""
    repo = Path(tempfile.mkdtemp(prefix="shard-index-"))

    def git(*args: str, cwd: Path = repo) -> str:
        return scratch_git(cwd, *args)

    try:
        git("init", "-q")
        for name in ("kept", "removed"):
            (repo / name).write_text(name, encoding="utf-8")
        git("add", ".")
        git("commit", "-q", "-m", "x")
        git("rm", "-q", "removed")
        for name in ("added", "intended", "loose"):
            (repo / name).write_text(name, encoding="utf-8")
        git("add", "added")
        git("add", "-N", "intended")
        trees = shardtree.shard_trees(repo, 1)
        try:
            tracked = git("ls-files", cwd=trees[0]).split()
            copied = (trees[0] / "loose").is_file()
        finally:
            shardtree.drop_trees(repo, trees)
    finally:
        shutil.rmtree(repo, ignore_errors=True)
    if tracked != ["added", "intended", "kept"] or not copied:
        raise SystemExit(f"FAIL a shard's index is not its source's: tracked {tracked}, untracked copied {copied}")


def _worktrees_take_turns() -> None:
    """A shard died at setup when git raced itself: worktree commands never overlap, and a refusal says why."""
    meet, met = threading.Barrier(2), []

    def held(argv: list[str], **_: object) -> subprocess.CompletedProcess:
        with contextlib.suppress(threading.BrokenBarrierError):
            meet.wait(0.5)  # passes only while a second command is inside too
            met.append(argv)
        return subprocess.CompletedProcess(argv, 0, b"", b"")

    until = time.monotonic() + 60
    with patch.object(shardtree.subprocess, "run", side_effect=held), ThreadPoolExecutor(max_workers=2) as pool:
        list(pool.map(lambda _: shardtree._git(Path.cwd(), until, "worktree", "add"), range(2)))
    if met:
        raise SystemExit("FAIL two worktree commands ran at once: git loses one of them now and then")
    try:
        shardtree._git(Path.cwd(), until, "worktree", "remove", "no-such-tree-here")
    except OSError as exc:
        if "no-such-tree-here" not in str(exc):
            raise SystemExit(f"FAIL a git refusal lost git's own words: {exc}") from exc
    else:
        raise SystemExit("FAIL a refused git command read as done")


def _dead_owner_swept() -> None:
    """A killed run's tree goes on the next run; a live run's, a person's and another repository's all stay."""
    base = Path(tempfile.mkdtemp(prefix="shard-sweep-")).resolve()
    gone = subprocess.Popen([sys.executable, "-c", ""])  # a real id that no process holds once it is reaped
    gone.wait(timeout=60)
    try:
        for name in ("repo", "other"):
            (base / name).mkdir()
            ident = ["-c", "user.name=t", "-c", "user.email=", "-c", "commit.gpgsign=false"]
            for args in (["init", "-q"], ["commit", "-q", "--allow-empty", "-m", "x"]):
                subprocess.run(["git", *ident, *args], cwd=base / name, capture_output=True, check=True, timeout=600)
        dead, locked = base / f"headron-shard-{gone.pid}-a", base / f"headron-shard-{gone.pid}-b"
        kept = [base / f"headron-shard-{os.getpid()}-a", base / "headron-shard-person", base / "lane"]
        foreign = base / f"headron-shard-{gone.pid}-c"
        for home, trees in (("repo", [dead, locked, *kept]), ("other", [foreign])):
            for tree in trees:
                add = ["git", "worktree", "add", "-q", "--detach", str(tree)]
                subprocess.run(add, cwd=base / home, check=True, timeout=600)
        subprocess.run(["git", "worktree", "lock", str(locked)], cwd=base / "repo", check=True, timeout=600)
        (dead / "planted").write_text("x", encoding="utf-8")  # a dirty tree needs the force
        ran = shardtree.fan_out(base / "repo", ["a"], True, lambda *_: {"verdict": "PASS"}, 1, time.monotonic() + 60)
        stayed = [tree.name for tree in (dead, locked) if tree.exists()]
        lost = [tree.name for tree in (*kept, foreign) if not tree.exists()]
        if stayed or lost or ran[0]["verdict"] != "PASS":
            raise SystemExit(f"FAIL the shard sweep left {stayed}, took {lost} or failed the run: {ran}")
        if shardtree.sweep_dead(base, time.monotonic() + 60):  # not a repository: nothing to sweep, no error
            raise SystemExit("FAIL a sweep outside a repository claimed a tree")
    finally:
        shutil.rmtree(base, ignore_errors=True)


def _worktrees(root: Path) -> str:
    """Every worktree path git lists, resolved, as one text to search."""
    git = ["git", "worktree", "list", "--porcelain"]
    out = subprocess.run(git, cwd=root, capture_output=True, text=True, check=True, timeout=600).stdout
    return "\n".join(str(Path(line[9:]).resolve()) for line in out.splitlines() if line.startswith("worktree "))


def _objects(repo: Path) -> bytes:
    return subprocess.run(["git", "count-objects", "-v"], cwd=repo, check=True, capture_output=True, timeout=10).stdout
