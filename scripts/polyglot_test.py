"""Tests for the polyglot capability resolver, the boundary detector and the generated operations file."""

from __future__ import annotations

import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
from collections import Counter
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

import capability_catalog as cat
import headron_mcp
import mcp_tools
import packmanifest
from atlascore import ROOT
from capability_catalog import (
    COMPILE_OR_TYPECHECK,
    EXECUTE_TESTS,
    IDENTIFY_LANGUAGE,
    PRODUCE_EVIDENCE,
    answer,
    catalog_schema,
    get_capability,
    is_valid_capability,
    list_capabilities,
)
from commands import command_table
from operations_file import operations, operations_errors, operations_text
from polyglot import _revision, capabilities, explain, inspect
from polyglot import main as polyglot_main
from polyglot_boundary import detect_cross_language_contracts


def test_capability_catalog_completeness():
    caps = list_capabilities()
    assert len(caps) >= 12
    for cap in caps:
        assert is_valid_capability(cap.capability)
        assert cap.contract_version == 1
        assert len(cap.name) > 0
        assert cap.result_schema.startswith("headron.")


def test_capability_schema_tracks_catalog():
    schema_path = Path(__file__).resolve().parent.parent / "tools" / "capabilities.schema.json"
    schema = json.loads(schema_path.read_text(encoding="utf-8"))
    assert schema == catalog_schema(schema)
    pairs = {
        (item["properties"]["capability"]["const"], item["properties"]["name"]["const"]) for item in schema["oneOf"]
    }
    assert pairs == {(cap.capability, cap.name) for cap in list_capabilities()}
    schema["oneOf"][0]["properties"]["name"]["const"] = "incorrect.name"
    assert schema != catalog_schema(schema)


def test_capability_lookup():
    cap = get_capability(IDENTIFY_LANGUAGE)
    assert cap is not None
    assert cap.name == "language.identify"
    assert "file_path" in cap.requires


def test_polyglot_inspect_temp_repo():
    with tempfile.TemporaryDirectory() as tmpdir:
        root = Path(tmpdir)
        # Create python and typescript boundaries
        (root / "pyproject.toml").write_text("[project]\nname = 'test'\n", encoding="utf-8")
        (root / "web").mkdir()
        (root / "web/package.json").write_text('{"name": "web"}', encoding="utf-8")

        fp = inspect(root)
        assert fp["schema"] == 1
        assert fp["kind"] == "headron.polyglot"
        assert "python" in fp["languages"]
        assert "typescript" not in fp["languages"]
        assert any(b["manifest"] == "web/package.json" and b["route"] == "unknown" for b in fp["boundaries"])
        assert len(fp["boundaries"]) == 2
        assert fp["status"] == "partial"
        assert IDENTIFY_LANGUAGE in fp["capabilities_available"]
        assert PRODUCE_EVIDENCE in fp["capabilities_unavailable"]
        assert fp["revision"] == "unknown"


def test_cross_language_boundary_detection():
    with tempfile.TemporaryDirectory() as tmpdir:
        root = Path(tmpdir)
        # Create an openapi schema and a sql migration
        (root / "api").mkdir()
        (root / "api/openapi.json").write_text('{"openapi": "3.0.0"}', encoding="utf-8")
        (root / "db/migrations").mkdir(parents=True)
        (root / "db/migrations/001_init.sql").write_text("CREATE TABLE users (id INT);", encoding="utf-8")

        contracts = detect_cross_language_contracts(root)
        types = [c.contract_type for c in contracts]
        assert "api_schema" in types
        assert "database_migration" in types
        assert all(c.state == "contract_present" and c.source_route == c.target_route == "unknown" for c in contracts)


def test_deterministic_explanation():
    fp = {
        "capabilities_available": [IDENTIFY_LANGUAGE, PRODUCE_EVIDENCE],
        "capabilities_unavailable": [COMPILE_OR_TYPECHECK],
    }
    exp_avail = explain(fp, IDENTIFY_LANGUAGE)
    assert exp_avail["status"] == "available"
    assert "language.identify" in exp_avail["name"]

    exp_unavail = explain(fp, COMPILE_OR_TYPECHECK)
    assert exp_unavail["status"] == "unavailable"
    assert "prerequisites_needed" in exp_unavail


