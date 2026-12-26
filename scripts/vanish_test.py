#!/usr/bin/env python3
"""Regression cases for a walk over paths another session owns: a branch removed mid-walk is reported, never raised."""

from __future__ import annotations

import contextlib
import io
import tempfile
from pathlib import Path
from types import ModuleType
from unittest.mock import patch

from testgroups import scratch_git


def vanished_lane_cases(module: ModuleType) -> None:
    """`worktree list` and the first `cwd=` call are two moments; a sibling may remove the branch between them (3.51.0)."""
    import staleness

    real_git = staleness._git
    with tempfile.TemporaryDirectory() as scratch:
        gone = Path(scratch) / "clean"  # never created: the branch a sibling removed after the listing

    def listing(*args: str, cwd: Path = staleness.ROOT) -> str:
        if args[:2] == ("worktree", "list"):
            return f"worktree {staleness.ROOT}\nbranch refs/heads/main\n\nworktree {gone}\nbranch refs/heads/lane\n\n"
        return real_git(*args, cwd=cwd)

    out = io.StringIO()
    staleness._git = listing
    try:
        with contextlib.redirect_stdout(out):
            code = staleness.worktrees()
    except (FileNotFoundError, NotADirectoryError) as error:
        raise SystemExit(f"FAIL vanished branch: a worktree removed mid-walk crashed the walk: {error!r}") from None
    finally:
        staleness._git = real_git
    line = next((row for row in out.getvalue().splitlines() if str(gone) in row), "")
    if code != 0 or "PRUNABLE" not in line or "2 worktree(s); 1 need attention" not in out.getvalue():
        raise SystemExit(f"FAIL vanished branch: want exit 0 and the branch PRUNABLE, got {code}: {out.getvalue()!r}")
    module.CASES.append(
        (
            "a worktree another session removes between `worktree list` and the walk reads PRUNABLE, exit 0",
            "the planted suite died in staleness.worktrees on FileNotFoundError when a sibling removed its temp branch",
        )
    )
    print("  ok    a branch removed mid-walk is reported PRUNABLE, never raised")


def dropped_reference_cases(module: ModuleType) -> None:
    """A path one file stops naming is not a path the tree lost: only the second goes stale (3.54.0)."""
    import staleness

    real_git, real_changed = staleness._git, staleness.changed_paths
    diff = "-see languages/python/README.md\n-see languages/nowhere/GONE.md\n+see the pack guide\n"
    staleness._git = lambda *args, **_: diff if args[:2] == ("diff", "-U0") and len(args) == 3 else ""
    staleness.changed_paths = list
    try:
        keys = staleness.vanished()
    finally:
        staleness._git, staleness.changed_paths = real_git, real_changed
    if keys != {"languages/nowhere/GONE.md"}:
        raise SystemExit(f"FAIL dropped reference: want only the missing path vanished, got {sorted(keys)}")
    module.CASES.append(
        (
            "a path dropped from one file but still in the tree is not vanished; a missing one is",
            "drift review flagged four files naming pack READMEs that llms.txt stopped listing but never removed",
        )
    )
    print("  ok    a dropped reference to a path still in the tree is not vanished")


def shared_temp_cases(module: ModuleType) -> None:
    """A fixed name in the shared temp dir is refused; a per-run one is not (3.53.0, sighted as a non-root user)."""
    import declcheck

    fixed = "probe = Path(tempfile.gettempdir()) " + '/ "headron-edit-contract.json"\n'
    per_run = 'handle, probe = tempfile.mkstemp(prefix="headron-edit-contract-")\n'
    with tempfile.TemporaryDirectory() as scratch:
        bad, good = Path(scratch, "bad.py"), Path(scratch, "good.py")
        bad.write_text(fixed)
        good.write_text(per_run)
        found, clean = declcheck.shared_temp_errors([bad]), declcheck.shared_temp_errors([good])
    if len(found) != 1 or "bad.py:1" not in found[0] or clean:
        raise SystemExit(f"FAIL shared temp: planted fixed name -> {found}, per-run name -> {clean}")
    module.CASES.append(
        (
            "a script joining a fixed name to the shared temp dir is refused; a per-run name passes",
            "the planted suite died on PermissionError where another user owned that name in /tmp",
        )
    )
    print("  ok    a fixed name in the shared temp dir is refused; a per-run one passes")


