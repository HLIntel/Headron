"""A rebase that moves generated counts is regenerated and committed before the push, not refused."""

from __future__ import annotations

import functools
import json
import subprocess
import tempfile
import types
from collections.abc import Sequence
from pathlib import Path
from types import ModuleType
from typing import Any

import branchstate
import landregen
import mergegen


def real_pushes(calls: Sequence[Sequence[str]]) -> list:
    """The pushes that send something: a landing's dry run asks the remote first and publishes nothing."""
    return [c for c in calls if list(c[:2]) == ["git", "push"] and "--dry-run" not in c]


def _git(*args: str, cwd: Path) -> str:
    """Run git in a planted repository under a fixed identity; a conflict's exit code is the caller's case."""
    name = ["-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "commit.gpgsign=false"]
    return subprocess.run(["git", *name, *args], cwd=cwd, capture_output=True, text=True, timeout=60).stdout.strip()


def _updated(published: bool, hook: str = "", conflict: bool = False, holds_base: bool = False) -> tuple:
    """Run update_onto in a real repository whose base moved; (result, base held, merge left open)."""
    with tempfile.TemporaryDirectory() as scratch:
        tree = Path(scratch)

        def git(*args: str) -> str:
            return _git(*args, cwd=tree)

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
        "policy_refused": lambda *a: calls.append(["policy", "refused"]),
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
    sent = [c for c in calls if "--dry-run" not in c]
    order = [" ".join(c[:2]) if c[0] == "git" else " ".join(c[-2:]) for c in sent]
    want = ["git rebase", "index --write", "git commit", "policy refused", "git push"]
    if [step for step in order if step in want] != want or code == 65:
        raise SystemExit(f"FAIL a rebase's generated drift must be regenerated and committed before the push: {order}")
    print("  ok    generated blocks a rebase moved are regenerated and committed before the push")
    return [
        "generated blocks a rebase moved are regenerated and committed before the push",
        "a README count drifted by the rebase refused the land until a person ran index --write",
    ]


def check_push_refused() -> None:
    """The remote's own words come back without the credential a URL carries; silence is not consent."""

    def answer(code: int, said: str = "", slow: bool = False):
        def fake(argv: Sequence[str], **kwargs: Any):
            if "--dry-run" not in argv:
                raise SystemExit(f"FAIL the push preflight would have published: {argv}")
            if slow:
                raise subprocess.TimeoutExpired(argv, kwargs["timeout"])
            return subprocess.CompletedProcess(argv, code, "", said)

        return landregen.push_refused("abc", "lane", Path("."), fake)

    said = answer(128, "fatal: Authentication failed for 'https://PLANTED:x@example.invalid/r.git/'")
    if not said or "PLANTED" in said or "Authentication failed" not in said:
        raise SystemExit(f"FAIL a refused push lost its cause or printed the URL's credential: {said}")
    if answer(0) is not None or not answer(1) or not answer(0, slow=True):
        raise SystemExit("FAIL the push preflight misread a yes, a silent no or no answer")


def check_policy_refused() -> None:
    """A lane that edits a policy row is refused before any replay; one that appends a gate is not."""
    row = "    - {id: typecheck, argv: [python, a.py]}\n"
    base = "verification_policy:\n  done_set:\n" + row
    heads = {
        "unchanged": (base, None),
        "a gate appended": (base + row.replace("typecheck", "added"), None),
        "a row edited": (base.replace("a.py", "b.py"), "may only append"),
        "an exemption added": (base + "  ci_only: {extra.py: reason}\n", "may only append"),
        "no policy at all": ("routes: []\n", "unreadable"),
    }
    for name, (text, want) in heads.items():
        with tempfile.TemporaryDirectory() as folder:
            tree = Path(folder).resolve()

            git = functools.partial(_git, cwd=tree)

            git("init", "-q", "-b", "main")
            (tree / "atlas.yaml").write_text(base, encoding="utf-8")
            git("add", "-A")
            git("commit", "-q", "--no-verify", "-m", "base")
            git("update-ref", "refs/remotes/origin/main", "main")
            (tree / "atlas.yaml").write_text(text, encoding="utf-8")
            got = landregen.policy_refused("main", tree, git)
        if (got is None) != (want is None) or (want and want not in str(got)):
            raise SystemExit(f"FAIL a land judging the policy pin, {name}: {got}")


def landing_reason_cases(cases: list) -> None:
    """Every 65 in a landing names its declared cause on field_landed, and never the gate's output.

    MEASURED 2026-11: 47 of 182 landings exited 65 with only the code recorded, so no fix could be ranked.
    """
    import agents
    import cilocal
    from agents_test import scratch_home

    def refused(codes: dict[tuple[str, ...], int], **stubs: object) -> tuple[int, dict[str, str]]:
        def fake(argv: Sequence[str], **_):
            code = next((c for k, c in codes.items() if tuple(argv[: len(k)]) == k), 0)
            return subprocess.CompletedProcess(argv, code, "", "")

        with tempfile.TemporaryDirectory() as tree:
            fakes = {
                "subprocess": types.SimpleNamespace(run=fake, TimeoutExpired=subprocess.TimeoutExpired),
                "_git": lambda *a: "1" if a[:2] == ("rev-list", "--count") else "abc" if a[0] == "rev-parse" else "",
                "_tree": lambda: Path(tree),
                "_pass_ledger": lambda: Path(tree) / "atlas-clean-pass",
                "_is_atlas": lambda: False,
                "policy_refused": lambda *a: None,
                "clean_checkout_errors": lambda *a: None,
                "_pull_request": lambda b: (None, True),
                "replay_local_ci": lambda *a: True,
                "post_local_ci": lambda *a, **k: True,
                **stubs,
            }
            real = {name: getattr(branchstate, name) for name in fakes}
            for name, value in fakes.items():
                setattr(branchstate, name, value)
            cilocal.refusal.clear(), cilocal.REPLAY.clear()
            try:
                return branchstate._land_once("lane"), dict(cilocal.refusal)
            finally:
                for name, value in real.items():
                    setattr(branchstate, name, value)

    red_gate = "`/opt/py/bin/python3 /opt/x/scripts/verify.py --fast` exited 1: token=PLANTED-OUTPUT"
    table = [
        ({("git", "show-ref"): 2}, {}, {"reason": "uninspectable"}),
        ({("git", "show-ref"): 0, ("git", "merge-base"): 1}, {}, {"reason": "diverged"}),
        ({("git", "show-ref"): 1, ("git", "rebase"): 1}, {}, {"reason": "rebase"}),
        ({("git", "merge"): 1}, {}, {"reason": "merge"}),
        ({("git", "push", "--dry-run"): 1}, {}, {"reason": "push"}),
        (
            {("git", "show-ref"): 1},
            {"clean_checkout_errors": lambda *a: red_gate},
            {"reason": "gate", "gate": "verify.py --fast"},
        ),
        (
            {("git", "show-ref"): 1},
            {"_is_atlas": lambda: True, "replay_local_ci": lambda *a: cilocal.REPLAY.update(exit="2") or False},
            {"reason": "replay", "exit": "2"},
        ),
        (
            {("git", "show-ref"): 1},
            {"_is_atlas": lambda: True, "post_local_ci": lambda *a, **k: False},
            {"reason": "post_ci"},
        ),
    ]
    for codes, stubs, want in table:
        got = refused(codes, **stubs)
        if got != (65, want):
            raise SystemExit(f"FAIL a landing refused by {codes} {sorted(stubs)} recorded {got}, want (65, {want})")
    timed_out = lambda *a: cilocal.REPLAY.update(not_run="TimeoutExpired") or False  # noqa: E731
    if refused({("git", "show-ref"): 1}, _is_atlas=lambda: True, replay_local_ci=timed_out) != (75, {}):
        raise SystemExit("FAIL a replay that never finished was refused as a failing commit (65), not NOT RUN")
    if {want["reason"] for *_, want in table} != set(cilocal.LAND_REFUSALS):
        raise SystemExit(f"FAIL a declared refusal reason has no landing path proving it: {cilocal.LAND_REFUSALS}")
    try:
        cilocal.refuse("flaky")
        raise SystemExit("FAIL an undeclared refusal reason was recorded")
    except ValueError:
        pass

    # Through land() onto a ledger: the cause reaches the event, and an attempt that names none never
    # inherits the previous attempt's cause.
    cilocal.refuse("replay", red_gate)
    assert cilocal.refusal == {"reason": "replay"}
    saved = branchstate._land_once
    with scratch_home():
        try:
            for stub in (lambda b: cilocal.refuse("replay", "2"), lambda b: 65, lambda b: 0):
                branchstate._land_once = stub
                branchstate.land("lane")
        finally:
            branchstate._land_once = saved
        text = agents.field_stream().read_text(encoding="utf-8")
    bodies = [e["body"] for e in map(json.loads, text.splitlines()) if e.get("event") == "field_landed"]
    recorded = [(b.get("result_code"), b.get("reason"), b.get("exit")) for b in bodies]
    if recorded != [(65, "replay", "2"), (65, "unattributed", None), (0, None, None)]:
        raise SystemExit(f"FAIL field_landed recorded {recorded}, want the cause on each 65 and none on a 0")
    cases.append(
        (
            f"each of {len(table)} landing refusals records its declared cause, never the gate's output",
            "47 of 182 landings exited 65 and no fix could be ranked: the ledger held the code alone",
        )
    )
    print(f"  ok    {len(table)} landing refusals each record their declared cause on field_landed")


def run(module: ModuleType | None) -> None:
    check_update_onto()
    check_push_refused()
    check_policy_refused()
    case = regen_before_push_case()
    if module is not None:
        module.CASES.append(tuple(case))


if __name__ == "__main__":
    run(None)
