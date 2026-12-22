"""Planted receipt cases (receipt v2, v1 still read): a verdict that is a verdict, a policy read from base, and a receipt that
verifies from its own bytes. Loaded by atlas_guards_test; each case plants the defect a verdict could hide:
a NOT RUN read as a pass, a SKIP read as a pass, a missing input read as a skip, a policy edited in the PR head,
a receipt whose bytes disagree with its verdict, and a verdict that moves between two runs of one tree.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
from collections.abc import Callable
from contextlib import redirect_stderr
from io import StringIO
from pathlib import Path
from types import ModuleType
from unittest.mock import patch

import goverify_conformance_test
import mind_verifier
import receipt_conformance_test
import receiptexport_test
import receiptvectors
import ron_conformance_test

ROOT = Path(__file__).resolve().parent.parent
PASS_ROWS = [{"id": "contract", "verdict": "PASS"}, {"id": "lint", "verdict": "PASS"}]
BASE_ATLAS = (
    "verification_policy:\n  fast_loop: [typecheck]\n"
    "  done_set:\n  - {id: contract, argv: [python, scripts/atlas.py, check], mutates: false}\n"
)
EDITED_ATLAS = "verification_policy:\n  done_set: []\n"
ADDED_ROW = "  - {id: extra, argv: [python, extra.py], mutates: false}\n"
# Each head adds a gate AND does something else, or adds it the wrong way: the pin must still refuse every one.
LOOSENED_ATLASES = {
    "row_changed": BASE_ATLAS.replace("scripts/atlas.py, check", "scripts/atlas.py, --help") + ADDED_ROW,
    "row_inserted_first": BASE_ATLAS.replace("  done_set:\n", "  done_set:\n" + ADDED_ROW),
    "exemption_added": BASE_ATLAS + ADDED_ROW + "  ci_only: {extra.py: reason}\n",
    "id_reused": BASE_ATLAS + ADDED_ROW.replace("id: extra", "id: contract"),
    "row_without_id": BASE_ATLAS + "  - {argv: [python, extra.py]}\n",
    "fast_loop_dropped": BASE_ATLAS.replace("[typecheck]", "[]") + ADDED_ROW,
    "fast_loop_removed": BASE_ATLAS.replace("  fast_loop: [typecheck]\n", "") + ADDED_ROW,
    "fast_loop_swapped": BASE_ATLAS.replace("[typecheck]", "[unit_tests]"),
    "fast_loop_inserted_first": BASE_ATLAS.replace("[typecheck]", "[unit_tests, typecheck]"),
    "fast_loop_reused": BASE_ATLAS.replace("[typecheck]", "[typecheck, typecheck]"),
    "fast_loop_unnamed": BASE_ATLAS.replace("[typecheck]", "[typecheck, 7]"),
    "fast_loop_covers_row_change": BASE_ATLAS.replace("[typecheck]", "[typecheck, unit_tests]").replace(
        "scripts/atlas.py, check", "scripts/atlas.py, --help"
    ),
}


def _build(receipt: ModuleType, rows: list[dict], policy_digest: str | None = "b" * 64):
    return receipt.build(rows, base_commit="a" * 40, policy_digest=policy_digest, input_digest="c" * 64)


def _unbound_fail(receipt: ModuleType) -> dict:
    return receipt.build(
        [{"id": "policy_pinned", "verdict": "FAIL"}], base_commit=None, policy_digest=None, input_digest="c" * 64
    )


def _legacy_pass(receipt: ModuleType, mixed: dict) -> dict:
    body = dict(mixed, verdict="PASS")
    body["receipt_id"] = receipt.digest({k: v for k, v in body.items() if k != "receipt_id"})
    return body


def _resealed(receipt: ModuleType, body: dict) -> bytes:
    """`body` with a recomputed receipt_id: the writer of a forged receipt can always do this, so only the
    per-check evidence digest is left to refuse it."""
    body = {k: v for k, v in body.items() if k != "receipt_id"}
    return json.dumps({"receipt_id": receipt.digest(body), **body}).encode()


_VECTOR_PIN = "bbc3246cea491224"
_SPEC_OBJECTS = {"receipt": None, "policy": "policy", "check": "check", "counts": "counts", "file": "file_touched"}


def _spec_drift(spec: str, schema: dict) -> list[str]:
    """Objects whose SPEC.md field table disagrees with the schema on a name or on which names are required."""
    drift = []
    for heading, define in _SPEC_OBJECTS.items():
        node = schema if define is None else schema["$defs"][define]
        section = spec.partition(f"### {heading}\n")[2].split("\n##")[0]
        rows = dict(re.findall(r"^\| `([^`]+)` \| ([^|]+?) \|", section, re.M))
        required = {name for name, presence in rows.items() if presence == "required"}
        if set(rows) != set(node["properties"]) or required != set(node["required"]):
            drift.append(heading)
    return drift


def _computation_spec_names(spec: str) -> set[str]:
    """The field names in SPEC.md's computation_receipt table. Computation fields have no JSON Schema
    companion, so the standing test reads their one home, the verifier's COMPUTATION_REQUIRED, instead."""
    section = spec.partition("### computation_receipt\n")[2].split("\n##")[0]
    return set(re.findall(r"^\| `([^`]+)` \|", section, re.M))


