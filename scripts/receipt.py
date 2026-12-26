#!/usr/bin/env python3
"""Headron receipt v2: one verify run as a record that verifies from its own bytes.

WHY (receipt v1). A verify run's verdict lived in the terminal and in a marker inside .git, which nothing
outside this clone could read or re-check. A receipt is the same verdict as data: the base commit the policy
was read from, the tree the checks ran over, each check's state, and the verdict those states give. This is
the ONE mapping from states to a verdict and the ONE checker of a receipt. It is stdlib only, so a receipt is
verified from its bytes with no repository at hand.

WHY (v2). receipt_id said the receipt was not edited, but not that a check belongs where it sits: a check row
lifted from another run, or moved to another position, made a receipt whose id the writer simply recomputed. Each
v2 check carries `evidence_digest`, binding it to its position, the tree digest and the pinned policy digest; the
verifier recomputes every one and refuses a mismatch or a missing one. A v1 receipt still verifies under v1 rules.

STATES. PASS, FAIL, NOT RUN, SKIP. A verdict is PASS only with at least one PASS and no FAIL, NOT RUN, or SKIP;
SKIP is counted apart and makes the verdict incomplete. A verdict this module does not recognise is a FAIL finding.
INTEGRITY, NOT AUTHENTICITY. receipt_id detects an edited receipt; it does not prove who wrote it. The optional
detached signature in receiptsign.py does that, and leaves these bytes and this check as they are.

  headron receipt verify <file>     exit 0 when intact; 1 with each finding printed
  headron receipt sign <file> --key <private key>     write <file>.sig
  headron receipt verify <file> --signed-by <identity> --trust <file> [--revoked <file>]
                                    also check who signed, and that the key is not revoked

SCHEMA 2, COMPUTATION RECEIPTS. `provenance` says whether this record is an execution ("fresh") or a
content-cache replay of one ("reused"), inside receipt_id so a reused answer cannot pass as fresh. A v1
computation receipt predates the field and still verifies; it claims neither way.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import math
import re
import sys
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, NotRequired, TypedDict

RECEIPT_SCHEMA = 2
RECEIPT_SCHEMAS = (1, 2)
KIND = "headron.receipt"
COMPUTATION_KIND = "headron.computation_receipt"
DESIGN_KIND = "headronist.receipt"
# Schema 2 (computation receipts only) adds `provenance`: "fresh" for a run that executed, "reused" for an
# answer served from the content cache. A v1 computation receipt carries no provenance and still verifies
# as v1: a record that cannot say it was reused is read as a record that does not say either way.
COMPUTATION_SCHEMA = 2
PROVENANCE = ("fresh", "reused")
STATES = ("PASS", "FAIL", "NOT RUN", "SKIP")
# A module's receipt kind -> the file that publishes `verify_receipt(receipt) -> {"findings": [...]}` for it. A module
# registers here, so this file, which everything reads, imports nothing that reads it.
MODULE_VERIFIERS = {DESIGN_KIND: "integrations/headronist/headronist/receipt.py"}
_LOADED: dict[str, Any] = {}
COMPUTATION_STATUSES = ("ok", "unknown", "refused", "error")


def _is_sha_hex(value: object, length: int) -> bool:
    return isinstance(value, str) and re.fullmatch(rf"[0-9a-f]{{{length}}}", value) is not None


class Policy(TypedDict):
    source: str
    digest: str | None


class Check(TypedDict):
    id: str
    state: str
    name: NotRequired[str]
    duration_ms: NotRequired[int]
    why: NotRequired[str]
    evidence_digest: NotRequired[str]


class ReceiptBody(TypedDict):
    """What is hashed into `receipt_id`: tools/receipt.schema.json, as a type."""

    schema: int
    kind: str
    base_commit: str | None
    policy: Policy
    input_digest: str
    checks: list[Check]
    counts: dict[str, int]
    verdict: str
    repo: NotRequired[str | None]
    branch: NotRequired[str | None]
    head_commit: NotRequired[str | None]
    files_touched: NotRequired[list[dict[str, Any]]]
    diff_summary: NotRequired[str]
    failure_ids: NotRequired[list[str]]


class Receipt(ReceiptBody):
    receipt_id: str


REQUIRED = ("receipt_id", "base_commit", "policy", "input_digest", "checks", "counts", "verdict")
OPTIONAL = ("repo", "branch", "head_commit", "files_touched", "diff_summary", "failure_ids")
ALLOWED = frozenset((*REQUIRED, "schema", "kind", *OPTIONAL))
CHECK_KEYS = frozenset(("id", "name", "state", "why", "duration_ms"))
CHECK_KEYS_V2 = CHECK_KEYS | {"evidence_digest"}
EVIDENCE_EXCLUDES = frozenset(("duration_ms", "evidence_digest"))
FILE_TOUCHED_KEYS = frozenset(("path", "change_class", "lines_added", "lines_removed"))
FINDING_WHY_CAP = 200
MAX_RECEIPT_BYTES = 4 << 20


def _reject_nonfinite(token: str) -> Any:
    raise ValueError(f"non-finite JSON number {token!r}")


def _finite_float(token: str) -> float:
    """`1e999` is valid JSON that Python reads as infinity: refuse it as a finding, never let canonical() raise."""
    value = float(token)
    if not math.isfinite(value):
        _reject_nonfinite(token)
    return value


def _non_bool_int(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def _optional_fields_error(receipt: dict) -> str | None:
    head = receipt.get("head_commit")
    if "head_commit" in receipt and head is not None and not (_is_sha_hex(head, 40) or _is_sha_hex(head, 64)):
        return "head_commit is not a commit hash or null"
    if "repo" in receipt and receipt["repo"] is not None and not isinstance(receipt["repo"], str):
        return "repo is not a string or null"
    if "branch" in receipt and receipt["branch"] is not None and not isinstance(receipt["branch"], str):
        return "branch is not a string or null"
    if "diff_summary" in receipt and not isinstance(receipt["diff_summary"], str):
        return "diff_summary is not a string"
    if "failure_ids" in receipt and (
        not isinstance(receipt["failure_ids"], list) or not all(isinstance(f, str) for f in receipt["failure_ids"])
    ):
        return "failure_ids is not an array of strings"
    if "files_touched" in receipt:
        files = receipt["files_touched"]
        if not isinstance(files, list):
            return "files_touched is not an array"
        for item in files:
            if (
                not isinstance(item, dict)
                or not set(item) <= FILE_TOUCHED_KEYS
                or not isinstance(item.get("path"), str)
                or not item["path"]
                or ("change_class" in item and not isinstance(item["change_class"], str))
                or ("lines_added" in item and not _non_bool_int(item["lines_added"]))
                or ("lines_removed" in item and not _non_bool_int(item["lines_removed"]))
            ):
                return "files_touched item is invalid"
    return None


def _check_error(check: object, keys: frozenset[str]) -> str | None:
    """One check row against its fields: execution and computation receipts share this shape."""
    if not isinstance(check, dict) or not {"id", "state"} <= set(check) <= keys:
        return "check fields are invalid"
    if not isinstance(check["id"], str) or not check["id"] or check["state"] not in STATES:
        return "check id or state is invalid"
    if "why" in check and not isinstance(check["why"], str):
        return "check why is not a string"
    if "name" in check and not isinstance(check["name"], str):
        return "check name is not a string"
    if "duration_ms" in check and not _non_bool_int(check["duration_ms"]):
        return "check duration_ms must be a nonnegative integer"
    return None


def _shape_error(receipt: dict) -> str | None:
    """Check schema 1 or 2 with the standard library, including nested fields. Schema 2 adds one required field
    per check, `evidence_digest`; schema 1 has none. `verify_bytes` settled kind, schema and missing fields."""
    keys = set(receipt)
    schema = receipt.get("schema")
    if not keys <= ALLOWED:
        return f"receipt fields do not match schema {schema}"
    check_keys = CHECK_KEYS_V2 if schema == 2 else CHECK_KEYS
    if not _is_sha_hex(receipt["receipt_id"], 64) or not _is_sha_hex(receipt["input_digest"], 64):
        return "receipt_id or input_digest is not a sha256 digest"
    base = receipt["base_commit"]
    # Spelled here, not imported: this file verifies alone. gitobject_test holds the two to one answer.
    if base is not None and not (_is_sha_hex(base, 40) or _is_sha_hex(base, 64)):
        return "base_commit is not a commit hash or null"
    if opt_err := _optional_fields_error(receipt):
        return opt_err
    policy = receipt["policy"]
    if not isinstance(policy, dict) or set(policy) != {"source", "digest"} or policy["source"] != "base":
        return "policy fields or source are invalid"
    if policy["digest"] is not None and not _is_sha_hex(policy["digest"], 64):
        return "policy digest is not a sha256 digest or null"
    checks = receipt["checks"]
    if not isinstance(checks, list):
        return "checks is not an array"
    for check in checks:
        if check_err := _check_error(check, check_keys):
            return check_err
        if schema == 2 and not _is_sha_hex(check.get("evidence_digest"), 64):
            return f"check {check.get('id')!r} has no evidence_digest: schema 2 binds every check to its evidence"
    counts = receipt["counts"]
    if not isinstance(counts, dict) or set(counts) != set(STATES):
        return "counts fields are invalid"
    if any(
        isinstance(value, bool)
        or not isinstance(value, (int, float))
        or (isinstance(value, float) and (not math.isfinite(value) or not value.is_integer()))
        or value < 0
        for value in counts.values()
    ):
        return "counts must be nonnegative integers"
    if receipt["verdict"] not in STATES:
        return "verdict is invalid"
    return None


def check_state(verdict: object) -> str:
    """A verify row's verdict as a receipt state. REUSED is a PASS for this tree; anything unrecognised is a FAIL."""
    if verdict in ("PASS", "REUSED"):
        return "PASS"
    return verdict if verdict in STATES else "FAIL"


