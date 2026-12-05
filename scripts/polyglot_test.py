"""Tests for Headron polyglot capability resolver and boundary detector."""

from __future__ import annotations

import json
import tempfile
from pathlib import Path
from unittest.mock import patch

from capability_catalog import (
    COMPILE_OR_TYPECHECK,
    EXECUTE_TESTS,
    IDENTIFY_LANGUAGE,
    PRODUCE_EVIDENCE,
    catalog_schema,
    get_capability,
    is_valid_capability,
    list_capabilities,
)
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
    )
    for fn in cases:
        fn()
    print(f"polyglot_test: {len(cases)} cases passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
