"""`headron review [--base REF] [--checks RECEIPT | --verify] [--receipt PATH] [--json]`: may this branch merge?
`headron review --audit RECORD` refuses a review record edited after it was digested.

A THIN ADAPTER WITH NO ENGINE OF ITS OWN. change.verify (changeproof.py) judges the changed files, a verify receipt
(receipt.py) carries the checks, and this joins the two into one verdict that fails closed:
- block: a finding nobody declared, a FAIL check, or a checks receipt that does not verify
- pass: every invariant held over every file it read, AND a verified checks receipt PASSED for this base, this
  head and these exact bytes
- inconclusive: anything else. A check that did not run, a file nobody read, a receipt for another commit, or no
  checks at all is never a pass.

The record is `headron.review/1`, bound to the base and head commits and the tree's input digest; its
evidence_digest covers every other field, so `verify_record` finds an edited verdict.

proves: the verdict is what the findings and the checks receipt say, and the receipt answers for this tree
does_not_prove: more than each change rule and each check does; that the declared checks are the right ones
closed_by: review_test.py, which plants each verdict in a scratch repository
"""

from __future__ import annotations

import contextlib
import json
import subprocess
import sys
import tempfile
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import changeproof
import receipt
from atlascore import git_run, text_of
from verifyinputs import input_digest

SCHEMA = "headron.review/1"
VERIFY_SECONDS = 3600  # verify's own bound on waiting for a heavy suite's slot
CODES = {"pass": 0, "block": 1, "inconclusive": 2}  # verify's: 1 on a FAIL, 2 when something did not run


def _flag(argv: list[str], name: str) -> str | None:
    if name not in argv:
        return None
    at = argv.index(name) + 1
    if at >= len(argv) or argv[at].startswith("--"):
        raise SystemExit(f"review: {name} needs a value")
    return argv[at]


def judge(findings: Mapping[str, Any], checks: Mapping[str, Any] | None, here: Mapping[str, str]) -> dict[str, Any]:
    """The verdict and its reasons, from change.verify's answer, a parsed checks receipt and this tree. Pure."""
    block: list[str] = []
    open_: list[str] = []
    out = findings.get("output") or {}
    broken = [f for row in (out.get("invariants") or {}).values() for f in row["broken"]]
    block += [f"{f['id']} (line {f['line']}): {f['says']}" for f in broken]
    nothing_judged = bool(out) and not out.get("files") and not out.get("unread")  # e.g. a docs-only change
    if findings.get("status") != "ok" and not broken and not nothing_judged:
        open_ += [f"change check: {ref}" for ref in findings.get("evidence_refs") or ("it did not answer",)]
    if checks is None:
        open_.append("no checks: pass --checks <verify receipt> or --verify")
    else:
        block += [f"checks receipt: {f}" for f in checks.get("findings") or ()]
        for key in ("base_commit", "head_commit", "input_digest"):
            if not checks.get("findings") and checks.get(key) != here[key]:
                open_.append(f"checks receipt answers for another {key.replace('_', ' ')}")
        if not checks.get("checks") and not checks.get("findings"):
            open_.append("checks receipt contains no checks")
        for check in checks.get("checks") or ():
            state = receipt.check_state(check.get("state"))
            if state == "FAIL":
                block.append(f"check {check['id']} FAILED")
            elif state != "PASS":
                open_.append(f"check {check['id']} {state}: {check.get('why') or 'no reason given'}")
    return {"verdict": "block" if block else "inconclusive" if open_ else "pass", "reasons": block + open_}


def read_checks(path: Path, base: str, root: Path) -> dict[str, Any]:
    """A verify receipt with its own findings and its base resolved to this branch's merge base."""
    data = receipt.read_receipt(path)
    parsed = receipt.parse_receipt(data)
    record = parsed if isinstance(parsed, dict) else {}
    found = receipt.verify_bytes(data) if isinstance(parsed, dict) else [parsed]
    if found or record.get("kind") != receipt.KIND:
        return {"findings": found or ["expected a verification receipt"]}
    held = str(record.get("base_commit") or "")
    merged = git_run(root, "merge-base", "--", held, "HEAD") if held else None
    if merged is not None and not merged.returncode and merged.stdout.strip() == base:
        held = base  # verify was given a ref, such as origin/main; it answers for this branch's merge base
    return {**record, "base_commit": held, "findings": found}