def verdict_of(states: list[str]) -> str:
    """FAIL on any FAIL; NOT RUN on any NOT RUN or SKIP, or on no checks; else PASS."""
    if any(state not in STATES or state == "FAIL" for state in states):
        return "FAIL"
    if "NOT RUN" in states or "SKIP" in states or "PASS" not in states:
        return "NOT RUN"
    return "PASS"


def canonical(obj: object) -> bytes:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), default=str, allow_nan=False).encode("utf-8")


def digest(obj: object) -> str:
    return hashlib.sha256(canonical(obj)).hexdigest()


def json_values(obj: object) -> Any:
    """`obj` as the JSON values its canonical bytes spell: the same digest, and what a JSON peer (the server that
    checks completeness against a pinned policy) recomputes it from. A YAML date is the string it hashed as."""
    return json.loads(canonical(obj))


def evidence_digest(check: Mapping[str, Any], position: int, input_digest: str, policy_digest: str | None) -> str:
    """Schema 2: one check bound to where it sat, the tree it ran over and the policy it was judged by. The
    check's own fields are hashed without its timing and without this digest, so a re-run of one tree gives the
    same value; an edited byte, a check moved to another position, or one copied from another receipt does not.
    tools/receipt.schema.json spells the same rule for a peer that recomputes it."""
    evidence = {key: value for key, value in check.items() if key not in EVIDENCE_EXCLUDES}
    return digest(
        {"position": position, "input_digest": input_digest, "policy_digest": policy_digest, "check": evidence}
    )