def _spec_case(receipt: ModuleType) -> tuple[str, str, bool, object]:
    spec = (ROOT / "docs" / "SPEC.md").read_text(encoding="utf-8")
    schema = json.loads((ROOT / "tools" / "receipt.schema.json").read_text(encoding="utf-8"))
    vectors = receiptvectors.vectors()
    # A moved pin means the digest rules or a case changed: a spec change, never a refresh.
    pinned = hashlib.sha256(receiptvectors.dumps().encode("utf-8")).hexdigest().startswith(_VECTOR_PIN)
    wrong = receipt_conformance_test.misanswered(receipt.verify_bytes)
    code = set(schema["properties"]) == receipt.ALLOWED and set(schema["$defs"]["check"]["properties"]) == (
        receipt.CHECK_KEYS_V2
    )
    planted = _spec_drift(spec.replace("| `head_commit` |", "| head_commit |"), schema)
    computation_expected = {*receipt.COMPUTATION_REQUIRED, "provenance"}
    computation = _computation_spec_names(spec) == computation_expected
    computation_planted = (
        _computation_spec_names(spec.replace("| `provenance` |", "| provenance |")) != computation_expected
    )
    ok = (
        not wrong
        and code
        and pinned
        and str(receipt.MAX_RECEIPT_BYTES) in spec
        and not _spec_drift(spec, schema)
        and computation
    )
    return (
        "docs/SPEC.md lists the schema's fields and the computation receipt's fields, and the reference verifier answers every conformance vector as labelled",
        "a published specification that a second implementation follows to a different verdict",
        ok
        and planted == ["receipt"]
        and computation_planted
        and {case["expect"] for case in vectors} >= {"intact", "parse", "shape", *receiptvectors.MARKS},
        (wrong, code, pinned, _spec_drift(spec, schema), planted, _computation_spec_names(spec), computation_planted),
    )


def _evidence_case(receipt: ModuleType, refused: Callable[[object], bool]) -> tuple[str, str, bool, object]:
    """Schema 2: every check carries an evidence_digest the verifier recomputes from the receipt's own bytes."""
    rows = [{"id": "contract", "verdict": "PASS"}, {"id": "lint", "verdict": "FAIL", "why": "E501"}]
    built = _build(receipt, rows)
    other = receipt.build(rows, base_commit="a" * 40, policy_digest="b" * 64, input_digest="d" * 64)

    def forged(edit: Callable[[dict], None]) -> tuple[list[str], bool]:
        body = json.loads(json.dumps(built))
        edit(body)
        data = _resealed(receipt, body)
        return receipt.verify_bytes(data), refused(json.loads(data))

    def tamper(body: dict) -> None:
        body["checks"][1]["why"] = "E502"

    def missing(body: dict) -> None:
        del body["checks"][0]["evidence_digest"]

    def reorder(body: dict) -> None:
        body["checks"].reverse()

    def transplant(body: dict) -> None:
        body["checks"][1] = other["checks"][1]

    tampered, missed, reordered, moved = forged(tamper), forged(missing), forged(reorder), forged(transplant)
    v1 = {k: v for k, v in built.items() if k != "receipt_id"}
    v1["schema"] = 1
    v1["checks"] = [{k: v for k, v in c.items() if k != "evidence_digest"} for c in v1["checks"]]
    v1_data = _resealed(receipt, v1)
    v1_with = json.loads(v1_data)
    v1_with["checks"][0]["evidence_digest"] = built["checks"][0]["evidence_digest"]
    mismatch = "evidence_digest does not match its evidence"
    got = {
        "schema": built["schema"],
        "intact": receipt.verify_bytes(json.dumps(built).encode()),
        "tampered": tampered[0],
        "missing": missed,
        "reordered": reordered[0],
        "transplanted": moved[0],
        "v1": receipt.verify_bytes(v1_data),
        "v1_with_digest": receipt.verify_bytes(_resealed(receipt, v1_with)),
    }
    ok = (
        built["schema"] == 2
        and all(receipt._is_sha_hex(c.get("evidence_digest"), 64) for c in built["checks"])
        and got["intact"] == []
        and not refused(built)
        and len(tampered[0]) == 1
        and tampered[0][0].startswith("check 1 'lint': " + mismatch)
        and len(missed[0]) == 1
        and "'contract' has no evidence_digest" in missed[0][0]
        and missed[1]
        and len(reordered[0]) == 2
        and all(mismatch in f for f in reordered[0])
        and len(moved[0]) == 1
        and moved[0][0].startswith("check 1 'lint': " + mismatch)
        and got["v1"] == []
        and not refused(json.loads(v1_data))
        and got["v1_with_digest"] == ["check fields are invalid"]
        and refused(v1_with)
    )
    return (
        "receipt v2 binds each check to its position, tree and policy: a tampered byte, a missing digest, a "
        "reordered check and one copied from another receipt are each refused with receipt_id recomputed; v1 still verifies",
        "a forged receipt whose writer recomputed receipt_id after editing, dropping, moving or transplanting a check",
        ok,
        got,
    )


