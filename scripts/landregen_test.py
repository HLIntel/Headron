"""A rebase that moves generated counts is regenerated and committed before the push, not refused."""

from __future__ import annotations

import contextlib
import functools
import io
import json
import os
import runpy
import subprocess
import sys
import tempfile
import types
from collections.abc import Callable, Sequence
from pathlib import Path
from types import ModuleType
from typing import Any

import branchstate
import landregen
import mergegen
from testgroups import scratch_git


def real_pushes(calls: Sequence[Sequence[str]]) -> list:
    """The pushes that send something: a landing's dry run asks the remote first and publishes nothing."""
    return [c for c in calls if list(c[:2]) == ["git", "push"] and "--dry-run" not in c]


def draft_push_cases(table: list, sha: str, zero: str) -> None:
    """The pre-push hook admits only a matching verified draft ref."""
    line = f"refs/heads/feat/x {sha} refs/heads/feat/x {zero}"
    table.extend(
        [
            (line, {"ATLAS_DRAFT_PUBLISH": "1", "ATLAS_DRAFT_HEAD": sha, "ATLAS_DRAFT_BRANCH": "feat/x"}, 0),
            (line, {"ATLAS_DRAFT_PUBLISH": "1", "ATLAS_DRAFT_HEAD": "b" * 40, "ATLAS_DRAFT_BRANCH": "feat/x"}, 1),
        ]
    )


def draft_prepush_forge_cases(root: Path, cases: list) -> None:
    """A plain push is admitted only as a fast-forward of an open pull request."""
    hook = root / ".githooks" / "pre-push"
    git = ["git", "-c", "user.name=t", "-c", "user.email=t@t"]
    with tempfile.TemporaryDirectory() as directory:
        bindir = Path(directory) / "bin"
        bindir.mkdir()
        gh = bindir / "gh"
        gh.write_text('#!/bin/sh\n[ "${GH_FAIL:-0}" = "1" ] && exit 1\necho "${GH_OPEN:-0}"\n')
        gh.chmod(0o755)
        repo = Path(directory) / "repo"
        repo.mkdir()
        subprocess.run(["git", "init", "-q", str(repo)], check=True, timeout=60)
        for message in ("base", "tip"):
            subprocess.run(
                [*git, "-C", str(repo), "commit", "-q", "--allow-empty", "-m", message], check=True, timeout=60
            )
        old, new = (
            subprocess.run(
                ["git", "-C", str(repo), "rev-parse", ref], capture_output=True, text=True, check=True, timeout=60
            ).stdout.strip()
            for ref in ("HEAD~1", "HEAD")
        )
        zero = "0" * 40
        ff = f"refs/heads/feat/x {new} refs/heads/feat/x {old}"
        non_ff = f"refs/heads/feat/x {old} refs/heads/feat/x {new}"
        table = [
            (ff, {"GH_OPEN": "1"}, 0),
            (ff, {"GH_OPEN": "0"}, 1),
            (ff, {"GH_FAIL": "1"}, 1),
            (non_ff, {"GH_OPEN": "1"}, 1),
            (f"refs/heads/feat/x {new} refs/heads/feat/x {zero}", {"GH_OPEN": "1"}, 1),
        ]
        for line, extra, expected in table:
            clean_env = {
                key: value
                for key, value in os.environ.items()
                if key
                not in (
                    "ATLAS_LANDING",
                    "ATLAS_DRAFT_PUBLISH",
                    "ATLAS_DRAFT_HEAD",
                    "ATLAS_DRAFT_BRANCH",
                    "GH_OPEN",
                    "GH_FAIL",
                )
            }
            env = clean_env | extra | {"PATH": f"{bindir}:{os.environ['PATH']}"}
            result = subprocess.run(
                ["sh", str(hook), "origin", "url"],
                input=line + "\n",
                env=env,
                cwd=repo,
                capture_output=True,
                text=True,
                check=False,
                timeout=600,
            )
            assert result.returncode == expected, (
                f"pre-push forge case {extra or 'no env'} on {line.split()[2]!r}: "
                f"exit {result.returncode}, wanted {expected}"
            )
    cases.append(
        (
            "pre-push: a plain push is admitted only as a fast-forward of an open pull request",
            "a branch moved with no pull request to show it, or force-moved — invisible or unsafe",
        )
    )
    print("  ok    pre-push: fast-forward admitted only with an open pull request; force and forge outage refused")


