#!/usr/bin/env python3
"""Receipt loading, validation, and PR comment rendering for the Headron GitHub App."""

from __future__ import annotations

import json
import os
import sys
from collections import Counter
from collections.abc import Callable, Mapping
from pathlib import Path

import receiptexport
from atlascore import atlas, strict_yaml, text_of
from yaml import YAMLError

RECEIPT_CANDIDATES = (
    Path("receipts/verify.json"),
    Path(".headron/receipt.json"),
    Path("receipt.json"),
    Path("receipts/headron.receipt"),
)
REPORT_HEADING = "## HEADRON REPORT"


def load_receipt(tree: Path, head_sha: str, base_sha: str | None) -> tuple[dict | None, str | None]:
    """Reject receipts until their evidence can be bound to the reported head."""
    import receipt

    if not any(
        os.environ.get(key) for key in ("HEADRON_REQUIRE_SIGNED_RECEIPT", "HEADRON_TRUST_FILE", "HEADRON_SIGNER")
    ):
        return None, None  # Verify the actual checkout rather than accepting unbound evidence.
    for rel in RECEIPT_CANDIDATES:
        path = tree / rel
        if not path.is_file():
            continue
        try:
            data = path.read_bytes()
        except OSError as err:
            return None, f"cannot read receipt {rel}: {err}"
        findings = receipt.verify_bytes(data)
        if findings:
            return None, f"receipt {rel} invalid: {'; '.join(findings)}"
        try:
            rec = json.loads(data.decode("utf-8"))
        except Exception as err:
            return None, f"receipt {rel} unparseable: {err}"
        if base_sha and rec.get("base_commit") != base_sha:
            return None, f"receipt base_commit {rec.get('base_commit')} does not match base {base_sha}"
        sig_path = path.with_name(path.name + ".sig")
        trust_file = os.environ.get("HEADRON_TRUST_FILE")
        signer = os.environ.get("HEADRON_SIGNER")
        if trust_file or signer:
            if not trust_file or not signer:
                return None, "receipt signature verification requires both a trust file and signer"
            if not sig_path.is_file():
                return None, f"receipt {rel} signature is missing"
            import receiptsign

            sig_findings = receiptsign.verify_detached(
                data, sig_path, signer, Path(trust_file), None, receiptsign.NAMESPACE
            )
            if sig_findings:
                return None, "; ".join(sig_findings)
        # This receipt format has no head identity. A valid signature and base do
        # not establish that its checks ran on the commit being reported.
        return None, f"receipt {rel} cannot be bound to head {head_sha}: head identity is not supported"
    return None, None


def done_gate_ids(path: Path) -> tuple[str, ...]:
    try:
        policy = strict_yaml(text_of(path), "atlas.yaml")["verification_policy"]
        ids = tuple(gate["id"] for gate in policy["done_set"])
    except (OSError, KeyError, TypeError, ValueError, YAMLError):
        return ()
    if any(not isinstance(gate_id, str) or not gate_id.strip() for gate_id in ids):
        return ()
    if len(set(ids)) != len(ids) or not ids:
        return ()
    return (*ids, "unpushed_bound", "upstream_bound", "hooks_active")


def complete_rows(verify: dict, expected: tuple[str, ...] | None) -> bool:
    rows = verify.get("rows")
    if not isinstance(rows, list) or not rows:
        return False
    ids: set[str] = set()
    counts: Counter[str] = Counter()
    for row in rows:
        if not isinstance(row, dict):
            return False
        gate_id, verdict = row.get("id"), row.get("verdict")
        if not isinstance(gate_id, str) or not gate_id.strip() or gate_id in ids or verdict not in ("PASS", "REUSED"):
            return False
        ids.add(gate_id)
        counts[verdict] += 1
    tally = verify["tally"]
    return (
        (expected is None or ids == set(expected))
        and counts["PASS"] == tally.get("PASS", 0)
        and counts["REUSED"] == tally.get("REUSED", 0)
    )


def comment_markdown(report: dict) -> str:
    """HEADRON REPORT body for the pull request."""
    files = report.get("changed_files") or []
    gates = report.get("required_gates") or []
    blocked = "blocked" if not report["merge_allowed"] else "allowed"
    agent = report.get("agent") or {}
    lines = [
        REPORT_HEADING,
        "",
        f"**Verdict:** {report['verdict']}",
        f"**Merge:** {blocked}",
        f"**Agent:** `{agent.get('agent', 'unknown')}` (runtime `{agent.get('runtime', 'unknown')}`)",
        "",
        "### Changed files",
    ]
    lines += [f"- `{f}`" for f in files[:50]] or ["- _(none)_"]
    if len(files) > 50:
        lines.append(f"- … and {len(files) - 50} more")
    lines += ["", "### Required gates"]
    lines += [f"- `{g}`" for g in gates] or ["- _(none declared)_"]
    lines += ["", f"_Contract v{atlas().get('version')} · posted by Headron CI._"]
    return "\n".join(lines) + "\n"


def _is_our_report(comment: Mapping) -> bool:
    bot = (comment.get("user") or {}).get("type") == "Bot"
    return bot and (comment.get("body") or "").startswith(REPORT_HEADING)