def test_planted_defect_missing_tool_unavailable():
    """Verify that absent tools never produce false positive availability."""
    with tempfile.TemporaryDirectory() as tmpdir:
        root = Path(tmpdir)
        caps_map = capabilities(root)
        # In an empty directory with no manifests, compile and test are unavailable
        assert caps_map[EXECUTE_TESTS]["status"] == "unavailable"
        assert caps_map[COMPILE_OR_TYPECHECK]["status"] == "unavailable"


def test_unknown_and_fuzz_directory_do_not_claim_capability():
    with tempfile.TemporaryDirectory() as tmpdir:
        root = Path(tmpdir)
        (root / "fuzz").mkdir()
        fp = inspect(root)
        assert fp["languages"] == []
        assert IDENTIFY_LANGUAGE in fp["capabilities_unavailable"]
        from capability_catalog import IDENTIFY_PROJECT_BOUNDARY

        assert IDENTIFY_PROJECT_BOUNDARY in fp["capabilities_unavailable"]
        assert fp["revision"] == "unknown"
        from capability_catalog import EXECUTE_FUZZ

        assert EXECUTE_FUZZ in fp["capabilities_unavailable"]


def test_scan_refuses_truncation_and_ignores_symlinks():
    with tempfile.TemporaryDirectory() as tmpdir, tempfile.TemporaryDirectory() as outside:
        root = Path(tmpdir)
        (root / "pyproject.toml").write_text("", encoding="utf-8")
        (Path(outside) / "openapi.json").write_text("{}", encoding="utf-8")
        (root / "linked").symlink_to(outside, target_is_directory=True)
        assert detect_cross_language_contracts(root) == []
        with patch("polyglot_boundary._MAX_ENTRIES", 0):
            try:
                inspect(root)
            except OSError as exc:
                assert "scan budget" in str(exc)
            else:
                raise AssertionError("incomplete scan must not return a fingerprint")


def test_revision_labels_commit_as_worktree_base():
    with tempfile.TemporaryDirectory() as tmpdir:
        root = Path(tmpdir)
        with patch("polyglot.subprocess.run") as run:
            run.return_value.stdout = f"{root}\n{'a' * 40}\n"
            assert _revision(root) == f"base:{'a' * 40}"


def test_cli_reports_incomplete_scan():
    with patch("polyglot_boundary.scan_files", side_effect=PermissionError("private filesystem detail")):
        assert polyglot_main(["--json"]) == 1


def _violations(record: dict, schema_name: str) -> list[str]:
    """The repository's validator, then the reference one where it is installed."""
    schema = json.loads((ROOT / "tools" / schema_name).read_text(encoding="utf-8"))
    found = packmanifest.validate(record, schema, schema_name)
    try:
        from jsonschema import Draft202012Validator  # noqa: PLC0415 — optional, as in atlas_test
    except ImportError:
        return found
    Draft202012Validator.check_schema(schema)
    return found + [e.message for e in Draft202012Validator(schema).iter_errors(record)]


def test_operations_file_matches_its_schema():
    held = json.loads((ROOT / "tools" / "operations.json").read_bytes())
    assert not _violations(held, "operations.schema.json")
    bad = deepcopy(held)
    bad["operations"][0]["effect"] = "harmless"
    assert _violations(bad, "operations.schema.json"), "the schema must refuse an effect it does not name"


def test_operations_hold_every_verb_and_tool_exactly_once():
    rows = operations()["operations"]
    assert not [k for k, n in Counter(r["id"] for r in rows).items() if n > 1], "ids must be unique"
    argv = Counter(tuple(r["cli"]["argv"]) for r in rows if r["cli"])
    assert not [k for k, n in argv.items() if n > 1], "one operation per CLI binding"
    verbs = [r["id"] for r in rows if r["cli"] and len(r["cli"]["argv"]) == 1]
    assert sorted(verbs) == sorted(command_table())
    with patch.dict(os.environ):
        os.environ.pop("HEADRON_MCP_VERBS", None)  # a narrowed server offers fewer tools than exist
        offered = sorted(t["name"] for t in headron_mcp.tools())
    assert sorted(r["mcp"]["tool"] for r in rows if r["mcp"]) == offered


def test_operations_freshness_refuses_a_hand_edit_and_a_moved_source():
    assert not operations_errors()
    with tempfile.TemporaryDirectory() as tmp:
        edited = Path(tmp) / "operations.json"
        edited.write_text(operations_text().replace('"undeclared"', '"read"', 1), encoding="utf-8")
        assert operations_errors(edited), "a hand edit must read as stale"
        assert operations_errors(Path(tmp) / "absent.json"), "a missing file must read as stale"
    with patch.dict(mcp_tools.UNOFFERED, {"init": "planted"}):
        assert operations_errors(), "a change in mcp_tools must make the file stale"


