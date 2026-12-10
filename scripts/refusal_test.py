#!/usr/bin/env python3
"""Planted cases for refusal records: each measured output shape is read to its findings, and nothing else is.

The planted texts are the gates' real output, captured from a scratch tree: ruff check and ruff format,
basedpyright (absolute paths, a rule on a continuation line indented with no-break spaces; unindented under
GITHUB_ACTIONS), actionlint, zizmor, and gitleaks, which
names no location. One end-to-end case runs the declared lint gate through verify.run_gate.
"""

from __future__ import annotations

import tempfile
from pathlib import Path
from types import ModuleType

import refusal
import verify
from atlascore import atlas

RUFF = """I001 [*] Import block is un-sorted or un-formatted
 --> a.py:1:1
  |
1 | import os
F401 [*] `os` imported but unused
 --> a.py:1:8
help: Remove unused import: `os`
F821 Undefined name `y`
 --> a.py:2:7
Found 3 errors.
[*] 2 fixable with `--fix`."""
FORMAT = "unformatted: File would be reformatted\n --> a.py:1:2\n  - x=1\n1 file would be reformatted"
PYRIGHT = """{d}/a.py
  {d}/a.py:1:8 - error: Import "os" is not accessed (reportUnusedImport)
  {d}/a.py:2:10 - error: Type "Literal['a']" is not assignable to declared type "int"
  \xa0\xa0"Literal['a']" is not assignable to "int" (reportAssignmentType)
2 errors, 0 warnings, 0 notes"""
# The same tool under GITHUB_ACTIONS: rows unindented, plus `::error` annotation rows that locate nothing new.
PYRIGHT_CI = """{d}/a.py:2:10 - error: Type "Literal['a']" is not assignable to declared type "int"
\xa0 \xa0 "Literal['a']" is not assignable to "int" (reportAssignmentType)
::error file={d}/a.py,line=2,col=10::Type "Literal['a']" is not assignable%0A\xa0 \xa0 (reportAssignmentType)
::error::1 error
1 error, 0 warnings, 0 notes"""
ACTIONLINT = """.github/workflows/w.yml:6:5: unexpected key "runs-onn" for "job" section [syntax-check]
  |
6 |     runs-onn: ubuntu-latest
.github/workflows/w.yml:8:23: "github.event.issue.title" is potentially untrusted [expression]"""
ZIZMOR = """error[template-injection]: code injection via template expansion
 --> ./.github/workflows/w.yml:8:23
  = note: this finding has an auto-fix"""
GITLEAKS = "Finding:     ghp_REDACTED\nSecret:      REDACTED\nRuleID:      github-pat\nleaks found: 1"
LINT = ["uvx", "--from", "ruff==0.17.3", "ruff", "check", "."]


def _lines(text: str) -> list[str]:
    return [ln for ln in text.splitlines() if ln.strip()]


def _record(argv: list[str], text: str, cwd: Path) -> dict:
    """The refusal record, or an empty one, so a missing record fails its own check by name."""
    return refusal.record(argv, _lines(text), cwd).get("refusal", {"tool": None, "findings": [], "candidates": []})


def _judge(checks: list[tuple[str, object, object]]) -> None:
    """Every (name, got, want) row; the first that differs fails the suite with both sides."""
    wrong = [f"{name}: got {got!r}, want {want!r}" for name, got, want in checks if got != want]
    if wrong:
        raise SystemExit(f"FAIL refusal {wrong[0]}")


