#!/usr/bin/env python3
"""What git says about a tree: the one runner, and the one parser for each listing.

Split from atlascore, which re-exports every name here, so a caller imports either. Every path list is split on NUL,
so a space, a quote or a rename is one path. Nothing here reads a declaration or knows the atlas root: the tree is
always the caller's to name.

proves: a git that cannot answer is refused or raised, never read as an empty list, which would pass every scope.
does_not_prove: that the index or the remote is current; upstream.py and branchstate.py ask that.
closed_by: agent_test.py, enforce_test.py and vanish_test.py, which plant renamed, spaced and unmerged paths
"""

from __future__ import annotations

import functools
import os
import subprocess
from pathlib import Path

# git subcommands that only read. `branch` and `config` read only when they name nothing to set (git_reads).
READ_GIT = frozenset(
    {
        "", "branch", "cat-file", "check-ignore", "config", "describe", "diff", "for-each-ref", "log", "ls-files",
        "ls-tree", "merge-base", "name-rev", "rev-list", "rev-parse", "show", "status", "symbolic-ref", "var",
    }
)  # fmt: skip
_READ_OPTIONS = {"branch": {"--show-current", "--list", "-a", "-r", "--contains", "--format"}, "config": {"--get"}}


def git_reads(argv: list[str]) -> str:
    """The subcommand of a git argv, past -C, -c and other global options, or "+<sub>" when it may write.

    No subcommand (`git --version`) reads. `branch` and `config` read only with options that read and no value to
    set: `config core.hooksPath` reads one key, `config core.hooksPath x` and `config --unset k` change it.
    """
    rest, takes_value = argv[1:], {"-C", "-c", "--git-dir", "--work-tree", "--namespace"}
    while rest and rest[0].startswith("-"):
        rest = rest[2:] if rest[0] in takes_value else rest[1:]
    sub, args = (rest[0], rest[1:]) if rest else ("", [])
    if sub in _READ_OPTIONS:
        options = {a for a in args if a.startswith("-")}
        plain = [a for a in args if not a.startswith("-")]
        limit = 1 if sub == "config" or options & {"--contains", "--format"} else 0
        return sub if options <= _READ_OPTIONS[sub] and len(plain) <= limit else f"+{sub}"
    return sub


def changed_paths(tree: Path, *, expand_untracked: bool = False) -> list[str]:
    """Every path the working tree changed, from `git status -z`: ONE parser for every caller (agentrun's
    scope gate and verify's fast loop each sliced `ln[3:]`, mangling a rename's origin and a quoted name).
    A git that cannot answer REFUSES — an empty list passes every scope. A rename yields its new path only."""
    done = subprocess.run(
        ["git", "status", "--porcelain=v1", "-z", *(["--untracked-files=all"] if expand_untracked else [])],
        cwd=tree,
        capture_output=True,  # noqa: S607
        text=True,
        check=False,
        timeout=60,
    )
    if done.returncode:
        raise SystemExit(f"git status failed in {tree}: {done.stderr.strip()}")
    fields, out = iter(done.stdout.split("\0")), set()
    for field in fields:
        if len(field) > 3:
            out.add(field[3:])
            if field[0] in "RC":
                next(fields, None)  # the origin arrives as its own field, with no status prefix
    return sorted(out)


def git_run(cwd: Path | None, *args: str, errors: str = "strict", timeout: float = 600) -> subprocess.CompletedProcess:
    """`git <args>` in `cwd` (None: the caller's), captured: ONE runner, one timeout, for every module.

    A non-zero exit is returned, not raised. A hung git still raises TimeoutExpired. `errors` is the decode policy:
    a reader of diffs or user content passes "replace", so a non-UTF-8 byte in a staged file is not a crash."""
    return subprocess.run(  # noqa: S603
        ["git", *args],
        cwd=cwd,
        capture_output=True,
        text=True,
        errors=errors,
        check=False,
        timeout=timeout,  # noqa: S607
    )


