#!/usr/bin/env python3
"""A `.ron` bundle: one task's contract, receipts and evidence as a directory that verifies from its own bytes.

WHY. A task's proof lived in three places: its obligations under HEADRON_HOME, its receipts wherever `verify
--receipt` wrote them, and its evidence in whatever the closes named. None of them travelled together, so a reviewer
on another machine could check a receipt but not what it was owed for. A bundle carries all three, and its manifest
names every file by digest, so one edited, added or missing byte is a finding.

  <name>.ron/
    manifest.json                    schema, kind, task, tree, {path: sha256} for every other file, bundle_id
    contract.json                    the task's obligations as the ledger folded them when it was packed
    receipts/<file>.json             receipts from `headron verify --receipt`, each re-checked by receipt.verify_bytes
    evidence/<file>                  any other file a close names
    signatures/manifest.json.sig     optional: ssh-keygen over manifest.json's exact bytes, namespace headron-ron

INTEGRITY, NOT AUTHENTICITY, NOT DONE. bundle_id detects an edited manifest and the digests an edited file; whoever
edits one can recompute both, so only the signature, checked against the reader's own trust list, names who packed
it. An intact bundle is not a finished task: standing is reported apart, and an obligation is proven only while its
evidence covers the tree read, the bundle's own tree by default or, with --tree, the checkout the reader stands in.
Reading one is scripts/ronformat.py, which needs no repository; this file packs, signs and prints.

  python scripts/ronbundle.py pack <task> <out>.ron [--receipt FILE]... [--evidence FILE]... [--key PRIVATE_KEY]
  python scripts/ronbundle.py verify <bundle>.ron [--tree] [--signed-by ID --trust FILE [--revoked FILE]]

  exit 0 intact, and every obligation proven on the tree read; 1 an integrity or signature finding;
       3 intact, but an obligation is open, its evidence is not in the bundle or names a receipt that did not
         pass, or its evidence does not cover the tree read; 2 usage

proves: every file in the bundle is the one packed, none was added or removed, every receipt in it still verifies,
  a proven obligation counts only when its evidence ref names a file in the bundle and a receipt it names passed,
  and with --signed-by that the reader's trusted, unrevoked key signed exactly this manifest
does_not_prove: that the checks ran as the receipts say, that a receipt was made on the contract's tree (a receipt
  names a commit, the contract a tree id; binding them needs a receipt schema bump), or that an evidence file checks
  what its obligation states;
  the procedures the contract names are the instruments
closed_by: ron_conformance_test.py, which holds it to every case of ronvectors.py; receiptsign_test.py (ron_cases),
  which plants an edited, an unlisted and a missing file, a symlink, a `..` path, a tampered receipt, a manifest
  re-digested over a wrong hash, a stale tree, a wrong signer, evidence held outside the bundle and a proven
  obligation whose receipt answers FAIL
"""

from __future__ import annotations

import argparse
import shutil
import sys
import tempfile
from collections.abc import Sequence
from pathlib import Path

from receipt import digest, verify_bytes
from receiptsign import sign_detached, verify_detached
from ronformat import (
    CONTRACT,
    KIND,
    MANIFEST,
    NAMESPACE,
    SCHEMA,
    SIGNATURE,
    _dump,
    _sha,
    evidence_problems,
    path_problem,
    standing,
    verify,
)


