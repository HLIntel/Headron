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
import re
import shutil
import subprocess
import tempfile
import threading
import time
from collections.abc import Callable, Sequence
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from atlascore import ls_files

# GIT DOES NOT SERIALIZE THESE. MEASURED in a scratch repository: 1 of 450 concurrent adds died with "failed to
# read .git/worktrees/<name>/commondir". One lost add refuses a whole gate run over a healthy tree.
WORKTREES = threading.Lock()
OWNED = re.compile(r"headron-shard-(\d+)-")  # the process that made the tree, in its name


def _clean(env: dict) -> dict:
    return {
        k: v
        for k, v in env.items()
        if not k.startswith("GIT_")
        and k not in {"HEADRON_ROOT", "HEADRON_CLIENT_DIR", "VIRTUAL_ENV", "PYTHONPATH", "PWD"}
    }


def _git(cwd: Path, deadline: float, *args: str, feed: bytes | None = None) -> bytes:
    """One git command's stdout. Worktree commands take turns, and a refusal carries git's own words."""
    if args[0] == "worktree":
        with WORKTREES:
            return _run_git(cwd, deadline, *args, feed=feed)
    return _run_git(cwd, deadline, *args, feed=feed)


def _run_git(cwd: Path, deadline: float, *args: str, feed: bytes | None = None) -> bytes:
    left = deadline - time.monotonic()
    if left <= 0:
        raise TimeoutError("shard setup deadline")
    done = subprocess.run(
        ["git", *args],
        cwd=cwd,
        env=_clean(dict(os.environ)),
        input=feed,
        capture_output=True,
        check=False,
        timeout=min(600, left),
    )
    if done.returncode:
        raise OSError(f"git {' '.join(args[:2])} exited {done.returncode}: {os.fsdecode(done.stderr).strip()[-300:]}")
    return done.stdout


def _populate(cwd: Path, tree: Path, names: list[str], index: bytes, deadline: float) -> None:
    # No add, checkout filters or temporary commit. Copy the bytes the input digest reads.
    _git(cwd, deadline, "worktree", "add", "-q", "--no-checkout", "--detach", str(tree), "HEAD")
    # The index is the source's, not HEAD's: a check that reads tracked files never saw a new file that was
    # already added, so planted_suite failed on a healthy tree until the file was committed.
    _git(tree, deadline, "update-index", "-z", "--index-info", feed=index)
    for name in names:
        if time.monotonic() >= deadline:
            raise TimeoutError("shard copy deadline")
        source, target = cwd / name, tree / name
        if not name or not os.path.lexists(source):
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        if source.is_symlink():
            link = os.readlink(source)
            if os.path.isabs(link) or not source.resolve().is_relative_to(cwd.resolve()):
                raise ValueError("external shard symlink")
            target.symlink_to(link)
        else:
            shutil.copy2(source, target)


def _running(pid: int) -> bool:
    """Whether a process holds this id. A reused id reads as running: the tree is then kept, never taken."""
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except (OSError, OverflowError):
        return True
    return True


def sweep_dead(cwd: Path, deadline: float) -> list[Path]:
    """Remove this repository's shard trees whose owner is gone, and return them.

    WHY. A killed run never reaches its `finally`. MEASURED at 3.68.0: seven trees outlived their runs, two still
    holding a planted defect, and a salvage pass saved them as if they were someone's work. The owner is in the
    name, so only a tree whose process is gone is taken; one git does not list for `cwd` belongs to another
    repository. A sweep that cannot finish leaves the tree to the next run and never fails this one.
    """
    gone: list[Path] = []
    try:
        listed = os.fsdecode(_git(cwd, deadline, "worktree", "list", "--porcelain", "-z")).split("\0")
    except (OSError, subprocess.SubprocessError):
        return gone
    for tree in (Path(line.removeprefix("worktree ")) for line in listed if line.startswith("worktree ")):
        owner = OWNED.match(tree.name)
        if not owner or _running(int(owner[1])):
            continue
        try:
            # Twice forced: a run killed inside `worktree add` leaves its tree locked.
            _git(cwd, deadline, "worktree", "remove", "--force", "--force", str(tree))
        except (OSError, subprocess.SubprocessError):
            continue
        gone.append(tree)
    return gone


