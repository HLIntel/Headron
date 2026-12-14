#!/usr/bin/env python3
"""Receipt export cases: an in-toto Statement or SARIF log is made only from a receipt that verifies.

proves: receiptexport.py refuses a tampered and a computation receipt, and a Statement for one with no commit; its
  Statement names the head commit, else the base, and carries a predicate that verifies again; its SARIF log has
  one result per check that did not PASS at the declared level, and a location only for a relative path
does_not_prove: that an attestation store or code scanning accepts the output; it imports only receipt and
  receiptexport, and receipt_test.py runs it in the planted suite without adding a case row
"""

from __future__ import annotations

import base64
import json
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Callable
from pathlib import Path

import receipt
import receiptexport

ROWS = [
    {"id": "lint", "verdict": "PASS"},
    {"id": "types:scripts/a.py", "verdict": "FAIL", "why": "1 error"},
    {"id": "deps", "verdict": "NOT RUN", "why": "tool missing"},
    {"id": "docs", "verdict": "SKIP", "why": "no docs changed"},
    {"id": "abs:/etc/passwd", "verdict": "FAIL", "why": "planted"},
    {"id": "up:../outside.py", "verdict": "FAIL", "why": "planted"},
]


def _bytes(base: str | None = "a" * 40, head: str | None = None, repo: str | None = None) -> bytes:
    built = receipt.build(
        ROWS, base_commit=base, policy_digest="b" * 64, input_digest="c" * 64, head_commit=head, repo=repo
    )
    return receipt.canonical(built)


def test_refuses_what_does_not_verify() -> None:
    tampered = _bytes().replace(b'"verdict":"FAIL"', b'"verdict":"PASS"', 1)
    computation = receipt.canonical(
        receipt.build_computation_receipt(program="p", version="1", inputs={}, outputs={}, status="ok")
    )
    for name, data in (("tampered", tampered), ("computation", computation)):
        for export in (receiptexport.statement, receiptexport.sarif):
            made, findings = export(data)
            assert made is None and findings, f"{export.__name__} exported a {name} receipt"
    made, findings = receiptexport.statement(_bytes(base=None))
    assert made is None and findings, "a Statement with no commit as its subject"


def test_statement_subject_and_predicate() -> None:
    statement, findings = receiptexport.statement(_bytes(head="d" * 40, repo="o/r"))
    assert not findings and statement, findings
    assert statement["_type"] == "https://in-toto.io/Statement/v1"
    assert statement["subject"] == [{"name": "o/r", "digest": {"gitCommit": "d" * 40}}], statement["subject"]
    assert not receipt.verify_bytes(receipt.canonical(statement["predicate"])), "the predicate no longer verifies"
    base_only, _ = receiptexport.statement(_bytes())
    assert base_only and base_only["subject"][0]["digest"] == {"gitCommit": "a" * 40}, "base commit not the subject"


def test_sarif_results() -> None:
    assert not receiptexport._location("lint:https://example.org/file")
    assert not receiptexport._location("lint:C:/file")
    assert not receiptexport._location("lint:.")
    assert not receiptexport._location("check:unit")
    log, findings = receiptexport.sarif(_bytes())
    assert not findings and log, findings
    run = log["runs"][0]
    got = {
        r["ruleId"]: (r["level"], [loc["physicalLocation"]["artifactLocation"]["uri"] for loc in r["locations"]])
        for r in run["results"]
    }
    want = {
        "types:scripts/a.py": ("error", ["scripts/a.py"]),
        "deps": ("warning", []),
        "docs": ("note", []),
        "abs:/etc/passwd": ("error", []),
        "up:../outside.py": ("error", []),
    }
    assert got == want, got
    assert len(run["tool"]["driver"]["rules"]) == len(ROWS), "one rule per check"
    assert run["properties"]["verdict"] == "FAIL", run["properties"]

    attributed = receipt.canonical(
        receipt.build(
            [
                {"id": "typecheck", "verdict": "FAIL", "why": "scripts/doctor.py:42 type error"},
                {"id": "contract", "verdict": "FAIL", "why": "contract mismatch"},
            ],
            base_commit="a" * 40,
            policy_digest="b" * 64,
            input_digest="c" * 64,
            files_touched=[{"path": "scripts/port.py"}],
        )
    )
    attr_log, attr_findings = receiptexport.sarif(attributed)
    assert not attr_findings and attr_log
    by_rule = {r["ruleId"]: r["locations"] for r in attr_log["runs"][0]["results"]}
    assert by_rule["typecheck"] == [
        {"physicalLocation": {"artifactLocation": {"uri": "scripts/doctor.py"}, "region": {"startLine": 42}}}
    ]
    assert by_rule["contract"] == [{"physicalLocation": {"artifactLocation": {"uri": "scripts/port.py"}}}]


def test_signed_envelope() -> None:
    if not shutil.which("ssh-keygen"):
        return
    with tempfile.TemporaryDirectory() as tmp:
        top = Path(tmp)
        key = top / "ci"
        subprocess.run(
            ["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", "ci", "-f", str(key)],
            check=True,
            capture_output=True,
            timeout=30,
        )
        trust = top / "trust"
        trust.write_text(
            f'ci@host namespaces="{receiptexport.ATTESTATION_NAMESPACE}" {key.with_suffix(".pub").read_text()}',
            encoding="utf-8",
        )
        envelope, findings = receiptexport.signed_envelope(_bytes(head="d" * 40, repo="o/r"), key)
        assert not findings and envelope and envelope["payloadType"] == receiptexport.DSSE_PAYLOAD_TYPE
        raw = receipt.canonical(envelope)
        assert not receiptexport.verify_envelope(raw, "ci@host", trust)
        other, errors = receiptexport.signed_envelope(_bytes(head="a" * 40, repo="o/r"), key)
        assert other and not errors and other["signatures"][0]["keyid"] == envelope["signatures"][0]["keyid"]
        stmt = json.loads(base64.b64decode(envelope["payload"]))
        stmt["subject"] = []
        for payload in (receipt.canonical(stmt), b"[]"):
            sig, _ = receiptexport.receiptsign._ssh_keygen(
                ["sign", "-f", str(key)],
                receiptexport._dsse_pae(receiptexport.DSSE_PAYLOAD_TYPE, payload),
                receiptexport.ATTESTATION_NAMESPACE,
            )
            assert sig
            invalid = dict(
                envelope,
                payload=base64.b64encode(payload).decode(),
                signatures=[{"sig": base64.b64encode(sig).decode()}],
            )
            assert receiptexport.verify_envelope(receipt.canonical(invalid), "ci@host", trust)
        tampered = dict(envelope)
        tampered["payload"] = base64.b64encode(b"{}").decode("ascii")
        assert receiptexport.verify_envelope(json.dumps(tampered).encode(), "ci@host", trust)


def main() -> int:
    cases: tuple[Callable[[], None], ...] = (
        test_refuses_what_does_not_verify,
        test_statement_subject_and_predicate,
        test_sarif_results,
        test_signed_envelope,
    )
    failures = 0
    for case in cases:
        try:
            case()
            print(f"  ok    {case.__name__}")
        except AssertionError as error:
            failures += 1
            print(f"  FAIL  {case.__name__}: {error}")
    print(f"receiptexport_test: {len(cases) - failures}/{len(cases)} ok")
    return 1 if failures else 0


def run_cases() -> None:
    """The planted suite's entry: receipt_test.py calls it. It adds no CASES row, so the shard pins do not move."""
    if main():
        raise SystemExit("FAIL receipt export")


if __name__ == "__main__":
    sys.exit(main())
