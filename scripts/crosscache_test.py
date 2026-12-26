"""Planted tests for crosscache (scripts/crosscache.py).

proves: cross-session cache returns passing node results when contract, tree, toolchain and
  environment match; dag_invalidation_set invalidates all nodes when contract hash moves;
  dag_invalidation_set preserves passing nodes when tree is unchanged;
  dag_invalidation_set invalidates nodes when the tree moves;
  the cache resolves git metadata through a linked worktree's `.git` pointer and refuses a path
  without any git metadata instead of inventing one; concurrent writers serialize on the sidecar
  lock rather than lose each other's entries; a cache written under the previous schema is not
  read as valid, and a node minted under one toolchain or interpreter is not retrieved under another
does_not_prove: concurrency locks across separate machines
closed_by: crosscache_test.py
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import threading
from pathlib import Path
from unittest import mock

import crosscache
from testgroups import scratch_git as _git


def test_crosscache_node_key() -> None:
    key1 = crosscache.compute_node_key("hash-a", "gate-1", "tree-1")
    key2 = crosscache.compute_node_key("hash-a", "gate-1", "tree-1")
    key3 = crosscache.compute_node_key("hash-a", "gate-1", "tree-2")
    assert key1 == key2
    assert key1 != key3


def test_crosscache_put_and_get() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        repo = Path(tmp)
        (repo / ".git").mkdir()

        # Empty cache returns None
        assert crosscache.get_cached_node("contract-1", "syntax", "tree-1", repo=repo) is None

        # Failing row is never cached
        crosscache.put_cached_node("contract-1", "syntax", "tree-1", {"ran": True, "exit_code": 1}, repo=repo)
        assert crosscache.get_cached_node("contract-1", "syntax", "tree-1", repo=repo) is None

        # Passing row is cached and retrieved
        crosscache.put_cached_node(
            "contract-1",
            "syntax",
            "tree-1",
            {"ran": True, "exit_code": 0, "command": "python -m py_compile"},
            repo=repo,
        )
        got = crosscache.get_cached_node("contract-1", "syntax", "tree-1", repo=repo)
        assert got is not None
        assert got["exit_code"] == 0
        assert got["gate"] == "syntax"


def test_dag_invalidation() -> None:
    contract = {
        "task_id": "test-task",
        "route": "python",
        "change_class": "source_change",
        "objective": "Test task",
        "watch": ["scripts/test.py"],
    }
    # No previous state -> all invalidated
    inv_none = crosscache.dag_invalidation_set(contract, None, "tree-1")
    assert "formatter" in inv_none

    prev_state = {
        "contract": "different-hash",
        "tree": "tree-1",
        "nodes": {"formatter": {"state": "PASS", "exit_code": 0}},
    }
    # Contract hash moved -> all invalidated
    inv_diff_contract = crosscache.dag_invalidation_set(contract, prev_state, "tree-1")
    assert "formatter" in inv_diff_contract

    import agentpolicy

    c_hash = agentpolicy.contract_hash(contract)
    prev_state_match = {
        "contract": c_hash,
        "tree": "tree-1",
        "nodes": {"formatter": {"state": "PASS", "exit_code": 0}, "unit_tests": {"state": "FAIL", "exit_code": 1}},
    }
    # Same tree: passing node is kept, failing node is invalidated
    inv_same_tree = crosscache.dag_invalidation_set(contract, prev_state_match, "tree-1")
    assert "formatter" not in inv_same_tree
    assert "unit_tests" in inv_same_tree

    # Tree moved: all nodes invalidated
    inv_tree_moved = crosscache.dag_invalidation_set(contract, prev_state_match, "tree-2")
    assert "formatter" in inv_tree_moved


def test_cache_prune_and_stats() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        repo = Path(tmp)
        (repo / ".git").mkdir()

        # Seed with 10 entries
        for i in range(10):
            crosscache.put_cached_node(f"c-{i}", f"g-{i}", "tree", {"ran": True, "exit_code": 0}, repo=repo)

        stats = crosscache.cache_stats(repo=repo)
        assert stats["entries"] == 10
        assert stats["bytes"] > 0

        # Prune to 4 entries
        pruned = crosscache.prune_cache(max_entries=4, repo=repo)
        assert pruned == 6
        assert crosscache.cache_stats(repo=repo)["entries"] == 4


def test_cache_path_linked_worktree() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp)
        main = base / "main"
        main.mkdir()
        _git(main, "init")
        (main / "tracked.txt").write_text("seed\n")
        _git(main, "add", "tracked.txt")
        _git(
            main,
            "-c",
            "user.name=t",
            "-c",
            "user.email=t@example.com",
            "-c",
            "commit.gpgsign=false",
            "commit",
            "-m",
            "seed",
        )
        worktree = base / "wt"
        _git(main, "worktree", "add", str(worktree))
        assert (worktree / ".git").is_file()  # a linked worktree POINTS at its gitdir, it is not one

        path = crosscache.cache_path(worktree)
        assert path.parent == (main / ".git" / "worktrees" / "wt").resolve()
        crosscache.put_cached_node("c", "g", "t", {"ran": True, "exit_code": 0}, repo=worktree)
        assert crosscache.get_cached_node("c", "g", "t", repo=worktree) is not None
        assert path.is_file()

        # A path without git metadata is refused, never handed an invented cache location
        plain = base / "plain"
        plain.mkdir()
        refused = False
        try:
            crosscache.cache_path(plain)
        except FileNotFoundError:
            refused = True
        assert refused


def test_cache_lock_excludes_writer() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        repo = Path(tmp)
        (repo / ".git").mkdir()
        done = threading.Event()

        def writer() -> None:
            crosscache.put_cached_node("c", "g", "t", {"ran": True, "exit_code": 0}, repo=repo)
            done.set()

        with crosscache._locked(repo):  # noqa: SLF001
            thread = threading.Thread(target=writer)
            thread.start()
            assert not done.wait(0.3)  # serialized against the held lock, not interleaved into it
        thread.join(30)
        assert done.is_set()
        assert crosscache.get_cached_node("c", "g", "t", repo=repo) is not None


def test_cache_identity_provenance() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        repo = Path(tmp)
        (repo / ".git").mkdir()
        one = [sys.executable, "-c", "pass"]
        two = [sys.executable, "-c", "import sys"]
        key_one = crosscache.compute_node_key("h", "g", "t", command=one)
        assert key_one == crosscache.compute_node_key("h", "g", "t", command=one)
        assert key_one != crosscache.compute_node_key("h", "g", "t", command=two)
        assert key_one != crosscache.compute_node_key("h", "g", "t")
        assert crosscache.toolchain_identity(None) == "undeclared"

        crosscache.put_cached_node("h", "g", "t", {"ran": True, "exit_code": 0, "command": "x"}, repo=repo, command=one)
        entry = crosscache.get_cached_node("h", "g", "t", repo=repo, command=one)
        assert entry is not None
        assert entry["toolchain"] == crosscache.toolchain_identity(one)
        assert entry["environment"] == crosscache.environment_digest()
        # The identity is not a post-hoc check: the same gate under another toolchain is another node
        assert crosscache.get_cached_node("h", "g", "t", repo=repo, command=two) is None
        # ...and the same gate under another interpreter or platform is another node too
        minted_under = crosscache.environment_digest
        crosscache.environment_digest = lambda: "another-interpreter"
        try:
            assert crosscache.get_cached_node("h", "g", "t", repo=repo, command=one) is None
        finally:
            crosscache.environment_digest = minted_under
        # A gate may read any variable, so a changed one is another fact; the shell's own counters are not
        with mock.patch.dict(os.environ, {"HEADRON_PLANTED_MODE": "bad"}):
            assert crosscache.get_cached_node("h", "g", "t", repo=repo, command=one) is None
        with mock.patch.dict(os.environ, {"SHLVL": "97", "OLDPWD": "/elsewhere"}):
            assert crosscache.get_cached_node("h", "g", "t", repo=repo, command=one) is not None
        # A lockfile change is another dependency set: the PASS minted before it is not reused
        (repo / "uv.lock").write_text("locked-2\n")
        assert crosscache.get_cached_node("h", "g", "t", repo=repo, command=one) is None
        # A shim chooses its program at run time: no key, nothing read, nothing written
        shim = repo / "shims" / "python9"
        shim.parent.mkdir()
        shim.write_text("#!/bin/sh\n")
        shim.chmod(0o755)
        before = crosscache.cache_path(repo).read_bytes()
        assert crosscache.compute_node_key("h", "g", "t", command=[str(shim)]) is None
        crosscache.put_cached_node("h", "g", "t", {"ran": True, "exit_code": 0}, repo=repo, command=[str(shim)])
        assert crosscache.cache_path(repo).read_bytes() == before
        assert crosscache.get_cached_node("h", "g", "t", repo=repo, command=[str(shim)]) is None

        # A cache minted under the previous schema is not read as valid
        stale = {"schema": 1, "entries": {key_one: {"gate": "g", "exit_code": 0, "ran": True}}}
        crosscache.cache_path(repo).write_text(json.dumps(stale))
        assert crosscache.get_cached_node("h", "g", "t", repo=repo, command=one) is None

        # Non-object JSON (arrays, null, primitives) is treated as an empty cache, never AttributeError
        for raw_bad in ("[]", "null", "123"):
            crosscache.cache_path(repo).write_text(raw_bad)
            assert crosscache.get_cached_node("h", "g", "t", repo=repo, command=one) is None


def test_cache_refuses_unproven_and_corrupt() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        repo = Path(tmp)
        (repo / ".git").mkdir()
        key = crosscache.compute_node_key("h", "g", "t", repo=repo)
        assert key is not None

        # A row that never ran, or that names another gate, is not a hit even under the right key
        for row in ({"gate": "g", "exit_code": 0, "ran": False}, {"gate": "other", "exit_code": 0, "ran": True}):
            doc = {"schema": crosscache.SCHEMA, "entries": {key: row}}
            crosscache.cache_path(repo).write_text(json.dumps(doc))
            assert crosscache.get_cached_node("h", "g", "t", repo=repo) is None, row

        # Bytes that are not UTF-8 are an empty cache, never UnicodeDecodeError
        crosscache.cache_path(repo).write_bytes(b'{"schema": \xff}')
        try:
            got_corrupt = crosscache.get_cached_node("h", "g", "t", repo=repo)
        except Exception as exc:
            raise AssertionError(f"corrupt cache raised {type(exc).__name__}: {exc}") from exc
        assert got_corrupt is None

        # A negative cap is refused and the cache is left whole
        crosscache.cache_path(repo).unlink()
        for i in range(3):
            crosscache.put_cached_node(f"c-{i}", "g", "t", {"ran": True, "exit_code": 0}, repo=repo)
        try:
            crosscache.prune_cache(max_entries=-1, repo=repo)
        except ValueError:
            pass
        else:
            raise AssertionError("prune_cache(-1) must refuse")
        assert crosscache.cache_stats(repo=repo)["entries"] == 3

        # No cache file is 0 bytes, not FileNotFoundError
        crosscache.cache_path(repo).unlink()
        try:
            empty_stats = crosscache.cache_stats(repo=repo)
        except Exception as exc:
            raise AssertionError(f"missing cache raised {type(exc).__name__}: {exc}") from exc
        assert empty_stats == {"entries": 0, "bytes": 0}


if __name__ == "__main__":
    test_crosscache_node_key()
    test_crosscache_put_and_get()
    test_dag_invalidation()
    test_cache_prune_and_stats()
    test_cache_path_linked_worktree()
    test_cache_lock_excludes_writer()
    test_cache_identity_provenance()
    test_cache_refuses_unproven_and_corrupt()
    print("crosscache_test: PASS")
