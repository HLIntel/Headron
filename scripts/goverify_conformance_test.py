#!/usr/bin/env python3
"""The Go verifier, cmd/headron-verify, answers as the Python reference does.

proves: the built binary gives every vector of receiptvectors.py and ronvectors.py, and every computation case, its
  labelled answer through its own command line; and it agrees with `receipt.verify_bytes` and `ronbundle.verify` on
  a seeded set of mutated receipts and bundles, finding for finding, and on a bundle's standing.
does_not_prove: agreement on input the seeded mutations do not reach, or on deep nesting: the reference's limit is
  CPython's and moves by version (3.11 refuses under 1,000, 3.14 reads past 50,000), the binary keeps 3.13's, and
  only 3.12 and 3.13 are asked past 500; anything about signatures, which the binary does not check.
closed_by: nothing here; a new rule in the reference needs its vector, which then fails the binary until ported.

Without Go nothing here runs and the outcome is NOT RUN, never a pass. Given a path, that binary is held to the
same answers in place of a fresh build: a release tests the file it ships.
"""

from __future__ import annotations

import base64
import contextlib
import io
import json
import os
import random
import shutil
import struct
import subprocess
import sys
from collections.abc import Callable, Iterator
from contextlib import contextmanager, suppress
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any, cast
from unittest import SkipTest

import receipt
import receiptvectors
import ronbundle
import ronvectors
from receipt_conformance_test import _legacy, computation_cases, misanswered
from ron_conformance_test import unpack

ROOT = Path(__file__).resolve().parent.parent
SEED = 20260101
RECEIPT_MUTATIONS = 9000
BUNDLE_MUTATIONS = 1500
# Fixed wording both verifiers carry; what follows it may be spelled differently.
PHRASES = (
    "exceeds", "not a JSON receipt", "receipt must be an object", "schema 1 or 2 record", "missing field",
    "receipt fields do not match", "receipt_id or input_digest", "base_commit is not", "head_commit is not",
    "repo is not", "branch is not", "diff_summary is not", "failure_ids is not", "files_touched is not",
    "files_touched item", "policy fields", "policy digest is not", "checks is not an array", "check fields",
    "check id or state", "check why", "check name", "check duration_ms", "has no evidence_digest", "counts fields",
    "counts must be", "verdict is invalid", "receipt_id does not match the receipt", "counts disagree",
    "is not what the checks give", "evidence_digest does not match", "PASS without a pinned", "PASS without a base",
    "schema or kind is invalid", "do not match schema 2", "do not match schema 1", "provenance is invalid",
    "output_digest must be", "program is not", "version is not", "status is outside", "output_digest is null",
    "verification must be", "evidence_refs must be", "does not match the computation", "fields are invalid",
    "not a non-empty array", "contradicts the checks", "is not a bundle directory", "is a symlink", "is missing",
    "is not JSON", "manifest.json must hold", "headron.ron schema 1", "task and tree must be", "files must map",
    "is not a plain relative path", "is outside contract.json", "digest is not a sha256", "bundle_id does not",
    "is not in manifest.json", "listed but missing", "does not match its digest", "contract.json must hold",
    "names another task", "lists no obligations", "lacks one of", "has state",
)  # fmt: skip


class NoGo(Exception):
    """No Go toolchain: the outcome is NOT RUN."""


@contextmanager
def built() -> Iterator[Path]:
    go = shutil.which("go")
    if not go:
        raise NoGo("go is not installed")
    with TemporaryDirectory() as tmp:
        binary = Path(tmp) / "headron-verify"
        run = subprocess.run(
            [go, "build", "-o", str(binary), "./cmd/headron-verify"],
            cwd=ROOT, capture_output=True, text=True, timeout=300, check=False,
        )  # fmt: skip
        if run.returncode:
            raise AssertionError(f"go build failed:\n{run.stderr}")
        yield binary


