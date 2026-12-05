"""Tests for the bounded Help transport envelope."""

import json
import subprocess
import sys
from pathlib import Path
from types import ModuleType, SimpleNamespace
from unittest.mock import patch

from help_protocol import VERSION, encode_response, valid_envelope


def test_invalid_envelopes_are_rejected():
    assert not valid_envelope({"version": VERSION, "status": "ok", "result": [], "extra": 1})
    assert not valid_envelope({"version": VERSION, "status": "error", "error": []})
    assert not valid_envelope({"version": "unknown", "status": "ok", "result": {}})


def test_output_overflow_is_explicit_and_bounded():
    with patch("help_protocol.atlas", return_value={"agent_policy": {"default_budgets": {"output_bytes": 100}}}):
        encoded, ok = encode_response(VERSION, {"data": "é" * 100})
    assert not ok
    assert len(encoded) <= 100
    assert json.loads(encoded)["error"] == "output_overflow"


def test_invalid_result_and_version_return_errors():
    for version, result, error in [
        (VERSION, {"bad": float("nan")}, "invalid_result"),
        ("future", {}, "unsupported_version"),
    ]:
        encoded, ok = encode_response(version, result)
        assert not ok
        assert json.loads(encoded)["error"] == error


def test_cli_protocol_rejects_version_and_preserves_result_status():
    script = Path(__file__).with_name("help_dispatch.py")
    bad = subprocess.run(
        [sys.executable, str(script), "--protocol", "future"], capture_output=True, check=False, timeout=30
    )
    assert bad.returncode == 1
    assert json.loads(bad.stdout)["error"] == "unsupported_version"
    good = subprocess.run(
        [sys.executable, str(script), "--protocol", VERSION], capture_output=True, check=False, timeout=30
    )
    assert good.returncode == 0
    assert json.loads(good.stdout)["result"]["status"] == "suggested_questions"
    denied = subprocess.run(
        [sys.executable, str(script), "--protocol", VERSION, "unrecognized inquiry"],
        capture_output=True,
        check=False,
        timeout=30,
    )
    assert denied.returncode == 1
    assert json.loads(denied.stdout)["result"]["status"] == "unknown"


def test_overflow_stops_before_encoding_later_chunks():
    class MustNotEncode:
        pass

    with patch("help_protocol.atlas", return_value={"agent_policy": {"default_budgets": {"output_bytes": 100}}}):
        encoded, ok = encode_response(VERSION, {"items": ["small"] * 100 + [MustNotEncode()]})
    assert not ok
    assert json.loads(encoded)["error"] == "output_overflow"


def test_single_huge_string_and_cycles_fail_closed():
    with patch("help_protocol.atlas", return_value={"agent_policy": {"default_budgets": {"output_bytes": 100}}}):
        encoded, ok = encode_response(VERSION, {"data": "x" * 10000})
        assert not ok
        assert json.loads(encoded)["error"] == "output_overflow"
        cyclic = []
        cyclic.append(cyclic)
        encoded, ok = encode_response(VERSION, {"data": cyclic})
        assert not ok
        assert json.loads(encoded)["error"] == "invalid_result"


def run(module: ModuleType | SimpleNamespace) -> None:
    for case in (
        test_invalid_envelopes_are_rejected,
        test_output_overflow_is_explicit_and_bounded,
        test_invalid_result_and_version_return_errors,
        test_cli_protocol_rejects_version_and_preserves_result_status,
        test_overflow_stops_before_encoding_later_chunks,
        test_single_huge_string_and_cycles_fail_closed,
    ):
        case()
        module.CASES.append((case.__name__, "Help transport must reject invalid or oversized output"))
        print(f"  ok    {case.__name__}")


if __name__ == "__main__":
    run(SimpleNamespace(CASES=[]))
