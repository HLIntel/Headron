#!/usr/bin/env python3
"""Planted cases for the GitHub App (3.56.0): signature, events, JWT, queue, check run, timeline — offline.

Every case runs against recorded webhook payloads (scripts/fixtures/github) and a FAKE transport that
records each API call; nothing here reaches the network. The three decisions a defect would turn silently
permissive — the webhook signature check, the verdict -> conclusion mapping and whose verifier judges a head —
are each planted wrong in the source and the case must see it, because a check that cannot fail is decoration.
"""

from __future__ import annotations

import hashlib
import hmac
import importlib
import json
import os
import subprocess
import tempfile
import threading
from pathlib import Path
from types import ModuleType
from typing import TYPE_CHECKING, Any, cast
from unittest import mock

import githubjob
import githubjob_test
from githubjob_test import _claimed, _job

if TYPE_CHECKING:
    pass
ROOT = CASES = cast(Any, None)
SECRET = "fixture-webhook-secret"
FIXTURES = "scripts/fixtures/github"
WANT_CASES = 29
TIMEOUT = 60


def receipt_signature_case(tmp_path: Path) -> None:
    import githubapp
    import githubreceipt
    import receipt
    import receiptsign

    (tmp_path / "receipt.json").write_text(json.dumps({"base_commit": "base"}), encoding="utf-8")
    with mock.patch.object(receipt, "verify_bytes", return_value=[]), mock.patch.dict(os.environ, {}, clear=True):
        assert githubreceipt.load_receipt(tmp_path, "head", "base") == (None, None)
        os.environ["HEADRON_REQUIRE_SIGNED_RECEIPT"] = "1"
        error = githubreceipt.load_receipt(tmp_path, "head", "base")[1]
        assert error and "cannot be bound to head" in error
        os.environ["HEADRON_TRUST_FILE"] = str(tmp_path / "trust")
        error = githubreceipt.load_receipt(tmp_path, "head", "base")[1]
        assert error and "requires both" in error
        os.environ["HEADRON_SIGNER"] = "agent"
        error = githubreceipt.load_receipt(tmp_path, "head", "base")[1]
        assert error and "signature is missing" in error
        (tmp_path / "receipt.json.sig").write_text("invalid", encoding="utf-8")
        assert githubreceipt.load_receipt(tmp_path, "head", "base")[0] is None
        with mock.patch.object(receiptsign, "verify_detached", return_value=[]) as verify:
            error = githubreceipt.load_receipt(tmp_path, "head", "base")[1]
            assert error and "cannot be bound to head" in error
            verify.assert_called_once()
    with (
        mock.patch.object(githubapp, "_git", return_value=subprocess.CompletedProcess([], 0, stdout="head")),
        mock.patch.object(githubapp, "_assemble", side_effect=lambda _base, _head, _sha, _files, result: result),
        mock.patch.object(githubapp, "run_verify", return_value={"marker": "verified"}) as run_verify,
        mock.patch.dict(os.environ, {}, clear=True),
    ):
        assert githubapp.build_report(None, "head", tree=tmp_path) == {"marker": "verified"}
        run_verify.assert_called_once_with(None, tmp_path, None, None)
        run_verify.reset_mock()
        (tmp_path / "receipt.json").unlink()
        for key in ("HEADRON_REQUIRE_SIGNED_RECEIPT", "HEADRON_TRUST_FILE", "HEADRON_SIGNER"):
            os.environ[key] = "1"
            result = githubapp.build_report(None, "head", tree=tmp_path)
            assert result["verify"]["verdict"] == "FAIL"
            del os.environ[key]
        run_verify.assert_not_called()


def action_surface_case(tmp_path: Path) -> None:
    import githubreceipt
    import mind_verifier

    rec = {
        "receipt_id": "a" * 64,
        "verdict": "FAIL",
        "counts": {"PASS": 1, "FAIL": 1, "NOT RUN": 1, "SKIP": 0},
        "files_touched": [{"path": "scripts/port.py"}],
        "checks": [
            {"id": "lint", "state": "PASS"},
            {"id": "typecheck", "state": "FAIL", "why": "scripts/doctor.py:42 bad type"},
            {"id": "secret_scan", "state": "NOT RUN", "why": "gitleaks missing"},
        ],
    }
    ann = githubreceipt.action_annotations(rec)
    assert ann == [
        "::error file=scripts/doctor.py,line=42::Headron typecheck: scripts/doctor.py:42 bad type",
        "::warning file=scripts/port.py::Headron secret_scan: gitleaks missing",
    ], ann
    summary = githubreceipt.action_summary(rec)
    assert "## Headron Verification" in summary and "`typecheck`" in summary
    summary_file = tmp_path / "summary.md"
    event_file = tmp_path / "event.json"
    event_file.write_text(json.dumps({"pull_request": {"number": 12}, "repository": {"full_name": "o/r"}}))
    posted: list[tuple[str, str, dict | None]] = []
    heading = githubreceipt.REPORT_HEADING
    # NOT OURS: a person's comment opening with the report, and a bot quoting it lower down.
    thread: list[dict] = [
        {"id": 1, "user": {"type": "User"}, "body": f"{heading}\nwhy did this fail?"},
        {"id": 2, "user": {"type": "Bot"}, "body": f"> {heading}\nquoted"},
        {"id": 3, "user": None, "body": heading},
    ]

    def fake_run(argv: list[str], **_kwargs: object) -> subprocess.CompletedProcess[str]:
        idx = argv.index("--receipt")
        Path(argv[idx + 1]).write_text(json.dumps(rec), encoding="utf-8")
        return subprocess.CompletedProcess(argv, 1)

    def fake_gh(_token: str, method: str, path: str, body: dict | None = None) -> object:
        posted.append((method, path, body))
        return thread if method == "GET" else {"id": 99}

    import argparse

    env = {"HEADRON_CMD": "verify", "HEADRON_ARGS": "", "GH_TOKEN": "tok"}
    ns = argparse.Namespace(
        summary=str(summary_file), event=str(event_file), repo="", comment_pr="true", required_gates="typecheck,codeql"
    )
    with (
        mock.patch.dict(os.environ, env, clear=False),
        mock.patch.object(mind_verifier.subprocess, "run", side_effect=fake_run),
        mock.patch.object(mind_verifier, "_gh_api", side_effect=fake_gh),
    ):
        assert mind_verifier._run_action(ns) == 1
        assert "## Headron Verification" in summary_file.read_text(encoding="utf-8")
        # A FAIL AND AN ABSENT CHECK ARE BOTH NAMED, and the command's exit code stays the verdict.
        assert "typecheck, codeql: no passing check" in summary_file.read_text(encoding="utf-8")
        assert posted[0][:2] == ("GET", "/repos/o/r/issues/12/comments?per_page=100")
        assert posted[1][:2] == ("POST", "/repos/o/r/issues/12/comments"), "another author's comment was taken as ours"
        thread.append({"id": 4, "user": {"type": "Bot"}, "body": f"{heading}\nlast run"})
        assert mind_verifier._run_action(ns) == 1
        assert posted[-1][:2] == ("PATCH", "/repos/o/r/issues/comments/4")
        ns.required_gates = ""
        summary_file.write_text("", encoding="utf-8")
        assert mind_verifier._run_action(ns) == 1
        assert "not proven" not in summary_file.read_text(encoding="utf-8")
    split = {"checks": [{"id": "lint:a.py", "state": "PASS"}, {"id": "lint:b.py", "state": "NOT RUN"}]}
    split["checks"].append({"id": "formatter:a.py", "state": "PASS"})
    assert mind_verifier.unproven_gates(["formatter", "lint", "form"], split) == ["lint", "form"]
    assert mind_verifier.unproven_gates(["formatter"], None) == ["formatter"]