def shard_trees(cwd: Path, count: int, deadline: float | None = None) -> list[Path]:
    """Build detached trees with independent working files and no shared .venv link."""
    deadline = deadline if deadline is not None else time.monotonic() + 600

    def listed(*flags: str) -> list[str]:
        return ls_files(cwd, flags=flags, env=_clean(dict(os.environ)), timeout=max(0, deadline - time.monotonic()))

    names = listed("--cached", "--others", "--exclude-standard")
    index = b"".join(os.fsencode(row) + b"\0" for row in listed("--stage"))
    trees: list[Path] = []
    try:
        for _ in range(count):
            trees.append(Path(tempfile.mkdtemp(prefix=f"headron-shard-{os.getpid()}-")))
            _populate(cwd, trees[-1], names, index, deadline)
    except BaseException:
        drop_trees(cwd, trees, deadline)
        raise
    return trees


def drop_trees(cwd: Path, trees: Sequence[Path], deadline: float | None = None) -> None:
    errors = []
    cleanup_until = max(deadline or 0, time.monotonic() + 5)
    for tree in trees:
        try:
            if (tree / ".git").is_file():
                _git(cwd, cleanup_until, "worktree", "remove", "--force", str(tree))
            elif tree.exists():
                tree.rmdir()
            if tree.exists():
                errors.append(str(tree))
        except (OSError, subprocess.SubprocessError):
            errors.append(str(tree))
    if errors:
        raise OSError("shard cleanup incomplete: " + ", ".join(errors))


def pinned(tree: Path, env: dict) -> dict:
    return _clean(env) | {"HEADRON_ROOT": str(tree), "PYTHONPATH": str(tree / "scripts"), "PWD": str(tree)}


def fan_out(
    cwd: Path, values: Sequence[str], isolate: bool, run: Callable[[Path, str], dict], workers: int, deadline: float
) -> list[dict]:
    """Record one result per value even on setup, execution or cleanup failure."""

    def attempt(value: str) -> dict:
        trees: list[Path] = []
        row: dict = {"verdict": "NOT RUN"}
        try:
            if isolate:
                trees = shard_trees(cwd, 1, deadline)
            row = run(trees[0] if trees else cwd, value)
        except (Exception, SystemExit) as exc:  # noqa: BLE001
            row = {
                "verdict": "NOT RUN",
                "why": f"shard infrastructure: {type(exc).__name__}: {exc}",
                "reason_code": "shard_error",
            }
        finally:
            try:
                drop_trees(cwd, trees, deadline)
            except OSError as exc:
                row["why"] = f"{row.get('why', '')} {exc}".strip()
                if row["verdict"] != "FAIL":
                    row.update(verdict="NOT RUN", reason_code="shard_cleanup")
        return row | {"shard": value}

    if isolate:
        sweep_dead(cwd, min(deadline, time.monotonic() + 60))
    if workers == 1 or len(values) == 1:
        return [attempt(value) for value in values]
    with ThreadPoolExecutor(max_workers=min(workers, len(values))) as pool:
        return list(pool.map(attempt, values))


def aggregate(name: str, values: Sequence[str], rows: list[dict], began: float) -> dict:
    pairs = list(zip(values, rows, strict=True))
    said = [f"{name}={v} {r.get('seconds', 0)}s: {x}" for v, r in pairs for x in r.get("self_report") or []]
    bad = sorted((r["verdict"] != "FAIL", k) for k, (_, r) in enumerate(pairs) if r["verdict"] != "PASS")
    last = rows[bad[0][1]] if bad else rows[-1]
    why = "; ".join(f"{name}={values[k]}: {rows[k].get('why')}" for _, k in bad)[:240]
    total = {key: sum(r.get(key, 0) for r in rows) for key in ("calls", "output_bytes")}
    each = "shards: " + ", ".join(f"{name}={v} {r.get('seconds', 0)}s" for v, r in pairs)
    seconds = round(time.monotonic() - began, 1)
    return last | total | {"shard_rows": rows, "seconds": seconds, "self_report": [each, *said], "why": why}
