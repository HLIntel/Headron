#!/usr/bin/env python3
"""Receipt conformance: the reference verifier answers every conformance vector and every computation case.

proves: `receipt.verify_bytes` gives each vector of receiptvectors.py its labelled answer, and refuses a computation
  receipt whose verification verdict or status the checks contradict, without raising on any input. It imports only
  receipt and receiptvectors, so the mutation runner can run it against a weakened copy
  (receipt_conformance_mutants.tsv).
does_not_prove: that another implementation agrees; run it against `python scripts/receiptvectors.py` for that.
"""

from __future__ import annotations

import io
import json
from collections.abc import Callable
from contextlib import redirect_stdout, suppress
from pathlib import Path
from tempfile import TemporaryDirectory

import receipt
import receiptvectors


def misanswered(verify: Callable[[bytes], list[str]] = receipt.verify_bytes) -> list[str]:
    """Names of the vectors `verify` answers wrongly: a finding on an intact case, none on a refused one, a refusal
    without its label's phrase, or a raise in place of an answer."""
    wrong = []
    for case in receiptvectors.vectors():
        try:
            found = verify(case["text"].encode("utf-8"))
        except Exception as error:  # noqa: BLE001 - a verifier that raises gave no answer
            wrong.append(f"{case['name']}: raised {type(error).__name__}")
            continue
        mark = receiptvectors.MARKS.get(case["expect"])
        if bool(found) == (case["expect"] == "intact") or (mark and not any(mark in f for f in found)):
            wrong.append(case["name"])
    return wrong


def _sealed(body: dict) -> bytes:
    fields = {key: value for key, value in body.items() if key != "receipt_id"}
    return receipt.canonical({"receipt_id": receipt.digest(fields), **fields})


def _computation(status: str = "ok", states: tuple[str, ...] = ("PASS", "PASS")) -> dict:
    return receipt.build_computation_receipt(
        program="finance.variance",
        version="1",
        inputs={"actual": "105", "plan": "100"},
        outputs={"variance": "5"} if status == "ok" else None,
        status=status,
        checks=[{"id": f"finance.variance.c{i}", "state": state} for i, state in enumerate(states)],
    )


def _legacy() -> dict:
    body = {
        "schema": 1,
        "kind": receipt.COMPUTATION_KIND,
        "program": "legacy.calc",
        "version": "1",
        "status": "ok",
        "input_digest": receipt.digest({"x": 1}),
        "output_digest": receipt.digest({"y": 2}),
        "verification": {"status": "PASS", "checks": [{"id": "legacy.calc.contract", "state": "PASS"}]},
        "evidence_refs": [],
    }
    return {"receipt_id": receipt.digest(body), **body}


def computation_cases() -> list[tuple[str, bytes, str]]:
    """(name, bytes, expected): "" for intact, else a phrase some finding must contain."""
    ok, legacy = _computation(), _legacy()
    failed = {"verdict": "FAIL", "checks": [{"id": "finance.variance.c0", "state": "FAIL"}]}
    overflow = receipt.canonical({**legacy, "verification": {**legacy["verification"], "tolerance": "BIG"}})
    return [
        ("v2 ok", receipt.canonical(ok), ""),
        ("v2 refused", receipt.canonical(_computation("refused", ("FAIL",))), ""),
        ("v1 legacy", receipt.canonical(legacy), ""),
        ("edited after sealing", receipt.canonical({**ok, "version": "2"}), "receipt_id does not match"),
        (
            "verdict the checks contradict",
            _sealed({**ok, "verification": {**failed, "verdict": "PASS"}}),
            "is not what the checks give",
        ),
        ("status the verdict contradicts", _sealed({**ok, "verification": failed}), "contradicts the checks"),
        ("number too large for a float", overflow.replace(b'"BIG"', b"1e999"), "non-finite"),
        ("not a number", overflow.replace(b'"BIG"', b"NaN"), "non-finite"),
    ]


def test_compact_receipt_fits_reader_limit() -> None:
    body = receiptvectors.make(diff_summary="")
    # Fill the byte budget, including the writer's trailing newline.
    body["diff_summary"] = "x" * (receipt.MAX_RECEIPT_BYTES - len(receipt.canonical(body)) - 1)
    body = receiptvectors.seal(body)
    assert len(json.dumps(body, indent=2).encode()) > receipt.MAX_RECEIPT_BYTES
    wire = receipt.dumps(body).encode()
    assert len(wire) == receipt.MAX_RECEIPT_BYTES
    assert json.loads(wire) == body
    assert not receipt.verify_bytes(wire)
    body["diff_summary"] += "x"
    with suppress(ValueError):
        receipt.dumps(body)
        raise AssertionError("writer emitted an oversized receipt")