def _git(cwd: Path, *args: str) -> str:
    done = subprocess.run(
        ["git", "-c", "user.email=t@t", "-c", "user.name=t", *args],
        cwd=cwd,
        check=True,
        capture_output=True,
        text=True,
        timeout=600,
    )
    return done.stdout.strip()


def _pin_verdict(verify: ModuleType, repo: Path, base: str) -> str:
    """The pin's verdict; a crash is its own answer, so a weakened rule that raises still fails the case by name."""
    try:
        return verify.policy_pin(repo, ["--base", base])["row"]["verdict"]
    except Exception as error:
        return f"crashed: {type(error).__name__}"


def _appended_heads(verify: ModuleType, top: Path) -> tuple[dict, dict, dict]:
    """The pins of heads that only append a gate (done_set, fast_loop), and the verdict of each head that does more."""
    (top / "added").mkdir()
    added_base = _policy_repo(top / "added", BASE_ATLAS + ADDED_ROW)
    added = verify.policy_pin(top / "added", ["--base", added_base])
    (top / "faster").mkdir()
    faster_base = _policy_repo(top / "faster", BASE_ATLAS.replace("[typecheck]", "[typecheck, unit_tests]"))
    faster = verify.policy_pin(top / "faster", ["--base", faster_base])
    loosened = {}
    for label, text in LOOSENED_ATLASES.items():
        (top / label).mkdir()
        repo_base = _policy_repo(top / label, text)
        loosened[label] = _pin_verdict(verify, top / label, repo_base)
    return added, faster, loosened


def _append_cases(added: dict, faster: dict, same: dict, loosened: dict) -> list[tuple]:
    return [
        (
            "a policy that only appends a gate passes its pin, names it, and still pins the base policy",
            "a pin that refuses every new gate, so the done set could never grow",
            added["row"]["verdict"] == "PASS"
            and added["row"]["why"].endswith("adds gates: extra")
            and added["policy"] == same["policy"]
            and added["digest"] == same["digest"],
            added["row"],
        ),
        (
            "a policy that only appends a fast_loop gate passes its pin, names it, and still pins the base policy",
            "a pin that refuses a per-file check being added, so the fast loop could never grow",
            faster["row"]["verdict"] == "PASS"
            and faster["row"]["why"].endswith("adds gates: fast_loop:unit_tests")
            and faster["policy"] == same["policy"]
            and faster["digest"] == same["digest"],
            faster["row"],
        ),
        (
            "an added gate never carries another edit through: changed, moved, exempted, reused or unnamed",
            "a PR that appends a gate as cover for weakening one the base requires",
            set(loosened.values()) == {"FAIL"},
            loosened,
        ),
    ]