def run(module: ModuleType) -> None:
    checks: list[tuple[str, object, object]] = []
    with tempfile.TemporaryDirectory() as scratch:
        cwd = Path(scratch)
        lint = _record(LINT, RUFF, cwd)
        checks.append(("ruff tool", lint["tool"], "ruff"))
        checks.append(
            (
                "ruff findings",
                [(f["path"], f["line"], f["column"], f["code"]) for f in lint["findings"]],
                [("a.py", 1, 1, "I001"), ("a.py", 1, 8, "F401"), ("a.py", 2, 7, "F821")],
            )
        )
        checks.append(("ruff fixable", [f.get("fixable", False) for f in lint["findings"]], [True, True, False]))
        checks.append(("ruff candidate", lint["candidates"], [{"argv": [*LINT, "--fix"], "repairs": ["F401", "I001"]}]))
        fmt = _record(["uvx", "--from", "ruff==0.17.3", "ruff", "format", "--check", "."], FORMAT, cwd)
        checks.append(("format finding", [(f["path"], f["code"]) for f in fmt["findings"]], [("a.py", "unformatted")]))
        checks.append(("format candidate", [c["argv"][-2:] for c in fmt["candidates"]], [["format", "."]]))
        typed = _record(["uvx", "basedpyright@1.40.2"], PYRIGHT.format(d=cwd.resolve()), cwd)
        checks.append(
            (
                "pyright findings",
                [(f["path"], f["line"], f["code"]) for f in typed["findings"]],
                [("a.py", 1, "reportUnusedImport"), ("a.py", 2, "reportAssignmentType")],
            )
        )
        checks.append(
            ("pyright tool and no invented repair", (typed["tool"], typed["candidates"]), ("basedpyright", []))
        )
        on_ci = _record(["uvx", "basedpyright@1.40.2"], PYRIGHT_CI.format(d=cwd.resolve()), cwd)
        checks.append(
            (
                "pyright findings under GITHUB_ACTIONS",
                [(f["path"], f["line"], f["code"]) for f in on_ci["findings"]],
                [("a.py", 2, "reportAssignmentType")],
            )
        )
        flow = _record(["uvx", "--from", "actionlint-py==1.7.7.23", "actionlint"], ACTIONLINT, cwd)
        checks.append(
            (
                "actionlint findings",
                [(f["line"], f["code"]) for f in flow["findings"]],
                [(6, "syntax-check"), (8, "expression")],
            )
        )
        audit = _record(["uvx", "zizmor@1.14.2", "--offline", "."], ZIZMOR, cwd)
        checks.append(
            (
                "zizmor finding",
                [(f["path"], f["code"]) for f in audit["findings"]],
                [(".github/workflows/w.yml", "template-injection")],
            )
        )
        checks.append(("zizmor: its own auto-fix note is not a repair this record offers", audit["candidates"], []))
        checks.append(
            ("gitleaks names no location, so no record", refusal.record(["gitleaks", "dir"], _lines(GITLEAKS), cwd), {})
        )
        cut = _lines(RUFF.replace("F821", "[verify: 9 bytes of output not read]\nF821"))
        checks.append(
            (
                "output cut short marks the record partial",
                refusal.record(LINT, cut, cwd).get("refusal", {}).get("partial"),
                True,
            )
        )
        checks.append(("whole output is not partial", lint["partial"], False))
    _judge(checks)
    module.CASES.extend(
        [
            (
                "refusal: every measured output shape reads to its path, line, column and rule code",
                "a refusal record whose location or rule a tool cannot act on",
            ),
            (
                "refusal: a repair is offered only where the failing tool itself performs it",
                "a refusal record that invents a fix the gate never ran",
            ),
            (
                "refusal: output with no location and output cut short are said so, never filled in",
                "a refusal record that reads as complete when it is not",
            ),
        ]
    )
    _end_to_end(module)
    print("  ok    refusal records: measured shapes located, repairs only the tool's own, gaps stated")


END_TO_END = (
    ("lint", "x = 1\n", "import os\n", [("a.py", 1, "F401")]),
    # Real basedpyright output, not planted text: its continuation lines are indented with no-break spaces.
    ("typecheck", "x: int = 1\n", 'x: int = "a"\n', [("a.py", 1, "reportAssignmentType")]),
)


def _end_to_end(module: ModuleType) -> None:
    from testgroups import host_skipped

    checks: list[tuple[str, object, object]] = []
    for gate_id, clean, planted, want in END_TO_END:
        gate = next(g for g in atlas()["verification_policy"]["done_set"] if g["id"] == gate_id)
        rows = []
        for text in (clean, planted):
            with tempfile.TemporaryDirectory() as scratch:
                (Path(scratch) / "a.py").write_text(text, encoding="utf-8")
                rows.append(verify.run_gate(gate, cwd=Path(scratch)))
        if "NOT RUN" in {r["verdict"] for r in rows}:
            host_skipped(module, 1, f"refusal end to end: {gate_id}'s program is not installed (verify reads NOT RUN)")
            continue
        checks.append((f"a {gate_id} PASS row carries no refusal", "refusal" in rows[0], False))
        checks.append(
            (
                f"the {gate_id} gate's FAIL row locates its finding",
                [(f["path"], f["line"], f["code"]) for f in rows[1].get("refusal", {}).get("findings", [])],
                want,
            )
        )
        _judge(checks)
        module.CASES.append(
            (
                f"refusal: the declared {gate_id} gate's real FAIL output reads to its located finding and rule",
                "a verify row whose refusal record is never attached, or misreads the tool's real output",
            )
        )