def command(binary: Path, target: str, data: bytes | None = None) -> dict[str, Any]:
    """One run of the command line, refused unless its exit code agrees with what it printed."""
    run = subprocess.run([binary, "--json", target], input=data, capture_output=True, timeout=60, check=False)
    if run.returncode not in (0, 1, 3):
        raise AssertionError(f"exit {run.returncode}: {run.stderr[:200]!r}")
    said = json.loads(run.stdout)
    wanted = 1 if said["findings"] else 3 if said.get("standing") == "open" else 0
    if run.returncode != wanted or said["intact"] == bool(said["findings"]):
        raise AssertionError(f"exit {run.returncode} disagrees with {said}")
    return said


def verifier(binary: Path) -> Callable[[bytes], list[str]]:
    return lambda data: command(binary, "-", data)["findings"]


def check_vectors(binary: Path) -> str:
    verify = verifier(binary)
    wrong = misanswered(verify)
    computations = computation_cases()
    for name, data, phrase in computations:
        found = verify(data)
        if bool(found) != bool(phrase) or (phrase and not any(phrase in f for f in found)):
            wrong.append(f"computation {name}: {found}")
    bundles = ronvectors.vectors()
    with TemporaryDirectory() as tmp:
        for at, case in enumerate(bundles):
            files = {rel: base64.b64decode(data) for rel, data in case["files"].items()}
            path = unpack(files, Path(tmp), str(at))
            said = command(binary, str(path))
            found = said["findings"]
            with contextlib.redirect_stdout(io.StringIO()):
                reference = ronbundle.main(["verify", str(path)])
            if reference != (1 if found else 3 if said["standing"] == "open" else 0):
                wrong.append(f"bundle {case['name']}: ronbundle.py exits {reference}, not as headron-verify does")
            if case["expect"] == "intact":
                right = not found and said.get("standing") == case["standing"]
            else:
                right = len(found) == 1 and any(mark in found[0] for mark in ronvectors.MARKS[case["expect"]])
            if not right:
                wrong.append(f"bundle {case['name']}: {found or said.get('standing')}")
        check_not_a_bundle(binary, Path(tmp))
        check_odd_entries(binary, Path(tmp))
    assert not wrong, "\n".join(wrong)
    return f"receipt vectors {len(receiptvectors.vectors())}, computation {len(computations)}, ron {len(bundles)}"


def check_not_a_bundle(binary: Path, tmp: Path) -> None:
    good = unpack(ronvectors.bundle(), tmp, "good")
    link, plain = tmp / "link.ron", tmp / "plain.ron"
    link.symlink_to(good, target_is_directory=True)
    plain.write_bytes(b"{}")
    for path in (str(link), f"{link}/", f"{link}/.", str(plain)):
        found = command(binary, path)["findings"]
        assert len(found) == 1 and "is not a bundle directory" in found[0], (path, found)
    for args, code in (([tmp / "absent.ron"], 2), ([tmp / "absent.json"], 2), ([], 2), (["--nope"], 2),
                       (["--help"], 0), (["--version"], 0)):  # fmt: skip
        run = subprocess.run([binary, *args], capture_output=True, timeout=60, check=False)
        assert run.returncode == code, (args, run.returncode)
    text = subprocess.run([binary, str(good)], capture_output=True, text=True, timeout=60, check=True).stdout
    assert "not who signed" in text and "STANDING " in text, text


def check_odd_entries(binary: Path, tmp: Path) -> None:
    """Entries no vector can carry: a link, a pipe, a linked manifest, an empty folder."""

    def linked_manifest(bundle: Path) -> None:
        (bundle / ronbundle.MANIFEST).rename(tmp / "moved.json")
        (bundle / ronbundle.MANIFEST).symlink_to(tmp / "moved.json")

    changes: list[Callable[[Path], object]] = [
        lambda b: (b / "evidence" / "link").symlink_to(b / ronbundle.CONTRACT),
        lambda b: (b / "folder-link").symlink_to(b / "evidence", target_is_directory=True),
        linked_manifest,
        lambda b: (b / "empty" / "inner").mkdir(parents=True),
    ]
    if hasattr(os, "mkfifo"):
        changes.append(lambda b: os.mkfifo(b / "pipe"))
    for at, edit in enumerate(changes):
        bundle = unpack(ronvectors.bundle(), tmp, f"entry{at}")
        (bundle / "evidence").mkdir(exist_ok=True)
        edit(bundle)
        want = python_bundle(bundle)
        got = go_answer(command(binary, str(bundle)))
        assert want == got, (at, want, got)


