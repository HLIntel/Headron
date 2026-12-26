"""The bytes of a `.ron` bundle: its layout, its digests and the rules a reader holds it to. Runs nothing.

Kept apart from scripts/ronbundle.py, which reads a task's ledger, signs, and writes one: whoever only needs to know
whether a bundle holds imports this. It reads the
bundle's own files and imports only the standard library and receipt.py.

proves: every file in the bundle is the one its manifest names, none was added or removed, every receipt in it still
  verifies, and a proven obligation counts only when its evidence is in the bundle and a receipt it names passed
does_not_prove: who packed it, or that the checks ran as the receipts say (see ronbundle.py)
closed_by: ron_conformance_test.py, which holds it to every case of ronvectors.py and deletes each of its rules
"""

from __future__ import annotations

import hashlib
import json
import os
import re
from collections.abc import Container
from pathlib import Path, PurePosixPath
from typing import Any

from receipt import MAX_RECEIPT_BYTES, _finite_float, _reject_nonfinite, _unique_pairs, digest, verify_bytes

SCHEMA = 1
KIND = "headron.ron"
NAMESPACE = "headron-ron"  # a bundle signature must never verify as a receipt signature, nor the reverse
MANIFEST = "manifest.json"
CONTRACT = "contract.json"
SIGNATURE = "signatures/manifest.json.sig"
MANIFEST_KEYS = {"schema", "kind", "task", "tree", "files", "bundle_id"}
STATES = ("pending", "not-run", "unknown", "proven")  # obligations.STATES; ron_cases asserts they agree
UNKNOWN_TREE = "unknown-tree"  # obligations.UNKNOWN_TREE
SEGMENT = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,119}")
HEX64 = re.compile(r"[0-9a-f]{64}")


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _dump(obj: object) -> bytes:
    return (json.dumps(obj, indent=2, sort_keys=True) + "\n").encode("utf-8")


def path_problem(rel: str) -> str | None:
    """Why a manifest path may not name a bundle file, or None: contract.json, receipts/<f>.json or evidence/<f>."""
    parts = PurePosixPath(rel).parts
    if rel != PurePosixPath(rel).as_posix() or not all(SEGMENT.fullmatch(part) for part in parts):
        return f"{rel!r} is not a plain relative path"
    if parts == (CONTRACT,) or (len(parts) == 2 and parts[0] == "evidence"):
        return None
    if len(parts) == 2 and parts[0] == "receipts" and parts[1].endswith(".json"):
        return None
    return f"{rel!r} is outside contract.json, receipts/<file>.json and evidence/<file>"


def standing(rows: list[dict[str, Any]], now: str, unbound: Container[str] = ()) -> tuple[int, str]:
    """(proven count, first open obligation id or ""), by obligations.standing's rule: proven only while the
    evidence covers `now`, and nothing covers an unknown or a dirty tree. An id in `unbound` (evidence_problems)
    is open: its evidence is not in the bundle, or names a receipt that did not pass."""
    covered = now != UNKNOWN_TREE and not now.endswith("+dirty")
    proven = [
        row
        for row in rows
        if row["state"] == "proven" and covered and row.get("tree") == now and row["id"] not in unbound
    ]
    first_open = next((row["id"] for row in rows if row not in proven), "")
    return len(proven), first_open


def evidence_problems(bundle: Path, rows: list[dict[str, Any]]) -> dict[str, str]:
    """{obligation id: why} for each proven row whose evidence does not hold inside the bundle.

    The ledger's evidence is a free string; pack stores a file as receipts/<name> or evidence/<name>. A ref holds
    when it is one of those paths, or its last segment names exactly one, and when that file is a receipt, its verdict is
    PASS (status ok for a computation receipt). Read after verify(): every listed file already matches its digest."""
    files = json.loads((bundle / MANIFEST).read_bytes())["files"]
    found: dict[str, str] = {}
    for row in rows:
        if row["state"] != "proven":
            continue
        held_by = row.get("evidence")
        ref = held_by.strip() if isinstance(held_by, str) else ""  # only a string can name a file
        name = PurePosixPath(ref.replace("\\", "/")).name
        candidates = [rel for rel in (f"receipts/{name}", f"evidence/{name}") if rel in files]
        hits = [ref] if ref in candidates else candidates if ref != CONTRACT else []
        if not ref or not hits:
            found[row["id"]] = f"evidence {ref!r} is not in the bundle"
        elif len(hits) > 1:
            found[row["id"]] = f"evidence {ref!r} is ambiguous: {', '.join(hits)}"
        elif hits[0].startswith("receipts/"):
            held = json.loads((bundle / hits[0]).read_bytes())
            said = held.get("verdict", {"ok": "PASS"}.get(held.get("status"), held.get("status")))
            if said != "PASS":
                found[row["id"]] = f"{hits[0]} answers {said}, not PASS"
    return found


