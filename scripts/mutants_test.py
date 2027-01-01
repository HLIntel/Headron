#!/usr/bin/env python3
"""Mutation runner cases: a kill is counted only by a named failure, after a control that passed.

proves: mutants.py refuses a table whose test fails unweakened, scores a row that does not match as ERROR, a row
  the test passes as SURVIVED, a row that crashes the test on a NameError as ERROR rather than KILLED, a named
  failure as KILLED, a row whose old text occurs twice as ERROR, reads \\n and a doubled backslash in a cell, and kills every row of
  receipt_conformance_mutants.tsv
does_not_prove: that the other tables run standalone; receipt_conformance_test.py runs this without a case row
"""

from __future__ import annotations

import tempfile
from collections.abc import Callable
from pathlib import Path
from unittest import mock

import mutants

TARGET = "def f():\n    return 1\n\n\ndef g():\n    return 1\n"
TEST = (
    "import sys\nimport t\nfrom pathlib import Path\nPath('once').touch(exist_ok=False)\n"
    "if t.f() != 1:\n    print('  FAIL  f_returns_one')\n    raise AssertionError()\n"
    "print('  ok    f_returns_one')\n"
)
HEADER = "# Each row weakens t.py in one way; t_test.py must fail on every one.\n"
ROWS = (
    "killed\tdef f():\\n    return 1\tdef f():\\n    return 2\n"
    "survived\tdef g():\tdef g():  # same\n"
    "crashed\tdef f():\\n    return 1\tdef f():\\n    return nope\n"
    "stale\treturn 9\treturn 8\n"
    "noop\tdef f():\tdef f():\n"
    "twice\treturn 1\treturn 3\n"
)


def _fixture(top: Path, test: str) -> Path:
    (top / "t.py").write_text(TARGET, encoding="utf-8")
    (top / "t_test.py").write_text(test, encoding="utf-8")
    (top / "t_mutants.tsv").write_text(HEADER + ROWS, encoding="utf-8")
    return top / "t_mutants.tsv"


def test_scores_only_a_named_failure() -> None:
    with tempfile.TemporaryDirectory() as scratch:
        control, results = mutants.run_table(_fixture(Path(scratch), TEST), Path(scratch))
    assert control, "a passing control was refused"
    got = {name: verdict.split(":")[0] for name, verdict in results}
    assert got == {
        "killed": "KILLED",
        "survived": "SURVIVED",
        "crashed": "ERROR",
        "stale": "ERROR",
        "noop": "ERROR",
        "twice": "ERROR",
    }, got


def test_refuses_a_failing_control() -> None:
    with tempfile.TemporaryDirectory() as scratch:
        failing = TEST.replace("!= 1", "!= 3")
        control, results = mutants.run_table(_fixture(Path(scratch), failing), Path(scratch))
    assert not control and [name for name, _ in results] == ["control"], results
    assert "FAIL  f_returns_one" in results[0][1], f"the refusal hides why the control failed: {results}"
    silent = 'print("  ok    a case\\n" * 400)\nraise SystemExit("FAIL no toolchain here")\n'
    with tempfile.TemporaryDirectory() as scratch:
        _, results = mutants.run_table(_fixture(Path(scratch), silent), Path(scratch))
    assert "FAIL no toolchain here" in results[0][1], f"a cause only the exit names is lost: {results}"


def test_a_timed_out_row_gets_one_longer_try() -> None:
    answers = ["SURVIVED", mutants.TIMED_OUT, "SURVIVED", mutants.TIMED_OUT, mutants.TIMED_OUT, "ERROR"]
    rows = [(name, "return 1", "return 2") for name in ("slow", "hung", "crashed")]
    with tempfile.TemporaryDirectory() as scratch, mock.patch.object(mutants, "_run", side_effect=answers) as run:
        (Path(scratch) / "t.py").write_text(TARGET)
        _, results = mutants._score(None, "", (), "t.py", "t_test.py", "return 1", rows)
    short, long = mutants.TIMEOUT_S, mutants.CONTROL_TIMEOUT_S
    assert results == [("slow", "SURVIVED"), ("hung", mutants.TIMED_OUT), ("crashed", "ERROR")], results
    limits = [call.args[2] for call in run.call_args_list]
    assert limits == [long, short, long, short, long, short], limits
    with tempfile.TemporaryDirectory() as scratch:
        (Path(scratch) / "hang.py").write_text("import time\ntime.sleep(30)")
        assert mutants._run(Path(scratch), "hang.py", 1) == mutants.TIMED_OUT


def test_reads_escapes() -> None:
    with tempfile.TemporaryDirectory() as scratch:
        top = Path(scratch)
        (top / "loud.py").write_text("print('FAIL planted' + 'x'*300000)\nraise SystemExit(1)", encoding="utf-8")
        assert mutants._run(top, "loud.py") == "ERROR"
        (top / "bad.py").write_text("raise AssertionError('wrong source')")
        (top / "other.py").write_text("import bad")
        assert mutants._run(top, "other.py") == "ERROR"
    with tempfile.TemporaryDirectory() as scratch:
        table = Path(scratch) / "empty.tsv"
        table.write_text(HEADER, encoding="utf-8")
        try:
            mutants.read_table(table)
        except ValueError as error:
            assert "no mutations" in str(error)
        else:
            raise AssertionError("empty mutation table accepted")
    assert mutants._unescape("a\\nb\\tc\\\\nd") == "a\nb\tc\\nd"
    assert len(mutants.all_tables()) >= 10
    assert mutants.read_table(Path(mutants.SCRIPTS / "privacy_guard_mutants.tsv"))[:2] == (
        "privacy_guard.py",
        "privacy_guard_test.py",
    )


def test_receipt_conformance_table_is_all_killed() -> None:
    control, results = mutants.run_table(mutants.SCRIPTS / "receipt_conformance_mutants.tsv")
    survivors = [(name, verdict) for name, verdict in results if verdict != "KILLED"]
    assert control and results and not survivors, survivors or "control failed"


def main() -> int:
    failed = 0
    cases: tuple[Callable[[], None], ...] = (
        test_scores_only_a_named_failure,
        test_refuses_a_failing_control,
        test_a_timed_out_row_gets_one_longer_try,
        test_reads_escapes,
        test_receipt_conformance_table_is_all_killed,
    )
    for case in cases:
        try:
            case()
            print(f"  ok    {case.__name__}")
        except AssertionError as error:
            failed += 1
            print(f"  FAIL  {case.__name__}: {error}")
    return 1 if failed else 0


def run_cases() -> None:
    """The planted suite's entry: receipt_conformance_test.run_cases calls it, with no case row."""
    if main():
        raise SystemExit("FAIL mutation runner")


if __name__ == "__main__":
    if main():
        raise SystemExit("FAIL mutants")