# The differential.


def keys(findings: list[str]) -> list[str]:
    """Each finding as its fixed wording; unknown wording stays whole, so it can only disagree."""
    out = []
    for finding in findings:
        if "not a JSON receipt" in finding or "is not JSON" in finding:
            finding = finding.split("JSON")[0] + "JSON"
        out.append(next((p for p in PHRASES if p in finding), finding) if "JSON" not in finding[:80] else finding)
    return sorted(out)


def python_receipt(data: bytes) -> tuple[object, ...]:
    try:
        return (keys(receipt.verify_bytes(data)),)
    except Exception as error:  # noqa: BLE001 - reported as a disagreement
        return ("python raised", type(error).__name__)


def python_bundle(path: Path) -> tuple[object, ...]:
    try:
        findings, contract = ronbundle.verify(path)
        if findings or contract is None:
            return (keys(findings),)
        rows = contract["obligations"]
        unbound = ronbundle.evidence_problems(path, rows)
        proven, first = ronbundle.standing(rows, contract["tree"], unbound)
    except Exception as error:  # noqa: BLE001
        return ("python raised", type(error).__name__)
    return ([], proven, first, sorted(unbound))


def go_answer(said: dict[str, Any]) -> tuple[object, ...]:
    if "error" in said:
        return ("go error", said["error"])
    if said["findings"] or said["kind"] != "ron":
        return (keys(said["findings"]),)
    return ([], said["proven"], said.get("next", ""), sorted(said["unbound"]))


def batch(binary: Path, requests: list[dict[str, str]]) -> list[dict[str, Any]]:
    feed = "".join(json.dumps(r) + "\n" for r in requests).encode()
    run = subprocess.run([binary, "--batch"], input=feed, capture_output=True, timeout=240, check=False)
    assert run.returncode == 0, f"batch exit {run.returncode}: {run.stderr[-2000:]!r}"
    answers = [json.loads(line) for line in run.stdout.splitlines()]
    assert len(answers) == len(requests), (len(answers), len(requests))
    return answers


ODD: tuple[Any, ...] = (
    None, True, False, 0, -1, 1, 2, 1.0, 2.0, -0.0, 0.1, 1e-4, 1e-5, 1e15, 1e16, 1e22, 1.5e-320, 1.7976931348623157e308,
    2**53, 2**63, 2**64, -(2**70), 10**4299, "", " ", "\x1c", "\x1f ", "\x85", "\u00a0", "\u200b", "\u2028\u2029",
    "<&>/\\\"", "\x00\x01\b\f\x7f", "é漢", "\ud800", "\udfff", "\udc00\ud800", "\ue000", "\uffff", "\U00010000", "PASS",
    "FAIL", "NOT RUN", "SKIP", "ok", "base", "a" * 64, "a" * 40, [], {}, [1], {"a": 1}, {"\ud800": 1, "\ue000": 2,
    "\U00010000": 3, "é": 4, "z": 5, "Z": 6, "": 7},
)  # fmt: skip
TOKENS = (
    b'"', b"\\", b"{", b"}", b"[", b"]", b",", b":", b" ", b"\t", b"\x0c", b"\x00", b"\xff", b"\xc0\xaf", b"\xed\xa0\x80",
    b"\xef\xbb\xbf", b"\\u0000", b"\\ud800", b"\\udc00", b"\\uD83D\\uDE00", b"\\x41", b"\\/", b"-0", b"-0.0", b"1.0",
    b"1e0", b"1E+2", b"1e999", b"-1e999", b"1e-999", b"01", b"1.", b".5", b"+1", b"NaN", b"Infinity", b"-Infinity",
    b"true", b"null", b"1" * 4300, b"1" * 4301, b"-" + b"1" * 4300, b"{}", b'"schema":2,', b'"kind":"x",',
)  # fmt: skip


