#!/usr/bin/env python3
"""The conformance vectors of docs/SPEC.md, written to standard output as JSON.

Each case is a receipt as a string and the answer a verifier owes it: `intact`, or the rule that refuses it. A refused
case breaks ONE rule and is otherwise resealed, so a verifier missing that rule accepts it. Generated, not stored: the
receipts are derived from the reference verifier, and receipt_test.py pins the bytes so they cannot move unnoticed.
"""

from __future__ import annotations

import copy
import json
import sys
from collections.abc import Callable, Sequence
from typing import Any

import receipt as R

BASE, INPUT, POLICY = "a" * 40, "c" * 64, "b" * 64


def make(states: Sequence[str] = ("PASS", "PASS"), schema: int = 2, **over: Any) -> dict[str, Any]:
    checks = []
    for i, state in enumerate(states):
        check = {"id": f"check{i}", "state": state}
        if state != "PASS":
            check["why"] = "reason"
        checks.append(check)
    body = {
        "schema": schema,
        "kind": "headron.receipt",
        "base_commit": BASE,
        "policy": {"source": "base", "digest": POLICY},
        "input_digest": INPUT,
        "checks": checks,
        "counts": {s: list(states).count(s) for s in R.STATES},
        "verdict": R.verdict_of(list(states)),
    }
    body.update(over)
    return seal(evidence(body))


def evidence(body: dict[str, Any]) -> dict[str, Any]:
    if body["schema"] == 2:
        for i, check in enumerate(body["checks"]):
            check["evidence_digest"] = R.evidence_digest(check, i, body["input_digest"], body["policy"]["digest"])
    return body


def seal(body: dict[str, Any]) -> dict[str, Any]:
    body = {k: v for k, v in body.items() if k != "receipt_id"}
    return {"receipt_id": R.digest(body), **body}


def edit(
    change: Callable[[dict[str, Any]], object],
    *,
    reseal: bool = True,
    rebind: bool = False,
    base: dict[str, Any] | None = None,
) -> dict[str, Any]:
    body = copy.deepcopy(base or make())
    change(body)
    if rebind:
        evidence(body)
    return seal(body) if reseal else body


def text(obj: object) -> str:
    return json.dumps(obj, ensure_ascii=False)


def put(path: tuple[str | int, ...], value: object) -> Callable[[dict[str, Any]], None]:
    def change(body: dict[str, Any]) -> None:
        at: Any = body
        for key in path[:-1]:
            at = at[key]
        at[path[-1]] = value

    return change


def hard_strings():
    """Every escaping rule at once; a verifier with its own serializer gets a different digest."""
    body = make(("PASS", "FAIL"))
    body["checks"][1]["why"] = 'quote " back \\ slash / tab\t nl\n bs\b ff\f cr\r unit\x01 del\x7f é 漢 \U0001f600'
    body["checks"][1]["name"] = "<&> \u2028 \u2029"
    return seal(evidence(body))


FULL = {
    "repo": "owner/name",
    "branch": "feature",
    "head_commit": "d" * 40,
    "diff_summary": "one file",
    "failure_ids": ["check1"],
    "files_touched": [{"path": "src/é.py", "change_class": "source_change", "lines_added": 3, "lines_removed": 0}],
}


def _file(**fields: object) -> list[dict[str, object]]:
    return [{"path": "a", **fields}]


# (name, path, value, rebind): one field of the wrong type or range, resealed so that only its own rule refuses it.
ILL_TYPED: list[tuple[str, tuple[str | int, ...], object, bool]] = [
    ("input digest not a digest", ("input_digest",), "c" * 63, True),
    ("policy digest not a digest", ("policy", "digest"), "b" * 63, True),
    ("check id not a string", ("checks", 0, "id"), 7, True),
    ("why not a string", ("checks", 0, "why"), 7, True),
    ("short head commit", ("head_commit",), "d" * 12, False),
    ("branch not a string", ("branch",), 7, False),
    ("diff summary not a string", ("diff_summary",), None, False),
    ("failure ids not an array", ("failure_ids",), {}, False),
    ("files not an array", ("files_touched",), {}, False),
    ("file not an object", ("files_touched",), [""], False),
    ("empty file path", ("files_touched",), _file(path=""), False),
    ("change class not a string", ("files_touched",), _file(change_class=7), False),
    ("negative lines added", ("files_touched",), _file(lines_added=-1), False),
    ("boolean lines added", ("files_touched",), _file(lines_added=True), False),
    ("lines removed as a string", ("files_touched",), _file(lines_removed="1"), False),
    ("negative lines removed", ("files_touched",), _file(lines_removed=-1), False),
]


