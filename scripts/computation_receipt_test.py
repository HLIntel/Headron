"""Planted tests for computation receipts (execution-to-evidence chain).

proves: every computation binds inputs, version, outputs, and verification to a receipt that verifies from bytes
does_not_prove: that the underlying calculation's mathematical assumptions are economically suitable
closed_by: computation_receipt_test.py, running as part of the done set
"""

from __future__ import annotations

import subprocess
import sys
import tempfile
from pathlib import Path
from unittest import mock

import atlasindex
import microprogram
import receipt
from calculation import Calculation

ROOT = Path(__file__).resolve().parent.parent


def test_build_and_verify_intact() -> None:
    comp = receipt.build_computation_receipt(
        program="finance.variance",
        version="1",
        inputs={"metric": "arr", "value": 100},
        outputs={"diff": 10},
        status="ok",
        checks=[{"id": "finance.variance.contract", "state": "PASS"}],
        evidence_refs=("knowledge.py",),
    )
    assert comp["schema"] == 2
    assert comp["kind"] == "headron.computation_receipt"
    assert comp["program"] == "finance.variance"
    assert comp["version"] == "1"
    assert comp["status"] == "ok"
    assert comp["provenance"] == "fresh"
    assert len(comp["receipt_id"]) == 64
    assert len(comp["input_digest"]) == 64
    assert len(comp["output_digest"]) == 64

    data = receipt.canonical(comp)
    findings = receipt.verify_bytes(data)
    assert not findings, f"expected no findings, got: {findings}"


def test_provenance_is_stamped_and_tamper_evident() -> None:
    """Schema 2 says whether a record executed or was replayed, and lies about it do not verify."""
    fresh = receipt.build_computation_receipt(program="p", version="1", inputs={"x": 1}, outputs={"y": 2}, status="ok")
    reused = receipt.build_computation_receipt(
        program="p", version="1", inputs={"x": 1}, outputs={"y": 2}, status="ok", provenance="reused"
    )
    assert reused["provenance"] == "reused" and reused["receipt_id"] != fresh["receipt_id"]
    assert reused["input_digest"] == fresh["input_digest"] and reused["output_digest"] == fresh["output_digest"]
    assert not receipt.verify_bytes(receipt.canonical(reused)), "a reused record must verify clean"

    relabelled = dict(reused)
    relabelled["provenance"] = "fresh"  # a replay re-stamped as an execution
    assert any("receipt_id does not match" in f for f in receipt.verify_bytes(receipt.canonical(relabelled))), (
        "provenance is outside receipt_id"
    )

    stripped = {k: v for k, v in reused.items() if k != "provenance"}
    stripped["receipt_id"] = receipt.digest({k: v for k, v in stripped.items() if k != "receipt_id"})
    assert any("fields do not match schema 2" in f for f in receipt.verify_bytes(receipt.canonical(stripped))), (
        "schema 2 without provenance is an incomplete record"
    )

    invented = dict(reused)
    invented["provenance"] = "invented"
    invented["receipt_id"] = receipt.digest({k: v for k, v in invented.items() if k != "receipt_id"})
    assert any("provenance is invalid" in f for f in receipt.verify_bytes(receipt.canonical(invented))), (
        "an unknown provenance must be refused"
    )

    rekinded = dict(reused)
    rekinded["kind"] = "headron.receipt"  # a direct caller hands in a record of another kind
    rekinded["receipt_id"] = receipt.digest({k: v for k, v in rekinded.items() if k != "receipt_id"})
    assert receipt.verify_computation_receipt(rekinded) == ["computation receipt schema or kind is invalid"], (
        "schema 2 must check kind as schema 1 does"
    )

    try:
        receipt.build_computation_receipt(
            program="p", version="1", inputs={}, outputs=None, status="unknown", provenance="maybe"
        )
    except ValueError as exc:
        assert "not one of" in str(exc), exc
    else:
        raise AssertionError("a producer must refuse an unknown provenance, not write it")


