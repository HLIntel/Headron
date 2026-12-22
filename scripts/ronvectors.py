#!/usr/bin/env python3
"""The conformance cases for a `.ron` bundle verifier, written to standard output as JSON.

Each case is a bundle as {path: base64 of the file's bytes}, and the answer a verifier owes it: `intact`, or the rule
that refuses it. An intact case also carries `standing`, judged on the bundle's own tree: `proven`, or `open` while an
obligation is. A refused case breaks ONE rule and is otherwise re-digested, so a verifier missing that rule accepts it.
The exception is a path unsafe to write (UNSAFE): it is only listed, so a case is safe to unpack, and a verifier with
no path rule may still refuse it as missing.

Left out, because this format cannot carry them: a symlink, a special file, and a real signature
(receiptsign_test.py plants those). Generated, not stored: ron_conformance_test.py pins the bytes.
"""

from __future__ import annotations

import base64
import json
import sys
from collections.abc import Callable
from typing import Any

import receipt as R
import receiptvectors as V
import ronbundle as B

RUN, FAILED, LOG = "receipts/run.json", "receipts/fail.json", "evidence/test.log"
ZERO = "0" * 64
LOG_DIGEST = B._sha(b"ok\n")
Edit = Callable[[Any], object]
Files = dict[str, bytes]

ROW = {
    "id": "tests",
    "statement": "the suite passes",
    "check": "suite",
    "state": "proven",
    "evidence": RUN,
    "tree": "t1",
}


def row(**over: Any) -> dict[str, Any]:
    return {**ROW, **over}


def contract(*rows: Any, **over: Any) -> bytes:
    return B._dump({"task": "lane", "tree": "t1", "obligations": list(rows or (row(),)), **over})


def payload(contract_bytes: bytes | None = None, **more: bytes) -> Files:
    """The files a manifest lists. A keyword names a file by the constant above that holds its path."""
    extra = {{"failed": FAILED, "log": LOG}[name]: data for name, data in more.items()}
    return {B.CONTRACT: contract_bytes or contract(), RUN: R.canonical(V.make()), **extra}


def sealed(body: dict[str, Any]) -> bytes:
    return B._dump({**body, "bundle_id": R.digest(body)})


def body_of(held: Files, **over: Any) -> dict[str, Any]:
    listed = {rel: B._sha(data) for rel, data in held.items()}
    return {"schema": B.SCHEMA, "kind": B.KIND, "task": "lane", "tree": "t1", "files": listed, **over}


def bundle(held: Files | None = None, edit: Edit | None = None, **over: Any) -> Files:
    """A bundle over `held`, its manifest body changed by `edit` and then sealed, so bundle_id still recomputes."""
    held = payload() if held is None else held
    body = body_of(held, **over)
    if edit:
        edit(body)
    return {**held, B.MANIFEST: sealed(body)}


def manifest_text(change: Callable[[str], str]) -> Files:
    """The good bundle with its manifest's text rewritten and nothing resealed."""
    good = bundle()
    return {**good, B.MANIFEST: change(good[B.MANIFEST].decode("utf-8")).encode("utf-8")}


def listing(rel: str, value: object = ZERO) -> Files:
    """A manifest that also lists `rel`, which is never written."""
    return bundle(edit=lambda body: body["files"].update({rel: value}))


def relisted(value: object) -> Files:
    """A bundle holding LOG, whose listed digest is `value`."""
    return bundle(payload(log=b"ok\n"), lambda body: body["files"].update({LOG: value}))


def without(files: Files, rel: str) -> Files:
    return {name: data for name, data in files.items() if name != rel}


def reordered(text: str) -> str:
    return json.dumps(dict(reversed(list(json.loads(text).items()))), indent=5)


HARD = 'quote " back \\ slash / tab\t nl\n unit\x01 del\x7f <&> \u2028 é 漢 \U0001f600'