def run(module: ModuleType) -> None:
    global ROOT, CASES
    ROOT, CASES = module.ROOT, module.CASES
    before = len(CASES)
    with tempfile.TemporaryDirectory(prefix="headron-app-test-") as scratch:
        work = Path(scratch)
        receipt_dir = work / "receipt-case"
        receipt_dir.mkdir()
        receipt_signature_case(receipt_dir)
        action_surface_case(receipt_dir)
        signature_cases(module)
        conclusion_cases(module)
        event_case()
        malformed_job_case(work)
        trusted_verifier_case(module, work)
        consumer_verifier_case(work)
        checkout_prepares_verifier_case(work)
        checkout_upstream_case(work)
        jwt_case(work)
        githubjob_test.run(module, work)
        replaced_case(work)
        stale_worker_case(work)
        busy_queue_case(work)
        batch_case()
        body_bound_case(work)
        finish_give_up_case(work)
        end_to_end_case(work)
    if len(CASES) - before != WANT_CASES:
        raise SystemExit(f"githubapp_test registered {len(CASES) - before} cases, want {WANT_CASES}")
    print("  ok    githubapp flow cases")


def _sign(body: bytes, secret: str = SECRET) -> str:
    return "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()


def _signature_defects() -> list[str]:
    """Each way a forged or unsigned delivery could pass; empty = the check refuses all of them."""
    import githubapp

    body = b'{"action":"opened"}'
    wrong = []
    if not githubapp.signed(SECRET, body, _sign(body)):
        wrong.append("a correctly signed body was refused")
    key = SECRET.encode()
    forged = {
        "wrong secret": _sign(body, "other-secret"),
        "tampered body": _sign(body + b" "),
        "no header": None,
        "sha1 prefix": "sha1=" + hmac.new(key, body, hashlib.sha1).hexdigest(),
        "bare hex": hmac.new(key, body, hashlib.sha256).hexdigest(),
    }
    wrong += [f"{name} accepted" for name, header in forged.items() if githubapp.signed(SECRET, body, header)]
    if githubapp.signed("", body, _sign(body, "")):
        wrong.append("an unset secret accepted a body signed with the empty key")
    return wrong


def signature_cases(module: ModuleType) -> None:
    import githubapp

    if defects := _signature_defects():
        raise SystemExit(f"FAIL webhook signature: {defects}")
    CASES.append(("webhook signature accepts only HMAC-SHA256 under the secret", "anyone on the network queues runs"))
    planted = 'return hmac.compare_digest(want, header[len("sha256=") :])'
    with module.mutated("scripts/githubapp.py", lambda s: s.replace(planted, "return True")):
        importlib.reload(githubapp)
        caught = _signature_defects()
    importlib.reload(githubapp)
    if not caught:
        raise SystemExit("FAIL a signature check that accepts everything passed the signature case")
    CASES.append(("MUTATION: a signature check that always accepts is caught", "a decorative signature case"))


def _conclusion_defects() -> list[str]:
    """The harvested mapping: green only for exit 0 that measured something; FAIL or a crash is red."""
    import githubapp

    want = [
        ((0, {"PASS": 3}), "success"),
        ((0, {"REUSED": 3}), "success"),
        ((0, {"PASS": 1, "FAIL": 1}), "failure"),
        ((0, {"PASS": 1, "NOT RUN": 1}), "neutral"),
        ((0, {"PASS": "1"}), "neutral"),
        ((0, {"PASS": True}), "neutral"),
        ((0, {"PASS": 1, "OTHER": 1}), "neutral"),
        ((0, {}), "neutral"),  # exit 0 that measured nothing is never green
        ((1, {"PASS": 2, "FAIL": 1}), "failure"),
        ((2, {"PASS": 2, "NOT RUN": 1}), "neutral"),
        ((2, {"FAIL": 1}), "failure"),
        ((None, {}), "neutral"),
        ((137, {"PASS": 5}), "failure"),  # killed mid-run
    ]
    wrong = [f"{args} -> {got}, want {c}" for args, c in want if (got := githubapp.conclusion(*args)) != c]
    for verdict, ok in (("PASS", True), ("FAIL", False), ("NOT RUN", False)):
        if githubapp.merge_allowed(verdict) is not ok:
            wrong.append(f"merge_allowed({verdict}) is not {ok}")
    if githubapp.VERDICT != {"success": "PASS", "failure": "FAIL", "neutral": "NOT RUN"}:
        wrong.append(f"conclusion -> verdict drifted: {githubapp.VERDICT}")
    return wrong