def test_operations_bytes_do_not_depend_on_hash_seed_or_directory():
    code = "from operations_file import operations_text; print(operations_text(), end='')"
    with tempfile.TemporaryDirectory() as tmp:
        for seed in ("1", "2"):
            env = os.environ | {"PYTHONHASHSEED": seed, "PYTHONPATH": str(ROOT / "scripts"), "HOME": tmp}
            made = subprocess.run(
                [sys.executable, "-c", code], cwd=tmp, env=env, capture_output=True, check=True, timeout=60
            )
            assert made.stdout == (ROOT / "tools" / "operations.json").read_bytes()


def test_capabilities_answer_is_one_compact_record_of_the_file():
    said = io.StringIO()
    with contextlib.redirect_stdout(said):
        assert answer(True) == 0
    record = json.loads(said.getvalue())
    assert said.getvalue().count("\n") == 1
    assert not _violations(record, "headron-capabilities.schema.json")
    assert [r["id"] for r in record["operations"]] == [r["id"] for r in operations()["operations"]]
    assert record["version"] == (ROOT / "VERSION").read_text(encoding="utf-8").strip()
    full = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "atlas.py"), "capabilities", "--json"],
        capture_output=True,
        text=True,
        check=True,
        timeout=60,
    )
    assert full.stdout == said.getvalue(), "the launcher's shortcut and the engine must answer alike"
    refused = io.StringIO()
    with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stderr(refused):
        assert answer(True, Path(tmp)) == 2
    assert refused.getvalue().startswith("REFUSED:")


def test_registry_binds_every_operation_once_and_refuses_each_planted_defect():
    ids = [op["id"] for op in operations()["operations"]]
    assert not cat.registry_errors(ids)
    assert all(op["capability"] in {c.capability for c in cat.all_capabilities()} for op in operations()["operations"])
    planted = {
        "an operation bound to nothing": (ids + ["planted-verb"], {}),
        "an operation bound twice": (ids, {130: cat._b("domains", "port", "route", "verify")}),
        "a pathway the chip lacks": (ids, {130: cat._b("cockpit", "port", "route")}),
        "a verification that is no gate": (ids, {130: cat._b("domains", "port", "route", verification="planted")}),
        "a capability with no binding": (ids, {130: None}),
    }
    for case, (held, change) in planted.items():
        bindings = {k: v for k, v in {**cat.BINDINGS, **change}.items() if v is not None}
        with patch.object(cat, "BINDINGS", bindings):
            assert cat.registry_errors(held), f"the registry must refuse {case}"


def test_registry_schema_refuses_an_undeclared_fact_read_as_none():
    held = json.loads((ROOT / "tools" / "operations.json").read_bytes())
    for field, planted in (("permissions", "none"), ("budget", "unbounded"), ("entitlement", "free")):
        bad = deepcopy(held)
        bad["capabilities"][0][field] = planted
        assert _violations(bad, "operations.schema.json"), f"the schema must refuse {field}={planted!r}"
    bad = deepcopy(held)
    del bad["operations"][0]["capability"]
    assert _violations(bad, "operations.schema.json"), "every operation must name its capability"


def main() -> int:
    cases = (
        test_capability_catalog_completeness,
        test_capability_schema_tracks_catalog,
        test_capability_lookup,
        test_polyglot_inspect_temp_repo,
        test_cross_language_boundary_detection,
        test_deterministic_explanation,
        test_planted_defect_missing_tool_unavailable,
        test_unknown_and_fuzz_directory_do_not_claim_capability,
        test_scan_refuses_truncation_and_ignores_symlinks,
        test_cli_reports_incomplete_scan,
        test_revision_labels_commit_as_worktree_base,
        test_operations_file_matches_its_schema,
        test_operations_hold_every_verb_and_tool_exactly_once,
        test_operations_freshness_refuses_a_hand_edit_and_a_moved_source,
        test_operations_bytes_do_not_depend_on_hash_seed_or_directory,
        test_capabilities_answer_is_one_compact_record_of_the_file,
        test_registry_binds_every_operation_once_and_refuses_each_planted_defect,
        test_registry_schema_refuses_an_undeclared_fact_read_as_none,
    )
    for fn in cases:
        fn()
    print(f"polyglot_test: {len(cases)} cases passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
