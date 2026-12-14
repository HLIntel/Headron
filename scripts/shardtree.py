#!/usr/bin/env python3
"""Throwaway worktrees for a mutating gate's shards, so they run at once without planting into each other.

WHY. MEASURED at 3.67.0: planted_suite's three shards one after another were 341.5 s of a 401 s Gate run.
A planted defect lands in the tree it runs in, so shards sharing one checkout must queue; each in its own
detached worktree of the tree AS IT STANDS (uncommitted and untracked edits included) need not. Every shard
runs inside the ONE machine slot verify took for the gate, and its PYTHONPATH is pinned to its own tree, so
the editable install (which points at the root checkout) never shadows a plant.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
from collections.abc import Callable, Sequence
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path


def _git_out(cwd: Path, *args: str, env: dict | None = None) -> str:
    return subprocess.run(
        ["git", *args], cwd=cwd, env=env, capture_output=True, text=True, check=True, timeout=600
    ).stdout.strip()


def _tree_snapshot(cwd: Path) -> str:
    """A commit of the tree AS IT STANDS: HEAD when clean, else HEAD plus every uncommitted and untracked edit.

    Built in a scratch index, so the owner's index, refs and the shared stash stack are never touched: a
    worktree of bare HEAD would pass a dirty tree on bytes the receipt never measured."""
    head = _git_out(cwd, "rev-parse", "HEAD")
    if not _git_out(cwd, "status", "--porcelain"):
        return head
    with tempfile.TemporaryDirectory(prefix="headron-snapshot-") as scratch:
        index, own = Path(scratch) / "index", cwd / _git_out(cwd, "rev-parse", "--git-path", "index")
        if own.is_file():
            shutil.copyfile(own, index)
        who = {
            f"GIT_{role}_{part}": value
            for role in ("AUTHOR", "COMMITTER")
            for part, value in (("NAME", "verify"), ("EMAIL", ""))
        }
        env = {**os.environ, "GIT_INDEX_FILE": str(index), **who}  # an ident of its own: a CI runner has none
        _git_out(cwd, "add", "-A", env=env)
        tree = _git_out(cwd, "write-tree", env=env)
        return _git_out(cwd, "commit-tree", tree, "-p", head, "-m", "verify shard snapshot", env=env)


def shard_trees(cwd: Path, count: int) -> list[Path]:
    """`count` detached worktrees of the tree as it stands: a mutating shard plants only into its own."""
    sha, trees = _tree_snapshot(cwd), []
    try:
        for _ in range(count):
            trees.append(Path(tempfile.mkdtemp(prefix="headron-shard-")))
            _git_out(cwd, "worktree", "add", "-q", "--force", "--detach", str(trees[-1]), sha)
            if (cwd / ".venv").is_dir():  # the tools the tree resolves, never a second install per shard
                (trees[-1] / ".venv").symlink_to(cwd / ".venv")
    except BaseException:
        drop_trees(cwd, trees)
        raise
    return trees


def drop_trees(cwd: Path, trees: Sequence[Path]) -> None:
    for tree in trees:
        git = ["git", "worktree", "remove", "--force", str(tree)]
        subprocess.run(git, cwd=cwd, capture_output=True, check=False, timeout=600)
        shutil.rmtree(tree, ignore_errors=True)
    subprocess.run(["git", "worktree", "prune"], cwd=cwd, capture_output=True, check=False, timeout=600)


def pinned(tree: Path, env: dict) -> dict:
    """The shard's own scripts first on PYTHONPATH: never the root checkout the editable install names."""
    return {"PYTHONPATH": os.pathsep.join(filter(None, [str(tree / "scripts"), env.get("PYTHONPATH", "")]))}


def fan_out(cwd: Path, values: Sequence[str], isolate: bool, run: Callable[[Path, str], dict]) -> list[dict]:
    """Every shard at once, each in its own tree when it plants; the trees go whatever the shards did."""
    trees = shard_trees(cwd, len(values)) if isolate else [cwd] * len(values)
    try:
        with ThreadPoolExecutor(max_workers=len(values)) as pool:
            return list(pool.map(run, trees, values))
    finally:
        if isolate:
            drop_trees(cwd, trees)