def conclusion_cases(module: ModuleType) -> None:
    import githubapp

    if defects := _conclusion_defects():
        raise SystemExit(f"FAIL conclusion mapping: {defects}")
    CASES.append(
        ("success needs exit 0 AND a PASS; FAIL or a crash is failure; else neutral", "a red verify posts green")
    )
    with module.mutated("scripts/githubapp.py", lambda s: s.replace('return "failure"', 'return "success"', 1)):
        importlib.reload(githubapp)
        caught = _conclusion_defects()
    importlib.reload(githubapp)
    if not caught:
        raise SystemExit("FAIL a FAIL -> success mapping passed the conclusion case")
    CASES.append(("MUTATION: FAIL mapped to success is caught", "a decorative conclusion case"))

    a = {"id": "first", "verdict": "PASS"}
    b = {"id": "second", "verdict": "REUSED"}
    for rows, tally, expected in (
        ([a, b], {"PASS": 1, "REUSED": 1}, "PASS"),
        ([a], {"PASS": 1, "REUSED": 1}, "NOT RUN"),
        ([a], {"PASS": 1}, "NOT RUN"),
        ([a, a], {"PASS": 2}, "NOT RUN"),
    ):
        report = githubapp._assemble(
            None,
            "HEAD",
            "a" * 40,
            [],
            {"exit": 0, "expected_gate_ids": ("first", "second"), "verify": {"rows": rows, "tally": tally}},
        )
        if report["verdict"] != expected or report["merge_allowed"] != (expected == "PASS"):
            raise SystemExit(f"FAIL incomplete report conclusion: {rows}, {report['verdict']} expected {expected}")
        if report["check_run"]["conclusion"] != report["conclusion"]:
            raise SystemExit("FAIL check run disagrees with its report")


def event_case() -> None:
    """Which deliveries ask for a verdict, and whose code the host will execute."""
    import githubapp

    repo = {"full_name": "example-org/r", "clone_url": "https://example.invalid/r.git"}
    pr = {"number": 3, "base": {"sha": "b" * 40}}
    suite = {"head_sha": "a" * 40, "pull_requests": [pr], "head_repository": {"owner": {"login": "example-org"}}}
    common = {"repository": repo, "installation": {"id": 9}}
    got = githubapp.job("check_suite", {**common, "action": "requested", "check_suite": suite}) or {}
    if (got.get("head_sha"), got.get("base_sha"), got.get("pr"), got.get("owner")) != (
        "a" * 40,
        "b" * 40,
        3,
        "example-org",
    ):
        raise SystemExit(f"FAIL check_suite job {got}")
    rerun = {
        **common,
        "action": "rerequested",
        "check_run": {
            "name": githubapp.CHECK_NAME,
            "head_sha": "c" * 40,
            "check_suite": {"head_repository": {"owner": {"login": "fork-owner"}}},
        },
    }
    rerun_job = githubapp.job("check_run", rerun) or {}
    if rerun_job.get("base_sha", "missing") is not None or rerun_job.get("owner") != "fork-owner":
        raise SystemExit(f"FAIL rerequested check run did not preserve its head owner: {rerun_job}")
    missing_head = {**rerun, "check_run": {"name": githubapp.CHECK_NAME, "head_sha": "d" * 40}}
    if (githubapp.job("check_run", missing_head) or {}).get("owner", "missing") != "":
        raise SystemExit("FAIL a rerequest with no head-repository identity inherited the trusted base owner")
    other = {**rerun, "check_run": {"name": "someone else", "head_sha": "c" * 40}}
    if githubapp.job("check_run", other) is not None or githubapp.job("push", common) is not None:
        raise SystemExit("FAIL another App's check run or an unasked event was queued")
    edited = {**common, "action": "edited", "pull_request": {**pr, "head": {"sha": "a" * 40, "repo": {}}}}
    moved = githubapp.job("pull_request", {**edited, "changes": {"base": {"ref": {"from": "old"}}}}) or {}
    if moved.get("base_sha") != "b" * 40 or githubapp.job("pull_request", {**edited, "changes": {"title": {}}}):
        raise SystemExit(f"FAIL only an edit that moves the base asks for a new verdict: {moved}")
    saved = os.environ.get("HEADRON_APP_RUN_OWNERS")
    try:
        os.environ["HEADRON_APP_RUN_OWNERS"] = "Example-Org, other"
        verdicts = (githubapp.allowed("example-org", "example-org/r"), githubapp.allowed("fork-owner", "example-org/r"))
        os.environ["HEADRON_APP_RUN_OWNERS"] = ""
        verdicts += (githubapp.allowed("example-org", "example-org/r"),)
    finally:
        os.environ.pop("HEADRON_APP_RUN_OWNERS", None) if saved is None else os.environ.__setitem__(
            "HEADRON_APP_RUN_OWNERS", saved
        )
    if verdicts != (True, False, False):
        raise SystemExit(f"FAIL allowlist (owner, fork, empty) = {verdicts}, want (True, False, False)")
    CASES.append(
        (
            "events: check_suite/check_run/pull_request queue a head; forks and unlisted owners never run",
            "a stranger's PR runs on the host",
        )
    )


JUDGE = """import json, os, sys
rows = [{"id": "fixture", "verdict": "PASS"}]
seen = {"judge": WHO, "cwd": os.getcwd(), "argv": sys.argv[1:], "env": dict(os.environ)}
print(json.dumps({"tally": {"PASS": 1}, "rows": rows, "seen": seen}))
"""


def _judged_repo(work: Path) -> tuple[Path, str]:
    """A repository whose head rewrites its own verifier and drops a gate; returns it and its honest commit."""
    tree = work / "judged"
    (tree / "scripts").mkdir(parents=True)
    _git(tree, "init", "--quiet", "-b", "main")
    _git(tree, "config", "user.email", "fixture@example.invalid")
    _git(tree, "config", "user.name", "fixture")
    for who, gates in (("trusted", "[{id: fixture}, {id: second}]"), ("head", "[{id: fixture}]")):
        policy = f"version: fixture\nverification_policy:\n  done_set: {gates}\n"
        (tree / "atlas.yaml").write_text(policy, encoding="utf-8")
        (tree / "scripts" / "verify.py").write_text(JUDGE.replace("WHO", repr(who)), encoding="utf-8")
        _git(tree, "add", ".")
        _git(tree, "commit", "--quiet", "-m", who)
    return tree, _git(tree, "rev-parse", "HEAD~1")