def as_check(row: Mapping[str, Any]) -> Check:
    """Any result row (`state` or `verdict`, `id`, optional `why`) as a receipt check. A PASS drops its why, so a
    re-used proof and a fresh one write the same bytes; a non-PASS always says why."""
    raw = row.get("state", row.get("verdict"))
    check: Check = {"id": str(row.get("id", "")), "state": check_state(raw)}
    if isinstance(row.get("name"), str) and row["name"]:
        check["name"] = row["name"]
    if _non_bool_int(row.get("duration_ms")):
        check["duration_ms"] = row["duration_ms"]
    if check["state"] != "PASS":
        check["why"] = str(row.get("why") or f"verdict {raw!r}")[:FINDING_WHY_CAP]
    return check


def repo_slug(remote: str) -> str | None:
    """Normalize an https/ssh git remote URL into owner/repo, stripping credentials and ignoring local paths."""
    raw = remote.strip()
    if raw.startswith("git@") and ":" in raw:
        slug = raw.split(":", 1)[1]
    elif raw.startswith(("https://", "http://", "ssh://")):
        rest = raw.split("://", 1)[1].split("/", 1)
        slug = rest[1] if len(rest) == 2 else ""
    else:
        return None
    slug = slug.removesuffix(".git").strip("/")
    return slug if re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", slug) else None


def verify_context(tree_root: Path, rows: list[dict], changed: list[str]) -> dict[str, Any]:
    """Optional workspace context for hosted chat triage (repo, branch, head, changed files, failures)."""
    import subprocess  # noqa: PLC0415

    def _git(*args: str) -> str:
        done = subprocess.run(["git", *args], cwd=tree_root, capture_output=True, text=True, check=False, timeout=60)
        return done.stdout.strip() if done.returncode == 0 else ""

    ctx: dict[str, Any] = {}
    if slug := repo_slug(_git("remote", "get-url", "origin")):
        ctx["repo"] = slug
    branch = _git("rev-parse", "--abbrev-ref", "HEAD")
    if branch and branch != "HEAD":
        ctx["branch"] = branch
    head = _git("rev-parse", "--verify", "--quiet", "HEAD^{commit}")
    if _is_sha_hex(head, 40) or _is_sha_hex(head, 64):
        ctx["head_commit"] = head
    touched = [{"path": p} for p in changed[:50]]
    if touched:
        ctx["files_touched"] = touched
    failed = list(dict.fromkeys(str(r["id"]) for r in rows if r.get("verdict") == "FAIL" and r.get("id")))
    if failed:
        ctx["failure_ids"] = failed
    return ctx