def seeds() -> list[bytes]:
    found = [case["text"].encode("utf-8", "surrogatepass") for case in receiptvectors.vectors()]
    found += [data for _, data, _ in computation_cases()]
    return [data for data in found if len(data) < 20_000]


def edit_bytes(rng: random.Random, data: bytes) -> bytes:
    for _ in range(rng.choice((1, 1, 2, 3, 6))):
        at = rng.randrange(len(data) + 1)
        span = rng.choice((0, 1, 1, 2, 5, 40))
        piece = rng.choice((rng.choice(TOKENS), bytes([rng.randrange(256)]), b"", data[at : at + span] * 2))
        data = data[:at] + piece + data[at + rng.choice((0, span)) :]
    return data


def respell(rng: random.Random, value: Any) -> str:
    """The same value written another way: escapes, whitespace and member order."""
    gap = rng.choice(("", "", " ", "\n", "\t", "\r\n  "))
    if isinstance(value, dict):
        items = list(value.items())
        rng.shuffle(items)
        if items and rng.random() < 0.01:
            items.append((rng.choice(items)[0], None))  # a repeated member
        return "{" + gap + f",{gap}".join(f"{respell(rng, k)}{gap}:{respell(rng, v)}" for k, v in items) + gap + "}"
    if isinstance(value, list):
        return "[" + gap + f",{gap}".join(respell(rng, item) for item in value) + gap + "]"
    if isinstance(value, str):
        units = []
        for char in value:
            code = ord(char)
            if rng.random() < 0.2:
                pair = char.encode("utf-16-be", "surrogatepass")
                units += [f"\\u{pair[i : i + 2].hex().upper()}" for i in range(0, len(pair), 2)]
            elif char == "/" and rng.random() < 0.5:
                units.append("\\/")
            else:
                units.append(json.dumps(char, ensure_ascii=0xD800 <= code <= 0xDFFF or rng.random() < 0.3)[1:-1])
        return '"' + "".join(units) + '"'
    if isinstance(value, float) and rng.random() < 0.5:
        return f"{value:.17e}"
    if value == 0 and value is not False and isinstance(value, int) and rng.random() < 0.5:
        return "-0"
    return json.dumps(value)


def places(value: Any, path: tuple[Any, ...] = ()) -> Iterator[tuple[Any, ...]]:
    items = value.items() if isinstance(value, dict) else enumerate(value) if isinstance(value, list) else ()
    for key, child in items:
        yield (*path, key)
        yield from places(child, (*path, key))


def odd(rng: random.Random) -> Any:
    """A value the two languages might write differently: a fixed hard one, any float, or any text."""
    roll = rng.random()
    if roll < 0.6:
        return json.loads(json.dumps(rng.choice(ODD)))
    if roll < 0.8:
        found = struct.unpack("<d", rng.randbytes(8))[0] if rng.random() < 0.6 else rng.randrange(10**18) / 10**9
        return found if found == found and abs(found) != float("inf") else 0.5
    return "".join(chr(rng.randrange(rng.choice((0x80, 0x3000, 0x11000, 0x110000)))) for _ in range(rng.randrange(6)))


def change(rng: random.Random, body: Any) -> None:
    """Set, drop or add one member anywhere."""
    found = list(places(body))
    if not found:
        return
    *path, last = rng.choice(found)
    held = body
    for key in path:
        held = held[key]
    roll = rng.random()
    if roll < 0.65:
        held[last] = odd(rng)
    elif roll < 0.8:
        del held[last]
    elif isinstance(held, dict):
        held[rng.choice(("x", "Schema", "ID", "\ud800", "é", "why", "name", "duration_ms", "head_commit", "repo"))] = (
            rng.choice(ODD[:40])
        )
    else:
        held.append(held[last])


