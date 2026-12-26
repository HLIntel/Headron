"""Headronist verification receipt v1: self-verifying record aligned with Headron receipt semantics.

Stdlib-only so worker runtimes and offline agents can verify any receipt from its own bytes.
"""
import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

SCHEMA = 1
KIND = "headronist.receipt"
STATES = ("PASS", "FAIL", "NOT RUN", "SKIP")
VERDICTS = ("PASS", "FAIL", "NOT RUN")
_HEX64 = re.compile(r"^[0-9a-f]{64}$")
_EVIDENCE_EXCLUDE = frozenset(("duration_ms", "evidence_digest"))
# Headronist proves the design surface; Headron Core proves the code change. One home for that handoff.
CORE_HANDOFF = (
    "Headronist checks the design surface. To verify the code change itself, use Headron Core: "
    "pip install headron, then headron verify --receipt verify.json "
    "(https://github.com/HLIntel/Headron)."
)


def canonical_json(payload):
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("utf-8")


def digest_json(payload):
    return hashlib.sha256(canonical_json(payload)).hexdigest()


def check_evidence_digest(position, input_digest, policy_digest, check):
    stripped = {k: v for k, v in check.items() if k not in _EVIDENCE_EXCLUDE}
    return digest_json({
        "position": position,
        "input_digest": input_digest,
        "policy_digest": policy_digest,
        "check": stripped,
    })


def verdict_from_checks(checks):
    counts = {state: 0 for state in STATES}
    for item in checks:
        state = item.get("state")
        if state not in counts:
            return "FAIL", counts
        counts[state] += 1
    if counts["FAIL"] > 0:
        return "FAIL", counts
    if counts["NOT RUN"] > 0 or counts["SKIP"] > 0 or counts["PASS"] == 0:
        return "NOT RUN", counts
    return "PASS", counts


def build_receipt(input_digest, policy_digest, checks, metadata=None):
    if not _HEX64.fullmatch(input_digest or ""):
        raise ValueError("input_digest must be a 64-char sha256 hex string")
    if policy_digest is not None and not _HEX64.fullmatch(policy_digest):
        raise ValueError("policy_digest must be sha256 hex or null")
    if not isinstance(checks, list) or not checks:
        raise ValueError("checks must be a non-empty list")

    sealed_checks = []
    for idx, item in enumerate(checks):
        row = dict(item)
        if not isinstance(row.get("id"), str) or not row["id"]:
            raise ValueError(f"checks[{idx}] missing non-empty id")
        if row.get("state") not in STATES:
            raise ValueError(f"checks[{idx}] invalid state")
        row["evidence_digest"] = check_evidence_digest(idx, input_digest, policy_digest, row)
        sealed_checks.append(row)

    verdict, counts = verdict_from_checks(sealed_checks)
    if policy_digest is None and verdict == "PASS":
        verdict = "NOT RUN"

    body = {
        "schema": SCHEMA,
        "kind": KIND,
        "input_digest": input_digest,
        "policy_digest": policy_digest,
        "checks": sealed_checks,
        "counts": counts,
        "verdict": verdict,
    }
    if metadata:
        for key in ("repo", "commit", "target", "mode"):
            if key in metadata and metadata[key] is not None:
                body[key] = metadata[key]
    body["receipt_id"] = digest_json(body)
    return body


def _exact_int(value):
    """JSON integers only: Python's bool is an int, and true == 1."""
    return type(value) is int


def _nonempty_str(value):
    return isinstance(value, str) and bool(value)


def verify_receipt(receipt):
    findings = []
    if not isinstance(receipt, dict):
        return {"ok": False, "findings": ["receipt must be a JSON object"]}
    required = ("schema", "kind", "receipt_id", "input_digest", "policy_digest", "checks", "counts", "verdict")
    for field in required:
        if field not in receipt:
            findings.append(f"missing required field: {field}")
    if not _exact_int(receipt.get("schema")) or receipt.get("schema") != SCHEMA:
        findings.append("unsupported receipt schema")
    if receipt.get("kind") != KIND:
        findings.append("unexpected receipt kind")
    if not isinstance(receipt.get("receipt_id"), str) or not _HEX64.fullmatch(receipt["receipt_id"]):
        findings.append("invalid receipt_id")
    input_digest = receipt.get("input_digest", "")
    policy_digest = receipt.get("policy_digest")
    if not isinstance(input_digest, str) or not _HEX64.fullmatch(input_digest):
        findings.append("invalid input_digest")
    if policy_digest is not None and (not isinstance(policy_digest, str) or not _HEX64.fullmatch(policy_digest)):
        findings.append("invalid policy_digest")

    checks = receipt.get("checks")
    if not isinstance(checks, list) or not checks:
        findings.append("checks must be a non-empty list")
        checks = []
    well_formed = []
    for idx, item in enumerate(checks):
        if not isinstance(item, dict) or not _nonempty_str(item.get("id")) or not _nonempty_str(item.get("state")) or item["state"] not in STATES:
            findings.append(f"checks[{idx}] malformed")
            continue
        well_formed.append(item)
        expected_ev = check_evidence_digest(idx, input_digest, policy_digest, item)
        if item.get("evidence_digest") != expected_ev:
            findings.append(f"checks[{idx}] evidence_digest mismatch")

    # Malformed rows are already findings; derive counts from the rows that can be read.
    expected_verdict, expected_counts = verdict_from_checks(well_formed)
    if policy_digest is None and expected_verdict == "PASS":
        expected_verdict = "NOT RUN"
    counts = receipt.get("counts")
    if not isinstance(counts, dict) or not all(_exact_int(v) for v in counts.values()) or counts != expected_counts:
        findings.append("counts mismatch")
    if receipt.get("verdict") not in VERDICTS or receipt.get("verdict") != expected_verdict:
        findings.append("verdict mismatch")

    body = {k: v for k, v in receipt.items() if k != "receipt_id"}
    if not findings and digest_json(body) != receipt.get("receipt_id"):
        findings.append("receipt_id mismatch")
    elif isinstance(receipt.get("receipt_id"), str) and digest_json(body) != receipt.get("receipt_id"):
        if "receipt_id mismatch" not in findings:
            findings.append("receipt_id mismatch")

    return {"ok": not findings, "verdict": receipt.get("verdict"), "findings": findings}


def main(argv=None):
    parser = argparse.ArgumentParser(description="Verify a Headronist verification receipt")
    parser.add_argument("path", help="Path to receipt JSON or '-' for stdin")
    args = parser.parse_args(argv)
    raw = sys.stdin.read() if args.path == "-" else Path(args.path).read_text(encoding="utf-8")
    result = verify_receipt(json.loads(raw))
    print(json.dumps(result, sort_keys=True, separators=(",", ":")))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