def diff_names(tree: Path, *revs: str) -> list[str]:
    """Every path `git diff revs` names, NUL-split: ONE parser for every caller (one split on whitespace, so a
    path with a space became two). A git that cannot answer RAISES ValueError with its own words — an empty
    list passes every scope, so each caller decides out loud whether to refuse or fall back."""
    done = git_run(tree, "diff", "--name-only", "-z", *revs)
    if done.returncode:
        raise ValueError(done.stderr.strip()[:300])
    return sorted(f for f in done.stdout.split("\0") if f)


def ls_files(
    tree: Path, *pathspec: str, flags: tuple[str, ...] = (), env: dict | None = None, timeout: float = 600
) -> list[str]:
    """Every path `tree` tracks, NUL-split: ONE reader for every caller. A git that cannot answer REFUSES —
    the inline copies this replaced split it differently, and two returned [] outside a repository."""
    done = subprocess.run(
        ["git", "ls-files", "-z", *flags, "--", *pathspec],
        cwd=tree,
        env=env,
        capture_output=True,  # noqa: S607
        text=True,
        errors="surrogateescape",
        check=False,
        timeout=timeout,
    )
    if done.returncode:
        raise SystemExit(f"git ls-files failed in {tree}: {done.stderr.strip()}")
    # ONE ROW PER PATH (3.54.0): mid-merge, an unmerged path is listed once per stage, and a README
    # regenerated then counted four phantom documents and linked one file three times.
    return list(dict.fromkeys(p for p in done.stdout.split("\0") if p))


def files_under(root: Path) -> list[Path]:
    """Every file that belongs to `root`: git's tracked and untracked-unignored set, else a walk that never
    enters a directory holding its own `.git`. NESTED WORKTREES (3.51.0): copies under
    `.claude/worktrees/` were read by `root.rglob` as this tree's source, and a planted-suite case failed
    on files no branch held. A worktree or clone inside the tree is another tree, never this one's files."""
    try:
        # GIT_DIR / GIT_WORK_TREE would answer for ANOTHER repository and skip the fallback: `root` alone decides
        own = {k: v for k, v in os.environ.items() if k not in ("GIT_DIR", "GIT_WORK_TREE")}
        rel = ls_files(root, flags=("--cached", "--others", "--exclude-standard"), env=own)
    except (SystemExit, FileNotFoundError):
        found = []
        for here, dirs, files in os.walk(root):
            dirs[:] = sorted(d for d in dirs if d != ".git" and not os.path.lexists(os.path.join(here, d, ".git")))
            found += [Path(here, f) for f in files]
        return sorted(found)
    nested = functools.lru_cache(maxsize=None)(lambda d: d != root and os.path.lexists(d / ".git"))
    return sorted(
        p
        for p in (root / r for r in rel)
        if p.is_file() and not any(map(nested, p.parents[: len(p.relative_to(root).parts) - 1]))
    )


def worktree() -> Path:
    """The git repository a command ACTS ON — not always the atlas it READS its policy from.

    ROOT answers "where are the rules"; this answers "whose tree is changing". Here they are one path.
    From another repository an agent routes through this atlas and lands in ITS OWN tree: every git
    command in a landing runs here, never at ROOT. Refuses outside a git repository rather than falling
    back to ROOT, because a fallback would retarget a push at the atlas — `none` is a real answer.
    """
    out = subprocess.run(
        ["git", "rev-parse", "--show-toplevel"],
        cwd=Path.cwd(),  # noqa: S607
        capture_output=True,
        text=True,
        check=False,
        timeout=600,
    ).stdout.strip()
    if not out:
        raise ValueError(
            f"REFUSED: {Path.cwd()} is not inside a git repository, so there is no tree to "
            "act on. Run this from the repository you mean to change; the atlas it reads its "
            "policy from is a separate question, answered by HEADRON_ROOT."
        )
    return Path(out).resolve()