def build(
    rows: list[dict],
    *,
    base_commit: str | None,
    policy_digest: str | None,
    input_digest: str,
    repo: str | None = None,
    branch: str | None = None,
    head_commit: str | None = None,
    files_touched: list[dict[str, Any]] | None = None,
    diff_summary: str | None = None,
    failure_ids: list[str] | None = None,
) -> Receipt:
    """One receipt from verify rows, optionally enriched with workspace context for chat triage."""
    checks = [as_check(row) for row in rows]
    for position, check in enumerate(checks):
        check["evidence_digest"] = evidence_digest(check, position, input_digest, policy_digest)
    states = [check["state"] for check in checks]
    body: ReceiptBody = {
        "schema": RECEIPT_SCHEMA,
        "kind": KIND,
        "base_commit": base_commit,
        "policy": {"source": "base", "digest": policy_digest},
        "input_digest": input_digest,
        "checks": checks,
        "counts": {state: states.count(state) for state in STATES},
        "verdict": verdict_of(states),
    }
    if repo is not None:
        body["repo"] = repo
    if branch is not None:
        body["branch"] = branch
    if head_commit is not None:
        body["head_commit"] = head_commit
    if files_touched is not None:
        body["files_touched"] = files_touched
    if diff_summary is not None:
        body["diff_summary"] = diff_summary
    if failure_ids is not None:
        body["failure_ids"] = failure_ids
    return {"receipt_id": digest(body), **body}


def build_computation_receipt(
    *,
    program: str,
    version: str,
    inputs: Any,
    outputs: Any,
    status: str,
    checks: Iterable[Mapping[str, Any]] = (),
    evidence_refs: Iterable[str] = (),
    provenance: str = "fresh",
) -> dict:
    """The one computation-receipt producer. Callers pass the rows they already have (`as_check` shape); the
    verdict is derived here, never hand-mapped. No rows: the status is the one check. Raises when status and
    verdict disagree (ok iff PASS), so a contradictory receipt is never written. `provenance` records
    whether THIS receipt is an execution ("fresh") or a cache replay of one ("reused"); it is inside the
    receipt_id, so a reused answer cannot be re-stamped fresh without the digest saying so."""
    if provenance not in PROVENANCE:
        raise ValueError(f"provenance {provenance!r} is not one of {list(PROVENANCE)}")
    rows = [as_check(row) for row in checks] or [
        as_check({"id": f"{program}.status", "state": "PASS" if status == "ok" else "FAIL", "why": f"status {status}"})
    ]
    verdict = verdict_of([row["state"] for row in rows])
    if (status == "ok") != (verdict == "PASS"):
        raise ValueError(f"{program}: status {status!r} contradicts check verdict {verdict}")
    body: dict[str, Any] = {
        "schema": COMPUTATION_SCHEMA,
        "kind": COMPUTATION_KIND,
        "program": str(program),
        "version": str(version),
        "status": str(status),
        "provenance": provenance,
        "input_digest": digest(inputs),
        "output_digest": digest(outputs) if outputs is not None else None,
        "verification": {"verdict": verdict, "checks": rows},
        "evidence_refs": [str(r) for r in evidence_refs],
    }
    return {"receipt_id": digest(body), **body}


def dumps(receipt: Mapping[str, object]) -> str:
    wire = json.dumps(receipt, separators=(",", ":"), ensure_ascii=True, allow_nan=False) + "\n"
    if len(wire) > MAX_RECEIPT_BYTES:  # ASCII makes the character and byte lengths identical.
        raise ValueError(f"receipt exceeds {MAX_RECEIPT_BYTES} bytes")
    return wire


def _unique_pairs(pairs: list[tuple[str, object]]) -> dict:
    result: dict = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON key")
        result[key] = value
    return result


COMPUTATION_REQUIRED = (
    "schema",
    "kind",
    "receipt_id",
    "program",
    "version",
    "status",
    "input_digest",
    "output_digest",
    "verification",
    "evidence_refs",
)


def _computation_shape_error(receipt: dict) -> str | None:
    schema = receipt.get("schema")
    if receipt.get("kind") != COMPUTATION_KIND or isinstance(schema, bool):
        return "computation receipt schema or kind is invalid"
    if schema == COMPUTATION_SCHEMA:
        if set(receipt) != {*COMPUTATION_REQUIRED, "provenance"}:
            return "computation receipt fields do not match schema 2"
        if receipt["provenance"] not in PROVENANCE:
            return "computation receipt provenance is invalid: it must say fresh or reused"
    elif schema == 1:
        # A v1 computation receipt predates provenance: it verifies, and it cannot claim either way.
        if set(receipt) != set(COMPUTATION_REQUIRED):
            return "computation receipt fields do not match schema 1"
    else:
        return "computation receipt schema or kind is invalid"
    if not _is_sha_hex(receipt["receipt_id"], 64) or not _is_sha_hex(receipt["input_digest"], 64):
        return "receipt_id or input_digest is not a sha256 digest"
    if receipt["output_digest"] is not None and not _is_sha_hex(receipt["output_digest"], 64):
        return "output_digest must be a sha256 digest or null"
    if not isinstance(receipt["program"], str) or not receipt["program"].strip():
        return "program is not a non-empty string"
    if not isinstance(receipt["version"], str) or not receipt["version"].strip():
        return "version is not a non-empty string"
    if receipt["status"] not in COMPUTATION_STATUSES:
        return f"status is outside {list(COMPUTATION_STATUSES)}"
    if receipt["status"] == "ok" and receipt["output_digest"] is None:
        return "status is ok but output_digest is null"
    if not isinstance(receipt["verification"], dict):
        return "verification must be an object"
    if not isinstance(receipt["evidence_refs"], list) or any(not isinstance(r, str) for r in receipt["evidence_refs"]):
        return "evidence_refs must be a list of strings"
    return None