def _judge_defects(tree: Path, trusted: str) -> list[str]:
    """What is wrong with how the App grades a head that edited its own verifier and gate list."""
    import githubapp

    keys: dict[str, str] = dict.fromkeys(githubapp.KEYS, "fixture-secret")
    with mock.patch.dict(os.environ, {**keys, "HEADRON_BASE": "stale"}):
        result = githubapp.run_verify("b" * 40, tree, trusted)
        alone = githubapp.run_verify(None, tree)
        unknown = githubapp.run_verify(None, tree, "c" * 40)
        without = {}
        for name in (githubapp.VERIFIER, githubapp.POLICY):
            kept = (tree / name).read_text(encoding="utf-8")
            (tree / name).unlink()
            without[name] = githubapp.run_verify("b" * 40, tree, trusted)
            (tree / name).write_text(kept, encoding="utf-8")
    seen: dict[str, Any] = result["verify"].get("seen") or {"cwd": "", "env": {}}
    wrong = []
    if seen.get("judge") != "trusted" or Path(seen["cwd"]).resolve() != tree.resolve():
        wrong.append(f"the head was graded by {seen.get('judge')} in {seen.get('cwd')}")
    if result.get("expected_gate_ids") != ("fixture", "second", "unpushed_bound", "upstream_bound", "hooks_active"):
        wrong.append(f"the gate list came from the head: {result.get('expected_gate_ids')}")
    if seen.get("argv") != ["--json", "--fresh", "--base", "b" * 40] or seen["env"].get("HEADRON_BASE") != "b" * 40:
        wrong.append(f"verify did not get the requested base and a fresh run: {seen.get('argv')}")
    for name, refused in without.items():
        if (refused["exit"], refused["verify"]["tally"]) != (1, {"FAIL": 1}):
            wrong.append(f"a head that deleted {name} was graded instead of refused")
    if leaked := sorted(k for k in githubapp.KEYS if k in seen["env"]):
        wrong.append(f"the App's keys reached the graded head's gates: {leaked}")
    if [r["verify"]["tally"] for r in (alone, unknown)] != [{"NOT RUN": 1}] * 2:
        wrong.append("a head with no trusted commit was graded anyway")
    if len(_git(tree, "worktree", "list", "--porcelain").split("\n\n")) != 1:
        wrong.append("the trusted checkout was left registered in the graded repository")
    return wrong


def trusted_verifier_case(module: ModuleType, work: Path) -> None:
    """A pull request cannot pass by editing the verifier or the policy that judge it."""
    import githubapp

    tree, trusted = _judged_repo(work)
    if defects := _judge_defects(tree, trusted):
        raise SystemExit(f"FAIL trusted verifier: {defects}")
    CASES.append(
        ("a head that rewrites or deletes verify.py or atlas.yaml never picks its own judge", "a PR that passes itself")
    )
    CASES.append(("the App's private key and webhook secret never reach a graded head", "a PR that posts the App key"))
    for planted, defect in (
        ("str(judge / VERIFIER)", "str(cwd / VERIFIER)"),
        ("owned = set(listed.stdout.split())", "owned = held"),
    ):
        with module.mutated("scripts/githubapp.py", lambda s, old=planted, new=defect: s.replace(old, new)):
            importlib.reload(githubapp)
            caught = _judge_defects(tree, trusted)
        importlib.reload(githubapp)
        if not caught:
            raise SystemExit(f"FAIL the trusted-verifier case passed with {defect} planted")
    CASES.append(("MUTATION: a head running or deleting its own verifier is caught", "a decorative trust case"))


def consumer_verifier_case(work: Path) -> None:
    """A consumer carries no verifier, so the installed one grades it in its own tree."""
    import githubapp

    consumer = work / "consumer-tree"
    consumer.mkdir()
    (consumer / "atlas.yaml").write_text("version: fixture\n", encoding="utf-8")
    done = subprocess.CompletedProcess([], 0, json.dumps({"tally": {"PASS": 1}, "rows": []}), "")
    keys: dict[str, str] = dict.fromkeys(githubapp.KEYS, "fixture-secret")
    with mock.patch.dict(os.environ, keys), mock.patch.object(githubapp.subprocess, "run", return_value=done) as ran:
        os.environ.pop("HEADRON_BASE", None)
        githubapp.run_verify(None, consumer)
    argv, seen = ran.call_args.args[0], ran.call_args.kwargs
    if (
        Path(argv[1]) != githubapp.ROOT / "scripts" / "verify.py"
        or seen["env"].get("HEADRON_ROOT") == str(consumer)
        or seen["cwd"] != consumer
        or "HEADRON_BASE" in seen["env"]
        or any(key in seen["env"] for key in githubapp.KEYS)
    ):
        raise SystemExit("FAIL a consumer head was not graded by the installed verifier in its own tree")
    _git(consumer, "init", "--quiet", "-b", "main")
    _git(consumer, "add", ".")
    _git(consumer, "-c", "user.name=f", "-c", "user.email=f@example.invalid", "commit", "--quiet", "-m", "consumer")
    (consumer / "scripts").mkdir()
    (consumer / githubapp.VERIFIER).write_text("print('mine')\n", encoding="utf-8")
    with mock.patch.object(githubapp, "_verify_with", return_value=githubapp.not_run("fixture")) as graded:
        added = githubapp.run_verify(None, consumer, "main")
        (consumer / githubapp.VERIFIER).unlink()
        (consumer / githubapp.POLICY).rename(work / "policy-aside")
        dropped = githubapp.run_verify(None, consumer, "main")
        (work / "policy-aside").rename(consumer / githubapp.POLICY)
        (consumer / githubapp.VERIFIER).write_text("print('mine')\n", encoding="utf-8")
        _git(consumer, "rm", "--quiet", "--cached", githubapp.POLICY)
        _git(consumer, "add", githubapp.VERIFIER)
        _git(consumer, "-c", "user.name=f", "-c", "user.email=f@example.invalid", "commit", "--quiet", "-m", "own")
        adopted = githubapp.run_verify(None, consumer, "main")
    if graded.called or [r["verify"]["tally"] for r in (added, dropped, adopted)] != [{"FAIL": 1}] * 3:
        raise SystemExit("FAIL a consumer head that adds a verifier or drops its policy was not refused")
    CASES.append(
        ("a consumer head is graded by the installed verifier from its own tree", "every consumer check NOT RUN")
    )