def vectors() -> list[dict]:
    good = make()
    one = text(good)
    cases = [
        ("pass", one, "intact"),
        ("fail", text(make(("PASS", "FAIL"))), "intact"),
        ("not run", text(make(("PASS", "NOT RUN"))), "intact"),
        ("skip gives not run", text(make(("PASS", "SKIP"))), "intact"),
        ("fail outranks not run", text(make(("NOT RUN", "FAIL"))), "intact"),
        ("no checks is not run", text(make(())), "intact"),
        ("schema 1", text(make(schema=1)), "intact"),
        (
            "no base and no policy digest, not a pass",
            text(make(("FAIL",), base_commit=None, policy={"source": "base", "digest": None})),
            "intact",
        ),
        ("every optional field", text(seal(evidence({**make(("PASS", "FAIL")), **FULL}))), "intact"),
        ("nullable fields as null", text(make(repo=None, branch=None, head_commit=None)), "intact"),
        ("long commit names", text(make(base_commit="a" * 64)), "intact"),
        ("string escaping", text(hard_strings()), "intact"),
        ("timing is outside the evidence digest", text(edit(put(("checks", 0, "duration_ms"), 41))), "intact"),
        ("member order and spacing do not matter", json.dumps(dict(reversed(list(good.items()))), indent=3), "intact"),
        ("not json", one[:-1], "parse"),
        ("not an object", "[" + one + "]", "parse"),
        ("byte order mark", "\ufeff" + one, "parse"),
        ("repeated member", one.replace('"verdict": "PASS"', '"verdict": "FAIL", "verdict": "PASS"'), "parse"),
        ("repeated nested member", one.replace('"source": "base"', '"source": "head", "source": "base"'), "parse"),
        ("not a number", one[:-1] + ', "diff_summary": NaN}', "parse"),
        ("number too large for a float", one[:-1] + ', "diff_summary": 1e999}', "parse"),
        ("unknown schema", text(edit(put(("schema",), 3))), "shape"),
        ("unknown kind", text(edit(put(("kind",), "receipt"))), "shape"),
        ("missing field", text(edit(lambda b: b.pop("input_digest"))), "shape"),
        ("unlisted field", text(edit(put(("note",), "x"))), "shape"),
        ("unlisted check field", text(edit(put(("checks", 0, "note"), "x"), rebind=True)), "shape"),
        ("unlisted policy field", text(edit(put(("policy", "note"), "x"))), "shape"),
        ("policy not read from base", text(edit(put(("policy", "source"), "head"))), "shape"),
        ("uppercase digest", text(edit(put(("input_digest",), "C" * 64), rebind=True)), "shape"),
        ("short commit", text(edit(put(("base_commit",), "a" * 12))), "shape"),
        ("invented state", text(make(("OK", "PASS"))), "shape"),
        ("empty check id", text(edit(put(("checks", 0, "id"), ""), rebind=True)), "shape"),
        ("name not a string", text(edit(put(("checks", 0, "name"), 1), rebind=True)), "shape"),
        ("negative duration", text(edit(put(("checks", 0, "duration_ms"), -1))), "shape"),
        ("boolean count", text(edit(put(("counts", "SKIP"), False))), "shape"),
        ("missing count", text(edit(lambda b: b["counts"].pop("SKIP"))), "shape"),
        ("schema 2 check without evidence", text(edit(lambda b: b["checks"][0].pop("evidence_digest"))), "shape"),
        (
            "schema 1 check with evidence",
            text(edit(put(("checks", 0, "evidence_digest"), "e" * 64), base=make(schema=1))),
            "shape",
        ),
        ("optional string as number", text(edit(put(("repo",), 7))), "shape"),
        ("failure ids not strings", text(edit(put(("failure_ids",), [1]))), "shape"),
        ("file without path", text(edit(put(("files_touched",), [{"change_class": "x"}]))), "shape"),
        ("unlisted file field", text(edit(put(("files_touched",), [{"path": "a", "x": 1}]))), "shape"),
        ("edited after sealing", text(edit(put(("diff_summary",), "later"), reseal=False)), "id"),
        ("counts disagree", text(edit(put(("counts", "PASS"), 3))), "counts"),
        ("verdict overstates", text(edit(put(("verdict",), "PASS"), base=make(("PASS", "SKIP")))), "verdict"),
        ("verdict understates", text(edit(put(("verdict",), "FAIL"))), "verdict"),
        ("check edited and id recomputed", text(edit(put(("checks", 0, "id"), "other"))), "evidence"),
        ("checks reordered", text(edit(lambda b: b["checks"].reverse())), "evidence"),
        ("check copied from another tree", text(edit(put(("input_digest",), "f" * 64))), "evidence"),
        ("check judged by another policy", text(edit(put(("policy", "digest"), "f" * 64))), "evidence"),
        ("pass without base commit", text(edit(put(("base_commit",), None))), "unpinned"),
        ("pass without policy digest", text(make(policy={"source": "base", "digest": None})), "unpinned"),
        *((name, text(edit(put(path, value), rebind=rebind)), "shape") for name, path, value, rebind in ILL_TYPED),
        ("unknown schema over schema 1 checks", text(edit(put(("schema",), 3), base=make(schema=1))), "shape"),
        ("boolean schema", text(edit(put(("schema",), True), base=make(schema=1))), "shape"),
        ("check not an object", text(edit(put(("checks",), [["id", "state"]]))), "shape"),
        ("checks not an array", text(edit(put(("checks",), {}), base=make(()))), "shape"),
        ("policy not an object", text(edit(put(("policy",), ["source", "digest"]))), "shape"),
        ("counts not an object", text(edit(put(("counts",), list(R.STATES)))), "shape"),
    ]
    return [{"name": name, "expect": expect, "text": body} for name, body, expect in cases]


# A phrase of the reference finding that each vector label stands for; parse and shape need only a refusal.
MARKS = {
    "id": "receipt_id does not",
    "counts": "counts disagree",
    "verdict": "is not what the checks",
    "evidence": "evidence_digest does not",
    "unpinned": "PASS without",
}


def dumps() -> str:
    return "[\n" + ",\n".join(json.dumps(case) for case in vectors()) + "\n]\n"


if __name__ == "__main__":
    if sys.argv[1:] in (["-h"], ["--help"]):
        print(__doc__)
    elif sys.argv[1:]:
        sys.exit("receiptvectors.py takes no arguments")
    else:
        sys.stdout.write(dumps())
