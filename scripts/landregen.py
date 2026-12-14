"""Regenerate the atlas's derived blocks after a land's rebase, and commit them.

WHY. A rebase moves the counts that generated blocks print (README port-example, .agent/facts.json):
the clean checkout then refused the land as "drifted", and a person ran `atlas.py index --write` and
landed again — twice in one session. The tree was clean before the rebase, so every path this leaves
dirty is derived output; the commit's own pre-commit hook still checks the result.
closed_by: landregen_test.py
"""

from __future__ import annotations

import subprocess
import sys
from collections.abc import Callable
from pathlib import Path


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