def _draft_publish_fakes(calls: list[list[str]], head: str, gh_fn: Callable[..., subprocess.CompletedProcess]) -> dict:
    """Build fake branchstate hooks for draft publishing tests."""

    def command(argv: Sequence[str], **_kwargs: object):
        calls.append(list(argv))
        if argv[1:3] == ["show-ref", "--verify"]:
            return subprocess.CompletedProcess(argv, 1, "", "")
        return subprocess.CompletedProcess(argv, 0, "", "")

    def git(*args: str) -> str:
        if args[:2] == ("rev-list", "--count") and "--merges" not in args:
            return "1" if "origin/main.." in args[-1] else "0"
        if args[:3] == ("rev-parse", "--verify", "--quiet"):
            return "origin/main"
        if args[:2] == ("rev-parse", "HEAD"):
            return head
        if args[:1] == ("log",):
            return "Add contract efficiency\nAdd draft publish path"
        return ""

    return {
        "subprocess": types.SimpleNamespace(run=command, TimeoutExpired=subprocess.TimeoutExpired),
        "_own_checkout": lambda: None,
        "_git": git,
        "_tree": lambda: Path.cwd(),
        "_is_atlas": lambda: True,
        "tag_rescue": lambda *_: "rescue-tag",
        "update_onto": lambda *_: None,
        "clean_checkout_errors": lambda gates, got_head: "wrong fast gate" if not gates or got_head != head else None,
        "push_refused": lambda *_: None,
        "_gh": gh_fn,
        "pinguard": types.SimpleNamespace(verdict=lambda *_: None),
        "regenerate_derived": lambda *_: None,
        "policy_refused": lambda *_: None,
    }


def _run_draft_publish_with_fakes(fakes: dict) -> int:
    """Run draftpublish.publish_draft with patched branchstate hooks and restore them."""
    import draftpublish

    real = {name: getattr(branchstate, name) for name in fakes}
    for name, value in fakes.items():
        setattr(branchstate, name, value)
    try:
        return draftpublish.publish_draft("copilot/contract-efficiency-slice")
    finally:
        for name, value in real.items():
            setattr(branchstate, name, value)


def _check_draft_push_refusal() -> None:
    """A push the hook refuses names the hook's reason, which it prints on stdout, beside git's own on stderr."""

    def gh(*args: str):
        repo = '{"nameWithOwner":"HLIntel/Headron","defaultBranchRef":{"name":"main"}}'
        return subprocess.CompletedProcess(args, 0, repo if args[0] == "repo" else "[]", "")

    fakes = _draft_publish_fakes([], "a" * 40, gh)
    allowed = fakes["subprocess"].run

    def run(argv: Sequence[str], **kwargs: object):
        if argv[:2] == ["git", "push"]:
            return subprocess.CompletedProcess(argv, 1, "hook: audit refused", "git: failed to push")
        return allowed(argv, **kwargs)

    fakes["subprocess"].run = run
    said = io.StringIO()
    with contextlib.redirect_stdout(said):
        result = _run_draft_publish_with_fakes(fakes)
    if result != 1 or "hook: audit refused" not in said.getvalue() or "git: failed to push" not in said.getvalue():
        raise SystemExit(f"FAIL a refused draft push hid its reason: result={result}, said={said.getvalue()!r}")