def checkout_prepares_verifier_case(work: Path) -> None:
    """A checked-out atlas gets hooks and its hash lock before the verifier starts."""
    import githubapp

    tree, other = work / "job-1" / "tree", work / "job-2" / "tree"
    for each in (tree, other):
        (each / "scripts").mkdir(parents=True)
        (each / "scripts" / "requirements.lock.txt").write_text("fixture-lock\n", encoding="utf-8")
    lock = tree / "scripts" / "requirements.lock.txt"
    calls: list[dict] = []
    saved_git, saved_run = githubapp._git_auth, githubapp.subprocess.run

    def fake_git(args: list[str], cwd: Path, token: str) -> subprocess.CompletedProcess:
        calls.append({"kind": "git", "args": args, "cwd": cwd, "token": token})
        return subprocess.CompletedProcess(args, 0, "", "")

    def fake_run(args: list[str], **kwargs: object):
        calls.append({"kind": "install", "args": args, **kwargs})
        return subprocess.CompletedProcess(args, 0, "", "")

    githubapp._git_auth, githubapp.subprocess.run = fake_git, fake_run
    saved_env = dict(githubapp.os.environ)
    githubapp.os.environ.update(dict.fromkeys(githubapp.KEYS, "fixture-secret"))
    try:
        python = githubapp.checkout(_job(), tree, "token")
        git_calls = [c for c in calls if c["kind"] == "git"]
        installs = [c for c in calls if c["kind"] == "install"]
        beside = githubapp.checkout(_job(), other, "token")
    finally:
        githubapp._git_auth, githubapp.subprocess.run = saved_git, saved_run
        githubapp.os.environ.clear()
        githubapp.os.environ.update(saved_env)
    if not git_calls or git_calls[-1]["args"] != ["config", "core.hooksPath", ".githooks"]:
        raise SystemExit(f"FAIL checkout did not activate hooks: {calls}")
    if f"+HEAD:{githubapp.TRUSTED_REF}" not in git_calls[1]["args"]:
        raise SystemExit(f"FAIL checkout did not fetch the default branch that judges the head: {git_calls[1]}")
    if len(installs) != 2 or installs[1]["args"][0] != str(python) or installs[1]["args"][-2:] != ["-r", str(lock)]:
        raise SystemExit(f"FAIL checkout did not install its hash lock in the job's environment: {calls}")
    if python.is_relative_to(tree) or tree.parent not in python.parents or python == beside:
        raise SystemExit(f"FAIL two jobs share an environment, or one sits inside the graded tree: {python}, {beside}")
    if any(key in step.get("env", {}) for key in githubapp.KEYS for step in installs):
        raise SystemExit("FAIL the App's credentials reached dependency installation")
    CASES.append(("the GitHub App prepares hooks and the hash lock before verify", "a runner-only dependency mismatch"))
    CASES.append(("each job installs its pins in an environment of its own", "one head's pins grading another head"))


def checkout_upstream_case(work: Path) -> None:
    """A real fetch leaves the ref upstream_bound counts against, whatever the default branch is called."""
    import githubapp
    from upstream import upstream_count

    remote, shas = work / "upstream-remote", []
    remote.mkdir()
    who = ("-c", "user.name=case", "-c", "user.email=case@example.invalid", "-c", f"core.hooksPath={os.devnull}")
    for args in (("init", "-q", "-b", "trunk"), *[("commit", "-q", "--allow-empty", "-m", str(n)) for n in range(3)]):
        subprocess.run(["git", "-C", str(remote), *who, *args], check=True, capture_output=True, timeout=TIMEOUT)  # noqa: S603
        if args[0] == "commit":
            shas.append(githubapp._git("rev-parse", "HEAD", cwd=remote).stdout.strip())
    job = _job(clone_url=str(remote), head_sha=shas[0], base_sha=shas[1])
    tree = work / "upstream-job" / "tree"
    githubapp.checkout(job, tree, "token")
    if (behind := upstream_count(tree, "trunk")) != 2:
        raise SystemExit(f"FAIL the checkout counts {behind} commits behind its default branch, not 2")
    CASES.append(("a checkout can count its upstream", "a required gate NOT RUN on every head"))


