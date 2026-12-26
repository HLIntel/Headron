"""Bring a branch onto its base for a land, then regenerate the atlas's derived blocks and commit them.

WHY. A rebase moves the counts that generated blocks print (README headline, .agent/facts.json):
the clean checkout then refused the land as "drifted", and a person ran `atlas.py index --write` and
landed again — twice in one session. The tree was clean before the rebase, so every path this leaves
dirty is derived output; the commit's own pre-commit hook still checks the result.

MEASURED at 3.68.0: two lands refused with no conflict in them. A branch that had already merged main was
rebased anyway, which drops its merge commits and replays what they resolved; and a merge that mergegen
held only to add its regenerated files was aborted as a conflict.
closed_by: landregen_test.py
"""

from __future__ import annotations

import re
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path

import mergegen
from atlascore import text_of
from mind_verifier import appended_gates, policy_of


def update_onto(
    base: str, published: bool, tree: Path, run: Callable[..., subprocess.CompletedProcess], git: Callable[..., str]
) -> str | None:
    """None when the branch now holds origin/base; else the step that failed, "merge" or "rebase", aborted."""
    if git("rev-list", "--count", f"HEAD..origin/{base}") == "0":
        print(f"  ok  the branch already holds origin/{base}")
        return None
    step = ["git", "merge", "--no-edit", f"origin/{base}"] if published else ["git", "rebase", f"origin/{base}"]
    done = run(step, cwd=tree, capture_output=True, text=True, check=False, timeout=600)
    if published and done.returncode != 0 and mergegen.HELD in (done.stderr or ""):
        step = ["git", "commit", "--no-edit"]
        done = run(step, cwd=tree, capture_output=True, text=True, check=False, timeout=600)
    print(f"  {'ok ' if done.returncode == 0 else 'FAIL'} {' '.join(step)}")
    if done.returncode == 0:
        return None
    verb = "merge" if published else "rebase"
    run(["git", verb, "--abort"], cwd=tree, capture_output=True, check=False, timeout=600)
    print(f"land: the {verb} onto origin/{base} failed — aborted and REFUSING; reconcile by hand, then land")
    return verb


def push_refused(head: str, branch: str, tree: Path, run: Callable[..., subprocess.CompletedProcess]) -> str | None:
    """None when the remote would take this push; else git's own words, asked before any gate is paid for.

    WHY. MEASURED at 3.68.0: a stale `url.insteadOf` made every push fail authentication, and the land said so
    only after a seven-minute replay. A dry run meets the same URL, credential and ref update and sends nothing,
    so the pre-push hook, which judges what is sent, is left to the real push.
    """
    ask = ["git", "push", "--dry-run", "--no-verify", "origin", f"{head}:refs/heads/{branch}"]
    try:
        done = run(ask, cwd=tree, capture_output=True, text=True, check=False, timeout=120)
    except subprocess.TimeoutExpired:
        return "`git push --dry-run` gave no answer in 120s"
    if done.returncode == 0:
        return None
    said = re.sub(r"//[^/@\s]+@", "//", done.stderr or "").strip()  # a URL in git's message may carry a token
    return said[-300:] or f"`git push --dry-run` exited {done.returncode}"


def regenerate_derived(
    base: str, tree: Path, run: Callable[..., subprocess.CompletedProcess], git: Callable[..., str]
) -> str | None:
    """None when the derived blocks are current or were committed; else why the land must stop."""
    done = run(
        [sys.executable, str(tree / "scripts" / "atlas.py"), "index", "--write"],
        cwd=tree,
        capture_output=True,
        text=True,
        timeout=600,
    )
    if done.returncode != 0:
        return f"`atlas.py index --write` exited {done.returncode}: {(done.stderr or done.stdout).strip()[-300:]}"
    if not git("status", "--porcelain"):
        return None
    for step in (["git", "add", "-A"], ["git", "commit", "-q", "-m", f"Regenerate derived blocks onto origin/{base}"]):
        done = run(step, cwd=tree, capture_output=True, text=True, timeout=600)
        if done.returncode != 0:
            return (
                f"`{' '.join(step[:2])}` of regenerated blocks exited {done.returncode}: {done.stderr.strip()[-300:]}"
            )
    print(f"  ok  regenerated derived blocks onto origin/{base} and committed them")
    return None


def policy_refused(base: str, tree: Path, git: Callable[..., str]) -> str | None:
    """None when GitHub's policy_pinned row will pass; else why it will not.

    WHY. MEASURED at 3.69.0: a branch edited a row of `verification_policy`. The whole local replay passed, the push
    went out, and only then did GitHub refuse it: that row reads the base, which no local step did."""
    try:
        old = policy_of(git("show", f"origin/{base}:atlas.yaml"))
        new = policy_of(text_of(tree / "atlas.yaml"))
    except ValueError as error:
        return f"verification_policy unreadable at origin/{base} or in this branch: {error}"
    if old == new or appended_gates(old, new):
        return None
    return f"verification_policy edited: GitHub reads it from origin/{base}, and a branch may only append a gate"
