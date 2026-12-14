#!/usr/bin/env python3
"""A verified receipt as an in-toto Statement or a SARIF 2.1.0 log, so attestation and code-scanning tools read a verdict.

WHY. A receipt verifies from its own bytes, but only a Headron verifier reads it. An in-toto Statement lets an
attestation store or policy engine carry it, and SARIF lets code scanning show the checks that did not pass. Both
are views, never verdicts: the receipt goes through receipt.verify_bytes first, one that does not verify exports
nothing, and the Statement's predicate is the receipt itself, so its reader can verify it again.

  python scripts/receiptexport.py intoto <receipt.json> [--key <private key>]   in-toto Statement v1 (or signed DSSE envelope) on stdout
  python scripts/receiptexport.py sarif <receipt.json>    SARIF 2.1.0 log on stdout

proves: an export is made only from an execution receipt that verify_bytes accepts; the Statement's subject is the
  receipt's head commit, else its base commit, and its predicate is the receipt, which verifies again as written;
  an optional --key wraps the Statement in a signed DSSE attestation envelope;
  SARIF carries one result per check that did not PASS (FAIL error, NOT RUN warning, SKIP note), with no result
  for a PASS, and attributes safe relative file[:line] locations from check ids, diagnostics, or files_touched
does_not_prove: who wrote the receipt unless signed (check the receipt or DSSE envelope with a trusted key), or that a
  consumer reads the export as Headron does; checks with no relative path carry no SARIF location
closed_by: receiptexport_test.py, which plants a tampered receipt, a computation receipt, a receipt with no
  commit, an absolute and a `..` path in a check id, diagnostic path:line extraction, DSSE envelope signing, and
  reads back every field each format carries
"""

from __future__ import annotations

import base64
import hashlib
import json
import re
import sys
import tempfile
from pathlib import Path, PurePosixPath
from typing import Any
from urllib.parse import quote

import receiptsign
from receipt import KIND, MAX_RECEIPT_BYTES, canonical, read_receipt, verify_bytes