def _openssl(*args: str, data: bytes | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(["openssl", *args], input=data, capture_output=True, check=False, timeout=TIMEOUT)  # noqa: S603


def _b64d(part: str) -> bytes:
    import base64

    return base64.urlsafe_b64decode(part + "=" * (-len(part) % 4))


def _test_key(work: Path) -> Path:
    key = work / "app.pem"
    if not key.exists() and _openssl("genrsa", "-out", str(key), "2048").returncode != 0:
        raise SystemExit("FAIL openssl genrsa could not make a test key")
    return key


def jwt_case(work: Path) -> None:
    import base64

    import githubapp

    key = _test_key(work)
    token = githubapp.app_jwt("12345", base64.b64encode(key.read_bytes()).decode(), now=1_700_000_000)
    header, claims, signature = token.split(".")
    if json.loads(_b64d(header)) != {"alg": "RS256", "typ": "JWT"}:
        raise SystemExit(f"FAIL JWT header {_b64d(header)!r}")
    body = json.loads(_b64d(claims))
    if body != {"iat": 1_700_000_000 - 60, "exp": 1_700_000_000 + 540, "iss": "12345"}:
        raise SystemExit(f"FAIL JWT claims {body}")
    public = work / "app.pub"
    _openssl("rsa", "-in", str(key), "-pubout", "-out", str(public))
    sig = work / "sig.bin"
    sig.write_bytes(_b64d(signature))
    signed = f"{header}.{claims}".encode()
    if _openssl("dgst", "-sha256", "-verify", str(public), "-signature", str(sig), data=signed).returncode != 0:
        raise SystemExit("FAIL the app JWT does not verify against its own public key")
    if _openssl("dgst", "-sha256", "-verify", str(public), "-signature", str(sig), data=signed + b"x").returncode == 0:
        raise SystemExit("FAIL openssl verified a tampered JWT — the JWT proof proves nothing")
    if githubapp.urllib_transport("GET", (work / "app.pub").as_uri(), {}, None)[0] != 0:
        raise SystemExit("FAIL the live transport opened a file: URL — HEADRON_GITHUB_API must be https")
    CASES.append(("app JWT is RS256 over iat/exp/iss and verifies with openssl", "a token GitHub rejects on install"))


def _given_up_defects(work: Path) -> list[str]:
    """What is wrong when a job that only has a check run left to complete meets a live one."""
    queue, wrong = githubjob.Queue(work / "given-up"), []
    for sha, run_id in (("d" * 40, 88), ("f" * 40, 99)):
        queue.enqueue(_job(head_sha=sha, base_sha="c" * 39 + "1"))
        queue.finalize_later({**_claimed(queue), "check_run_id": run_id}, "gave up", 60)
    queue.enqueue(_job(head_sha="d" * 40))
    newest = _claimed(queue)
    left = {r["head_sha"]: r for r in (json.loads(p.read_text("utf-8")) for p in (queue.root / "pending").iterdir())}
    if newest.get("check_run_id") != 88 or left["d" * 40].get("check_run_id") or not left["d" * 40].get("superseded"):
        wrong.append("a given-up run of this commit would complete neutral after the newer verdict")
    if left["f" * 40].get("superseded") or left["f" * 40].get("check_run_id") != 99:
        wrong.append("a given-up run of another commit lost its refusal")
    queue = githubjob.Queue(work / "gives-up")
    queue.enqueue(_job(base_sha="c" * 39 + "1"))
    interrupted = _claimed(queue)  # its worker is still out when the newer base is queued, then loses the lease
    queue.enqueue(_job())
    queue.finalize_later(_claimed(queue), "gave up")
    queue.defer(interrupted, "lease expired")
    if not _claimed(queue).get("finalize") or _claimed(queue).get("finalize"):
        wrong.append("a given-up job retired the only run that would still grade this commit")
    return wrong


def replaced_case(work: Path) -> None:
    """Only a job for the same pull request is retired; its check run never hides the newer verdict."""
    import githubapp

    queue = githubjob.Queue(work / "replaced")
    push = _job(pr=None, base_sha=None, head_sha="d" * 40)
    jobs = {
        "unrelated push": _job(pr=None, base_sha=None, head_sha="e" * 40),
        "another pull request": _job(pr=2, head_sha="d" * 40, base_sha="c" * 40),
        "push before its pull request": push,
        "old head": _job(),
        "old base": _job(head_sha="d" * 40, base_sha="c" * 39 + "1"),
        "newest": _job(head_sha="d" * 40),
    }
    with mock.patch.object(githubapp.time, "time", side_effect=range(100, 200)):
        if not all(queue.enqueue(job) for job in jobs.values()):
            raise SystemExit("FAIL a head queued against another base, or with no base, was refused as a duplicate")
    path = queue.root / "pending" / f"{githubjob.job_id(push['repo'], push['head_sha'], None)}.json"
    githubjob._write_atomic(path, {**json.loads(path.read_text(encoding="utf-8")), "check_run_id": 77, "attempts": 1})
    newest = _claimed(queue)
    ids = {githubjob.job_id(j["repo"], j["head_sha"], j.get("base_sha")): name for name, j in jobs.items()}
    waiting = [json.loads(p.read_text(encoding="utf-8")) for p in (queue.root / "pending").glob("*.json")]
    retired = {ids[r["id"]]: r for r in waiting if r.get("superseded")}
    if ids[newest["id"]] != "newest" or set(retired) != {"push before its pull request", "old head", "old base"}:
        raise SystemExit(f"FAIL {ids[newest['id']]} retired {sorted(retired)}")
    if newest.get("check_run_id") != 77 or any(r.get("check_run_id") for r in retired.values()):
        raise SystemExit("FAIL a retired run of the same commit would complete neutral after the newer verdict")
    queue.complete(newest, {"verdict": "FAIL"})
    for record in waiting:  # leave only the retired jobs: the other two would need a checkout
        if not record.get("superseded"):
            (queue.root / "pending" / f"{record['id']}.json").unlink()
    fake = FakeGitHub()
    tally = githubapp.drain(queue, fake, lambda installation_id: "ghs_fixture")
    if tally != {"done": 0, "retried": 0, "gave_up": 0, "superseded": 3} or fake.calls:
        raise SystemExit(f"FAIL retired jobs were graded or reported as failures: {tally}, {fake.calls}")
    if (queue.root / "timeline.jsonl").exists() or (queue.result("o/r", "d" * 40) or {}).get("verdict") != "FAIL":
        raise SystemExit("FAIL a retired job wrote a refusal, or replaced the verdict on its commit")
    for sha in ("1" * 40, "2" * 40):
        queue.enqueue(_job(pr=None, base_sha=None, head_sha=sha))
    _claimed(queue)
    if _claimed(queue).get("superseded"):
        raise SystemExit("FAIL a push with no pull request retired another branch's push")
    if defects := _given_up_defects(work):
        raise SystemExit(f"FAIL {defects}")
    CASES.append(
        ("only an older job of the same pull request is retired, by the job that wins", "a PR that cancels another's")
    )
    CASES.append(("a retired job never hides the newer verdict or counts as a refusal", "neutral posted over a FAIL"))


def stale_worker_case(work: Path) -> None:
    """A worker that outlived its lease posts no verdict and cannot touch the next worker's record."""
    import githubapp

    queue = githubjob.Queue(work / "stale-worker")
    queue.enqueue(_job())
    stale = _claimed(queue)
    stale["check_run_id"] = 77
    queue.recover(lease=0, now=float("inf"))
    owner = _claimed(queue)
    fake = FakeGitHub()
    late = {
        "post": lambda: githubapp.run_job(stale, queue, fake, lambda installation_id: "ghs_fixture"),
        "complete": lambda: queue.complete(stale, {"verdict": "PASS"}),
        "release": lambda: queue.release(stale, "late"),
        "finalize": lambda: queue.finalize_later(stale, "late"),
    }
    for name, step in late.items():
        try:
            step()
        except githubjob.LostLease:
            continue
        raise SystemExit(f"FAIL a worker past its lease could still {name}")
    if fake.calls:
        raise SystemExit(f"FAIL a worker past its lease posted to GitHub: {fake.calls}")
    queue.complete(owner, {"verdict": "FAIL"})
    if queue.result("o/r", "a" * 40) != {"verdict": "FAIL"}:
        raise SystemExit("FAIL the current worker's verdict did not stand")
    CASES.append(("a worker past its lease posts nothing and changes nothing", "a stale PASS over the current FAIL"))


def busy_queue_case(work: Path) -> None:
    """A delivery the queue could not take is refused, so GitHub lists it as failed and can redeliver it."""
    queue = githubjob.Queue(work / "busy")
    opened = _fixture("pull_request_opened.json", HEAD_SHA="a" * 40, BASE_SHA="b" * 40, CLONE_URL="fixture")
    with mock.patch.object(queue, "enqueue", side_effect=TimeoutError):
        if _deliver(queue, "pull_request", opened)[0] != 503:
            raise SystemExit("FAIL a busy queue did not answer 503, so GitHub would show the delivery as accepted")
    CASES.append(("a busy queue answers 503", "a delivery accepted and then lost"))


def batch_case() -> None:
    import githubapp

    notes = [{"path": f"f{i}.py", "message": "m"} for i in range(120)]
    sizes = [len(b) for b in githubapp.annotation_batches(notes)]
    if sizes != [50, 50, 20] or githubapp.annotation_batches([]) != [[]]:
        raise SystemExit(f"FAIL annotation batches {sizes}; GitHub refuses more than 50 per request")
    CASES.append(("annotations go in batches of at most 50, and an empty run still completes", "a 422 on big PRs"))


class FakeGitHub:
    """Records every call; answers the three endpoints the flow uses. No network."""

    def __init__(self) -> None:
        self.calls: list[dict] = []

    def __call__(self, method: str, url: str, headers: dict, body: bytes | None) -> tuple[int, dict]:
        path = url.split("://", 1)[-1].split("/", 1)[-1]
        self.calls.append(
            {
                "method": method,
                "path": "/" + path,
                "auth": headers["Authorization"],
                "body": json.loads(body or b"null"),
            }
        )
        if path.endswith("/access_tokens"):
            return 201, {"token": "ghs_fixture-installation-token"}
        if method == "POST" and path.endswith("/check-runs"):
            return 201, {"id": 77}
        if method == "PATCH" and "/check-runs/" in path:
            return 200, {"id": 77}
        return 404, {"message": "not recorded"}


def body_bound_case(work: Path) -> None:
    """A missing, non-numeric, negative or oversized length is a 413 and the body is never read."""

    from githubapp import MAX_BODY, REQUEST_TIMEOUT, WEBHOOK_PATH, make_handler

    hook = make_handler(SECRET, githubjob.Queue(work / "bound"), threading.Event(), True)
    if not hook.timeout or hook.timeout != REQUEST_TIMEOUT:
        raise SystemExit(f"webhook handler waits forever on a stalled client: timeout={hook.timeout}")
    for length in (None, "abc", "-5", "1e3", str(MAX_BODY + 1)):
        handler, sent, read = cast(Any, hook.__new__(hook)), [], []
        handler.path, handler.headers = WEBHOOK_PATH, {} if length is None else {"Content-Length": length}
        handler.rfile = cast(Any, type("R", (), {"read": lambda self, n: read.append(n) or b""})())
        handler._send = lambda status, body: sent.append(status)
        handler.do_POST()
        if sent != [413] or read:
            raise SystemExit(f"Content-Length {length!r}: answered {sent}, read {read}; want [413] and no read")
    CASES.append(
        (
            "webhook body: missing, non-numeric, negative or oversized Content-Length is 413, never read",
            "a crafted header that raises in the handler or makes it read an unbounded body",
        )
    )


def finish_give_up_case(work: Path) -> None:
    """An exhausted job completes an existing check run as neutral before its queue record becomes done."""
    import githubapp

    queue = githubjob.Queue(work / "give-up")
    original = _job(repo="example-org/example-repo", installation_id=4242, pr=7, owner="example-org")
    queue.enqueue(original)
    claimed = _claimed(queue)
    claimed["check_run_id"] = 77
    fake = FakeGitHub()
    result = githubapp.finish_give_up(claimed, queue, fake, lambda installation_id: "ghs_fixture", "permanent failure")
    patches = [call for call in fake.calls if call["method"] == "PATCH"]
    if (
        result.get("conclusion") != "neutral"
        or queue.counts() != {"pending": 0, "running": 0, "done": 1}
        or len(patches) != 1
        or patches[0]["body"].get("status") != "completed"
        or patches[0]["body"].get("conclusion") != "neutral"
    ):
        raise SystemExit(f"FAIL exhausted check was not completed neutral: {result}, {queue.counts()}, {patches}")
    CASES.append(("an exhausted job completes its existing check run as neutral", "a permanent in-progress check"))

    second: githubjob.Job = {**original, "head_sha": "c" * 40}
    queue.enqueue(second)
    running = _claimed(queue)
    running.update(check_run_id=78, attempts=githubjob.MAX_ATTEMPTS - 1)
    githubjob._write_atomic(queue.root / "running" / f"{running['id']}.json", running)
    if queue.recover(lease=0, now=float("inf")) != 1:
        raise SystemExit("FAIL an expired lease at the attempt cap was not recovered")
    fake = FakeGitHub()
    tally = githubapp.drain(queue, fake, lambda installation_id: "ghs_fixture")
    graded = [call for call in fake.calls if call["method"] == "POST"]
    finished = [call for call in fake.calls if call["method"] == "PATCH" and call["path"].endswith("/check-runs/78")]
    if (
        tally != {"done": 0, "retried": 0, "gave_up": 1, "superseded": 0}
        or graded
        or len(finished) != 1
        or finished[0]["body"].get("conclusion") != "neutral"
    ):
        raise SystemExit(
            f"FAIL a head past its attempt cap was graded again, not completed neutral: {tally}, {fake.calls}"
        )
    CASES.append(("a head past its attempt cap is completed neutral, never graded again", "a full verify per lease"))


def _git(tree: Path, *args: str) -> str:
    done = subprocess.run(["git", *args], cwd=tree, capture_output=True, text=True, check=False, timeout=TIMEOUT)  # noqa: S603
    if done.returncode != 0:
        raise SystemExit(f"FAIL git {' '.join(args)}: {done.stderr}")
    return done.stdout.strip()


def _origin(work: Path) -> tuple[Path, str, str]:
    origin = work / "origin"
    origin.mkdir()
    _git(origin, "init", "--quiet", "-b", "main")
    _git(origin, "config", "user.email", "fixture@example.invalid")
    _git(origin, "config", "user.name", "fixture")
    (origin / "app.py").write_text("print('hello')\n", encoding="utf-8")
    _git(origin, "add", "app.py")
    _git(origin, "commit", "--quiet", "-m", "base")
    base = _git(origin, "rev-parse", "HEAD")
    _git(origin, "checkout", "--quiet", "-b", "topic")
    (origin / "app.py").write_text("print('hello, world')\n", encoding="utf-8")
    _git(origin, "commit", "--quiet", "-am", "head")
    head = _git(origin, "rev-parse", "HEAD")
    _git(origin, "checkout", "--quiet", "main")  # a remote's HEAD names its default branch
    return origin, base, head


def _fixture(name: str, **subs: str) -> bytes:
    text = (ROOT / FIXTURES / name).read_text(encoding="utf-8")
    for key, value in subs.items():
        text = text.replace(key, value)
    return text.encode()


def _deliver(queue: githubjob.Queue, event: str, body: bytes, signature: str | None = None) -> tuple[int, dict]:
    import githubapp

    headers = {"X-GitHub-Event": event, "X-GitHub-Delivery": "fixture-delivery"}
    headers["X-Hub-Signature-256"] = signature if signature is not None else _sign(body)
    return githubapp.handle(headers, body, SECRET, queue)


def malformed_job_case(work: Path) -> None:
    queue = githubjob.Queue(work / "malformed-state")
    common = {"action": "requested", "check_suite": {"head_sha": "a" * 40}, "repository": {"full_name": "o/r"}}
    for installation in ({"id": "bad"}, {"id": [1]}, "invalid"):
        body = json.dumps({**common, "installation": installation}).encode()
        if _deliver(queue, "check_suite", body) != (400, {"error": "invalid event payload"}):
            raise SystemExit("FAIL malformed signed event was not refused")
    if queue.counts()["pending"]:
        raise SystemExit("FAIL malformed event queued work")
    CASES.append(("malformed signed jobs return 400 without queueing", "a malformed event crashes the handler"))


def _ingest(queue: githubjob.Queue, opened: bytes) -> None:
    """A forged delivery is refused before queueing; a redelivery is a no-op; installs are recorded."""
    if (
        _deliver(queue, "pull_request", opened, signature=_sign(opened, "forged"))[0] != 401
        or queue.counts()["pending"]
    ):
        raise SystemExit("FAIL a forged delivery was not refused with 401 before queueing")
    if _deliver(queue, "pull_request", opened)[0] != 202 or _deliver(queue, "pull_request", opened)[0] != 200:
        raise SystemExit("FAIL first delivery must queue (202), the redelivery must be a no-op (200)")
    if _deliver(queue, "installation", _fixture("installation_created.json"))[0] != 200:
        raise SystemExit("FAIL installation event not recorded")


def _drain(queue: githubjob.Queue, work: Path, default_tip: str) -> FakeGitHub:
    """Drain the queue against a fake GitHub with canned verify rows; env and run_verify are restored."""
    import base64

    import githubapp

    # The gate run is the one seam replaced: verify itself is proven by its own suite, and running it here
    # would run this suite inside itself. Everything around it — diff, report, mapping — is the real code.
    canned = {
        "exit": 1,
        "stderr_tail": "",
        "verify": {
            "rows": [
                {"id": "unit_tests:app.py", "verdict": "FAIL", "why": "1 failed, 3 passed"},
                {"id": "formatter:app.py", "verdict": "NOT RUN", "why": "ruff is not installed here"},
                {"id": "contract", "verdict": "PASS", "why": ""},
            ],
            "tally": {"PASS": 1, "FAIL": 1, "NOT RUN": 1},
        },
    }
    env = {
        "HEADRON_GITHUB_APP_ID": "12345",
        "HEADRON_GITHUB_APP_PRIVATE_KEY_B64": base64.b64encode(_test_key(work).read_bytes()).decode(),
        "HEADRON_APP_RUN_OWNERS": "example-org",
    }
    saved_verify, saved_env = githubapp.run_verify, {k: os.environ.get(k) for k in env}

    def graded(base_sha: str | None, tree: Path, judge_ref: str, python: Path) -> dict:
        if _git(tree, "rev-parse", judge_ref) != default_tip or not python.is_file():
            raise SystemExit("FAIL the fetched head was not handed the default branch's tip as its judge")
        return canned

    githubapp.run_verify = graded
    os.environ.update(env)
    fake = FakeGitHub()
    try:
        tally = githubapp.drain(queue, fake, githubapp.env_tokens(fake))
    finally:
        githubapp.run_verify = saved_verify
        for key, value in saved_env.items():
            os.environ.pop(key, None) if value is None else os.environ.__setitem__(key, value)
    if tally != {"done": 1, "retried": 0, "gave_up": 0, "superseded": 0}:
        raise SystemExit(f"FAIL drain tally {tally}; done/ holds {queue.counts()}")
    return fake


def _check_calls(fake: FakeGitHub, head: str) -> None:
    """Token, check run in_progress, fresh token, PATCH completed as failure with per-file annotations."""
    import githubapp

    sequence = [(c["method"], c["path"]) for c in fake.calls]
    want = [
        ("POST", "/app/installations/4242/access_tokens"),
        ("POST", "/repos/example-org/example-repo/check-runs"),
        ("POST", "/app/installations/4242/access_tokens"),  # fresh token: a suite can outlive the first
        ("PATCH", "/repos/example-org/example-repo/check-runs/77"),
    ]
    if sequence != want:
        raise SystemExit(f"FAIL API sequence {sequence}, want {want}")
    if fake.calls[0]["auth"].count(".") != 2 or "ghs_fixture" not in fake.calls[1]["auth"]:
        raise SystemExit("FAIL the token exchange must use the app JWT, the check run the installation token")
    started, finished = fake.calls[1]["body"], fake.calls[3]["body"]
    if (started["status"], started["head_sha"], started["name"]) != ("in_progress", head, githubapp.CHECK_NAME):
        raise SystemExit(f"FAIL check run did not start in_progress on the head: {started}")
    if finished.get("status") != "completed" or finished.get("conclusion") != "failure":
        raise SystemExit(f"FAIL check run did not complete as failure: {finished}")
    notes = finished["output"]["annotations"]
    messages = sorted(n["message"] for n in notes)
    if [n["path"] for n in notes] != ["app.py", "app.py"] or not any(
        "skipped its required gate `formatter`" in m for m in messages
    ):
        raise SystemExit(f"FAIL per-file annotations {notes}")


def _timeline(queue: githubjob.Queue) -> list[dict]:
    path = queue.root / "timeline.jsonl"
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def _check_timeline(queue: githubjob.Queue, head: str, subs: dict) -> None:
    """The done record, the refusal row, then a merge of the refused head records an override."""
    result = queue.result("example-org/example-repo", head) or {}
    if result.get("changed_files") != ["app.py"] or result.get("check_run_id") != 77:
        raise SystemExit(f"FAIL done record {result}")
    rows = _timeline(queue)
    if (
        len(rows) != 1
        or rows[0]["kind"] != "refusal"
        or {b["gate"] for b in rows[0]["blocked"]} != {"unit_tests", "formatter"}
    ):
        raise SystemExit(f"FAIL refusal timeline {rows}")
    merged = _fixture("pull_request_closed_merged.json", **subs)
    if _deliver(queue, "pull_request", merged)[1] != {"override": True}:
        raise SystemExit("FAIL merging a refused head did not record an override")
    rows = _timeline(queue)
    if [r["kind"] for r in rows] != ["refusal", "override"] or rows[1]["actor"] != "example-admin":
        raise SystemExit(f"FAIL override timeline {rows}")


def end_to_end_case(work: Path) -> None:
    """webhook -> queue -> runner (real checkout + build_report) -> fake GitHub -> timeline, then an override."""
    origin, base, head = _origin(work)
    subs = {"HEAD_SHA": head, "BASE_SHA": base, "CLONE_URL": str(origin), "MERGE_SHA": "f" * 40}
    queue = githubjob.Queue(work / "state")
    _ingest(queue, _fixture("pull_request_opened.json", **subs))
    _check_calls(_drain(queue, work, base), head)
    _check_timeline(queue, head, subs)
    CASES.append(
        (
            "end to end: signed webhook -> queue -> checkout + build_report -> check run on a fake GitHub -> timeline",
            "an App whose pieces each pass while the flow between them was never run",
        )
    )