def _computation_verdict_findings(receipt: dict) -> list[str]:
    """Schema 2: re-derive the verdict from the check states, as an execution receipt is re-derived, and hold
    status to it (ok iff PASS). A receipt_id recomputed over a contradiction no longer verifies."""
    verification = receipt["verification"]
    if set(verification) != {"verdict", "checks"}:
        return ["verification fields are invalid: schema 2 carries verdict and checks"]
    checks = verification["checks"]
    if not isinstance(checks, list) or not checks:
        return ["verification checks is not a non-empty array"]
    for check in checks:
        if check_err := _check_error(check, CHECK_KEYS):
            return [check_err]
    derived = verdict_of([check["state"] for check in checks])
    findings = []
    if verification["verdict"] != derived:
        findings.append(f"verification verdict {verification['verdict']!r} is not what the checks give ({derived!r})")
    if (receipt["status"] == "ok") != (derived == "PASS"):
        findings.append(f"status {receipt['status']!r} contradicts the checks' verdict {derived!r}")
    return findings


def verify_computation_receipt(receipt: dict) -> list[str]:
    """Check a computation receipt: shape, receipt_id, and for schema 2 the verdict its checks give. A v1
    computation receipt predates the one producer and keeps v1 rules: shape and receipt_id only."""
    shape_err = _computation_shape_error(receipt)
    if shape_err:
        return [shape_err]
    findings = []
    body = {k: v for k, v in receipt.items() if k != "receipt_id"}
    if receipt["receipt_id"] != digest(body):
        findings.append("receipt_id does not match the computation's contents: edited or mis-copied")
    if receipt["schema"] == COMPUTATION_SCHEMA:
        findings.extend(_computation_verdict_findings(receipt))
    return findings


def parse_receipt(data: bytes) -> dict[str, Any] | str:
    """A receipt's object, or why these bytes are not one. ONE strict reader for every receipt kind."""
    if len(data) > MAX_RECEIPT_BYTES:
        return f"receipt exceeds {MAX_RECEIPT_BYTES} bytes"
    try:
        receipt = json.loads(
            data.decode("utf-8"),
            object_pairs_hook=_unique_pairs,
            parse_constant=_reject_nonfinite,
            parse_float=_finite_float,
        )
    except (UnicodeDecodeError, ValueError, RecursionError) as error:
        return f"not a JSON receipt: {error}"
    return receipt if isinstance(receipt, dict) else "receipt must be an object"


def _module_findings(receipt: dict[str, Any]) -> list[str]:
    """A module's receipt by the verifier the module publishes, loaded from its file on the first receipt of that kind."""
    import importlib.util  # noqa: PLC0415 - only a module's receipt needs it

    kind = str(receipt["kind"])
    if kind not in _LOADED:
        source = Path(__file__).resolve().parent.parent / MODULE_VERIFIERS[kind]
        spec = importlib.util.spec_from_file_location(f"receipt_kind_{len(_LOADED)}", source)
        if spec is None or spec.loader is None or not source.is_file():
            return [f"{kind} is verified by {MODULE_VERIFIERS[kind]}, which this install does not have"]
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        _LOADED[kind] = module.verify_receipt
    return _LOADED[kind](receipt)["findings"]


def verify_any(data: bytes) -> list[str]:
    """The findings on a receipt of any registered kind: execution, computation, or a module's. The Obsidian plugin
    reads the same three."""
    receipt = parse_receipt(data)
    if isinstance(receipt, dict) and str(receipt.get("kind")) in MODULE_VERIFIERS:
        return _module_findings(receipt)
    return verify_bytes(data)


def verify_bytes(data: bytes) -> list[str]:
    """Each finding against a receipt's own bytes; an empty list means intact. Reads no repository."""
    receipt = parse_receipt(data)
    if isinstance(receipt, str):
        return [receipt]
    if receipt.get("kind") == COMPUTATION_KIND:
        return verify_computation_receipt(receipt)
    schema = receipt.get("schema")
    if isinstance(schema, bool) or schema not in RECEIPT_SCHEMAS or receipt.get("kind") != KIND:
        return [f"not a {KIND} schema {' or '.join(map(str, RECEIPT_SCHEMAS))} record"]
    missing = [field for field in REQUIRED if field not in receipt]
    if missing:
        return [f"missing field(s): {', '.join(missing)}"]
    shape_error = _shape_error(receipt)
    if shape_error:
        return [shape_error]
    checks = receipt["checks"]
    states = [check["state"] for check in checks]
    findings = []
    body = {key: value for key, value in receipt.items() if key != "receipt_id"}
    if receipt["receipt_id"] != digest(body):
        findings.append("receipt_id does not match the receipt's contents: edited or mis-copied")
    if receipt["counts"] != {state: states.count(state) for state in STATES}:
        findings.append("counts disagree with the checks")
    if receipt["verdict"] != verdict_of(states):
        findings.append(f"verdict {receipt['verdict']!r} is not what the checks give ({verdict_of(states)!r})")
    policy = receipt["policy"] if isinstance(receipt["policy"], dict) else {}
    if schema == 2:
        for position, check in enumerate(checks):
            if check["evidence_digest"] != evidence_digest(
                check, position, receipt["input_digest"], policy.get("digest")
            ):
                findings.append(
                    f"check {position} {check['id']!r}: evidence_digest does not match its evidence "
                    "(edited, moved, or copied from another receipt)"
                )
    if receipt["verdict"] == "PASS" and not policy.get("digest"):
        findings.append("PASS without a pinned policy digest: nothing says which policy it was judged against")
    if receipt["verdict"] == "PASS" and not receipt["base_commit"]:
        findings.append("PASS without a base commit: nothing identifies where the policy was pinned")
    return findings