MAX_ENVELOPE_BYTES = 4 * ((MAX_RECEIPT_BYTES + 2) // 3) + 65536
STATEMENT_TYPE = "https://in-toto.io/Statement/v1"
PREDICATE_TYPE = "https://github.com/HLIntel/Headron/blob/main/docs/SPEC.md"
DSSE_PAYLOAD_TYPE = "application/vnd.in-toto+json"
ATTESTATION_NAMESPACE = "headron-attestation"
SARIF_SCHEMA = "https://json.schemastore.org/sarif-2.1.0.json"
LEVELS = {"FAIL": "error", "NOT RUN": "warning", "SKIP": "note"}
USAGE = (
    "usage: python scripts/receiptexport.py intoto <receipt.json> [--key <private key>] | "
    "sarif <receipt.json> | verify-envelope <envelope.json> --signed-by <id> --trust <file> [--revoked <file>]"
)
_WHY_PATH = re.compile(
    r"(?<![A-Za-z0-9_./:-])([A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+)+\.[A-Za-z0-9]{1,10})(?::([1-9]\d*))?"
)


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


def _safe_physical_location(raw_path: str, line: int | None = None) -> dict[str, Any] | None:
    if not raw_path or ":" in raw_path or "\\" in raw_path:
        return None
    path = PurePosixPath(raw_path)
    if not path.parts or path.is_absolute() or ".." in path.parts:
        return None
    location: dict[str, Any] = {"artifactLocation": {"uri": quote(str(path))}}
    if line is not None and line > 0:
        location["region"] = {"startLine": line}
    return {"physicalLocation": location}


def _location(check_id: str, why: str = "", fallback_paths: tuple[str, ...] = ()) -> list[dict[str, Any]]:
    """Attribute a safe relative path (and line if present) from check_id, diagnostic text, or touched files."""
    _, sep, name = check_id.partition(":")
    if sep:
        stem, line_sep, line_no = name.rpartition(":")
        line = int(line_no) if line_sep and re.fullmatch(r"[0-9]{1,9}", line_no) else None
        target = stem if line is not None else name
        if ":" not in target and ("/" in target or PurePosixPath(target).suffix):
            loc = _safe_physical_location(target, line)
            return [loc] if loc else []
    if why:
        found: list[dict[str, Any]] = []
        seen: set[tuple[str, int | None]] = set()
        for match in _WHY_PATH.finditer(why):
            raw_path = match.group(1)
            line = int(match.group(2)) if match.group(2) else None
            key = (raw_path, line)
            if key not in seen and (loc := _safe_physical_location(raw_path, line)):
                seen.add(key)
                found.append(loc)
                if len(found) == 5:
                    break
        if found:
            return found
    return [loc for raw in fallback_paths[:5] if (loc := _safe_physical_location(raw))]


def _dsse_pae(payload_type: str, payload: bytes) -> bytes:
    return f"DSSEv1 {len(payload_type)} {payload_type} {len(payload)} ".encode("ascii") + payload


def signed_envelope(data: bytes, key: Path) -> tuple[dict[str, Any] | None, list[str]]:
    """Wrap a verified in-toto Statement in a DSSE envelope signed with an SSH key."""
    stmt, findings = statement(data)
    if stmt is None:
        return None, findings

    payload = canonical(stmt)
    pae = _dsse_pae(DSSE_PAYLOAD_TYPE, payload)
    sig, reason = receiptsign._ssh_keygen(["sign", "-f", str(key)], pae, ATTESTATION_NAMESPACE)
    if sig is None:
        return None, [f"not signed: {reason}"]
    # SSHSIG v1 carries the signing public key as its first length-prefixed string.
    wire = base64.b64decode(b"".join(sig.splitlines()[1:-1]), validate=True)
    size = int.from_bytes(wire[10:14], "big")
    if not wire.startswith(b"SSHSIG\x00\x00\x00\x01") or not 0 < size <= len(wire) - 14:
        return None, ["invalid SSH signature"]
    keyid = hashlib.sha256(wire[14 : 14 + size]).hexdigest()
    return {
        "payloadType": DSSE_PAYLOAD_TYPE,
        "payload": base64.b64encode(payload).decode("ascii"),
        "signatures": [{"keyid": keyid, "sig": base64.b64encode(sig).decode("ascii")}],
    }, []


def verify_envelope(envelope_bytes: bytes, signed_by: str, trust: Path, revoked: Path | None = None) -> list[str]:
    """Verify a signed DSSE envelope and the execution receipt inside its Statement predicate."""
    try:
        if len(envelope_bytes) > MAX_ENVELOPE_BYTES:
            return ["DSSE envelope exceeds size limit"]
        envelope = json.loads(envelope_bytes)
        payload = base64.b64decode(envelope["payload"], validate=True)
        sigs = envelope["signatures"]
        if envelope.get("payloadType") != DSSE_PAYLOAD_TYPE or not isinstance(sigs, list) or len(sigs) != 1:
            return ["invalid DSSE envelope shape"]
        sig = base64.b64decode(sigs[0]["sig"], validate=True)
    except (KeyError, TypeError, ValueError, RecursionError):
        return ["malformed DSSE envelope"]

    with tempfile.TemporaryDirectory() as folder:
        signature = Path(folder) / "statement.sig"
        signature.write_bytes(sig)
        findings = receiptsign.verify_detached(
            _dsse_pae(DSSE_PAYLOAD_TYPE, payload), signature, signed_by, trust, revoked, ATTESTATION_NAMESPACE
        )
    if findings:
        return findings
    try:
        stmt = json.loads(payload)
        if (
            not isinstance(stmt, dict)
            or stmt.get("_type") != STATEMENT_TYPE
            or stmt.get("predicateType") != PREDICATE_TYPE
        ):
            return ["envelope payload is not a Headron in-toto Statement"]
        expected, findings = statement(canonical(stmt["predicate"]))
        if expected is None:
            return findings
        return [] if stmt.get("subject") == expected["subject"] else ["statement subject differs from receipt"]
    except (KeyError, TypeError, ValueError, RecursionError):
        return ["malformed in-toto Statement in envelope"]


def sarif(data: bytes) -> tuple[dict[str, Any] | None, list[str]]:
    """A SARIF 2.1.0 log: one rule per check, one result per check that did not PASS."""
    receipt, findings = _verified(data)
    if receipt is None:
        return None, findings
    checks = receipt["checks"]
    touched = tuple(
        str(row["path"]) for row in receipt.get("files_touched") or [] if isinstance(row, dict) and row.get("path")
    )
    results = [
        {
            "ruleId": check["id"],
            "level": LEVELS[check["state"]],
            "message": {"text": f"{check['state']}: {check['why']}" if check.get("why") else check["state"]},
            "locations": _location(check["id"], check.get("why") or "", touched),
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
    if len(argv) in (6, 8) and argv[0] == "verify-envelope" and argv[2] == "--signed-by" and argv[4] == "--trust":
        revoked = Path(argv[7]) if len(argv) == 8 and argv[6] == "--revoked" else None
        if len(argv) == 8 and revoked is None:
            print(USAGE, file=sys.stderr)
            return 2
        try:
            with Path(argv[1]).open("rb") as stream:
                env_findings = verify_envelope(stream.read(MAX_ENVELOPE_BYTES + 1), argv[3], Path(argv[5]), revoked)
        except OSError:
            print("FAIL  cannot read envelope", file=sys.stderr)
            return 1
        for finding in env_findings:
            print(f"FAIL  {finding}", file=sys.stderr)
        if not env_findings:
            print("ok    envelope verified")
        return 1 if env_findings else 0
    signing = len(argv) == 4 and argv[0] == "intoto" and argv[2] == "--key" and bool(argv[3])
    if not signing and (len(argv) != 2 or argv[0] not in ("intoto", "sarif")):
        print(USAGE, file=sys.stderr)
        return 2
    try:
        data = read_receipt(Path(argv[1]))
    except OSError:
        print("FAIL  cannot read receipt", file=sys.stderr)
        return 1
    if signing:
        export, findings = signed_envelope(data, Path(argv[3]))
    else:
        export, findings = (statement if argv[0] == "intoto" else sarif)(data)
    if export is None:
        for finding in findings:
            print(f"FAIL  {finding}", file=sys.stderr)
        return 1
    sys.stdout.write(canonical(export).decode() + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
