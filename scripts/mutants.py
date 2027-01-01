#!/usr/bin/env python3
"""The mutation runner: each row of a *_mutants.tsv weakens one file, and the table's test must fail on every one.

Every trial runs in a separate directory. An unmodified control must pass first.
The runner checks the exit status and a bounded record from the named test. An assertion
or explicit FAIL must originate in that test. A crash, missing record or timeout is an error.
Stdout and stderr are discarded. This isolates ordinary tests, not hostile code.

  python scripts/mutants.py scripts/receipt_conformance_mutants.tsv [...]

  table: a header line `# Each row weakens <target>.py ...; <test>_test.py must fail on every one.`, then rows of
  name<TAB>old<TAB>new, where \\n, \\t and \\\\ in a cell are a newline, a tab and a backslash

proves: every row of a table was planted into a copy of its target exactly once, the table's test passed on the
  unweakened copy, and each row is KILLED (named failure), SURVIVED (exit 0) or ERROR (anything else); the run
  exits 0 only when the control passed and every row was KILLED
does_not_prove: that the table names the defects that matter, or that a test needing more than the checkout's
  files and one baseline commit can run here; such a table fails its control and is reported, not scored
closed_by: mutants_test.py, which plants a control that fails, a row that does not match, a row that survives
  and a row that crashes on import, and runs receipt_conformance_mutants.tsv to all KILLED
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import BinaryIO

from atlascore import ls_files, text_of
from gaterunner import GIT_ENV

SCRIPTS = Path(__file__).resolve().parent
TIMEOUT_S = 60
# The unweakened control only has to PASS, so a slow machine must not read as a weakened gate:
# receipt_test took 52s of the 60 under load 20. A row that ran out of TIMEOUT_S gets this limit once, alone:
# MEASURED 2026-12, one row of five timed out at load 65 and refused a landing whose rows all die in 94s at load 13.
# A timeout is never a kill: out of time twice is ERROR.
CONTROL_TIMEOUT_S = 240
TAIL_BYTES = 2000
TIMED_OUT = "ERROR: timed out"
# Ignore stdout entirely. Only an assertion or explicit FAIL originating in the named
# test module is a kill. The subprocess writes one small record after unwinding.
_RUNNER = """
import json, runpy, sys, traceback
from pathlib import Path
test = Path(sys.argv[1]).resolve()
sys.argv = [str(test)]
try:
    runpy.run_path(str(test), run_name="__main__")
except (SystemExit, AssertionError) as exc:
    if not isinstance(exc, SystemExit) or exc.code not in (None, 0):
        traceback.print_exc()
    frame = traceback.extract_tb(exc.__traceback__)[-1]
    if isinstance(exc, SystemExit) and exc.code in (None, 0):
        pass
    elif Path(frame.filename).resolve() == test and (isinstance(exc, AssertionError) or str(exc).startswith("FAIL ")):
        Path(".outcome").write_text(json.dumps([test.name, "FAIL", frame.name]))
        sys.exit(1)
    else:
        sys.exit(2)
Path(".outcome").write_text(json.dumps([test.name, "PASS", "main"]))
"""
_ESCAPES = {"\\n": "\n", "\\t": "\t", "\\\\": "\\"}


def _unescape(cell: str) -> str:
    return re.sub(r"\\[nt\\]", lambda m: _ESCAPES[m.group(0)], cell)


def read_table(tsv: Path) -> tuple[str, str, list[tuple[str, str, str]]]:
    """(target file, test file, rows) from a table's header and rows; raises ValueError on a malformed table."""
    lines = text_of(tsv).splitlines()
    header = lines[0] if lines else ""
    head = header.split(";", 1)[0]
    target = re.search(r"weakens\b.*?\b(\w+)\.py\b", head) or re.search(r"weakens\b.*?\b(\w+)\.\w", head)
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


def _run(top: Path, test: str, timeout: int = TIMEOUT_S, said: BinaryIO | None = None) -> str:
    """The verdict of `test` run in `top`; what it printed goes to `said` when one is given."""
    env = {k: v for k, v in os.environ.items() if k not in ("PYTHONPATH", "PYTHONHOME", "PYTHONOPTIMIZE", *GIT_ENV)}
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["PYTHONUNBUFFERED"] = "1"  # else buffered output lands after the traceback, and the tail misses the cause
    try:
        done = subprocess.run(
            [sys.executable, "-c", _RUNNER, test],
            cwd=top,
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=said or subprocess.DEVNULL,
            stderr=subprocess.STDOUT,
            timeout=timeout,
            check=False,
        )
        with (top / ".outcome").open("rb") as result:
            data = result.read(1025)
        if len(data) > 1024:
            return "ERROR"
        record = json.loads(data)
    except subprocess.TimeoutExpired:
        return TIMED_OUT
    except (OSError, ValueError):
        return "ERROR"
    return classify(test, done.returncode, record)


def classify(test: str, code: int, record: object) -> str:
    if not isinstance(record, list) or len(record) != 3 or record[0] != test or not record[2]:
        return "ERROR"
    if code == 1 and record[1] == "FAIL":
        return "KILLED"
    return "SURVIVED" if code == 0 and record[1] == "PASS" else "ERROR"