@dataclass(frozen=True)
class ReceiptSummary:
    """Summary of an execution receipt verified against the receipt integrity rules (schema 1 or 2)."""

    receipt_id: str
    verdict: str
    base_commit: str | None
    policy_digest: str | None
    checks_count: int
    pass_count: int
    fail_count: int
    valid: bool
    timestamp: float

    def to_dict(self) -> dict:
        return asdict(self)


def _marker_path() -> Path:
    """The last verify's marker, resolved lazily so a plain verify never loads safeedit."""
    from safeedit import _git_path  # noqa: PLC0415

    return _git_path("headron-last-verify.json")


def read_marker(path: Path) -> dict | None:
    """The last verify's record, or None when the file is not one. Its readers trust this shape, so it is checked once.

    A record that contradicts itself is not one (3.69.0): a verdict verify never writes, a PASS over a nonzero exit,
    or an `exit` its own rows do not add up to."""
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, RecursionError):
        return None
    if not isinstance(doc, dict) or not isinstance(doc.get("measured_at"), int | float | None):
        return None
    if any(not isinstance(doc.get(key), str | None) for key in ("base", "policy_digest", "input_digest")):
        return None
    rows = doc.setdefault("rows", [])
    shaped = isinstance(rows, list) and all(
        isinstance(row, dict)
        and isinstance(row.get("id"), str)
        and row.get("verdict") in (*STATES, "REUSED")
        and type(code := row.get("exit")) in (int, type(None))
        and not (code and check_state(row["verdict"]) == "PASS")
        and isinstance(row.get("inputs"), list | None)
        for row in rows
    )
    if not shaped:
        return None
    if "exit" in doc:  # absent from a record written by hand; verify always writes it
        want = {"PASS": 0, "FAIL": 1, "NOT RUN": 2}[verdict_of([check_state(row["verdict"]) for row in rows])]
        if type(doc["exit"]) is not int or doc["exit"] != want:
            return None
    return doc


def _load_last_verify_receipt(seen: set[str], records: list[dict]) -> None:
    with contextlib.suppress(OSError):
        last_v = _marker_path()
        if (d := read_marker(last_v)) and (rows := d["rows"]):
            # NO PLACEHOLDER DIGESTS: a field the run did not record stays empty, so the entry reads invalid.
            built = build(
                rows,
                base_commit=d.get("base"),
                policy_digest=d.get("policy_digest"),
                input_digest=d.get("input_digest") or "",
            )
            if (rid := built["receipt_id"]) not in seen:
                cnt, pol = built.get("counts") or {}, built.get("policy") or {}
                valid = len(verify_bytes(canonical(built))) == 0
                records.append(
                    ReceiptSummary(
                        rid,
                        built["verdict"],
                        built["base_commit"],
                        pol.get("digest", ""),
                        len(built.get("checks", [])),
                        int(cnt.get("PASS", 0)),
                        int(cnt.get("FAIL", 0)),
                        valid,
                        last_v.stat().st_mtime,  # when it was measured: reading an old verdict must not freshen it
                    ).to_dict()
                )
                seen.add(rid)


def gather_receipts(limit: int = 20) -> list[dict]:
    """The receipts on record: today the last verify's, the one that says what is true now."""
    records: list[dict] = []
    seen: set[str] = set()
    # The last verdict leads: a limit must never cut off the one receipt that says what is true now.
    _load_last_verify_receipt(seen, records)
    return records[:limit]


USAGE = (
    "usage: headron receipt snapshot   (one-screen background brain: totals, pass rate, touched files, open gates)\n"
    "       headron receipt features <file>   (verified check-pattern vector as JSON)\n"
    "       headron receipt benchmark <file> [...]   (compare hashed vectors against exact check-set similarity)\n"
    "       headron receipt verify <file> [--expect-id <sha256>] [--expect-verdict <state>] [--signed-by <identity> --trust <file> [--revoked <file>]]\n"
    "       headron receipt sign <file> --key <private key>   (-h/--help prints this)"
)