def intact_cases() -> list[tuple[str, Files, str]]:
    """(name, bundle, standing)."""
    fail = R.canonical(V.make(("PASS", "FAIL")))
    two = contract(row(), row(id="docs", state="pending", evidence=None, tree=None))
    return [
        ("proven by a receipt", bundle(), "proven"),
        ("proven by an evidence file", bundle(payload(contract(row(evidence=LOG)), log=b"ok\n")), "proven"),
        ("evidence named by its last segment", bundle(payload(contract(row(evidence="/tmp/run.json")))), "proven"),
        ("evidence named by a backslash path", bundle(payload(contract(row(evidence="C:\\out\\run.json")))), "proven"),
        ("evidence that is not text", bundle(payload(log=b"\x00\xff\xfe")), "proven"),
        ("empty evidence file", bundle(payload(log=b"")), "proven"),
        ("string escaping", bundle(payload(contract(task=HARD)), task=HARD), "proven"),
        ("manifest order and spacing do not matter", manifest_text(reordered), "proven"),
        ("extra obligation field", bundle(payload(contract(row(note="x")))), "proven"),
        ("unlisted signature", {**bundle(), B.SIGNATURE: b"not checked here\n"}, "proven"),
        ("failed receipt that proves nothing", bundle(payload(failed=fail)), "proven"),
        ("proven by a failed receipt", bundle(payload(contract(row(evidence=FAILED)), failed=fail)), "open"),
        ("one obligation pending", bundle(payload(two)), "open"),
        ("obligation not run", bundle(payload(contract(row(state="not-run")))), "open"),
        ("obligation unknown", bundle(payload(contract(row(state="unknown")))), "open"),
        ("evidence covers another tree", bundle(payload(contract(row(tree="t2")))), "open"),
        ("dirty tree", bundle(payload(contract(row(tree="t1+dirty"), tree="t1+dirty")), tree="t1+dirty"), "open"),
        (
            "unknown tree",
            bundle(payload(contract(row(tree=B.UNKNOWN_TREE), tree=B.UNKNOWN_TREE)), tree=B.UNKNOWN_TREE),
            "open",
        ),
        ("no evidence named", bundle(payload(contract(row(evidence=None)))), "open"),
        ("evidence not in the bundle", bundle(payload(contract(row(evidence="the log on the runner")))), "open"),
        ("the contract is not evidence", bundle(payload(contract(row(evidence=B.CONTRACT)))), "open"),
        ("evidence not a string", bundle(payload(contract(row(evidence=[RUN])))), "open"),
        (
            "ambiguous evidence",
            bundle({**payload(contract(row(evidence="run.json"))), "evidence/run.json": b"{}"}),
            "open",
        ),
    ]


def manifest_cases() -> list[tuple[str, Files, str]]:
    good = bundle()
    return [
        ("no manifest", without(good, B.MANIFEST), "missing"),
        ("manifest not json", manifest_text(lambda t: t.rstrip()[:-1]), "parse"),
        ("manifest not utf-8", {**good, B.MANIFEST: good[B.MANIFEST].replace(b'"lane"', b'"lan\xff"')}, "parse"),
        ("manifest byte order mark", manifest_text(lambda t: "\ufeff" + t), "parse"),
        ("repeated manifest member", manifest_text(lambda t: t.replace("{", '{"task": "other",', 1)), "parse"),
        ("manifest holds not a number", manifest_text(lambda t: t.replace('"schema": 1', '"schema": NaN')), "parse"),
        ("manifest not an object", manifest_text(lambda t: f"[{t}]"), "manifest"),
        ("unlisted manifest field", bundle(note="x"), "manifest"),
        ("missing manifest field", bundle(edit=lambda b: b.pop("tree")), "manifest"),
        ("no bundle id", {**good, B.MANIFEST: B._dump(body_of(payload()))}, "manifest"),
        ("unknown schema", bundle(schema=2), "manifest"),
        ("boolean schema", bundle(schema=True), "manifest"),
        ("fractional schema", bundle(schema=1.0), "manifest"),
        ("unknown kind", bundle(kind="headron.receipt"), "manifest"),
        ("task not a string", bundle(payload(contract(task=7)), task=7), "manifest"),
        ("tree not a string", bundle(payload(contract(tree=None)), tree=None), "manifest"),
        ("files not an object", bundle(files=[B.CONTRACT, RUN]), "manifest"),
        ("contract not listed", bundle(without(payload(), B.CONTRACT)), "manifest"),
        ("edited after sealing", manifest_text(lambda t: t.replace('"tree": "t1"', '"tree": "t2"')), "id"),
        ("bundle id not a string", {**good, B.MANIFEST: B._dump({**body_of(payload()), "bundle_id": None})}, "id"),
        ("digest too short", relisted(LOG_DIGEST[:-1]), "digest form"),
        ("uppercase digest", relisted(LOG_DIGEST.upper()), "digest form"),
        ("digest a number", relisted(int("1" * 64)), "digest form"),
        ("digest an array", relisted([LOG_DIGEST]), "digest form"),
    ]


# Refused by the path rule alone: the file is written and its digest is right.
PATHS = [
    ("hidden file", "evidence/.x"),
    ("leading dash", "evidence/-x"),
    ("space in a name", "evidence/a b"),
    ("name too long", "evidence/" + "x" * 121),
    ("file at the top", "notes.txt"),
    ("another folder", "other/x.json"),
    ("nested evidence", "evidence/a/b"),
    ("nested receipt", "receipts/a.json/b.json"),
    ("receipt without its suffix", "receipts/run"),
    ("signature listed", B.SIGNATURE),
]
# A second spelling of LOG, listed beside it with the same digest: a verifier that only joins paths finds the file.
ALIASES = [
    ("dot path", f"./{LOG}"),
    ("doubled slash", "evidence//test.log"),
    ("trailing slash", f"{LOG}/"),
    ("parent path inside evidence", "evidence/../evidence/test.log"),
]
UNSAFE = [
    ("parent path", "../x"),
    ("absolute path", "/evidence/x"),
    ("empty path", ""),
    ("backslash path", "evidence\\x"),
    ("newline ends a name", "evidence/x\n"),
    ("letter outside ASCII", "evidence/é"),
    ("manifest lists itself", B.MANIFEST),
]


