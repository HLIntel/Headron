#!/usr/bin/env python3
"""Bundle conformance: the reference `.ron` verifier answers every case of ronvectors.py.

proves: `ronformat.verify` gives each case its labelled answer with one finding on a refused one, standing is what an
  intact case says, no malformed manifest or contract raises, and no case names a file that unpacks outside its folder.
  Deleting any rule of the verifier fails some case, except the few BACKSTOPPED names, and so does every row of
  ron_conformance_mutants.tsv. A standalone run does not import the mutation runner, which
  runs it against a weakened copy.
does_not_prove: that another implementation agrees; run it against `python scripts/ronvectors.py` for that. A symlink
  inside a bundle and a signature are receiptsign_test.py's.
"""

from __future__ import annotations

import base64
import hashlib
import re
import tracemalloc
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from types import ModuleType
from typing import Any

import ronformat
import ronvectors
from receipt_conformance_test import report, undefended_rules, weakened

_VECTOR_PIN = "5ba5b3f5c435c2bb"


VERIFIER = {"path_problem", "standing", "evidence_problems", "_manifest_problems", "_contract_problems", "verify"}

# Rules whose removal leaves every answer unchanged, each with what still refuses or what this format cannot carry.
BACKSTOPPED = {
    "row['state'] != 'proven'": "standing counts only a proven row",
    "not ref": "an empty name is no file's",
    "bundle.is_symlink() or not bundle.is_dir()": "not carried: test_only_a_real_directory_is_a_bundle",
    "bundle.is_symlink()": "not carried: test_only_a_real_directory_is_a_bundle",
    "not bundle.is_dir()": "not carried: test_only_a_real_directory_is_a_bundle",
}


def unpack(files: dict[str, bytes], into: Path, name: str = "case") -> Path:
    bundle = into / f"{name}.ron"
    bundle.mkdir()
    for rel, data in files.items():
        (bundle / rel).parent.mkdir(parents=True, exist_ok=True)
        (bundle / rel).write_bytes(data)
    return bundle


def answer(bundle: Path, module: ModuleType = ronformat) -> tuple[list[str], str]:
    """A verifier's findings, and the standing of an intact bundle on its own tree."""
    findings, contract = module.verify(bundle)
    if findings or contract is None:
        return findings, ""
    rows = contract["obligations"]
    unbound = module.evidence_problems(bundle, rows)
    return [], "open" if module.standing(rows, contract["tree"], unbound)[1] else "proven"


@contextmanager
def unpacked() -> Iterator[list[tuple[dict[str, Any], Path]]]:
    """Every case beside its bundle on disk."""
    with TemporaryDirectory() as tmp:
        yield [
            (case, unpack({rel: base64.b64decode(data) for rel, data in case["files"].items()}, Path(tmp), str(at)))
            for at, case in enumerate(ronvectors.vectors())
        ]


def misanswer(case: dict[str, Any], bundle: Path, module: ModuleType = ronformat) -> str:
    """Why a verifier answers `case` wrongly, or "": a refused case owes exactly one finding, its label's."""
    try:
        findings, standing = answer(bundle, module)
    except Exception as error:  # noqa: BLE001 - a verifier that raises gave no answer
        return f"{case['name']}: raised {type(error).__name__}"
    if case["expect"] == "intact":
        right = not findings and standing == case["standing"]
    else:
        right = len(findings) == 1 and any(mark in findings[0] for mark in ronvectors.MARKS[case["expect"]])
    return "" if right else f"{case['name']}: {findings or standing}"


def test_every_case_answers_as_labelled() -> None:
    with unpacked() as cases:
        wrong = [why for case, bundle in cases if (why := misanswer(case, bundle))]
    assert not wrong, "\n".join(wrong)


def test_cases_are_distinct_and_safe_to_unpack() -> None:
    cases = ronvectors.vectors()
    assert len({case["name"] for case in cases}) == len(cases), "two cases share a name"
    assert {case["expect"] for case in cases} == {"intact", *ronvectors.MARKS}, "a label has no case"
    plain = re.compile(r"[\w. -]+(/[\w. -]+)*", re.ASCII)
    paths = {rel for case in cases for rel in case["files"]}
    unsafe = {rel for rel in paths if not plain.fullmatch(rel) or {".", ".."} & set(rel.split("/"))}
    assert not unsafe, f"a consumer would write {unsafe}"


def test_case_bytes_are_pinned() -> None:
    """A moved pin means a rule or a case changed, and every other verifier must be run again."""
    found = hashlib.sha256(ronvectors.dumps().encode("utf-8")).hexdigest()
    assert found.startswith(_VECTOR_PIN), f"the cases now hash to {found[:16]}"


