"""Tests for conditions.py.

proves: a line that does not read, names no routine or input, measures nothing or contradicts another is refused, on
  its line in a program; a program prints back as written; a run counts each answer, and refuses to start where nothing
  can answer
does_not_prove: that a file measures what its key says
closed_by: conditions_test.py
"""

from __future__ import annotations

import json
from types import SimpleNamespace
from typing import Any
from unittest import mock

import agentpolicy
import agentrun
import conditions
import headronlang
from atlascore import ROOT

REFERENCE = (ROOT / "tools" / "agent-task.example.headron").read_text(encoding="utf-8")


def _program(*lines: str) -> str:
    body = "\n".join(lines)
    return REFERENCE[: REFERENCE.rindex("}")] + f"ensure {{\n{body}\n}}\n}}"


def _why(line: str) -> str:
    try:
        conditions.parse(line)
    except ValueError as exc:
        return str(exc)
    return ""


def test_a_line_reads_or_says_why_not() -> None:
    row = conditions.parse("  out.json:p95   <=    250 ")
    assert (
        row.text == "out.json:p95 <= 250"
        and row.given["value"] == conditions.Measured("out.json", "p95")
        and row.right == 250
    )
    for line, why in {
        "out.json:p95 250": "a condition is",
        "out.json:p95 != 250": "a condition is",
        "0.9 <= 1": "measures nothing",
        "/etc/x.json:a <= 1": "neither a number",
        "../x.json:a <= 1": "neither a number",
        "a/../../x.json:a <= 1": "neither a number",
        "out.txt:a <= 1": "neither a number",
        "out.json <= 1": "neither a number",
        "out.json:a <= 1e9": "neither a number",
        "out.json:a <= \u0661": "neither a number",
        "out.json:a b=1 <= 1": "not a routine",
        "testing.nothing covered=out.json:a <= 1": "no domain has",
    }.items():
        assert why in _why(line), (line, _why(line))


def test_limits_that_can_never_hold_together_are_refused() -> None:
    def clash(*lines: str) -> int:
        return len(conditions.errors({"ensure": list(lines)}))

    assert clash("a.json:x >= 5", "a.json:x <= 3") == 1
    assert clash("a.json:x > 5", "a.json:x <= 5") == 1
    assert clash("a.json:x = 5", "a.json:x < 5") == 1
    assert clash("a.json:x = 5", "a.json:x = 6") == 1
    assert clash("a.json:x >= 5", "a.json:x <= 5", "a.json:x = 5") == 0
    assert clash("a.json:x >= 5", "a.json:y <= 3", "a.json:x <= b.json:x") == 0


def test_a_program_carries_its_conditions() -> None:
    contract = headronlang.parse(_program("out.json:p95 <= 250", "a.json:x >= 5"))
    assert (
        contract["ensure"] == ["out.json:p95 <= 250", "a.json:x >= 5"] and agentpolicy.contract_errors(contract) == []
    )
    assert headronlang.parse(headronlang.render(contract)) == contract
    try:
        headronlang.parse(_program("out.json:p95 <= 250", "out.json:p95 = fast"))
        raise AssertionError("a condition that does not read must be refused")
    except headronlang.HeadronSyntaxError as exc:
        line = _program("out.json:p95 <= 250", "out.json:p95 = fast").splitlines().index("out.json:p95 = fast") + 1
        assert f"line {line}:" in str(exc) and "'fast'" in str(exc)


def _runner(rows: list | None) -> Any:
    """agentrun with a part that answers conditions, or with none."""
    part = None if rows is None else SimpleNamespace(hold=lambda *_: rows)
    real = agentrun.extension.load
    return mock.patch.object(agentrun.extension, "load", side_effect=lambda r: part if r == "parts" else real(r))


def test_the_runner_counts_them() -> None:
    path = ROOT / "tools" / "agent-task.example.headron"
    contract = headronlang.parse(_program("out.json:p95 <= 250"))
    contract["required_gates"] = agentpolicy.required_gates(contract)  # `prove` lists the domain's gates too
    clean = mock.patch.object(agentrun, "changed_files", return_value=[])
    done = {"gate": "g", "ran": True, "exit_code": 0, "command": "true"}
    for holds, status in ((True, "verified"), (False, "failed"), (None, "controls_verified")):
        with (
            clean,
            mock.patch.object(agentrun.headronlang, "load_contract", return_value=json.loads(json.dumps(contract))),
            mock.patch.object(agentrun, "run_gates", return_value=[dict(done)]),
            _runner([("x", holds, "seen")]),
        ):
            assert agentrun.execute_contract(path, True)[0]["status"] == status
    with clean, mock.patch.object(agentrun.headronlang, "load_contract", return_value=json.loads(json.dumps(contract))):
        rows = agentrun.execute_contract(path, False)[0]["outcome"]["gates"]
    with clean, _runner(None), mock.patch.object(agentrun, "run_gates") as ran:
        with mock.patch.object(agentrun.headronlang, "load_contract", return_value=json.loads(json.dumps(contract))):
            record, code = agentrun.execute_contract(path, True)
    assert code == 2 and "cannot hold one" in record["refusals"][0] and not ran.called
    assert rows[-1]["gate"] == "ensure out.json:p95 <= 250" and rows[-1]["ran"] is False


if __name__ == "__main__":
    test_a_line_reads_or_says_why_not()
    test_limits_that_can_never_hold_together_are_refused()
    test_a_program_carries_its_conditions()
    test_the_runner_counts_them()
    print("conditions_test: PASS")
