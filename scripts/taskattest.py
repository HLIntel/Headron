"""The in-toto Statement a proven `.ron` makes, and the check of one that someone else signed (attest.py seals it).

proves: the Statement is the one this bundle makes, with nothing more marked reproduced than checks it says ran
does_not_prove: that the signer ran anything, or that two keys belong to two people
closed_by: taskentry_test.py
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import ronformat
from attest import STATEMENT_TYPE, TEST_RESULT, key_id, unseal
from taskproof import HEAD_IN_BUNDLE


def ron_statement(bundle: Path, record: dict[str, Any]) -> dict[str, Any]:
    """What a proven `.ron` says, as in-toto's test-result: the commit, the task it was held to, and what passed.

    `record` is taskproof.verify's, with whatever was run again already marked in its evidence."""
    manifest = json.loads((bundle / ronformat.MANIFEST).read_bytes())
    against = {"task.head": manifest["files"][HEAD_IN_BUNDLE], "contract": record["contract_id"]}
    against |= {f"graph.{name}": value for name, value in (record.get("run") or {}).items()}
    predicate = {
        "result": "PASSED",
        "configuration": [{"name": name, "digest": {"sha256": value}} for name, value in against.items()],
        "passedTests": sorted(record["evidence"]),
        "headronBundle": manifest["bundle_id"],
        "headronEvidence": record["evidence"],
    }
    subject = {"name": "git", "digest": {"gitCommit": record["next_step"]["arguments"]["revision"]}}
    return {"_type": STATEMENT_TYPE, "subject": [subject], "predicateType": TEST_RESULT, "predicate": predicate}


def ron_attested(
    bundle: Path, record: dict[str, Any], raw: bytes, signed_by: str, trust: Path, revoked: Path | None
) -> tuple[dict[str, Any], list[str]]:
    """({by, reproduced, other_key}, findings): who attests this bundle and which checks they say they ran again."""
    statement, key, findings = unseal(raw, signed_by, trust, revoked)
    if findings:
        return {}, findings
    try:
        said = statement["predicate"]["headronEvidence"]
        again = sorted(oid for oid, how in said.items() if how == "reproduced")
    except (KeyError, TypeError, AttributeError):
        return {}, ["the attestation is not one of a .ron"]
    held = {oid: "ran" if how == "reproduced" else how for oid, how in record["evidence"].items()}
    if any(held.get(oid) != "ran" for oid in again) or statement != ron_statement(
        bundle, {**record, "evidence": {**held, **dict.fromkeys(again, "reproduced")}}
    ):
        return {}, ["the attestation is for another bundle, or says more than this one holds"]
    signature = bundle / ronformat.SIGNATURE
    packer = key_id(signature.read_bytes()) if signature.is_file() else ""
    return {"by": signed_by, "reproduced": again, "other_key": key != packer if packer else None}, []