def test_only_a_real_directory_is_a_bundle() -> None:
    with TemporaryDirectory() as tmp:
        good = unpack(ronvectors.bundle(), Path(tmp))
        link, plain = Path(tmp) / "link.ron", Path(tmp) / "plain.ron"
        link.symlink_to(good, target_is_directory=True)
        plain.write_bytes(b"{}")
        said = [ronformat.verify(path)[0] for path in (good, link, plain, Path(tmp) / "absent.ron")]
    assert not said[0] and all(len(s) == 1 and "is not a bundle directory" in s[0] for s in said[1:]), said


def test_no_input_raises() -> None:
    """Every manifest, contract and obligation field dropped or set to every JSON type: an answer, never a raise."""
    nested = b"[" * 60_000 + b"]" * 60_000
    values: tuple[Any, ...] = (None, True, -1, 1.5, "", "x", "\ud800", [], [[]], {}, {"a": []})
    body = ronvectors.body_of(ronvectors.payload())
    inputs = [ronvectors.bundle(edit=lambda b, f=field: b.pop(f)) for field in body]
    inputs += [ronvectors.bundle(**{field: value}) for field in body for value in values]
    inputs += [ronvectors.listing(ronvectors.LOG, value) for value in values]
    contracts = [ronvectors.contract(**{f: v}) for f in ("task", "tree", "obligations") for v in values]
    contracts += [ronvectors.contract(ronvectors.row(**{f: v})) for f in ronvectors.ROW for v in values]
    contracts += [ronvectors.contract(value) for value in values]
    contracts.append(ronvectors.contract(ronvectors.row(evidence="@")).replace(b'"@"', nested))
    inputs += [ronvectors.bundle(ronvectors.payload(data)) for data in contracts]
    digest = ronvectors.ZERO.encode()
    listed = ronvectors.listing(ronvectors.LOG)
    inputs.append({**listed, ronformat.MANIFEST: listed[ronformat.MANIFEST].replace(b'"' + digest + b'"', nested)})
    for files in inputs:
        try:
            with TemporaryDirectory() as tmp:
                answer(unpack(files, Path(tmp)))
        except Exception as error:
            raise AssertionError(f"raised {type(error).__name__} on {files[ronformat.MANIFEST][:200]!r}") from error


def test_a_large_file_is_not_held_in_memory() -> None:
    """A bundle from elsewhere names its own sizes: verifying one must not take as much memory as it lists."""
    size = 32 << 20
    with TemporaryDirectory() as tmp:
        bundle = unpack(ronvectors.bundle(ronvectors.payload(log=bytes(size))), Path(tmp))
        tracemalloc.start()
        try:
            findings, _ = answer(bundle)
            peak = tracemalloc.get_traced_memory()[1]
        finally:
            tracemalloc.stop()
        assert not findings, findings
        assert peak < size // 4, f"verifying a {size} byte evidence file held {peak} bytes"
        with (bundle / ronvectors.LOG).open("r+b") as stream:
            stream.seek(-1, 2)
            stream.write(b"x")
        assert answer(bundle)[0] == [f"{ronvectors.LOG} does not match its digest; it was edited after packing"]


def test_every_rule_and_mutant_is_caught() -> None:
    """A rule no case covers is one a second implementation can omit and still conform."""
    import mutants  # noqa: PLC0415 - kept out of a standalone run, which the mutation runner makes

    source = Path(ronformat.__file__).read_text(encoding="utf-8")
    _, _, rows = mutants.read_table(mutants.SCRIPTS / "ron_conformance_mutants.tsv")
    stale = [name for name, old, new in rows if old == new or source.count(old) != 1]
    assert not stale, f"rows that no longer match ronformat.py once: {stale}"
    with unpacked() as cases:

        def answers(module: ModuleType) -> bool:
            return not any(misanswer(case, bundle, module) for case, bundle in cases)

        survivors = [name for name, old, new in rows if answers(weakened(ronformat, source.replace(old, new)))]
        assert not survivors, f"mutants no case catches: {survivors}"
        undefended = undefended_rules(source, ronformat, VERIFIER.__contains__, answers)
        assert undefended == set(BACKSTOPPED), undefended ^ set(BACKSTOPPED)


def main() -> int:
    return report(
        test_every_case_answers_as_labelled,
        test_cases_are_distinct_and_safe_to_unpack,
        test_case_bytes_are_pinned,
        test_only_a_real_directory_is_a_bundle,
        test_no_input_raises,
        test_a_large_file_is_not_held_in_memory,
    )


def run_cases() -> None:
    """The planted suite's entry: receipt_test.py calls it, with no case row."""
    if main():
        raise SystemExit("FAIL ron conformance")
    test_every_rule_and_mutant_is_caught()


if __name__ == "__main__":
    if main():
        raise SystemExit("FAIL ron_conformance")