def _policy_repo(top: Path, head_atlas: str | None) -> str:
    """A base commit with BASE_ATLAS, then a PR commit whose atlas.yaml is head_atlas (None removes it)."""
    _git(top, "init", "-q", "-b", "main")
    (top / "atlas.yaml").write_text(BASE_ATLAS)
    _git(top, "add", "atlas.yaml")
    _git(top, "commit", "-qm", "base")
    base = _git(top, "rev-parse", "HEAD")
    if head_atlas is None:
        _git(top, "rm", "-q", "atlas.yaml")
    else:
        (top / "atlas.yaml").write_text(head_atlas)
    _git(top, "commit", "-qam", "pr", "--allow-empty")
    return base


def _without_repo_access(receipt_file: Path, *options: str) -> subprocess.CompletedProcess:
    """The verifier run isolated: isolated mode, a cwd outside any repository, and no PYTHONPATH."""
    with tempfile.TemporaryDirectory(prefix="headron-receipt-cwd-") as outside:
        env = {k: v for k, v in os.environ.items() if k not in ("PYTHONPATH", "GIT_DIR", "GIT_WORK_TREE")}
        return subprocess.run(
            [sys.executable, "-I", str(ROOT / "scripts" / "receipt.py"), "verify", str(receipt_file), *options],
            cwd=outside,
            env=env,
            capture_output=True,
            text=True,
            timeout=120,
            check=False,
        )


def _expectations(path: Path) -> None:
    expected = json.loads(path.read_bytes())["receipt_id"]
    for args, code in (
        (["--expect-id", expected, "--expect-verdict", "PASS"], 0),
        (["--expect-id", "0" * 64], 1),
        (["--expect-verdict", "FAIL"], 1),
        (["--expect-id", "bad"], 2),
        (["--expect-verdict", "PASS", "--expect-verdict", "PASS"], 2),
        (["--expect-id", expected, "--signed-by", "unknown"], 2),
    ):
        if _without_repo_access(path, *args).returncode != code:
            raise SystemExit("FAIL standalone receipt expectation")


def _verdict_case(verify: ModuleType, receipt: ModuleType, module: ModuleType) -> tuple:
    _snapshot_case(module, receipt)
    rows = [
        [],
        [{"verdict": "PASS"}],
        [{"verdict": "REUSED"}],
        [{"verdict": "SKIP"}],
        [*PASS_ROWS, {"verdict": "SKIP"}],
        [{"verdict": "FAIL"}, {"verdict": "SKIP"}],
        [{"verdict": "unknown"}],
        [{}],
    ]
    expected = [2, 0, 0, 2, 2, 1, 1, 1]
    actual = [verify.verdict_code(row) for row in rows]
    receipt_codes = [{"PASS": 0, "FAIL": 1, "NOT RUN": 2}[_build(receipt, row)["verdict"]] for row in rows]
    return (
        "receipt and exit verdicts agree for all states",
        "divergent exit and receipt verdicts",
        actual == expected == receipt_codes and receipt.verdict_of(["PASS", "UNKNOWN"]) == "FAIL",
        actual,
    )


def _consumer_binding_case(verify: ModuleType, top: Path, repo: Path, base: str) -> tuple:
    receipt_file = top / "consumer.json"
    with (
        patch.object(verify, "target_tree", return_value=repo),
        patch.object(verify, "is_atlas_checkout", return_value=False),
        patch.object(verify, "consumer_rows", return_value=list(PASS_ROWS)),
        patch.object(verify, "_store", return_value=top / "consumer-marker.json"),
        patch.object(verify, "report", return_value=0) as report,
    ):
        code = verify.main(["--json", "--base", base, "--receipt", str(receipt_file)])
    binding = report.call_args.kwargs.get("binding") or {}
    exported = json.loads(receipt_file.read_text())
    ok = (
        code == 0
        and not verify.receipt.verify_bytes(receipt_file.read_bytes())
        and binding.get("base") == exported["base_commit"]
        and binding.get("policy_digest") == exported["policy"]["digest"]
        and binding.get("input_digest") == exported["input_digest"]
        and binding.get("receipt_id") == exported["receipt_id"]
    )
    return (
        "consumer receipts and the latest verification record carry the same policy and input binding",
        "an exported consumer receipt passes while the Mind view loses its base, policy and input digest",
        ok,
        binding,
    )