def _tail(said: BinaryIO) -> str:
    """The last lines of a failed control: a refusal that hid them took three server runs to explain."""
    said.seek(max(0, said.seek(0, os.SEEK_END) - TAIL_BYTES))
    return said.read().decode("utf-8", "replace").strip() or "(it printed nothing)"


def _tree_files(root: Path) -> list[str] | None:
    """The checkout's tracked and unignored files, or None when `root` is not a Headron checkout."""
    if not (root / "atlas.yaml").is_file():
        return None
    env = {k: v for k, v in os.environ.items() if k not in GIT_ENV}
    try:
        return ls_files(root, flags=("--cached", "--others", "--exclude-standard"), env=env)
    except SystemExit:
        return None


def commit_copy(root: Path, names: list[str], into: Path) -> None:
    """Copy the checkout's files into `into` and commit them, so a test that reads atlas.yaml, ../.githooks or
    git state sees the tree it was written against. THE FLAT COPY FAILED SIX CONTROLS (3.67.0): gitobject_test
    runs ../.githooks/pre-push, atomicfile_test reads atlas.yaml, claude_hook_test asks git for the branch."""
    for name in names:
        source = root / name
        if source.is_file() and not source.is_symlink():
            (into / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, into / name)
    env = {k: v for k, v in os.environ.items() if k not in GIT_ENV}
    git = [
        "git",
        "-C",
        str(into),
        "-c",
        "user.name=mutants",
        "-c",
        "user.email=mutants@invalid",
        "-c",
        "commit.gpgsign=false",
        "-c",
        "core.hooksPath=/dev/null",
    ]
    for argv in (["init", "-q"], ["add", "-A"], ["commit", "-q", "--no-verify", "-m", "mutants baseline"]):
        subprocess.run([*git, *argv], env=env, check=True, capture_output=True, timeout=120)


def run_table(tsv: Path, scripts: Path = SCRIPTS) -> tuple[bool, list[tuple[str, str]]]:
    """Whether the control passed, and each row's (name, KILLED/SURVIVED/ERROR...) in table order."""
    target, test, rows = read_table(tsv)
    original = text_of(scripts / target)
    sources = (*scripts.glob("*.py"), *scripts.glob("*_mutants.tsv"))
    names = _tree_files(scripts.parent)
    with tempfile.TemporaryDirectory(prefix="headron-mutants-base-") as base_dir:
        base = Path(base_dir) / "tree"
        if names is not None:
            base.mkdir()
            commit_copy(scripts.parent, names, base)
        return _score(base if names is not None else None, scripts.name, sources, target, test, original, rows)


def _score(
    base: Path | None, sub: str, sources: tuple, target: str, test: str, original: str, rows: list
) -> tuple[bool, list[tuple[str, str]]]:
    def trial(source_text: str, timeout: int = TIMEOUT_S, said: BinaryIO | None = None) -> str:
        with tempfile.TemporaryDirectory(prefix="headron-mutants-") as scratch:
            if base is not None:  # a whole checkout: every trial gets its own copy of the committed baseline
                tree = Path(scratch) / "tree"
                shutil.copytree(base, tree, symlinks=True)
                top = tree / sub
            else:  # a bare scripts directory (mutants_test.py's fixtures): the flat copy it always was
                top = Path(scratch)
                for source in sources:
                    if source.name != target:
                        shutil.copyfile(source, top / source.name)
            (top / target).write_text(source_text, encoding="utf-8")
            return _run(top, test, timeout, said)

    # The control is retried once: a land replay refused on a control that "failed" in 0 s under load
    # average 22 and passed alone. A control red twice is the tree, not the load; a row is retried only on a timeout.
    with tempfile.TemporaryFile() as said:
        if (
            trial(original, CONTROL_TIMEOUT_S, said) != "SURVIVED"
            and trial(original, CONTROL_TIMEOUT_S, said) != "SURVIVED"
        ):
            why = f"ERROR: {test} does not pass unweakened here (twice). It ended:\n{_tail(said)}\n "
            return False, [("control", why)]
    results = []
    for name, old, new in rows:
        if old == new or original.count(old) != 1:
            results.append((name, f"ERROR: expected one effective replacement in {target}"))
            continue
        weakened = original.replace(old, new)
        verdict = trial(weakened)
        results.append((name, trial(weakened, CONTROL_TIMEOUT_S) if verdict == TIMED_OUT else verdict))
    return True, results


def all_tables(scripts: Path = SCRIPTS) -> list[Path]:
    """Every declared mutation table under `scripts`, in sorted order."""
    return sorted(scripts.glob("*_mutants.tsv"))


def main(argv: list[str]) -> int:
    usage = "usage: python scripts/mutants.py --all | <table.tsv> [...]   (-h/--help prints this)"
    if argv in (["-h"], ["--help"]):
        print(usage)
        return 0
    if not argv:
        print(usage, file=sys.stderr)
        return 2
    tables = [str(p) for p in all_tables()] if argv == ["--all"] else argv
    ok = True
    for arg in tables:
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