def path_cases() -> list[tuple[str, Files, str]]:
    data = payload()[RUN]
    logged = payload(log=b"ok\n")
    return [
        *((name, bundle({**payload(), rel: data}), "path") for name, rel in PATHS),
        *((name, bundle(logged, lambda b, r=rel: b["files"].update({r: LOG_DIGEST})), "path") for name, rel in ALIASES),
        *((name, listing(rel), "path") for name, rel in UNSAFE),
    ]


def file_cases() -> list[tuple[str, Files, str]]:
    good = bundle(payload(log=b"ok\n"))
    edited = V.edit(V.put(("diff_summary",), "later"), reseal=False)
    return [
        ("listed file missing", without(good, LOG), "missing"),
        ("listed contract missing", without(good, B.CONTRACT), "missing"),
        ("evidence edited", {**good, LOG: b"ok!\n"}, "digest"),
        ("contract edited", {**good, B.CONTRACT: contract(row(statement="less"))}, "digest"),
        ("unlisted evidence", {**good, "evidence/extra": b"x"}, "unlisted"),
        ("unlisted file at the top", {**good, "notes.txt": b"x"}, "unlisted"),
        ("stray file beside the signature", {**good, "signatures/extra": b"x"}, "unlisted"),
        ("receipt edited and re-digested", bundle({**payload(), RUN: R.canonical(edited)}), "receipt"),
        ("receipt that is not a receipt", bundle({**payload(), RUN: b"{"}), "receipt"),
    ]


def contract_cases() -> list[tuple[str, Files, str]]:
    text = contract().decode("utf-8")
    raw = [
        ("contract not json", text.rstrip()[:-1].encode(), "parse"),
        ("contract not utf-8", text.replace('"suite"', '"suit\udcff"').encode("utf-8", "surrogateescape"), "parse"),
        ("contract byte order mark", ("\ufeff" + text).encode(), "parse"),
        ("repeated contract member", text.replace("{", '{"tree": "t2",', 1).encode(), "parse"),
        ("repeated obligation member", text.replace('"state"', '"state": "pending", "state"').encode(), "parse"),
        ("contract holds not a number", text.replace('"tree": "t1"', '"tree": "t1", "x": NaN', 1).encode(), "parse"),
        ("contract number too large", text.replace('"tree": "t1"', '"tree": "t1", "x": 1e999', 1).encode(), "parse"),
        ("contract not an object", f"[{text}]".encode(), "contract"),
        ("unlisted contract field", contract(schema=1), "contract"),
        ("missing contract field", B._dump({"task": "lane", "tree": "t1"}), "contract"),
        ("contract names another task", contract(task="other"), "contract"),
        ("contract names another tree", contract(tree="t2"), "contract"),
        ("no obligations", contract(obligations=[]), "contract"),
        ("obligations not an array", contract(obligations={"tests": row()}), "contract"),
        ("obligations a number", contract(obligations=7), "contract"),
        ("obligation not an object", contract("tests"), "contract"),
        ("invented state", contract(row(state="done")), "contract"),
    ]
    for field in ("id", "statement", "check", "state"):
        raw += [
            (f"obligation without {field}", contract({k: v for k, v in ROW.items() if k != field}), "contract"),
            (f"obligation {field} empty", contract(row(**{field: ""})), "contract"),
            (f"obligation {field} not a string", contract(row(**{field: 7})), "contract"),
        ]
    return [(name, bundle(payload(data)), expect) for name, data, expect in raw]


def vectors() -> list[dict[str, Any]]:
    def case(name: str, expect: str, files: Files, **more: str) -> dict[str, Any]:
        wire = {rel: base64.b64encode(data).decode("ascii") for rel, data in sorted(files.items())}
        return {"name": name, "expect": expect, **more, "files": wire}

    refused = [*manifest_cases(), *path_cases(), *file_cases(), *contract_cases()]
    return [
        *(case(name, "intact", files, standing=standing) for name, files, standing in intact_cases()),
        *(case(name, expect, files) for name, files, expect in refused),
    ]


# Phrases of the reference finding that each label stands for: the finding must hold one of them.
MARKS = {
    "parse": ("is not JSON",),
    "manifest": (f"{B.MANIFEST} must hold", f"{B.MANIFEST} is not a", f"{B.MANIFEST} task", f"{B.MANIFEST} files"),
    "path": ("is not a plain relative path", "is outside contract.json"),
    "digest form": ("is not a sha256",),
    "id": ("bundle_id does not recompute",),
    "missing": ("is missing", "listed but missing"),
    "unlisted": (f"is not in {B.MANIFEST}",),
    "digest": ("does not match its digest",),
    "receipt": (f"{RUN}: ",),
    "contract": (f"{B.CONTRACT} must hold", f"{B.CONTRACT} names", f"{B.CONTRACT} lists", f"{B.CONTRACT}: "),
}


def dumps() -> str:
    return json.dumps(vectors(), indent=1) + "\n"


if __name__ == "__main__":
    if sys.argv[1:] in (["-h"], ["--help"]):
        print(__doc__)
    elif sys.argv[1:]:
        sys.exit("ronvectors.py takes no arguments")
    else:
        sys.stdout.write(dumps())