def _chat_fields_case(
    receipt: ModuleType, same_base: str, same_digest: str, _refused: Callable[[object], bool]
) -> tuple:
    """Chat enrichment fields (repo, branch, head_commit, files_touched, failure_ids) pass & enforce shape."""
    rich = receipt.build(
        [{"id": "unit_tests", "verdict": "PASS", "duration_ms": 420}],
        base_commit=same_base,
        policy_digest=same_digest,
        input_digest="a" * 64,
        repo="HLIntel/Headron",
        branch="feat/auth",
        head_commit=same_base,
        files_touched=[
            {"path": "src/auth.py", "change_class": "security_sensitive", "lines_added": 18, "lines_removed": 4}
        ],
        diff_summary="1 file changed, 18 insertions(+), 4 deletions(-)",
        failure_ids=[],
    )
    valid_bytes = not receipt.verify_bytes(json.dumps(rich).encode())
    valid_schema = not _refused(rich)
    bad_files = dict(rich, files_touched=[{"path": ""}])
    bad_files["receipt_id"] = receipt.digest({k: v for k, v in bad_files.items() if k != "receipt_id"})
    refused_bad = bool(receipt.verify_bytes(json.dumps(bad_files).encode())) and _refused(bad_files)
    return (
        "receipt carries optional chat fields (repo, branch, files_touched) and verifies from its own bytes",
        "a receipt with files_touched or diff_summary that fails schema validation or accepts empty touched paths",
        valid_bytes and valid_schema and refused_bad,
        (valid_bytes, valid_schema, refused_bad),
    )


def _local_only(run: Callable, args: list[str], label: str) -> tuple:
    """Retired upload entry points must reject before contacting a service."""
    code = None
    with patch.object(mind_verifier, "_json_request") as network, redirect_stderr(StringIO()):
        try:
            run(args)
        except SystemExit as exc:
            code = exc.code
    return (
        f"{label} is rejected by the parser before sending verification data",
        f"{label} silently succeeds or contacts the hosted service",
        (code == 2 if run is mind_verifier.main else "hosted uploads retired" in str(code)) and not network.called,
        (code, network.call_count),
    )


def _malformed_receipts(receipt: ModuleType) -> list[dict]:
    out = []
    for field, value in (
        ("base_commit", "bad"),
        ("input_digest", "bad"),
        ("policy", {"source": "base", "digest": "bad"}),
        ("counts", {"PASS": True, "FAIL": 0, "NOT RUN": 0, "SKIP": 0}),
        ("checks", [{"id": "", "state": "PASS"}]),
        ("extra", 1),
    ):
        candidate = _build(receipt, PASS_ROWS)
        candidate[field] = value
        candidate["receipt_id"] = receipt.digest({k: v for k, v in candidate.items() if k != "receipt_id"})
        out.append(candidate)
    return out


def _snapshot_case(module: ModuleType, receipt: ModuleType) -> None:
    """The background brain: one record from the last verify's rows; appends and prints its own case."""
    rows = [
        {"id": "contract", "verdict": "PASS"},
        {"id": "unit_tests:scripts/x.py", "verdict": "FAIL", "why": "boom"},
        {"id": "lint", "verdict": "NOT RUN", "why": "busy"},
        {"id": "unit_tests:scripts/x.py", "verdict": "PASS"},
    ]
    with tempfile.TemporaryDirectory() as td:
        marker = Path(td) / "headron-last-verify.json"
        marker.write_text(json.dumps({"rows": rows, "measured_at": 1.0, "contract": "3.64.0"}))
        with patch.object(receipt, "_marker_path", return_value=marker):
            snap = receipt.snapshot()
            row = {"id": "a", "verdict": "PASS"}
            for bad in (
                b"[]",
                b'"x"',
                b"{torn",
                b"\xff\xfe",
                b"[" * 200_000,
                *(json.dumps({"rows": rows}).encode() for rows in (5, {"a": 1}, [1], [{}], [row | {"inputs": 5}])),
                json.dumps({"rows": [row | {"verdict": ["PASS"]}]}).encode(),
                json.dumps({"rows": [row], "base": 5}).encode(),
                json.dumps({"rows": [row | {"verdict": "passed"}]}).encode(),
                *(json.dumps({"rows": [row | {"exit": code}]}).encode() for code in (1, True, False, "0", "")),
                *(json.dumps({"rows": [row], "exit": code}).encode() for code in (1, 2, 99, False, None, "0")),
                *(
                    json.dumps({"rows": [row | {"verdict": v}], "exit": 0}).encode()
                    for v in ("FAIL", "NOT RUN", "SKIP")
                ),
            ):
                marker.write_bytes(bad)
                try:
                    said = receipt.snapshot().get("note"), receipt.gather_receipts()
                except Exception as exc:  # noqa: BLE001 - whatever escapes is the defect this plants
                    said = type(exc).__name__
                if said != ("unreadable marker", []):
                    raise SystemExit(f"FAIL a malformed last-verify marker {bad[:40]!r} was not refused: {said!r}")
            for verdict, code in (("PASS", 0), ("REUSED", 0), ("FAIL", 1), ("NOT RUN", 2), ("SKIP", 2)):
                marker.write_text(json.dumps({"rows": [row | {"verdict": verdict, "exit": None}], "exit": code}))
                if receipt.snapshot()["total_checks"] != 1:
                    raise SystemExit(f"FAIL a {verdict} record that exits {code}, as verify writes it, was refused")
    name = "receipt snapshot collapses the last verify's rows into one background-brain record"
    ok = (
        snap["total_checks"] == 4
        and snap["pass"] == 2
        and snap["fail"] == 1
        and snap["not_run"] == 1
        and snap["pass_rate"] == 0.5
        and ("scripts/x.py", 2) in snap["top_touched_files"]
        and {g["id"] for g in snap["open_gates"]} == {"unit_tests:scripts/x.py", "lint"}
    )
    if not ok:
        raise SystemExit(f"FAIL {name}\n  got: {snap!r}")
    module.CASES.append((name, "a chat parsing 50 raw rows to learn pass rate, touched files and open gates"))
    print(f"  ok    {name}")


