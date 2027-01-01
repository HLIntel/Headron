"""Planted cases for failurelog.py: real logs, the exit code's say, and one rerun that is really run."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path
from types import ModuleType

import failurelog
import microprogram
import mind_diagnostics
import refusal
from testgroups import judged

LOGS = Path(__file__).parent / "fixtures" / "failure_logs"
FIELDS = ("file", "line", "column", "test")
# Logs of runs that passed: each must read to no failure.
PASSES = ("swift_test_pass", "bun_test_pass", "ruff_pass")


def _log(name: str) -> str:
    return (LOGS / f"{name}.txt").read_text(encoding="utf-8")


def _real_logs() -> list[tuple[str, object, object]]:
    want = json.loads((LOGS / "expected.json").read_text(encoding="utf-8"))
    rows: list[tuple[str, object, object]] = [
        ("every fixture has an answer", {p.stem for p in LOGS.glob("*.txt")}, {*want, *PASSES})
    ]
    for name, row in want.items():
        found = failurelog.diagnose(_log(name), row["exit"])
        first = found["failures"][0] if found["failures"] else {}
        got = {key: found[key] for key in ("tool", "kind", "fix_in", "rerun")} | {k: first.get(k) for k in FIELDS}
        rows.append((name, got, {key: value for key, value in row.items() if key != "exit"}))
    return rows


def _exit_code() -> list[tuple[str, object, object]]:
    program = failurelog.Diagnose()

    def status(log: str, code: int) -> str:
        return program.run({"log": log, "exit_code": code}).status

    return [
        ("a clean pass", status(_log("swift_test_pass"), 0), "ok"),
        *((f"{name} reads clean", status(_log(name), 0), "ok") for name in PASSES),
        ("failures under exit 0", status(_log("unittest_fail"), 0), "unknown"),
        ("a passing banner under exit 1", status(_log("swift_test_pass"), 1), "unknown"),
        ("no exit code", program.run({"log": "x"}).status, "refused"),
        ("a boolean is no exit code", program.run({"log": "x", "exit_code": True}).status, "refused"),
        (
            "a log file and a code from the command line",
            microprogram.run("failure.diagnose", {"args": [str(LOGS / "go_test_fail.txt"), "1"]}).output["tool"],
            "go",
        ),
    ]


def _sides() -> list[tuple[str, object, object]]:
    labelled = failurelog.diagnose(_log("node_test_fail"), 1)["failures"][0]
    bare = failurelog.diagnose(_log("unittest_fail"), 1)["failures"][0]
    return [
        ("labelled sides", (labelled["observed"], labelled["expected"]), ("2", "3")),
        ("unlabelled sides stay unknown", (bare["observed"], bare["expected"]), (None, None)),
    ]


def _real_rerun() -> list[tuple[str, object, object]]:
    """Run a failing suite, read its log, run the rerun it names, fix the file, run that again."""
    broken = (
        "import unittest\n\n\nclass T(unittest.TestCase):\n    def test_a(self):\n        self.assertEqual(1, {})\n"
    )
    with tempfile.TemporaryDirectory() as scratch:
        kit = Path(scratch) / "test_kit.py"
        kit.write_text(broken.format(2), encoding="utf-8")

        def run(argv: list[str]) -> tuple[int, str]:
            done = subprocess.run(
                [sys.executable, "-B", *argv[1:]], cwd=scratch, capture_output=True, text=True, check=False, timeout=60
            )
            return done.returncode, done.stdout + done.stderr

        code, log = run(["python3", "-m", "unittest", "discover", "-s", scratch])
        found = failurelog.diagnose(log, code)
        again = run(found["rerun"] or ["python3", "-c", "raise SystemExit(99)"])[0]
        kit.write_text(broken.format(1), encoding="utf-8")
        fixed = run(found["rerun"] or ["python3", "-c", "raise SystemExit(99)"])
    spot = found["failures"][0]
    return [
        ("the real failure is located", (Path(spot["file"]).name, spot["line"]), ("test_kit.py", 6)),
        ("the rerun reproduces it", again, 1),
        ("the rerun passes once fixed, over one test", (fixed[0], "Ran 1 test" in fixed[1]), (0, True)),
    ]


def _attached() -> list[tuple[str, object, object]]:
    lines = _log("pytest_fail").splitlines()
    row = refusal.record(["pytest"], lines, Path.cwd(), 1)
    silent = refusal.record(["tool"], ["nothing a reader knows"], Path.cwd(), 1)
    mind = mind_diagnostics.diagnose({"exit_code": 1, "stdout": _log("pytest_fail"), "stderr": ""})
    return [
        ("a failed gate carries the diagnosis", row.get("diagnosis", {}).get("tool"), "pytest"),
        ("an unknown log carries none", silent, {}),
        ("mind's evidence names the line", any("test_kit.py:4" in line for line in mind.evidence), True),
        ("mind's evidence names the rerun", any(line.startswith("rerun: ") for line in mind.evidence), True),
    ]


RULES = (
    (
        _real_logs,
        "each tool's real log reads to its first failure, file, line and rerun",
        "a reader that drops a tool's shape, or names a rerun its log never supported",
    ),
    (
        _exit_code,
        "the exit code decides and a contradiction is unknown",
        "a banner read as the verdict, so a piped run that hid its exit code looks fine",
    ),
    (
        _sides,
        "expected and observed are filled only where the log labels them",
        "a guess at which side of `7 != 10` was meant",
    ),
    (
        _real_rerun,
        "the rerun it names reproduces the failure and passes once fixed",
        "a rerun that selects no test and exits 0",
    ),
    (_attached, "a failed gate and mind.diagnose both carry the located failure", "a diagnosis nobody is handed"),
)


def run(module: ModuleType) -> None:
    judged(module, "failurelog", RULES)