def _check_draft_create_case() -> None:
    """Verify draft publish creates a new draft PR with explicit summary arguments."""
    calls: list[list[str]] = []
    bodies: list[str] = []

    def gh(*args: str):
        calls.append(["gh", *args])
        if args[:2] == ("repo", "view"):
            return subprocess.CompletedProcess(
                args, 0, '{"nameWithOwner":"HLIntel/Headron","defaultBranchRef":{"name":"main"}}\n', ""
            )
        if args[:2] == ("pr", "list"):
            return subprocess.CompletedProcess(args, 0, "[]\n", "")
        if args[:2] == ("pr", "create"):
            body_path = Path(args[args.index("--body-file") + 1])
            bodies.append(body_path.read_text(encoding="utf-8"))
            return subprocess.CompletedProcess(args, 0, "https://github.com/HLIntel/Headron/pull/1\n", "")
        return subprocess.CompletedProcess(args, 1, "", "unexpected GitHub operation")

    result = _run_draft_publish_with_fakes(_draft_publish_fakes(calls, "a" * 40, gh))
    pushes = [argv for argv in calls if argv[:2] == ["git", "push"]]
    queries = [argv for argv in calls if argv[:3] == ["gh", "pr", "list"]]
    lookups = [i for i, argv in enumerate(calls) if argv[:3] == ["gh", "pr", "list"]]
    creates = [argv for argv in calls if argv[:3] == ["gh", "pr", "create"]]
    merges = [argv for argv in calls if argv[:3] == ["gh", "pr", "merge"]]
    if (
        result
        or len(pushes) != 1
        or len(queries) != 2
        or len(creates) != 1
        or merges
        or not lookups[0] < calls.index(pushes[0]) < lookups[1]
    ):
        raise SystemExit(
            f"FAIL draft publishing result={result}, pushes={pushes}, queries={queries}, creates={creates}, merges={merges}"
        )
    expected = ("--draft", "--repo", "--base", "--head", "--title", "--body-file")
    if (
        any(flag not in creates[0] for flag in expected)
        or creates[0][creates[0].index("--repo") + 1] != "HLIntel/Headron"
        or creates[0][creates[0].index("--base") + 1] != "main"
        or creates[0][creates[0].index("--head") + 1] != "HLIntel:copilot/contract-efficiency-slice"
        or creates[0][creates[0].index("--title") + 1] != "Add draft publish path"
        or "--base" not in queries[0]
        or queries[0][queries[0].index("--head") + 1] != "copilot/contract-efficiency-slice"
        or queries[0][queries[0].index("--base") + 1] != "main"
        or bodies != ["## Summary\n\n- Add contract efficiency\n- Add draft publish path\n"]
    ):
        raise SystemExit(f"FAIL draft PR lacks explicit summary arguments: {creates}, bodies={bodies}")


def _check_draft_as_a_script() -> None:
    """Run as a script, no module is named `branchstate`: the publisher must be handed the running one."""
    import draftpublish

    got: list[Any] = []
    real, imported = draftpublish.publish_draft, sys.modules.pop("branchstate", None)
    draftpublish.publish_draft = lambda _branch, state=None: got.append(state) or 0
    argv, sys.argv = sys.argv, ["branchstate.py", "--publish-draft"]
    try:
        runpy.run_path(str(Path(branchstate.__file__)), run_name="__main__")
    except SystemExit as done:
        if done.code:
            raise SystemExit(f"FAIL --publish-draft run as a script exited {done.code}") from done
    finally:
        draftpublish.publish_draft, sys.argv = real, argv
        if imported is not None:
            sys.modules["branchstate"] = imported
    if len(got) != 1 or not hasattr(got[0], "landing"):
        raise SystemExit(f"FAIL --publish-draft run as a script was handed no branch state: {got}")


