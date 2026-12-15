"""A rebase that moves generated counts is regenerated and committed before the push, not refused."""

from __future__ import annotations

import subprocess
import types
from collections.abc import Sequence
from types import ModuleType

import branchstate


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
    case = regen_before_push_case()
    if module is not None:
        module.CASES.append(tuple(case))


if __name__ == "__main__":
    run(None)