def _signing_options(argv: list[str]) -> dict[str, str] | None:
    """The options a command takes, or None when the command line is not one of the two in USAGE."""
    if len(argv) < 2 or argv[0] not in ("verify", "sign"):
        return None
    pairs = argv[2:]
    if len(pairs) % 2:
        return None
    options = dict(zip(pairs[::2], pairs[1::2], strict=True))
    signer = {"--signed-by", "--trust"}
    if len(options) != len(pairs) // 2:
        return None
    if argv[0] == "sign":
        return options if options.keys() == {"--key"} else None
    if "--expect-id" in options and not _is_sha_hex(options["--expect-id"], 64):
        return None
    if options.get("--expect-verdict", "PASS") not in ("PASS", "FAIL", "NOT RUN"):
        return None
    keys = options.keys() - {"--expect-id", "--expect-verdict"}
    return options if keys in (set(), signer, signer | {"--revoked"}) else None


def read_receipt(path: Path) -> bytes:
    """Keep one excess byte so verify_bytes can distinguish oversize input from a valid prefix."""
    with path.open("rb") as stream:
        return stream.read(MAX_RECEIPT_BYTES + 1)


def _findings(command: str, path: Path, data: bytes, options: dict[str, str]) -> list[str]:
    """Only the signing paths load receiptsign, so a plain verify stays this one file."""
    import receiptsign  # noqa: PLC0415

    if command == "sign":
        return receiptsign.sign(path, Path(options["--key"]), data=data)
    revoked = Path(options["--revoked"]) if "--revoked" in options else None
    return receiptsign.verify_signed(path, options["--signed-by"], Path(options["--trust"]), revoked, data=data)


def snapshot(top_files: int = 10) -> dict:
    """The last verify's rows collapsed into one record a chat reads in a single call: totals, pass rate,
    the most-touched files, and the gates still open (FAIL / NOT RUN / SKIP).

    THE BACKGROUND BRAIN. A chat asked "where are we?" would otherwise parse every raw row; this is the
    one-screen answer. It reads the same marker `gather_receipts` does, so it is the current truth, never a
    freshened old verdict. A missing marker is an empty snapshot, not an error — no run is a real state."""
    marker = _marker_path()
    if not marker.is_file():
        return {
            "schema": 1,
            "command": "receipt snapshot",
            "measured_at": None,
            "total_checks": 0,
            "pass_rate": 0.0,
            "top_touched_files": [],
            "open_gates": [],
            "note": "no verify on record",
        }
    if data := read_marker(marker):
        rows = data["rows"]
        tally = Counter(str(r.get("verdict")) for r in rows)
        total = len(rows)
        passed = tally.get("PASS", 0) + tally.get("REUSED", 0)
        files: Counter[str] = Counter()
        for row in rows:
            rid = str(row.get("id") or "")
            if ":" in rid:  # a per-target gate id names its file after the colon
                files[rid.split(":", 1)[1]] += 1
            for name in row.get("inputs") or []:
                files[str(name)] += 1
        open_gates = [
            {"id": r.get("id"), "verdict": r.get("verdict"), "why": r.get("why")}
            for r in rows
            if r.get("verdict") in ("FAIL", "NOT RUN", "SKIP")
        ]
        return {
            "schema": 1,
            "command": "receipt snapshot",
            "measured_at": data.get("measured_at") or marker.stat().st_mtime,
            "contract": data.get("contract"),
            "total_checks": total,
            "pass": tally.get("PASS", 0),
            "reused": tally.get("REUSED", 0),
            "fail": tally.get("FAIL", 0),
            "not_run": tally.get("NOT RUN", 0) + tally.get("SKIP", 0),
            "pass_rate": round(passed / total, 4) if total else 0.0,
            "top_touched_files": files.most_common(top_files),
            "open_gates": open_gates,
        }
    return {
        "schema": 1,
        "command": "receipt snapshot",
        "measured_at": None,
        "total_checks": 0,
        "pass_rate": 0.0,
        "top_touched_files": [],
        "open_gates": [],
        "note": "unreadable marker",
    }


def _features(body: Mapping[str, Any]) -> dict:
    """Fixed-width check-pattern embedding for retrieval. Only called after integrity verification."""
    verification = body
    if body["kind"] == COMPUTATION_KIND:
        verification = body["verification"] if body["schema"] == 2 else {}
    vector = [0] * 64
    for check in verification.get("checks", []):
        slot = hashlib.sha256(canonical([check["id"], check["state"]])).digest()[0] % len(vector)
        vector[slot] += 1
    return {
        "encoding": "headron.check_histogram.v1",
        "receipt_id": body["receipt_id"],
        "kind": body["kind"],
        "verdict": verification.get("verdict"),
        "vector": vector,
    }