def test_features_cli() -> None:
    with TemporaryDirectory() as tmp:
        path = Path(tmp) / "receipt.json"

        with redirect_stdout(io.StringIO()) as out:
            assert receipt.main(["features", str(path)]) == 1
        assert json.loads(out.getvalue()) == {"error": "unreadable_receipt"}

        def features(data: bytes, expected: int = 0) -> dict:
            path.write_bytes(data)
            with redirect_stdout(io.StringIO()) as out:
                assert receipt.main(["features", str(path)]) == expected
            return json.loads(out.getvalue())

        body = receiptvectors.make(("PASS", "FAIL"))
        row = features(receipt.canonical(body))
        assert row["verdict"] == "FAIL" and row["receipt_id"] == body["receipt_id"]
        assert len(row["vector"]) == 64 and sum(row["vector"]) == 2
        changed = receiptvectors.make(("PASS", "FAIL"), diff_summary="different")
        changed["checks"].reverse()
        reordered = features(receipt.canonical(receiptvectors.seal(receiptvectors.evidence(changed))))
        assert reordered["vector"] == row["vector"] and reordered["receipt_id"] != row["receipt_id"]
        assert features(receipt.canonical(_legacy()))["verdict"] is None
        assert features(receipt.canonical(_legacy()))["vector"] == [0] * 64
        assert sum(features(receipt.canonical(_computation()))["vector"]) == 2
        for invalid in (b"{}", b" " * (receipt.MAX_RECEIPT_BYTES + 1)):
            refused = features(invalid, 1)
            assert refused["error"] == "invalid_receipt" and "vector" not in refused
            assert set(refused) == {"error", "finding_count"} and refused["finding_count"] >= 1
        # Planted leak: findings echo a check id, so a refusal must carry none of it into machine output.
        sentinel = "planted-leak-marker"
        leaky = receiptvectors.seal(receiptvectors.evidence(receiptvectors.make(("PASS", "FAIL"))))
        leaky["checks"][0]["id"] = sentinel
        refused = features(json.dumps(leaky, separators=(",", ":")).encode(), 1)
        assert refused["error"] == "invalid_receipt" and sentinel not in json.dumps(refused)
        assert set(refused) == {"error", "finding_count"} and refused["finding_count"] >= 1
        corpus = [
            receipt.build(
                [{"id": f"g{i}", "verdict": "PASS"}, {"id": f"k{i % 3}", "verdict": "FAIL"}],
                base_commit="a" * 40,
                policy_digest="b" * 64,
                input_digest="c" * 64,
            )
            for i in range(18)
        ]
        bench = receipt.retrieval_benchmark(corpus)
        assert bench["receipts"] == 18 and bench["unique_pairs"] == 21
        assert bench["collisions"] >= 0 and bench["top1_agreement"] is not None


def test_every_vector_answers_as_labelled() -> None:
    wrong = misanswered()
    assert not wrong, f"misanswered vectors: {wrong}"


def test_every_computation_case_answers_as_expected() -> None:
    wrong = []
    for name, data, phrase in computation_cases():
        try:
            found = receipt.verify_bytes(data)
        except Exception as error:  # noqa: BLE001 - a verifier that raises gave no answer
            wrong.append(f"{name}: raised {type(error).__name__}: {error}")
            continue
        if (not phrase and found) or (phrase and not any(phrase in f for f in found)):
            wrong.append(f"{name}: {found}")
    assert not wrong, "\n".join(wrong)


def main() -> int:
    failed = 0
    for case in (
        test_every_vector_answers_as_labelled,
        test_every_computation_case_answers_as_expected,
        test_compact_receipt_fits_reader_limit,
        test_features_cli,
    ):
        try:
            case()
            print(f"  ok    {case.__name__}")
        except AssertionError as error:
            failed += 1
            print(f"  FAIL  {case.__name__}: {error}")
    return 1 if failed else 0


def run_cases() -> None:
    """The planted suite's entry: receipt_test.py calls it, and it runs the mutation runner's cases, which kill every
    row of receipt_conformance_mutants.tsv. It adds no CASES row, so the shard pins in testgroups.py do not move."""
    if main():
        raise SystemExit("FAIL receipt conformance")
    import mutants_test  # noqa: PLC0415 - kept out of a standalone run, which the mutation runner makes

    mutants_test.run_cases()


if __name__ == "__main__":
    if main():
        raise SystemExit("FAIL receipt_conformance")