def unmerged_roster_cases(module: ModuleType) -> None:
    """Mid-merge, an unmerged path is ONE list row (3.54.0): git lists it once per stage, and a README
    regenerated then counted phantom documents and linked one file three times."""

    import atlascore

    with tempfile.TemporaryDirectory(prefix="headron-unmerged-") as scratch:
        repo = Path(scratch)
        scratch_git(repo, "init", "-q", "-b", "main")
        (repo / "doc.md").write_text("base\n")
        scratch_git(repo, "add", ".")
        scratch_git(repo, "commit", "-qm", "base")
        scratch_git(repo, "checkout", "-qb", "side")
        (repo / "doc.md").write_text("side\n")
        scratch_git(repo, "commit", "-qam", "side")
        scratch_git(repo, "checkout", "-q", "main")
        (repo / "doc.md").write_text("main\n")
        scratch_git(repo, "commit", "-qam", "main")
        scratch_git(repo, "merge", "-q", "side", check=False)
        staged = scratch_git(repo, "ls-files", "-s")
        rows = atlascore.ls_files(repo)
    if staged.count("doc.md") < 2 or rows != ["doc.md"]:
        raise SystemExit(f"FAIL unmerged list: stages {staged!r} -> rows {rows}")
    module.CASES.append(
        (
            "mid-merge, an unmerged path is one list row, never one per stage",
            "a README regenerated mid-conflict counted phantom documents and linked one file three times",
        )
    )
    print("  ok    an unmerged path is one list row mid-merge")


def executed_path_cases(module: ModuleType) -> None:
    """A workflow that changes into a moved directory is refused (3.58.0: release.yml kept `cd chat`)."""
    import declcheck

    moved = (
        "      - run: |\n          (cd chat && zip -q ../skill.zip -r headron)\n          python models/chatt/x.py\n"
    )
    kept = '      - run: |\n          (cd models/chat && ls)\n          python scripts/atlas.py check\n          cd "$RUNNER_TEMP"\n'
    found = declcheck.executed_path_errors({"wf.yml": moved})
    clean = declcheck.executed_path_errors({"wf.yml": kept})
    if (
        sorted(f.split("`")[1] for f in found) != ["chat", "models/chatt/x.py"]
        or clean
        or declcheck.executed_path_errors()
    ):
        raise SystemExit(f"FAIL executed paths: moved -> {found}, kept -> {clean}")
    module.CASES.append(
        (
            "a workflow, hook or plugin that executes a path no longer in the tree is refused",
            "release.yml ran `cd chat` after the skill moved; v3.57.0 was tagged and never released",
        )
    )
    print("  ok    a workflow executing a moved path is refused; present and runtime paths pass")


def undecodable_diff_case(module: ModuleType) -> None:
    """A diff carries the bytes of the files it compares, and a tracked file need not be UTF-8."""

    import edges
    import mdshape
    import staleness
    from atlascore import git_run

    with tempfile.TemporaryDirectory() as scratch:
        tree = Path(scratch)
        for args in (("init", "-q"), ("config", "user.name", "plant"), ("config", "user.email", "p@example.invalid")):
            git_run(tree, *args)
        (tree / "a.md").write_bytes(b"caf\xe9\n")
        git_run(tree, "add", "-A")
        git_run(tree, "-c", "commit.gpgsign=false", "commit", "-qm", "base")
        (tree / "a.md").write_bytes(b"caf\xe9 two\n")
        try:
            read = "caf" in staleness._git("diff", "-U0", cwd=tree, errors="replace")
            with patch.object(edges, "ROOT", tree):
                touched = edges._touched_lines("a.md")
            mdshape.preservation_errors(tree, {}, "HEAD")
            missing = mdshape.preservation_errors(tree, {}, "no-such-ref")
        except UnicodeDecodeError as error:
            raise SystemExit(f"FAIL undecodable diff: {error!r}") from None
    if not read or touched != {1} or not missing:
        raise SystemExit(f"FAIL undecodable diff: read {read}, lines {touched}, a missing base gave {missing}")
    module.CASES.append(
        (
            "a diff holding a byte that is not UTF-8 is read, and a base git cannot resolve is refused",
            "a UnicodeDecodeError in drift review, or a record check passing on a diff git never made",
        )
    )
    print("  ok    a diff that is not UTF-8 is read; an unresolvable base is refused")


def run(module: ModuleType) -> None:
    for cases in (
        undecodable_diff_case,
        vanished_lane_cases,
        dropped_reference_cases,
        shared_temp_cases,
        unmerged_roster_cases,
        executed_path_cases,
    ):
        cases(module)