def test_tamper_detection() -> None:
    comp = receipt.build_computation_receipt(
        program="test.program", version="1", inputs={"x": 1}, outputs={"y": 2}, status="ok"
    )
    # 1. Tampered status
    bad_status = dict(comp)
    bad_status["status"] = "refused"
    findings = receipt.verify_bytes(receipt.canonical(bad_status))
    assert any("receipt_id does not match" in f for f in findings), findings

    # 2. Tampered output
    bad_out = dict(comp)
    bad_out["output_digest"] = "0" * 64
    findings = receipt.verify_bytes(receipt.canonical(bad_out))
    assert any("receipt_id does not match" in f for f in findings), findings

    # 3. Undeclared status with recomputed id
    bad_decl = dict(comp)
    bad_decl["status"] = "invented_status"
    bad_decl["receipt_id"] = receipt.digest({k: v for k, v in bad_decl.items() if k != "receipt_id"})
    findings = receipt.verify_bytes(receipt.canonical(bad_decl))
    assert any("status is outside" in f for f in findings), findings

    # 4. Status ok with null output
    bad_null = dict(comp)
    bad_null["output_digest"] = None
    bad_null["receipt_id"] = receipt.digest({k: v for k, v in bad_null.items() if k != "receipt_id"})
    findings = receipt.verify_bytes(receipt.canonical(bad_null))
    assert any("output_digest is null" in f for f in findings), findings


def test_microprogram_execution_receipt() -> None:
    """The REGISTERED search program, run through the process boundary its declaration requires,
    produces a receipt that verifies — the registry name is `search`; `mind.search` was the refusal
    path, and a refusal proved no boundary execution."""
    # A fresh checkout's first search builds the store inside the boundary: 11 s idle, past the 30 s budget
    # under the enforce pool's load. This proves the receipt, not a cold build, so it reads a current store.
    if atlasindex.verify():
        atlasindex.build()
    res = microprogram.run("search", {"query": "proof", "limit": 2})
    assert res.receipt is not None, "microprogram run must produce a receipt"
    findings = receipt.verify_bytes(receipt.canonical(res.receipt))
    assert not findings, f"microprogram receipt failed verification: {findings}"
    assert res.receipt["program"] == "search"
    assert res.status == "ok", f"the registered search program answered {res.status}: {res.to_dict()}"
    assert res.receipt["status"] == res.status
    assert (res.status == "ok") == (res.receipt["verification"]["verdict"] == "PASS")
    assert res.to_dict().get("receipt") == res.receipt


def test_boundary_execution_receipt() -> None:
    """A registered effectful run that crossed the process boundary still stamps a fresh schema-2
    receipt that verifies from its bytes; the planted program is module-level in microboundary_test,
    so it pickles across and the boundary really carries it."""
    import microboundary_test

    program = microboundary_test._ReceiptThroughBoundary()
    with mock.patch.dict(microprogram.REGISTRY, {program.name: program}):
        res = microprogram.run(program.name)
    assert res.status == "ok", res.to_dict()
    assert res.receipt is not None, "a boundary run must produce a receipt"
    assert res.receipt["provenance"] == "fresh", res.receipt
    findings = receipt.verify_bytes(receipt.canonical(res.receipt))
    assert not findings, f"boundary receipt failed verification: {findings}"


def test_calculation_receipt() -> None:
    class DummyCalc(Calculation):
        name = "test.dummy"
        version = "1"
        next_step = "fix input"
        operation = staticmethod(lambda ctx: ({"doubled": ctx["val"] * 2}, ("ref1",)))

    calc = DummyCalc()
    res = calc.run({"val": 21})
    assert res.status == "ok"
    assert res.output == {"doubled": 42}
    assert res.receipt is not None
    findings = receipt.verify_bytes(receipt.canonical(res.receipt))
    assert not findings, f"calculation receipt failed verification: {findings}"
    assert res.receipt["verification"]["verdict"] == "PASS"

    class BrokenCalc(DummyCalc):
        @staticmethod
        def operation(ctx: object) -> tuple[dict, tuple[str, ...]]:
            raise TypeError("not a number")

    res = BrokenCalc().run({"val": 1})
    assert res.status == "refused" and res.next == "fix input"
    assert res.receipt["verification"] == {
        "verdict": "FAIL",
        "checks": [{"id": "test.dummy.operation", "state": "FAIL", "why": "not a number"}],
    }, res.receipt["verification"]
    assert not receipt.verify_bytes(receipt.canonical(res.receipt))