def pack(
    task: str,
    out: Path,
    receipts: Sequence[Path] = (),
    evidence: Sequence[Path] = (),
    key: Path | None = None,
    at: str | None = None,
) -> list[str]:
    """Write `out` from the task's ledger and the named files; findings, empty when written. Writes nothing on one."""
    import atomicfile  # noqa: PLC0415
    import obligations  # noqa: PLC0415  packing reads the ledger; verifying must not need it

    if out.suffix != ".ron" or out.exists() or out.is_symlink():
        return [f"{out} must be a new path ending in .ron; a bundle is never rewritten in place"]
    try:
        rows = obligations.current(task)
    except obligations.LedgerError as error:
        return [str(error)]
    if not rows:
        return [f"{task} records no obligations; a bundle with nothing owed proves nothing"]
    tree = obligations.tree() if at is None else at
    contract = {"task": task, "tree": tree, "obligations": [{"id": oid, **row} for oid, row in sorted(rows.items())]}
    payload: dict[str, bytes] = {CONTRACT: _dump(contract)}
    findings: list[str] = []
    for folder, sources in (("receipts", receipts), ("evidence", evidence)):
        for source in sources:
            rel = f"{folder}/{source.name}"
            if source.is_symlink() or not source.is_file():
                findings.append(f"{source} is not a regular file")
            elif rel in payload:
                findings.append(f"{source}: a second file by that name")
            elif problem := path_problem(rel):
                findings.append(f"{source}: {problem}")
            else:
                payload[rel] = source.read_bytes()
                if folder == "receipts":
                    findings += [f"{source}: {finding}" for finding in verify_bytes(payload[rel])]
    if findings:
        return findings
    body = {
        "schema": SCHEMA,
        "kind": KIND,
        "task": task,
        "tree": tree,
        "files": {rel: _sha(data) for rel, data in sorted(payload.items())},
    }
    manifest = _dump({**body, "bundle_id": digest(body)})
    out.parent.mkdir(parents=True, exist_ok=True)
    stage = Path(tempfile.mkdtemp(prefix=".ron-", dir=out.parent))
    try:
        for rel, data in {**payload, MANIFEST: manifest}.items():
            (stage / rel).parent.mkdir(parents=True, exist_ok=True)
            (stage / rel).write_bytes(data)
        if key is not None:
            (stage / SIGNATURE).parent.mkdir()
            if findings := sign_detached(manifest, key, stage / SIGNATURE, NAMESPACE):
                return findings
        atomicfile.move(stage, out)
    finally:
        shutil.rmtree(stage, ignore_errors=True)
    return []


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="ronbundle", description=(__doc__ or "ronbundle").splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    pack_cmd = sub.add_parser("pack", help="write a bundle from a task's ledger and its receipts and evidence")
    pack_cmd.add_argument("task")
    pack_cmd.add_argument("out", type=Path)
    pack_cmd.add_argument("--receipt", type=Path, action="append", default=[])
    pack_cmd.add_argument("--evidence", type=Path, action="append", default=[])
    pack_cmd.add_argument("--key", type=Path, help="sign manifest.json with this private key")
    check = sub.add_parser("verify", help="check a bundle's bytes, then report its standing")
    check.add_argument("bundle", type=Path)
    check.add_argument("--tree", action="store_true", help="judge standing on the current checkout's tree")
    check.add_argument("--signed-by")
    check.add_argument("--trust", type=Path)
    check.add_argument("--revoked", type=Path)
    args = parser.parse_args(argv)
    if args.command == "pack":
        findings = pack(args.task, args.out, args.receipt, args.evidence, args.key)
        for finding in findings:
            print(f"FAIL  {finding}")
        if not findings:
            print(f"packed {args.out}")
        return 1 if findings else 0
    if bool(args.signed_by) != bool(args.trust):
        parser.error("--signed-by and --trust go together")
    findings, contract = verify(args.bundle)
    if contract is not None and args.signed_by:
        data = (args.bundle / MANIFEST).read_bytes()
        findings = verify_detached(data, args.bundle / SIGNATURE, args.signed_by, args.trust, args.revoked, NAMESPACE)
    for finding in findings:
        print(f"FAIL  {finding}")
    if findings or contract is None:
        return 1
    signed = "signature checked" if args.signed_by else "signed, not checked"
    print(f"INTEGRITY ok  {args.bundle} ({signed if (args.bundle / SIGNATURE).is_file() else 'unsigned'})")
    now = contract["tree"]
    if args.tree:
        import obligations  # noqa: PLC0415  only a reader standing in a checkout asks for its tree

        now = obligations.tree()
    unbound = evidence_problems(args.bundle, contract["obligations"])
    proven, first_open = standing(contract["obligations"], now, unbound)
    total = len(contract["obligations"])
    where = "the current tree" if args.tree else "the packed tree"
    print(f"STANDING {'proven' if not first_open else 'open'}  {proven}/{total} proven on {where} {now}")
    for oid, why in sorted(unbound.items()):
        print(f"OPEN  {oid}: {why}")
    if first_open:
        print(f"next: prove {first_open}, close it, then pack a new bundle")
    return 3 if first_open else 0


if __name__ == "__main__":
    sys.exit(main())
