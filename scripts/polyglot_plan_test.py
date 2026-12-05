"""Tests for polyglot capability negotiation and verification planning."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

from agentpolicy import gate_resolution
from capability_catalog import EXECUTE_TESTS, FORMAT_CODE
from polyglot_plan import negotiate_capability, plan_cross_language_verification


def test_negotiate_python_capabilities():
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        target = root / "main.py"
        target.write_text("pass\n", encoding="utf-8")
        with patch("polyglot_plan.shutil.which", return_value=None):
            declared = negotiate_capability(EXECUTE_TESTS, root, route="python", target_file=target)
        assert declared["status"] == "declared" and declared["command"] is None
        with patch("polyglot_plan.shutil.which", return_value="/bin/pytest"):
            installed = negotiate_capability(EXECUTE_TESTS, root, route="python")
            foreign = negotiate_capability(EXECUTE_TESTS, root, route="python", target_file=target)
            with (
                patch("polyglot_plan.ROOT", root),
                patch("polyglot_plan.placement", return_value={"argv": ["pytest"], "home": "/wrong", "cwd": str(root)}),
            ):
                placed = negotiate_capability(EXECUTE_TESTS, root, route="python", target_file=target)
        assert foreign["command"] is None and "external" in foreign["reason"]
        assert placed["cwd"] == str(root.resolve())
        assert installed["status"] == "installed" and installed["command"] is None
        assert placed["status"] == "installed" and placed["command"]
        assert "unproven" in placed["reason"]
        wrong = negotiate_capability(FORMAT_CODE, root, route="go", target_file=target)
        assert wrong["status"] == "unsupported" and wrong["command"] is None


def test_no_arbitrary_language_or_foreign_target():
    with tempfile.TemporaryDirectory() as td, tempfile.TemporaryDirectory() as other:
        root = Path(td)
        foreign = Path(other) / "main.py"
        foreign.write_text("pass\n", encoding="utf-8")
        with patch("polyglot_plan.project_languages", return_value=["go", "python"]):
            assert negotiate_capability(EXECUTE_TESTS, root)["status"] == "unsupported"
        assert negotiate_capability(EXECUTE_TESTS, root, target_file=foreign)["status"] == "unsupported"


def test_negotiate_unsupported_route():
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        res = negotiate_capability(9999, root, route="brainfuck")
        assert res["status"] == "unsupported"
        assert res["selected_tool"] is None


def test_undeclared_gate_names_nearest():
    """A refusal that only says no makes an agent retry blind: field 2026-12 asked 'unit' for 'unit_tests'."""
    assert "unit_tests" in gate_resolution("python", "unit")["why"]
    assert "headron verify" in gate_resolution("python", "code_shape")["why"]
    assert "headron route" in gate_resolution("python", "zz9")["why"]


def test_plan_single_file_verification():
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        f = root / "src" / "main.py"
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text("print(1)\n", encoding="utf-8")

        plan = plan_cross_language_verification(f, root)
        assert plan["is_cross_language"] is None
        assert plan["status"] == "unknown"
        assert plan["plan_steps"] == []


def test_plan_cross_language_verification():
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        proto = root / "proto" / "service.proto"
        proto.parent.mkdir(parents=True, exist_ok=True)
        proto.write_text("syntax = 'proto3'; service S {}", encoding="utf-8")

        plan = plan_cross_language_verification(proto, root)
        assert plan["is_cross_language"] is None
        assert plan["status"] == "unknown"
        assert plan["plan_steps"][0]["action"] == "inspect_contract"
        unrelated = root / "other.proto"
        unrelated.write_text("syntax = 'proto3';", encoding="utf-8")
        unrelated_plan = plan_cross_language_verification(unrelated, root)
        assert len(unrelated_plan["affected_contracts"]) == 1


def test_cli_unknown_and_scan_failure():
    script = Path(__file__).with_name("polyglot_plan.py")
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        missing = subprocess.run(
            [sys.executable, str(script), "missing.py", "--root", str(root), "--json"],
            capture_output=True,
            text=True,
            check=False,
            timeout=30,
        )
        assert missing.returncode == 1
        assert json.loads(missing.stdout)["status"] == "unknown"
        from polyglot_plan import main

        with patch("polyglot_plan.project_languages", side_effect=OSError("incomplete")):
            assert main(["220", "--root", str(root), "--json"]) == 1


def main() -> int:
    cases = (
        test_negotiate_python_capabilities,
        test_no_arbitrary_language_or_foreign_target,
        test_negotiate_unsupported_route,
        test_undeclared_gate_names_nearest,
        test_plan_single_file_verification,
        test_plan_cross_language_verification,
        test_cli_unknown_and_scan_failure,
    )
    for c in cases:
        c()
    print("polyglot_plan_test: ok")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