def _files(bundle: Path) -> tuple[set[str], list[str]]:
    """Every regular file under the bundle, relative and posix, and each entry that is not one."""
    found: set[str] = set()
    problems: list[str] = []
    for top, dirs, names in os.walk(bundle, followlinks=False):
        for name in [*dirs, *names]:
            entry = Path(top) / name
            rel = entry.relative_to(bundle).as_posix()
            if entry.is_symlink():
                problems.append(f"{rel} is a symlink; a bundle holds only regular files")
            elif name in names:
                if entry.is_file():
                    found.add(rel)
                else:
                    problems.append(f"{rel} is not a regular file")
    return found, problems


def _json(data: bytes, what: str) -> tuple[Any, list[str]]:
    try:
        value = json.loads(
            data.decode("utf-8"),
            object_pairs_hook=_unique_pairs,
            parse_constant=_reject_nonfinite,
            parse_float=_finite_float,
        )
        return value, []
    except (UnicodeDecodeError, ValueError, RecursionError) as error:
        return None, [f"{what} is not JSON: {error}"]


def _manifest_problems(manifest: Any) -> list[str]:
    if not isinstance(manifest, dict) or set(manifest) != MANIFEST_KEYS:
        return [f"{MANIFEST} must hold exactly {sorted(MANIFEST_KEYS)}"]
    # True and 1.0 equal 1 in Python and in few other languages: only the integer is the schema.
    if type(manifest["schema"]) is not int or manifest["schema"] != SCHEMA or manifest["kind"] != KIND:
        return [f"{MANIFEST} is not a {KIND} schema {SCHEMA} manifest"]
    if not isinstance(manifest["task"], str) or not isinstance(manifest["tree"], str):
        return [f"{MANIFEST} task and tree must be strings"]
    files = manifest["files"]
    if not isinstance(files, dict) or CONTRACT not in files:
        return [f"{MANIFEST} files must map paths to digests and name {CONTRACT}"]
    found = [problem for rel in files if (problem := path_problem(rel))]
    found += [
        f"{rel}: its digest is not a sha256"
        for rel, value in files.items()
        if not isinstance(value, str) or not HEX64.fullmatch(value)
    ]
    if found:  # past here every value is a string, so the digest below cannot raise on a nested one
        return found
    body = {k: v for k, v in manifest.items() if k != "bundle_id"}
    if manifest["bundle_id"] != digest(body):
        return [f"bundle_id does not recompute from {MANIFEST}; it was edited after packing"]
    return []


def _contract_problems(contract: Any, manifest: dict[str, Any]) -> list[str]:
    if not isinstance(contract, dict) or set(contract) != {"task", "tree", "obligations"}:
        return [f"{CONTRACT} must hold exactly task, tree and obligations"]
    if (contract["task"], contract["tree"]) != (manifest["task"], manifest["tree"]):
        return [f"{CONTRACT} names another task or tree than {MANIFEST}"]
    rows = contract["obligations"]
    if not isinstance(rows, list) or not rows:
        return [f"{CONTRACT} lists no obligations"]
    found = []
    for row in rows:
        fields = ("id", "statement", "check", "state")
        if not isinstance(row, dict) or not all(isinstance(row.get(f), str) and row[f] for f in fields):
            found.append(f"{CONTRACT}: an obligation lacks one of {fields}")
        elif row["state"] not in STATES:
            found.append(f"{CONTRACT}: {row['id']} has state {row['state']!r}, outside {STATES}")
    return found


def _read_listed(path: Path, keep: int) -> tuple[str, bytes]:
    """A whole file's digest and its first `keep` bytes, so a large evidence file is never held in memory."""
    hasher = hashlib.sha256()
    with path.open("rb") as stream:
        head = stream.read(keep)
        hasher.update(head)
        while chunk := stream.read(1 << 20):
            hasher.update(chunk)
    return hasher.hexdigest(), head


def verify(bundle: Path) -> tuple[list[str], dict[str, Any] | None]:
    """Each integrity finding, and the contract when there are none. Reads only the bundle's bytes."""
    if bundle.is_symlink() or not bundle.is_dir():
        return [f"{bundle} is not a bundle directory"], None
    present, findings = _files(bundle)
    if MANIFEST not in present:
        return [*findings, f"{MANIFEST} is missing"], None
    manifest, problems = _json((bundle / MANIFEST).read_bytes(), MANIFEST)
    findings += problems or _manifest_problems(manifest)
    if findings:
        return findings, None
    listed = set(manifest["files"])
    loose = present - listed - {MANIFEST, SIGNATURE}
    findings += [f"{rel} is not in {MANIFEST}" for rel in sorted(loose)]
    findings += [f"{rel} is listed but missing" for rel in sorted(listed - present)]
    for rel in sorted(listed & present):
        is_receipt = rel.startswith("receipts/")
        found, head = _read_listed(bundle / rel, MAX_RECEIPT_BYTES + 1 if is_receipt else 0)
        if found != manifest["files"][rel]:
            findings.append(f"{rel} does not match its digest; it was edited after packing")
        elif is_receipt:
            findings += [f"{rel}: {finding}" for finding in verify_bytes(head)]
    if findings:
        return findings, None
    contract, problems = _json((bundle / CONTRACT).read_bytes(), CONTRACT)
    findings = problems or _contract_problems(contract, manifest)
    return findings, None if findings else contract