def run(module: ModuleType) -> None:
    try:
        import jsonschema  # noqa: PLC0415
    except ImportError:  # a missing validator is a finding: the schema cases cannot run, so the suite fails
        raise SystemExit(
            "FAIL receipt_test: jsonschema is not installed, so tools/receipt.schema.json was not checked"
        ) from None

    import receipt  # noqa: PLC0415
    import verify  # noqa: PLC0415

    schema = json.loads((ROOT / "tools" / "receipt.schema.json").read_text(encoding="utf-8"))
    with tempfile.TemporaryDirectory(prefix="headron-receipt-") as tmp:
        top = Path(tmp)
        (edited_repo := top / "edited").mkdir()
        edited_base = _policy_repo(edited_repo, EDITED_ATLAS)
        (same_repo := top / "same").mkdir()
        same_base = _policy_repo(same_repo, BASE_ATLAS)
        (removed_repo := top / "removed").mkdir()
        removed_base = _policy_repo(removed_repo, None)
        (nogit := top / "nogit").mkdir()
        (nogit / "atlas.yaml").write_text(BASE_ATLAS)
        edited = verify.policy_pin(edited_repo, ["--base", edited_base])
        same = verify.policy_pin(same_repo, ["--base", same_base])
        removed = verify.policy_pin(removed_repo, ["--base", removed_base])
        no_base = verify.policy_pin(nogit, [])
        added, faster, loosened = _appended_heads(verify, top)
        receipt_file = top / "receipt.json"
        receipt_file.write_text(json.dumps(_build(receipt, PASS_ROWS), indent=2) + "\n", encoding="utf-8")
        intact = _without_repo_access(receipt_file)
        _expectations(receipt_file)
        tampered = top / "tampered.json"
        tampered.write_text(receipt_file.read_text().replace('"verdict": "PASS"', '"verdict": "FAIL"', 1))
        tamper = _without_repo_access(tampered)
        first = _build(
            receipt, [{"id": "contract", "verdict": "PASS", "seconds": 1.2}, {"id": "lint", "verdict": "PASS"}]
        )
        second = _build(
            receipt,
            [
                {"id": "contract", "verdict": "REUSED", "seconds": 0, "why": "REUSED evidence"},
                {"id": "lint", "verdict": "PASS"},
            ],
        )
        skip_only = _build(receipt, [{"id": "x", "verdict": "SKIP"}])
        mixed = _build(receipt, [*PASS_ROWS, {"id": "y", "verdict": "SKIP"}])
        legacy_mixed = _legacy_pass(receipt, mixed)
        unknown = _build(receipt, [{"id": "x", "verdict": "PASSED"}, {"id": "y"}])
        no_policy_pass = _build(receipt, PASS_ROWS, policy_digest=None)
        no_base_pass = receipt.build(PASS_ROWS, base_commit=None, policy_digest="b" * 64, input_digest="c" * 64)
        no_base_fail = _unbound_fail(receipt)
        bad_state = json.loads(json.dumps(_build(receipt, PASS_ROWS)))
        bad_state["checks"][0]["state"] = "PASSED"
        verdicts = [
            _build(receipt, [{"id": "x", "verdict": "PASS"}, {"id": "y", "verdict": "NOT RUN", "why": "gone"}]),
            _build(receipt, [{"id": "x", "verdict": "NOT RUN"}]),
            _build(receipt, []),
        ]
        schema_ok = True
        try:
            jsonschema.validate(_build(receipt, PASS_ROWS), schema)
            jsonschema.validate(_build(receipt, [*PASS_ROWS, {"id": "y", "verdict": "SKIP"}]), schema)
            jsonschema.validate(_build(receipt, [{"id": "x", "verdict": "NOT RUN"}]), schema)
        except jsonschema.ValidationError:
            schema_ok = False

        def _refused(candidate: object) -> bool:
            try:
                jsonschema.validate(candidate, schema)
            except jsonschema.ValidationError:
                return True
            return False

        schema_refuses = all(
            _refused(v) for v in (bad_state, no_policy_pass, no_base_pass, legacy_mixed, dict(mixed, verdict="SKIP"))
        )
        numeric_receipt = _build(receipt, PASS_ROWS)
        numeric_receipt["schema"] = float(receipt.RECEIPT_SCHEMA)
        numeric_receipt["counts"]["PASS"] = 2.0
        numeric_receipt["receipt_id"] = receipt.digest({k: v for k, v in numeric_receipt.items() if k != "receipt_id"})
        malformed = _malformed_receipts(receipt)
        valid_json = receipt.dumps(_build(receipt, PASS_ROWS))
        duplicates = [
            valid_json.replace('"verdict":"PASS"', '"verdict":"FAIL","verdict":"PASS"'),
            valid_json.replace('"source":"base"', '"source":"other","source":"base"'),
        ]
        cases = [
            _consumer_binding_case(verify, top, same_repo, same_base),
            _consumer_binding_case(verify, top, removed_repo, "HEAD"),
            _verdict_case(verify, receipt, module),
            _chat_fields_case(receipt, same_base, same["digest"], _refused),
            _local_only(verify.main, ["--push"], "verify --push"),
            _local_only(verify.main, ["--push=https://example.invalid"], "explicit push destination"),
            _local_only(mind_verifier.main, ["push", "verify.json"], "Mind receipt push"),
            _evidence_case(receipt, _refused),
            _spec_case(receipt),
            (
                "a NOT RUN check, alone or beside PASSes, never yields PASS; an empty receipt is NOT RUN",
                "a gate that did not run counted as a pass because the others passed, or no check at all counted as done",
                [v["verdict"] for v in verdicts] == ["NOT RUN", "NOT RUN", "NOT RUN"],
                [v["verdict"] for v in verdicts],
            ),
            (
                "a SKIP makes the overall verdict NOT RUN, alone or beside passing checks",
                "a skipped gate beside a passing gate produces a green receipt",
                skip_only["verdict"] == "NOT RUN"
                and skip_only["counts"]["SKIP"] == 1
                and skip_only["counts"]["PASS"] == 0
                and mixed["counts"] == {"PASS": 2, "FAIL": 0, "NOT RUN": 0, "SKIP": 1}
                and mixed["verdict"] == "NOT RUN"
                and any("verdict" in finding for finding in receipt.verify_bytes(receipt.canonical(legacy_mixed)))
                and receipt.verdict_of(["FAIL", "SKIP"]) == "FAIL",
                (skip_only["verdict"], skip_only["counts"], mixed["counts"], mixed["verdict"]),
            ),
            (
                "a verdict the receipt does not recognise, or a row with none, is a FAIL finding, never a skip or a pass",
                "a row whose verdict was lost on the way into the receipt, recorded as a skip so the run stays green",
                [c["state"] for c in unknown["checks"]] == ["FAIL", "FAIL"] and unknown["verdict"] == "FAIL",
                [c["state"] for c in unknown["checks"]],
            ),
            (
                "a policy edited in the PR head is refused: FAIL, read from the base commit, the digest is the base's",
                "a PR that drops its own gates from verification_policy and then reports a green receipt",
                edited["row"]["verdict"] == "FAIL"
                and "edited" in edited["row"]["why"]
                and edited["base_commit"] == edited_base,
                (edited["row"], edited["base_commit"] == edited_base),
            ),
            *_append_cases(added, faster, same, loosened),
            (
                "a policy unchanged from base passes its pin; the pin names the base commit and its digest",
                "a pin that refuses every receipt, so a clean repository could never prove anything",
                same["row"]["verdict"] == "PASS"
                and same["base_commit"] == same_base
                and len(same["digest"] or "") == 64,
                same["row"],
            ),
            (
                "a policy removed in the PR head is refused, not read as an empty policy",
                "a PR that deletes atlas.yaml so the pin has nothing to compare and reads silence as a match",
                removed["row"]["verdict"] == "FAIL" and removed["base_commit"] == removed_base,
                removed["row"],
            ),
            (
                "a missing input is a FAIL finding: no base commit, and no atlas.yaml at base, are never a skip",
                "a repository without a base or a policy turning absence of evidence into a green receipt",
                no_base["row"]["verdict"] == "FAIL" and no_base["digest"] is None and no_base["base_commit"] is None,
                no_base["row"],
            ),
            (
                "a receipt verifies from its own bytes with no repository access: an intact one passes, a tampered verdict is refused",
                "a verifier that re-derives the verdict from the repo it was run in, so the receipt proves only its author's tree",
                intact.returncode == 0 and tamper.returncode == 1,
                (intact.returncode, intact.stdout, tamper.returncode, tamper.stdout, tamper.stderr),
            ),
            (
                "duplicate JSON keys at the top level or in nested objects are refused",
                "conflicting receipt values silently resolve to the last key and verify differently across parsers",
                all(any("duplicate JSON key" in f for f in receipt.verify_bytes(raw.encode())) for raw in duplicates),
                [receipt.verify_bytes(raw.encode()) for raw in duplicates],
            ),
            (
                "a PASS needs both a pinned policy digest and its base commit; a failure can record a missing base",
                "a receipt that says PASS without naming the base where its policy was pinned",
                any("policy" in f for f in receipt.verify_bytes(json.dumps(no_policy_pass).encode()))
                and any("base commit" in f for f in receipt.verify_bytes(json.dumps(no_base_pass).encode()))
                and not receipt.verify_bytes(json.dumps(no_base_fail).encode())
                and not _refused(dict(no_base_fail)),
                (
                    receipt.verify_bytes(json.dumps(no_policy_pass).encode()),
                    receipt.verify_bytes(json.dumps(no_base_pass).encode()),
                ),
            ),
            (
                "two runs of one tree give byte-identical receipts: re-use and timing do not move the verdict",
                "a receipt that records seconds or REUSED-versus-PASS, so the same tree is judged two ways",
                json.dumps(first, sort_keys=True) == json.dumps(second, sort_keys=True),
                (first["verdict"], second["verdict"]),
            ),
            (
                "tools/receipt.schema.json accepts real receipts and refuses a check state outside PASS/FAIL/NOT RUN/SKIP",
                "a schema that describes the shape of a receipt but lets an invented state through",
                schema_ok
                and schema_refuses
                and not _refused(numeric_receipt)
                and not receipt.verify_bytes(json.dumps(numeric_receipt).encode())
                and bool(receipt.verify_bytes(("[" * 2000 + "]" * 2000).encode()))
                and bool(receipt.verify_bytes(b'{"schema":2,"kind":"headron.receipt","verdict":NaN}'))
                and bool(receipt.verify_bytes(b" " * (receipt.MAX_RECEIPT_BYTES + 1)))
                and all(_refused(item) and receipt.verify_bytes(json.dumps(item).encode()) for item in malformed),
                (schema_ok, schema_refuses),
            ),
        ]
    for name, kills, ok, got in cases:
        if not ok:
            raise SystemExit(f"FAIL {name}\n  got: {got!r}\n  kills: {kills}")
        module.CASES.append((name, kills))
        print(f"  ok    {name}")
    receipt_conformance_test.run_cases()
    ron_conformance_test.run_cases()
    goverify_conformance_test.run_cases()
    receiptexport_test.run_cases()


if __name__ == "__main__":
    standalone = ModuleType("receipt_cases")
    standalone.__dict__["CASES"] = []
    run(standalone)
