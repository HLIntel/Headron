#!/usr/bin/env python3
"""A verified receipt as an in-toto Statement or a SARIF 2.1.0 log, so attestation and code-scanning tools read a verdict.

WHY. A receipt verifies from its own bytes, but only a Headron verifier reads it. An in-toto Statement lets an
attestation store or policy engine carry it, and SARIF lets code scanning show the checks that did not pass. Both
are views, never verdicts: the receipt goes through receipt.verify_bytes first, one that does not verify exports
nothing, and the Statement's predicate is the receipt itself, so its reader can verify it again.

  python scripts/receiptexport.py intoto <receipt.json>   in-toto Statement v1 on stdout
  python scripts/receiptexport.py sarif <receipt.json>    SARIF 2.1.0 log on stdout

proves: an export is made only from an execution receipt that verify_bytes accepts; the Statement's subject is the
  receipt's head commit, else its base commit, and its predicate is the receipt, which verifies again as written;
  SARIF carries one result per check that did not PASS (FAIL error, NOT RUN warning, SKIP note), with no result
  for a PASS
does_not_prove: who wrote the receipt (sign the Statement, or check the receipt with receiptsign.py), or that a
  consumer reads the export as Headron does; a check whose id names no file has no SARIF location, and GitHub
  code scanning displays only results with one
closed_by: receiptexport_test.py, which plants a tampered receipt, a computation receipt, a receipt with no
  commit, an absolute and a `..` path in a check id, and reads back every field each format carries
"""

from __future__ import annotations

import json
import sys
from pathlib import Path, PurePosixPath
from typing import Any
from urllib.parse import quote

from receipt import KIND, canonical, read_receipt, verify_bytes

STATEMENT_TYPE = "https://in-toto.io/Statement/v1"
PREDICATE_TYPE = "https://github.com/HLIntel/Headron/blob/main/docs/SPEC.md"
SARIF_SCHEMA = "https://json.schemastore.org/sarif-2.1.0.json"
LEVELS = {"FAIL": "error", "NOT RUN": "warning", "SKIP": "note"}
USAGE = "usage: python scripts/receiptexport.py intoto|sarif <receipt.json>   (-h/--help prints this)"


def _verified(data: bytes) -> tuple[dict[str, Any] | None, list[str]]:
    """The parsed receipt and no findings, or None and why it exports nothing."""
    findings = verify_bytes(data)
    if findings:
        return None, findings
    receipt = json.loads(data)
    if receipt.get("kind", KIND) != KIND:
        return None, [f"only an execution receipt exports; this is {receipt.get('kind')}"]
    return receipt, []


def statement(data: bytes) -> tuple[dict[str, Any] | None, list[str]]:
    """An in-toto Statement v1 whose predicate is the verified receipt."""
    receipt, findings = _verified(data)
    if receipt is None:
        return None, findings
    commit = receipt.get("head_commit") or receipt.get("base_commit")
    if not commit:
        return None, ["the receipt names no commit, so the Statement has no subject"]
    subject = {"name": receipt.get("repo") or "git", "digest": {"gitCommit": commit}}
    return {"_type": STATEMENT_TYPE, "subject": [subject], "predicateType": PREDICATE_TYPE, "predicate": receipt}, []


def _location(check_id: str) -> list[dict[str, Any]]:
    """A per-target gate id names its file after the colon; only a relative path inside the tree becomes a location."""
    _, sep, name = check_id.partition(":")
    path = PurePosixPath(name)
    if not sep or not path.parts or ":" in name or path.is_absolute() or ".." in path.parts or "\\" in name:
        return []
    return [{"physicalLocation": {"artifactLocation": {"uri": quote(str(path))}}}]


def sarif(data: bytes) -> tuple[dict[str, Any] | None, list[str]]:
    """A SARIF 2.1.0 log: one rule per check, one result per check that did not PASS."""
    receipt, findings = _verified(data)
    if receipt is None:
        return None, findings
    checks = receipt["checks"]
    results = [
        {
            "ruleId": check["id"],
            "level": LEVELS[check["state"]],
            "message": {"text": f"{check['state']}: {check['why']}" if check.get("why") else check["state"]},
            "locations": _location(check["id"]),
            "properties": {"state": check["state"], "evidence_digest": check.get("evidence_digest")},
        }
        for check in checks
        if check["state"] in LEVELS
    ]
    rules = {c["id"]: c.get("name") for c in checks}  # SARIF wants one rule per id; ids may repeat
    keys = ("receipt_id", "verdict", "base_commit", "head_commit", "input_digest", "repo")
    run = {
        "tool": {
            "driver": {
                "name": "Headron",
                "informationUri": "https://github.com/HLIntel/Headron",
                "rules": [{"id": i, **({"name": n} if n else {})} for i, n in rules.items()],
            }
        },
        "results": results,
        "properties": {k: receipt[k] for k in keys if receipt.get(k) is not None},
    }
    return {"$schema": SARIF_SCHEMA, "version": "2.1.0", "runs": [run]}, []


def main(argv: list[str]) -> int:
    if argv in (["-h"], ["--help"]):
        print(USAGE)
        return 0
    if len(argv) != 2 or argv[0] not in ("intoto", "sarif"):
        print(USAGE, file=sys.stderr)
        return 2
    try:
        data = read_receipt(Path(argv[1]))
    except OSError:
        print("FAIL  cannot read receipt", file=sys.stderr)
        return 1
    export, findings = (statement if argv[0] == "intoto" else sarif)(data)
    if export is None:
        for finding in findings:
            print(f"FAIL  {finding}", file=sys.stderr)
        return 1
    sys.stdout.write(canonical(export).decode() + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