def test_verdict_is_derived_never_contradicted() -> None:
    """The producer derives the verdict from the checks and refuses a status that contradicts it."""
    rows = [{"id": "a", "verdict": "REUSED", "why": "dropped on PASS"}, {"id": "b", "state": "SKIP"}]
    comp = receipt.build_computation_receipt(
        program="p", version="1", inputs={}, outputs=None, status="unknown", checks=rows
    )
    assert comp["verification"] == {
        "verdict": "NOT RUN",
        "checks": [{"id": "a", "state": "PASS"}, {"id": "b", "state": "SKIP", "why": "verdict 'SKIP'"}],
    }, comp["verification"]
    for status, state in (("ok", "FAIL"), ("refused", "PASS"), ("ok", "SKIP")):
        try:
            receipt.build_computation_receipt(
                program="p", version="1", inputs={}, outputs={}, status=status, checks=[{"id": "c", "state": state}]
            )
        except ValueError as exc:
            assert "contradicts" in str(exc), exc
        else:
            raise AssertionError(f"status {status} with a {state} check must be refused")


def test_legacy_v1_verification_still_verifies() -> None:
    """Receipts written before the one-producer path carried {status, checks}; they must keep verifying."""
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
    legacy = {"receipt_id": receipt.digest(body), **body}
    assert not receipt.verify_bytes(receipt.canonical(legacy))


def test_cli_verification() -> None:
    comp = receipt.build_computation_receipt(
        program="cli.test", version="1", inputs={"a": 10}, outputs={"b": 20}, status="ok"
    )
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as tf:
        tf.write(receipt.dumps(comp))
        tpath = tf.name

    try:
        cli = [sys.executable, str(ROOT / "scripts" / "receipt.py"), "verify", tpath]
        proc = subprocess.run(cli, capture_output=True, text=True, check=False, timeout=60)
        assert proc.returncode == 0, f"receipt verify exited {proc.returncode}: {proc.stderr}"
        assert "computation cli.test v1  status ok" in proc.stdout
        assert (
            subprocess.run(
                [*cli, "--expect-id", comp["receipt_id"], "--expect-verdict", "PASS"], check=False, timeout=60
            ).returncode
            == 0
        )
        assert (
            subprocess.run([*cli, "--expect-verdict", "FAIL"], capture_output=True, check=False, timeout=60).returncode
            == 1
        )
        assert (
            subprocess.run([*cli, "--expect-id", "0" * 64], capture_output=True, check=False, timeout=60).returncode
            == 1
        )
    finally:
        Path(tpath).unlink(missing_ok=True)


def run_cases() -> None:
    test_build_and_verify_intact()
    print("  ok    computation receipt build and verify intact")
    test_provenance_is_stamped_and_tamper_evident()
    print("  ok    computation provenance says fresh or reused, and lies do not verify")
    test_tamper_detection()
    print("  ok    computation receipt tamper detection")
    test_microprogram_execution_receipt()
    print("  ok    the registered search program produces a verifiable receipt")
    test_boundary_execution_receipt()
    print("  ok    a run that crossed the boundary stamps a fresh receipt that verifies clean")
    test_calculation_receipt()
    print("  ok    calculation execution binds inputs, outputs and receipt")
    test_cli_verification()
    print("  ok    CLI verification of computation receipt")
    test_verdict_is_derived_never_contradicted()
    print("  ok    computation verdict derived from checks; contradicting status refused")
    test_legacy_v1_verification_still_verifies()
    print("  ok    legacy v1 {status, checks} computation receipt still verifies")


if __name__ == "__main__":
    run_cases()
    print("PASS  computation_receipt_test")
