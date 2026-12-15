"""A rebase that moves generated counts is regenerated and committed before the push, not refused."""

from __future__ import annotations

import subprocess
import tempfile
import types
from collections.abc import Sequence
from pathlib import Path
from types import ModuleType

import branchstate
import landregen
import mergegen


def _updated(published: bool, hook: str = "", conflict: bool = False, holds_base: bool = False) -> tuple:
    """Run update_onto in a real repository whose base moved; (result, base held, merge left open)."""
    with tempfile.TemporaryDirectory() as scratch:
        tree = Path(scratch)

        def git(*args: str) -> str:
            name = ["-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "commit.gpgsign=false"]
            done = subprocess.run(["git", *name, *args], cwd=tree, capture_output=True, text=True, timeout=60)
            return done.stdout.strip()

        def commit(path: str, text: str) -> None:
            (tree / path).write_text(text, encoding="utf-8")
            git("add", "-A")
            git("commit", "-q", "-m", path)

        git("init", "-q", "-b", "main")
        hooks = tree / ".git" / "planted-hooks"
        hooks.mkdir()
        for key, value in (("user.name", "t"), ("user.email", "t@example.invalid"), ("core.hooksPath", str(hooks))):
            git("config", key, value)
        git("config", "commit.gpgsign", "false")
        commit("a", "base")
        git("checkout", "-q", "-b", "lane")
        commit("a" if conflict else "b", "lane")
        git("checkout", "-q", "main")
        commit("a" if conflict else "c", "main")
        git("update-ref", "refs/remotes/origin/main", "main")
        git("checkout", "-q", "lane")
        if holds_base:  # a resolved conflict: only the merge commit knows the answer, so a rebase cannot replay it
            git("merge", "--no-edit", "-s", "ours", "main")
        if hook:
            (hooks / "pre-merge-commit").write_text(f"#!/bin/sh\necho '{hook}' >&2\nexit 1\n", encoding="utf-8")
            (hooks / "pre-merge-commit").chmod(0o755)
        got = landregen.update_onto("main", published, tree, subprocess.run, git)
        return got, git("rev-list", "--count", "HEAD..main") == "0", (tree / ".git" / "MERGE_HEAD").exists()


def check_update_onto() -> None:
    table = {
        "an unpublished lane rebases": (_updated(False), (None, True, False)),
        "a lane that merged main is not rebased": (
            _updated(False, conflict=True, holds_base=True),
            (None, True, False),
        ),
        "a merge held for regenerated files concludes": (_updated(True, hook=mergegen.HELD), (None, True, False)),
        "a merge a hook refused stays refused": (_updated(True, hook="a rung refused"), ("merge", False, False)),
        "a conflicted merge is aborted": (_updated(True, conflict=True), ("merge", False, False)),
        "a conflicted rebase is aborted": (_updated(False, conflict=True), ("rebase", False, False)),
    }
    for name, (got, want) in table.items():
        if got != want:
            raise SystemExit(f"FAIL {name}: (failed step, holds main, merge left open) is {got}, want {want}")


def regen_before_push_case() -> list[str]:
    calls: list[list[str]] = []
    dirty = ["M README.md"]

    def fake(argv: Sequence[str], **_):
        calls.append(list(argv))
        if argv[:2] == ["git", "commit"]:
            dirty.clear()
        return subprocess.CompletedProcess(argv, 1 if argv[:2] == ["git", "show-ref"] else 0, "", "")

    def git(*a: str) -> str:
        if a[0] == "status":
            return dirty[0] if dirty and any(c[-2:] == ["index", "--write"] for c in calls) else ""
        return "1" if a[:2] == ("rev-list", "--count") else "abc" if a[0] == "rev-parse" else ""

    fakes = {
        "subprocess": types.SimpleNamespace(run=fake, TimeoutExpired=subprocess.TimeoutExpired),
        "_git": git,
        "_is_atlas": lambda: True,
        "clean_checkout_errors": lambda *a: None,
        "_pull_request": lambda b: (None, True),
        "replay_local_ci": lambda _tree, sha: True,
        "post_local_ci": lambda *a: True,
    }
    real = {name: getattr(branchstate, name) for name in fakes}
    for name, value in fakes.items():
        setattr(branchstate, name, value)
    try:
        code = branchstate._land_once("lane")
    finally:
        for name, value in real.items():
            setattr(branchstate, name, value)
    order = [" ".join(c[:2]) if c[0] == "git" else " ".join(c[-2:]) for c in calls]
    want = ["git rebase", "index --write", "git commit", "git push"]
    if [step for step in order if step in want] != want or code == 65:
        raise SystemExit(f"FAIL a rebase's generated drift must be regenerated and committed before the push: {order}")
    print("  ok    generated blocks a rebase moved are regenerated and committed before the push")
    return [
        "generated blocks a rebase moved are regenerated and committed before the push",
        "a README count drifted by the rebase refused the land until a person ran index --write",
    ]


def run(module: ModuleType | None) -> None:
    check_update_onto()
    case = regen_before_push_case()
    if module is not None:
        module.CASES.append(tuple(case))


if __name__ == "__main__":
    run(None)
