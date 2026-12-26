"""Planted cases for answercheck.py: an answer that fails, and each thing that must stay undecided and never pass."""

from __future__ import annotations

import contextlib
import io
import json
from typing import Any

import microprogram

TOOLS = [
    {
        "name": "read",
        "input_schema": {
            "type": "object",
            "required": ["path"],
            "additionalProperties": False,
            "properties": {
                "path": {"type": "string"},
                "lines": {"type": "array", "items": {"type": "integer"}},
                "env": {"type": "object", "additionalProperties": {"type": "string"}},
            },
        },
    },
    {"name": "when", "input_schema": {"type": "object", "properties": {"at": {"type": "string", "format": "date"}}}},
    {"name": "bare"},
    {"name": "far", "input_schema": {"$ref": "#/$defs/elsewhere"}},
]
SOURCES = {"doc": "The gate\n  refuses a blank query. It exits 2."}


def _fail(why: str) -> None:
    raise SystemExit(f"FAIL answer.check: {why}")


def _is(status: str, context: dict[str, Any]) -> None:
    got = microprogram.run("answer.check", context)
    if got.status != status:
        _fail(f"{context} was {got.status}, not {status}: {got.evidence_refs}")


def equation_cases() -> None:
    for text, status in (
        ("12 * 3 = 36", "ok"),
        ("12 * 3 = 35", "refused"),
        ("0.1 + 0.2 = 0.3", "ok"),  # false in floating point
        ("9007199254740993 = 9007199254740992", "refused"),  # equal in floating point
        ("10 / 3 = 3.33", "refused"),  # rounded is not equal
        ("2 + 2 = 4 = 5", "refused"),
        ("-2^2 = 0 − 4", "ok"),
        ("6 × 7 ÷ 2 = 21", "ok"),
        ("2^-1 = 0.5", "ok"),
        ("1 / 0 = 1 / 0", "unknown"),
        ("0^-1 = 1", "unknown"),
        ("9^9^9^9 = 1", "unknown"),
        ("2^0.5 = 1.41", "unknown"),
        ("x + 1 = 2", "unknown"),
        ("1e3 = 1000", "unknown"),
        ("True = 1", "unknown"),
        ("1,000 = 1000", "unknown"),
        ("12 * 3", "unknown"),
        ("1; 2 = 1", "unknown"),
        ("1 + = 1", "unknown"),
        ("(" * 300 + "1 = 1", "unknown"),
        ("1" + " + 1" * 200 + " = 201", "unknown"),
        ("__import__('os').getcwd() = 1", "unknown"),
    ):
        _is(status, {"equations": [text]})
    _is("unknown", {"equations": [36]})


def tool_call_cases() -> None:
    for name, arguments, status in (
        ("read", {"path": "a.py"}, "ok"),
        ("read", '{"path": "a.py", "lines": [1, 2]}', "ok"),
        ("read", "{path}", "refused"),
        ("read", {}, "refused"),
        ("read", {"path": 3}, "refused"),
        ("read", {"path": "a.py", "lines": [True]}, "refused"),
        ("read", {"path": "a.py", "env": {"A": 1}}, "refused"),
        ("read", {"path": "a.py", "mode": "r"}, "refused"),
        ("write", {"path": "a.py"}, "refused"),
        ("when", {"at": "noon"}, "unknown"),
        ("when", {}, "unknown"),  # the unread keyword sits under a field this call never sent
        ("bare", {}, "unknown"),
        ("far", {}, "unknown"),
    ):
        _is(status, {"tools": TOOLS, "tool_calls": [{"name": name, "arguments": arguments}]})
    _is("unknown", {"tool_calls": [{"name": "read", "arguments": {"path": "a.py"}}]})
    _is("refused", {"tools": TOOLS, "tool_calls": [{"arguments": {}}]})


def quote_cases() -> None:
    for text, source, status in (
        ("The gate refuses a blank query.", "doc", "ok"),
        ("The gate accepts a blank query.", "doc", "refused"),
        ("the gate refuses", "doc", "refused"),
        ("The gate refuses", "other", "unknown"),
        (" ", "doc", "unknown"),
    ):
        _is(status, {"sources": SOURCES, "quotes": [{"text": text, "source": source}]})
    _is("unknown", {"quotes": [{"text": "The gate", "source": "doc"}]})


def whole_cases() -> None:
    """One failure outranks what is undecided, what is undecided outranks what holds, and nothing given is no pass."""
    _is("unknown", {})
    _is("unknown", {"tools": TOOLS, "sources": SOURCES})
    _is("unknown", {"equations": ["1 = 1", "x = 1"]})
    _is("refused", {"equations": ["1 = 2", "x = 1"]})
    _is("refused", {"equation": ["1 = 1"]})
    _is("refused", {"equations": "1 = 1"})
    _is("refused", {"equations": ["1 = 1"] * 501})
    for text, code in (("1 = 1", 0), ("1 = 2", 1), ("x = 1", 1)):
        with contextlib.redirect_stdout(io.StringIO()):
            got = microprogram.cli("answer.check", [json.dumps({"equations": [text]})], True)
        if (got == 0) != (code == 0):
            _fail(f"the command line exits {got} on {text!r}")


def run_cases() -> None:
    equation_cases()
    tool_call_cases()
    quote_cases()
    whole_cases()
    print("  ok    micro answer.check refuses a planted failure and never passes what it cannot read")