def _cosine(a: Sequence[float], b: Sequence[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b, strict=True))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    return dot / (na * nb) if na and nb else 0.0


def retrieval_benchmark(bodies: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """Compare 64-bin hashed vectors against exact (id, state) set cosine similarity."""
    pairs: set[tuple[str, str]] = set()
    buckets: set[int] = set()
    exact_sets: list[set[tuple[str, str]]] = []
    hashed: list[list[int]] = []
    for body in bodies:
        verification = body if body.get("kind") != COMPUTATION_KIND else (body.get("verification") or {})
        item_pairs = {(c["id"], c["state"]) for c in verification.get("checks", [])}
        pairs |= item_pairs
        for check_id, state in item_pairs:
            buckets.add(hashlib.sha256(canonical([check_id, state])).digest()[0] % 64)
        exact_sets.append(item_pairs)
        hashed.append(_features(body)["vector"])
    compared = hits = 0
    for idx, q_set in enumerate(exact_sets):
        if not q_set:
            continue
        exact_best = max(
            (
                (len(q_set & o) / math.sqrt(len(q_set) * len(o)) if o else 0.0, j)
                for j, o in enumerate(exact_sets)
                if j != idx
            ),
            default=None,
        )
        hash_best = max(((_cosine(hashed[idx], hashed[j]), j) for j in range(len(bodies)) if j != idx), default=None)
        if exact_best is not None and hash_best is not None:
            compared += 1
            hits += exact_best[1] == hash_best[1]
    return {
        "receipts": len(bodies),
        "unique_pairs": len(pairs),
        "unique_buckets": len(buckets),
        "collisions": len(pairs) - len(buckets),
        "top1_agreement": round(hits / compared, 4) if compared else None,
    }


def main(argv: list[str]) -> int:
    if argv in (["-h"], ["--help"]):
        print(USAGE)
        return 0
    if argv[:1] == ["snapshot"]:
        print(json.dumps(snapshot(), indent=2))
        return 0
    if argv[:1] == ["benchmark"] and len(argv) >= 2:
        bodies = []
        for item in argv[1:]:
            try:
                raw = read_receipt(Path(item))
            except OSError:
                print("FAIL  cannot read receipt", file=sys.stderr)
                return 1
            if item_findings := verify_bytes(raw):
                print(f"FAIL  invalid receipt ({len(item_findings)} finding(s))", file=sys.stderr)
                return 1
            bodies.append(json.loads(raw))
        print(json.dumps(retrieval_benchmark(bodies), separators=(",", ":")))
        return 0
    features = len(argv) == 2 and argv[0] == "features"
    options = {} if features else _signing_options(argv)
    if options is None:
        print(USAGE, file=sys.stderr)
        return 2
    path = Path(argv[1])
    try:
        data = read_receipt(path)
    except OSError:
        if features:
            print('{"error":"unreadable_receipt"}')
        else:
            print("FAIL  cannot read receipt", file=sys.stderr)
        return 1
    if argv[0] == "sign" or "--signed-by" in options:
        # Signing findings carry the key and trust-list paths and ssh-keygen's own output, so only a count
        # is printed (clear-text logging of sensitive data); `ssh-keygen -Y` run by hand shows the reason.
        signing_count = len(_findings(argv[0], path, data, options))
        if signing_count:
            print(f"FAIL  signature check refused ({signing_count} finding(s))")
            return 1
    findings = verify_bytes(data) if features else verify_any(data)
    if findings:
        if features:
            # Machine output carries no receipt text: findings echo receipt fields and tool output,
            # and this channel is read by other machines (clear-text logging of sensitive data).
            print(json.dumps({"error": "invalid_receipt", "finding_count": len(findings)}, separators=(",", ":")))
            return 1
        for finding in findings:
            print(f"FAIL  {finding}")
        return 1
    receipt = json.loads(data)
    actual_verdict = (
        (receipt.get("verification") or {}).get("verdict")
        if receipt.get("kind") == COMPUTATION_KIND
        else receipt.get("verdict")
    )
    if "--expect-verdict" in options and actual_verdict != options["--expect-verdict"]:
        print("FAIL  receipt differs from the expected verdict", file=sys.stderr)
        return 1
    if "--expect-id" in options and receipt["receipt_id"] != options["--expect-id"]:
        print("FAIL  receipt differs from the expected id", file=sys.stderr)
        return 1
    if features:
        print(json.dumps(_features(receipt), separators=(",", ":")))
        return 0
    signed = "  signature verified" if "--signed-by" in options else ""
    wrote = "  signature written" if argv[0] == "sign" else ""
    if receipt.get("kind") == COMPUTATION_KIND:
        print(
            f"ok    {receipt['receipt_id']}  computation {receipt['program']} v{receipt['version']}  status {receipt['status']}{signed}{wrote}"
        )
        return 0
    print(
        f"ok    {receipt['receipt_id']}  verdict {receipt['verdict']}  {len(receipt['checks'])} checks{signed}{wrote}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
