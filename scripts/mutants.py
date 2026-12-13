#!/usr/bin/env python3
"""The mutation runner: each row of a *_mutants.tsv weakens one file, and the table's test must fail on every one.

WHY. A test that passes says nothing until it has been seen to fail on the defect it guards. The tables under
scripts/ name those defects, and the contract's failure mode a_mutation_harness_scored_over_zero_runs names how a
runner lies: an exit code read as a verdict scores a run that never happened as a kill, a sys.path insert shadows
the mutant, and a child that cannot import scores KILLED. So this runner copies scripts/*.py and the tables into a
fresh directory, where the test's own imports resolve to the copies; runs the test there unweakened first and refuses
the table unless that control passes; and counts a kill only when the test exits non-zero AND prints a line that
names the case that failed (`FAIL <name>`, `<suite>: FAILED`, or its own AssertionError). A crash, a timeout or a silent non-zero exit is an ERROR, never a
kill. A row whose old text does not occur exactly once in the target is an ERROR too: a mutation that did not
mutate scores nothing.

  python scripts/mutants.py scripts/receipt_conformance_mutants.tsv [...]

  table: a header line `# Each row weakens <target>.py ...; <test>_test.py must fail on every one.`, then rows of
  name<TAB>old<TAB>new, where \\n, \\t and \\\\ in a cell are a newline, a tab and a backslash

proves: every row of a table was planted into a copy of its target exactly once, the table's test passed on the
  unweakened copy, and each row is KILLED (named failure), SURVIVED (exit 0) or ERROR (anything else); the run
  exits 0 only when the control passed and every row was KILLED
does_not_prove: that the table names the defects that matter, or that a test which needs more of the tree than
  scripts/*.py can run here; such a table fails its control and is reported, not scored
closed_by: mutants_test.py, which plants a control that fails, a row that does not match, a row that survives
  and a row that crashes on import, and runs receipt_conformance_mutants.tsv to all KILLED
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from atlascore import text_of

SCRIPTS = Path(__file__).resolve().parent
TIMEOUT_S = 60
# A named failure: a `FAIL <case>` line, a `<suite>: FAILED` line before its named cases, or the test's own
# assert as the traceback's last word. An ImportError, a SyntaxError or a NameError is none of these.
NAMED_FAIL = re.compile(r"^(?:[ \t]*FAIL[ \t]+\S|[\w.]+: FAILED\b|AssertionError\b)", re.MULTILINE)
_ESCAPES = {"\\n": "\n", "\\t": "\t", "\\\\": "\\"}


def _unescape(cell: str) -> str:
    return re.sub(r"\\[nt\\]", lambda m: _ESCAPES[m.group(0)], cell)


def read_table(tsv: Path) -> tuple[str, str, list[tuple[str, str, str]]]:
    """(target file, test file, rows) from a table's header and rows; raises ValueError on a malformed table."""
    lines = text_of(tsv).splitlines()
    header = lines[0] if lines else ""
    target = re.search(r"weakens\b.*?\b(\w+)\.py\b", header) or re.search(r"weakens\b.*?\b(\w+)\.\w", header)
    test = re.search(r"\b(\w+_test\.py)\b", header)
    if not header.startswith("#") or not target or not test:
        raise ValueError(f"{tsv.name}: the header names no target .py and no *_test.py")
    rows = []
    for number, line in enumerate(lines[1:], 2):
        cells = line.split("\t")
        if len(cells) != 3 or not all(cells):
            raise ValueError(f"{tsv.name}:{number}: a row is name, old, new separated by tabs")
        rows.append((cells[0], _unescape(cells[1]), _unescape(cells[2])))
    if not rows:
        raise ValueError(f"{tsv.name}: no mutations")
    return f"{target.group(1)}.py", test.group(1), rows


def _run(top: Path, test: str) -> tuple[int | None, str]:
    """The test as a fresh process in `top`, with no inherited PYTHONPATH; None is a timeout."""
    env = {k: v for k, v in os.environ.items() if k not in ("PYTHONPATH", "PYTHONHOME")}
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    try:
        done = subprocess.run(
            [sys.executable, str(top / test)],
            cwd=top,
            env=env,
            capture_output=True,
            text=True,
            timeout=TIMEOUT_S,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return None, "timeout"
    return done.returncode, done.stdout + done.stderr


def classify(code: int | None, output: str) -> str:
    if code == 0:
        return "SURVIVED"
    if code is not None and NAMED_FAIL.search(output):
        return "KILLED"
    return "ERROR"


def run_table(tsv: Path, scripts: Path = SCRIPTS) -> tuple[bool, list[tuple[str, str]]]:
    """Whether the control passed, and each row's (name, KILLED/SURVIVED/ERROR...) in table order."""
    target, test, rows = read_table(tsv)
    with tempfile.TemporaryDirectory(prefix="headron-mutants-") as scratch:
        top = Path(scratch)
        for source in (*scripts.glob("*.py"), *scripts.glob("*_mutants.tsv")):
            shutil.copyfile(source, top / source.name)
        code, output = _run(top, test)
        if code != 0 or NAMED_FAIL.search(output):
            return False, [("control", f"ERROR: {test} does not pass unweakened here")]
        original = text_of(top / target)
        results = []
        for name, old, new in rows:
            if original.count(old) != 1:
                results.append((name, f"ERROR: old text occurs {original.count(old)} times in {target}"))
                continue
            (top / target).write_text(original.replace(old, new), encoding="utf-8")
            results.append((name, classify(*_run(top, test))))
        (top / target).write_text(original, encoding="utf-8")
    return True, results


def main(argv: list[str]) -> int:
    usage = "usage: python scripts/mutants.py <table.tsv> [...]   (-h/--help prints this)"
    if argv in (["-h"], ["--help"]):
        print(usage)
        return 0
    if not argv:
        print(usage, file=sys.stderr)
        return 2
    ok = True
    for arg in argv:
        try:
            control, results = run_table(Path(arg))
        except (OSError, ValueError) as error:
            print(f"ERROR {arg}: {error}")
            ok = False
            continue
        killed = sum(verdict == "KILLED" for _, verdict in results)
        for name, verdict in results:
            print(f"  {verdict:<8} {name}" if verdict in ("KILLED", "SURVIVED") else f"  {verdict}  ({name})")
        print(f"{Path(arg).name}: {killed} of {len(results)} killed" + ("" if control else ", control failed"))
        ok = ok and control and killed == len(results)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
