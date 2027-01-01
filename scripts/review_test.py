#!/usr/bin/env python3
"""review: each verdict planted in a scratch repository, and the record refused once a field is edited."""

from __future__ import annotations

import contextlib
import io
import json
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import githubreceipt
import mind_verifier
import receipt
import review
from testgroups import scratch_git
from verifyinputs import input_digest

TWO = "def test_a():\n    assert f() == 1\n    assert g() == 2\n"


def _repo(after: str) -> tuple[Path, str]:
    """main holds a two-assertion test; HEAD on a branch replaces it with `after`."""
    root = Path(tempfile.mkdtemp(prefix="review-test-"))
    scratch_git(root, "init", "-q", "-b", "main")
    (root / "test_a.py").write_text(TWO, encoding="utf-8")
    scratch_git(root, "add", ".")
    scratch_git(root, "commit", "-qm", "base")
    base = scratch_git(root, "rev-parse", "HEAD")
    scratch_git(root, "checkout", "-qb", "feat")
    (root / "test_a.py").write_text(after, encoding="utf-8")
    scratch_git(root, "commit", "-qam", "change")
    return root, base


def _checks(root: Path, base: str, *states: str) -> Path:
    rows = [{"id": f"gate{i}", "verdict": state, "why": "planted"} for i, state in enumerate(states)]
    built = receipt.build(
        rows,
        base_commit=base,
        policy_digest="0" * 64,
        input_digest=input_digest(root),
        head_commit=scratch_git(root, "rev-parse", "HEAD"),
    )
    path = Path(tempfile.mkdtemp()) / "verify.json"
    path.write_text(receipt.dumps(built), encoding="utf-8")
    return path


def _review(root: Path, *argv: str) -> tuple[int, dict]:
    here, out = Path.cwd(), io.StringIO()
    os.chdir(root)
    try:
        with contextlib.redirect_stdout(out):
            code = review.main(["--base", "main", "--json", *argv])
    finally:
        os.chdir(here)
    return code, json.loads(out.getvalue())


def test_pass_needs_findings_and_every_check() -> None:
    root, base = _repo(TWO + "    assert h() == 3\n")
    code, got = _review(root, "--checks", str(_checks(root, base, "PASS", "PASS")))
    assert (code, got["verdict"], got["reasons"]) == (0, "pass", [])
    assert got["base_commit"] == base and not review.verify_record(got)


def test_a_check_that_did_not_run_is_never_a_pass() -> None:
    root, base = _repo(TWO + "    assert h() == 3\n")
    assert _review(root)[1]["verdict"] == "inconclusive"  # no checks at all
    code, got = _review(root, "--checks", str(_checks(root, base)))
    assert (code, got["verdict"]) == (2, "inconclusive")
    path = _checks(root, base, "PASS")
    path.write_text('{"checks": [null], "policy": "broken"}', encoding="utf-8")
    assert _review(root, "--checks", str(path))[0] == 1
    code, got = _review(root, "--checks", str(_checks(root, base, "PASS", "NOT RUN")))
    assert (code, got["verdict"]) == (2, "inconclusive") and "gate1 NOT RUN" in got["reasons"][0]


def test_a_failed_check_or_a_finding_blocks() -> None:
    root, base = _repo(TWO + "    assert h() == 3\n")
    assert _review(root, "--checks", str(_checks(root, base, "PASS", "FAIL")))[:1] == (1,)
    root, base = _repo("def test_a():\n    f()\n")  # the assertions are gone
    code, got = _review(root, "--checks", str(_checks(root, base, "PASS")))
    assert (code, got["verdict"]) == (1, "block") and got["findings"][0]["id"] == "assert_dropped/test_a.py:test_a"


def test_a_receipt_for_another_tree_or_edited_is_not_trusted() -> None:
    root, base = _repo(TWO + "    assert h() == 3\n")
    path = _checks(root, base, "PASS")
    (root / "extra.py").write_text("x = 1\n", encoding="utf-8")  # the tree moved after the checks ran
    assert _review(root, "--checks", str(path))[1]["verdict"] == "inconclusive"
    edited = json.loads(path.read_text(encoding="utf-8")) | {"verdict": "PASS", "counts": {}}
    path.write_text(json.dumps(edited), encoding="utf-8")
    assert _review(root, "--checks", str(path))[1]["verdict"] == "block"


def test_an_edited_record_is_refused() -> None:
    root, base = _repo(TWO + "    assert h() == 3\n")
    got = _review(root, "--checks", str(_checks(root, base, "FAIL")))[1]
    assert review.verify_record(got) == [] and review.verify_record(got | {"verdict": "pass"})
    assert review.verify_record({"schema": "headron.review/0"})
    path = Path(tempfile.mkdtemp()) / "review.json"
    path.write_text(json.dumps(got | {"verdict": "pass"}), encoding="utf-8")
    with contextlib.redirect_stdout(io.StringIO()):
        assert review.main(["--audit", str(path)]) == 1
        path.write_text("[1]", encoding="utf-8")
        assert review.main(["--audit", str(path)]) == review.main(["--audit", str(path) + ".gone"]) == 1


def test_a_change_with_nothing_to_judge_rests_on_the_checks() -> None:
    findings = {"status": "unknown", "output": {"files": 0, "unread": [], "invariants": {}}, "evidence_refs": ["x"]}
    here = {"base_commit": "b", "head_commit": "h", "input_digest": "d"}
    checks = {**here, "findings": [], "checks": [{"id": "g", "state": "PASS"}]}
    assert review.judge(findings, checks, here)["verdict"] == "pass"
    assert review.judge({"status": "error", "output": None}, checks, here)["verdict"] == "inconclusive"


def test_the_action_reviews_the_pull_request_against_its_base() -> None:
    event = Path(tempfile.mkdtemp()) / "event.json"
    event.write_text(json.dumps({"pull_request": {"number": 7, "base": {"sha": "abc"}}}), encoding="utf-8")
    to = Path("/tmp/r.json")
    assert mind_verifier.review_args([], str(event), to) == ["--verify", "--base", "abc", "--receipt", str(to)]
    given = ["--checks", "v.json", "--base", "main", "--receipt", "mine.json"]
    assert mind_verifier.review_args(given, str(event), to) == given  # what the workflow set stays
    blocked = {"verdict": "block", "reasons": ["check unit FAILED"], "base_commit": "b" * 40, "head_commit": "h" * 40}
    notes, body = githubreceipt.review_surface(blocked)
    assert (
        notes == ["::error::Headron review: check unit FAILED"] and "`block`" in body and "- check unit FAILED" in body
    )
    assert githubreceipt.review_surface(blocked | {"verdict": "pass", "reasons": []})[0] == []


if __name__ == "__main__":
    test_pass_needs_findings_and_every_check()
    test_a_check_that_did_not_run_is_never_a_pass()
    test_a_failed_check_or_a_finding_blocks()
    test_a_receipt_for_another_tree_or_edited_is_not_trusted()
    test_an_edited_record_is_refused()
    test_a_change_with_nothing_to_judge_rests_on_the_checks()
    test_the_action_reviews_the_pull_request_against_its_base()
    print("review_test: PASS")