def post_pr_comment(call: Callable, work: Mapping, report: dict) -> None:
    """Post or update the HEADRON REPORT receipt summary comment on the pull request.

    ONLY A BOT'S COMMENT THAT OPENS WITH THE HEADING IS OURS TO REWRITE: a person who quoted a report had their own
    comment replaced by the next run."""
    pr_number = work.get("pr")
    if not pr_number:
        return
    body = report.get("comment_markdown") or ""
    if not body:
        return
    try:
        comments = call("GET", f"/repos/{work['repo']}/issues/{pr_number}/comments?per_page=100")
        existing = next((c for c in (comments if isinstance(comments, list) else []) if _is_our_report(c)), None)
        if existing and existing.get("id"):
            call("PATCH", f"/repos/{work['repo']}/issues/comments/{existing['id']}", {"body": body})
        else:
            call("POST", f"/repos/{work['repo']}/issues/{pr_number}/comments", {"body": body})
    except Exception as exc:
        sys.stderr.write(f"githubreceipt: comment post failed: {exc}\n")


def metrics_record(report: dict) -> dict:
    """Minimal metrics a future dashboard reads: counts, blocked, agent."""
    tally = (report.get("verify") or {}).get("tally") or {}
    passed = int(tally.get("PASS") or 0) + int(tally.get("REUSED") or 0)
    failed = int(tally.get("FAIL") or 0)
    not_run_count = int(tally.get("NOT RUN") or 0)
    return {
        "schema": 1,
        "kind": "headron_verification",
        "atlas_version": str(atlas().get("version")),
        "verifications": passed + failed + not_run_count,
        "pass": passed,
        "fail": failed,
        "not_run": not_run_count,
        "blocked": not report["merge_allowed"],
        "verdict": report["verdict"],
        "agent": (report.get("agent") or {}).get("agent"),
        "runtime": (report.get("agent") or {}).get("runtime"),
    }


def _escape_annotation(text: str) -> str:
    return text.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")


def action_annotations(rec: Mapping) -> list[str]:
    """Emit GitHub workflow ::error/::warning lines for non-passing receipt checks."""
    touched = tuple(str(r["path"]) for r in rec.get("files_touched") or [] if isinstance(r, dict) and r.get("path"))
    out: list[str] = []
    for check in rec.get("checks") or []:
        state = check.get("state")
        if state not in ("FAIL", "NOT RUN"):
            continue
        level = "error" if state == "FAIL" else "warning"
        locs = receiptexport._location(str(check.get("id") or ""), str(check.get("why") or ""), touched)
        meta = ""
        if locs:
            phys = locs[0].get("physicalLocation") or {}
            uri = (phys.get("artifactLocation") or {}).get("uri")
            line = (phys.get("region") or {}).get("startLine")
            parts = ([f"file={uri}"] if uri else []) + ([f"line={line}"] if line else [])
            if parts:
                meta = " " + ",".join(parts)
        why = str(check.get("why") or state)
        out.append(f"::{level}{meta}::Headron {check.get('id')}: {_escape_annotation(why)}")
    return out


def action_summary(rec: Mapping, *, heading: str = "## Headron Verification") -> str:
    """Render a compact Markdown summary (and sticky PR receipt body) for a receipt."""
    counts = rec.get("counts") or {}
    checks = rec.get("checks") or []
    lines = [
        heading,
        "",
        f"**Verdict:** `{rec.get('verdict', 'UNKNOWN')}` · "
        f"PASS {counts.get('PASS', 0)} · FAIL {counts.get('FAIL', 0)} · "
        f"NOT RUN {counts.get('NOT RUN', 0)} · SKIP {counts.get('SKIP', 0)}",
        "",
    ]
    if checks:
        lines += ["| Check | State | Detail |", "| :--- | :--- | :--- |"]
        for c in checks[:40]:
            why = str(c.get("why") or "").replace("|", "\\|").replace("\n", " ")[:100]
            lines.append(f"| `{c.get('id')}` | `{c.get('state')}` | {why} |")
        if len(checks) > 40:
            lines.append(f"| _… {len(checks) - 40} more_ | | |")
        lines.append("")
    rid = str(rec.get("receipt_id") or "")[:12]
    lines.append(f"_Receipt `{rid}` · Verified by [Headron](https://headron.tech)._")
    return "\n".join(lines) + "\n"


def review_surface(rec: Mapping, *, heading: str = "## Headron Review") -> tuple[list[str], str]:
    """A headron.review/1 record as workflow annotations and a Markdown summary: one line per reason."""
    level = {"block": "error", "inconclusive": "warning"}.get(str(rec.get("verdict")))
    notes = (
        [f"::{level}::Headron review: {_escape_annotation(str(r))}" for r in rec.get("reasons") or []] if level else []
    )
    base, head = str(rec.get("base_commit") or "")[:12], str(rec.get("head_commit") or "")[:12]
    lines = [heading, "", f"**Merge verdict:** `{rec.get('verdict', 'unknown')}` · `{base}..{head}`", ""]
    lines += [f"- {str(r).replace(chr(10), ' ')[:200]}" for r in (rec.get("reasons") or [])[:40]]
    lines += ["", f"_Review `{str(rec.get('evidence_digest') or '')[:12]}` · [Headron](https://headron.tech)._"]
    return notes, "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if args in (["-h"], ["--help"]):
        print("usage: python scripts/githubreceipt.py   (-h/--help prints this)")
        return 0
    print("githubreceipt.py: helper module; invoke `mind_verifier.py action` in workflows", file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