def run_checks(base: str, root: Path) -> Path:
    """`headron verify --base <merge base> --receipt <file>` now, its report kept off this command's output."""
    to = Path(tempfile.mkdtemp(prefix="headron-review-")) / "verify.json"
    cli = Path(__file__).with_name("atlas_cli.py")
    with contextlib.suppress(subprocess.TimeoutExpired):  # no receipt then: no checks, so never a pass
        subprocess.run(  # its exit is the receipt's verdict, read from the file
            [sys.executable, str(cli), "verify", "--base", base, "--receipt", str(to)],
            cwd=root,
            capture_output=True,
            check=False,
            timeout=VERIFY_SECONDS,
        )
    return to


def record(findings: Mapping[str, Any], checks: Mapping[str, Any] | None, here: Mapping[str, str]) -> dict[str, Any]:
    out = findings.get("output") or {}
    rows = (out.get("invariants") or {}).values()
    body = {
        "schema": SCHEMA,
        "command": "review",
        **here,
        "policy_digest": ((checks or {}).get("policy") or {}).get("digest"),
        "checks_receipt": (checks or {}).get("receipt_id"),
        "findings": [f for row in rows for f in row["broken"]],
        "declared": [f for row in rows for f in row["declared"]],
        "unread": list(out.get("unread") or ()),
        "checks": [{"id": c["id"], "state": c["state"]} for c in (checks or {}).get("checks") or ()],
        **judge(findings, checks, here),
    }
    return body | {"evidence_digest": receipt.digest(body)}


def verify_record(found: Mapping[str, Any]) -> list[str]:
    """Why a review record cannot be trusted: a wrong schema, or a field changed after it was digested."""
    if found.get("schema") != SCHEMA:
        return [f"schema is not {SCHEMA}"]
    body = {k: v for k, v in found.items() if k != "evidence_digest"}
    return [] if receipt.digest(body) == found.get("evidence_digest") else ["evidence_digest does not match the record"]


def main(argv: list[str]) -> int:
    if audited := _flag(argv, "--audit"):  # a record someone handed over: is it the one that was digested?
        try:
            held = json.loads(text_of(Path(audited)))
        except (OSError, ValueError) as error:
            held = {"unreadable": str(error)}
        found = verify_record(held if isinstance(held, dict) else {})
        print("\n".join(found) or f"{audited}: intact")
        return 1 if found else 0
    root = Path.cwd()
    named, given = _flag(argv, "--base"), _flag(argv, "--checks")
    try:
        root, base = changeproof.asked({"root": root, "base": named})
    except changeproof.FAULTS as error:
        print(f"review: inconclusive: {error}")
        return CODES["inconclusive"]
    here = {
        "base_commit": base,
        "head_commit": git_run(root, "rev-parse", "HEAD").stdout.strip(),
        "input_digest": input_digest(root),
    }
    findings = changeproof.ChangeVerify().run({"root": str(root), "base": base}).to_dict()
    path = Path(given) if given else run_checks(base, root) if "--verify" in argv else None
    checks = read_checks(path, base, root) if path and path.is_file() else None
    review = record(findings, checks, here)
    if out := _flag(argv, "--receipt"):
        Path(out).write_text(json.dumps(review, indent=2) + "\n", encoding="utf-8")
    if "--json" in argv:
        print(json.dumps(review, indent=2))
    else:
        print(f"review: {review['verdict']} ({base[:12]}..{here['head_commit'][:12]})")
        for reason in review["reasons"]:
            print(f"  {reason}")
    return CODES[review["verdict"]]