def reseal(rng: random.Random, body: Any) -> None:
    """Recompute the digests, so a changed receipt reaches the rules behind them."""
    if not isinstance(body, dict):
        return
    checks, policy = body.get("checks"), body.get("policy")
    if body.get("schema") == 2 and isinstance(checks, list) and isinstance(policy, dict) and rng.random() < 0.9:
        for position, check in enumerate(checks):
            if isinstance(check, dict):
                check["evidence_digest"] = receipt.evidence_digest(
                    check, position, cast(str, body.get("input_digest")), cast(str, policy.get("digest"))
                )
    if rng.random() < 0.95:
        body["receipt_id"] = receipt.digest({k: v for k, v in body.items() if k != "receipt_id"})


def open_receipt(rng: random.Random) -> dict[str, Any]:
    """A version 1 computation receipt takes any verification object, so any key or number reaches its digest."""
    letters = ("a", "Z", "~", "\x7f", "é", "\u2028", "\ud800", "\udfff", "\ue000", "\uffff", "\U00010000", "\U0010ffff")
    keys = ["".join(rng.choices(letters, k=rng.randrange(1, 4))) for _ in range(rng.randrange(2, 8))]
    body = {**_legacy(), "verification": {key: odd(rng) for key in keys}}
    body["receipt_id"] = receipt.digest({k: v for k, v in body.items() if k != "receipt_id"})
    return body


def mutations(rng: random.Random, count: int) -> Iterator[bytes]:
    plain = seeds()
    intact = [json.loads(data) for data in plain if not receipt.verify_bytes(data)]
    others = []
    for data in plain:
        with suppress(ValueError):
            if isinstance(body := json.loads(data), dict):
                others.append(body)
    made = 0
    while made < count:
        stream = made % 3
        try:
            if stream == 0:
                data = edit_bytes(rng, rng.choice(plain))
            else:
                chosen = rng.choice(intact if rng.random() < 0.8 else others)
                body = open_receipt(rng) if rng.random() < 0.15 else json.loads(json.dumps(chosen))
                if stream == 2:
                    for _ in range(rng.choice((1, 1, 2, 3))):
                        change(rng, body)
                    reseal(rng, body)
                data = respell(rng, body).encode("utf-8", "surrogatepass")
        except (ValueError, TypeError):
            continue
        made += 1
        yield data


def bundle_mutation(rng: random.Random, cases: list[dict[str, bytes]]) -> dict[str, bytes]:
    files = dict(rng.choice(cases))
    roll = rng.random()
    if roll < 0.2:
        rel = rng.choice(list(files))
        files[rel] = edit_bytes(rng, files[rel])
        return files
    if roll < 0.3:
        rel = rng.choice(list(files))
        if rng.random() < 0.5:
            del files[rel]
        else:
            files[rng.choice(("extra", "evidence/extra", "receipts/x.json", "signatures/manifest.json.sig"))] = b"{}"
        return files
    held = {rel: data for rel, data in files.items() if rel != ronbundle.MANIFEST}
    try:
        contract = json.loads(held[ronbundle.CONTRACT])
        rows = contract["obligations"]
        for _ in range(rng.choice((1, 1, 2))):
            if rows and rng.random() < 0.6:
                row = rng.choice(rows)
                name = rng.choice(list(held)).split("/")[-1]
                row["evidence"] = rng.choice((
                    name, f"evidence/{name}", f"receipts/{name}", f" {name}\x1c", f"a\\b\\{name}", f"{name}/",
                    f"{name}/.", f"./{name}", f"{name}/..", ronbundle.CONTRACT, "", ".", "\u2028", rng.choice(ODD),
                ))  # fmt: skip
                if rng.random() < 0.3:
                    row[rng.choice(("state", "tree", "id"))] = rng.choice(("proven", contract.get("tree"), "x+dirty"))
            else:
                change(rng, contract)
        held[ronbundle.CONTRACT] = respell(rng, contract).encode("utf-8", "surrogatepass")
        body = ronvectors.body_of(held)
        if rng.random() < 0.15:
            change(rng, body)
        body.pop("bundle_id", None)
        if rng.random() < 0.95:
            body["bundle_id"] = receipt.digest(body)
        return {**held, ronbundle.MANIFEST: respell(rng, body).encode("utf-8", "surrogatepass")}
    except (ValueError, KeyError, TypeError, AttributeError):
        return files


