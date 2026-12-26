"""Tests for Headron Help unified query dispatcher."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

from help_dispatch import dispatch_help
from help_dispatch import main as dispatch_main


def test_empty_query_returns_suggestions():
    res = dispatch_help("", page="gates")
    assert res["status"] == "suggested_questions"
    assert len(res["questions"]) > 0


def test_language_query_resolution():
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        (root / "pyproject.toml").write_text("[project]\nname='polyglot'\n", encoding="utf-8")

        res = dispatch_help("identify language", project_root=root)
        assert res["status"] == "resolved"
        assert res["authorized"] is False
        assert res["eligible"] is True
        assert res["capability"] in (100, 110)
        assert "polyglot_fingerprint" in res
        assert "RESOLVED" in res["explanation"]


def test_unauthorized_execution_query():
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        # compile_or_typecheck (200) is denied on trust plan
        res = dispatch_help("compile and typecheck this codebase", project_root=root, plan="trust")
        assert res["status"] == "denied"
        assert res["authorized"] is False
        assert "DENIED" in res["explanation"]


def test_credential_redaction_in_help_pipeline():
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        secret_query = "".join(("check gh", "p_", "A" * 36)) + " in python boundary"
        res = dispatch_help(secret_query, project_root=root)
        assert res["redactions_applied"] >= 1
        assert "ghp_" not in res["query"]


def test_ambiguous_request_stops_before_authorization_or_inspection():
    with patch("help_dispatch.authorize_capability") as authorize, patch("help_dispatch.inspect") as inspect:
        res = dispatch_help("language and project")
    assert res["status"] == "ambiguous"
    assert res["authorized"] is False
    assert res["choices"] == ["language.identify", "project.boundary"]
    authorize.assert_not_called()
    inspect.assert_not_called()


def test_unknown_and_unimplemented_are_not_resolved():
    assert dispatch_help("abracadabra")["status"] == "unknown"
    result = dispatch_help("receipt")
    assert result["status"] == "unknown"
    assert "No implementation" in result["explanation"]


def test_unknown_plan_never_resolves():
    with patch("help_dispatch.inspect") as inspect:
        result = dispatch_help("language", plan="unknown")
    assert result["status"] == "denied"
    assert result["authorized"] is False
    inspect.assert_not_called()


def test_file_test_plan_requires_explicit_valid_path():
    plan = {"path": "scripts/help_dispatch.py", "required_checks": []}
    with patch("help_dispatch.tests_for_file", return_value=plan) as get_plan:
        result = dispatch_help("which tests apply to scripts/help_dispatch.py?")
        assert result["status"] == "resolved"
        assert result["tests_for_file"] == plan
        assert result["authorized"] is False
        get_plan.assert_called_once()
        assert get_plan.call_args.args[0] == "scripts/help_dispatch.py"
    with patch("help_dispatch.tests_for_file", side_effect=ValueError("outside root")):
        assert dispatch_help("tests.for_file ../other.py")["status"] == "unknown"
    with patch("help_dispatch.tests_for_file") as get_plan:
        assert dispatch_help("which tests apply?")["status"] == "unknown"
        get_plan.assert_not_called()


def test_incomplete_scan_is_an_explicit_non_success():
    with patch("help_dispatch.inspect", side_effect=OSError("private filesystem detail")):
        result = dispatch_help("language")
        assert result["status"] == "unknown"
        assert result["error"] == "scan_incomplete"
        assert "private filesystem detail" not in result["explanation"]
        assert dispatch_main(["language", "--json"]) == 1
    with patch("help_dispatch.detect_cross_language_contracts", side_effect=PermissionError()):
        assert dispatch_help("boundary")["error"] == "scan_incomplete"


def test_empty_language_fingerprint_is_unknown():
    with tempfile.TemporaryDirectory() as td:
        assert dispatch_help("language", Path(td))["status"] == "unknown"
    with patch(
        "help_dispatch.inspect",
        return_value={"status": "partial", "languages": [], "primary_build_system": "unknown", "boundaries": []},
    ):
        assert dispatch_help("language")["status"] == "unknown"


def test_unsupported_negotiation_is_unknown():
    unsupported = {"route": "unknown", "status": "unsupported", "selected_tool": None, "command": None}
    with patch("help_dispatch.negotiate_capability", return_value=unsupported):
        assert dispatch_help("run tests", plan="pro")["status"] == "unknown"


def test_cli_status_exit_codes():
    script = Path(__file__).with_name("help_dispatch.py")
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        (root / "pyproject.toml").write_text("[project]\nname='demo'\n", encoding="utf-8")
        cases = [
            ("language", [], "resolved", 0),
            ("language", ["--plan", "unknown"], "denied", 1),
            ("language and project", [], "ambiguous", 1),
            ("receipt", [], "unknown", 1),
        ]
        for query, flags, status, code in cases:
            result = subprocess.run(
                [sys.executable, str(script), query, "--root", str(root), "--json", *flags],
                capture_output=True,
                text=True,
                check=False,
                timeout=30,
            )
            assert result.returncode == code, result.stderr
            assert json.loads(result.stdout)["status"] == status


def main() -> int:
    suite = [
        test_empty_query_returns_suggestions,
        test_language_query_resolution,
        test_unauthorized_execution_query,
        test_credential_redaction_in_help_pipeline,
        test_ambiguous_request_stops_before_authorization_or_inspection,
        test_unknown_and_unimplemented_are_not_resolved,
        test_unknown_plan_never_resolves,
        test_file_test_plan_requires_explicit_valid_path,
        test_incomplete_scan_is_an_explicit_non_success,
        test_empty_language_fingerprint_is_unknown,
        test_unsupported_negotiation_is_unknown,
        test_cli_status_exit_codes,
    ]
    idx = 0
    while idx < len(suite):
        suite[idx]()
        idx += 1
    print("help_dispatch_test: ok")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