def _check_draft_reuse_case() -> None:
    """Verify draft publish reuses a matching open draft PR without creating or merging."""
    calls: list[list[str]] = []
    existing_pr = {
        "number": 99,
        "isDraft": True,
        "headRefName": "copilot/contract-efficiency-slice",
        "baseRefName": "main",
        "headRepository": {"nameWithOwner": "HLIntel/Headron"},
    }

    def gh_reuse(*args: str):
        calls.append(["gh", *args])
        if args[:2] == ("repo", "view"):
            return subprocess.CompletedProcess(
                args, 0, '{"nameWithOwner":"HLIntel/Headron","defaultBranchRef":{"name":"main"}}\n', ""
            )
        if args[:2] == ("pr", "list"):
            return subprocess.CompletedProcess(args, 0, json.dumps([existing_pr]), "")
        return subprocess.CompletedProcess(args, 1, "", "unexpected GitHub operation")

    reused = _run_draft_publish_with_fakes(_draft_publish_fakes(calls, "a" * 40, gh_reuse))
    reused_queries = [argv for argv in calls if argv[:3] == ["gh", "pr", "list"]]
    reused_creates = [argv for argv in calls if argv[:3] == ["gh", "pr", "create"]]
    if reused or len(reused_queries) != 2 or reused_creates or any(argv[:3] == ["gh", "pr", "merge"] for argv in calls):
        raise SystemExit(f"FAIL draft publishing did not reuse the matching open PR: {calls}")

    calls.clear()
    existing_pr["isDraft"] = False
    result = _run_draft_publish_with_fakes(_draft_publish_fakes(calls, "a" * 40, gh_reuse))
    if not result or any(cmd[:2] == ["git", "push"] or cmd[:3] == ["gh", "pr", "ready"] for cmd in calls):
        raise SystemExit(f"FAIL draft publishing touched a ready PR: {calls}")


def draft_publish_cases(cases: list) -> None:
    """Draft publishing runs fast gates and never arms or invokes a merge."""
    _check_draft_create_case()
    _check_draft_push_refusal()
    _check_draft_as_a_script()
    _check_draft_reuse_case()
    cases.append(
        (
            "draft publish runs fast gates, binds the push to the verified head, creates or reuses the matching draft PR, and never merges",
            "a no-merge publish path that bypasses verification or silently arms auto-merge",
        )
    )
    print("  ok    draft publish creates or reuses a matching draft PR and never merges")


def _updated(published: bool, hook: str = "", conflict: bool = False, holds_base: bool = False) -> tuple:
    """Run update_onto in a real repository whose base moved; (result, base held, merge left open)."""
    with tempfile.TemporaryDirectory() as scratch:
        tree = Path(scratch)

        def git(*args: str) -> str:
            return scratch_git(tree, *args, check=False)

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
        "an unpublished branch rebases": (_updated(False), (None, True, False)),
        "a branch that merged main is not rebased": (
            _updated(False, conflict=True, holds_base=True),
            (None, True, False),
        ),
        "a merge held for regenerated files concludes": (_updated(True, hook=mergegen.HELD), (None, True, False)),
        "a merge a hook refused stays refused": (_updated(True, hook="a step refused"), ("merge", False, False)),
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
        "mergehold": types.SimpleNamespace(refusal=lambda *a: ""),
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
    """A branch that edits a policy row is refused before any replay; one that appends a gate is not."""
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

            git = functools.partial(scratch_git, tree, check=False)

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
                "mergehold": types.SimpleNamespace(refusal=lambda *a: ""),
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
            {"_is_atlas": lambda: True, "replay_local_ci": lambda *a: cilocal.REPLAY.update(exit="1") or False},
            {"reason": "replay", "exit": "1"},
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
    for undecided in ({"not_run": "TimeoutExpired"}, {"exit": "2"}):  # exit 2: a unit timed out or could not judge
        unfinished = lambda *a, u=undecided: cilocal.REPLAY.update(u) or False  # noqa: E731
        if refused({("git", "show-ref"): 1}, _is_atlas=lambda: True, replay_local_ci=unfinished) != (75, {}):
            raise SystemExit(f"FAIL a replay that never finished ({undecided}) was refused as a failing commit (65)")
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