def differential(binary: Path, receipts: int = RECEIPT_MUTATIONS, bundles: int = BUNDLE_MUTATIONS) -> str:
    rng = random.Random(SEED)
    inputs = list(mutations(rng, receipts))
    depths = (500, 9000, 20_000, 200_000) if sys.version_info[:2] in ((3, 12), (3, 13)) else (500,)
    for depth in depths:
        for opening, closing in (("[", "]"), ('{"a":', "}")):
            nest = opening * depth + "1" + closing * depth
            text = receipt.canonical({**_legacy(), "verification": {"x": 0}})
            inputs.append(text.replace(b'"x":0', b'"x":' + nest.encode()))
    answers = batch(binary, [{"data": base64.b64encode(data).decode()} for data in inputs])
    expected = [python_receipt(data) for data in inputs]
    wrong = [
        f"receipt {data[:600]!r}\n  python {want}\n  go     {go_answer(said)}"
        for data, want, said in zip(inputs, expected, answers, strict=True)
        if want != go_answer(said)
    ]
    intact = sum(want == ([],) for want in expected)
    cases = [{rel: base64.b64decode(d) for rel, d in case["files"].items()} for case in ronvectors.vectors()]
    good = [files for files, case in zip(cases, ronvectors.vectors(), strict=True) if case["expect"] == "intact"]
    with TemporaryDirectory() as tmp:
        paths, made = [], []
        for at in range(bundles):
            files = bundle_mutation(rng, good if at % 4 else cases)
            try:
                paths.append(unpack(files, Path(tmp), str(at)))
            except OSError:
                continue
            made.append(files)
        answers = batch(binary, [{"path": str(path)} for path in paths])
        wanted = [python_bundle(path) for path in paths]
        wrong += [
            f"bundle {files}\n  python {want}\n  go     {go_answer(said)}"[:1500]
            for files, want, said in zip(made, wanted, answers, strict=True)
            if want != go_answer(said)
        ]
    standing = sum(want[0] == [] and len(want) > 1 for want in wanted)
    assert intact >= receipts // 8 and standing >= bundles // 8, (
        f"too few intact: {intact} receipts, {standing} bundles"
    )
    assert not wrong, f"{len(wrong)} disagreements\n" + "\n".join(wrong[:12])
    return (
        f"differential {len(inputs)} receipts ({intact} intact) and {len(made)} bundles ({standing} intact), "
        f"0 disagreements, nesting asked to {depths[-1]}"
    )


def run_all() -> list[str]:
    with built() as binary:
        return [check_vectors(binary), differential(binary)]


def test_go_verifier_conforms() -> None:
    """The pytest entry. Without Go it is a skip that says NOT RUN, never a pass."""
    try:
        run_all()
    except NoGo as missing:
        raise SkipTest(f"NOT RUN goverify_conformance: {missing}") from missing


def run_cases() -> None:
    """The planted suite's entry, called by receipt_test.py; it adds no case row."""
    from testgroups import host_skipped  # noqa: PLC0415

    try:
        test_go_verifier_conforms()
    except SkipTest as skipped:
        host_skipped(sys.modules[__name__], 2, str(skipped))


def main() -> int:
    try:
        shipped = Path(sys.argv[1]).resolve(strict=True) if sys.argv[1:] else None
        lines = [check_vectors(shipped), differential(shipped)] if shipped else run_all()
    except NoGo as missing:
        print(f"NOT RUN goverify_conformance: {missing}")
        return 3
    print("\n".join(f"ok    {line}" for line in lines))
    return 0


if __name__ == "__main__":
    sys.exit(main())
