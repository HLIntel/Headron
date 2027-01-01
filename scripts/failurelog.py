"""A failed run's log, read into what an agent needs to carry on: where it failed, whose fix it is, what to rerun.

Each reader takes one tool's clean lines and returns records in the order the log has them. A record copies
what the log says: `expected` and `observed` stay None unless the log labels its sides, because `7 != 10` does
not say which one the author expected. `rerun` is the narrowest command the log supports, or None.

The exit code decides whether the run failed; a banner never does. `refusal.record` attaches `diagnosis` to a
failed gate, so `headron verify --json` carries the next step beside the verdict.

proves: a known failure line becomes one record with its file, line and test, and a rerun the log itself supports
does_not_prove: that the first record is the root cause, or that a log no reader knows holds no failure
closed_by: failurelog_test.py, over real logs in scripts/fixtures/failure_logs, and a rerun that is really run
"""

from __future__ import annotations

import re
import shlex
from collections.abc import Mapping
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from atlascore import text_of
from effects import Declared
from microresult import MicroResult

MAX_MESSAGE = 300
MAX_LINE = 4000

ANSI = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")
# `gh run view --log` puts the job, the step, and a time before every line.
GITHUB_PREFIX = re.compile(r"^(?:[^\t]*\t[^\t]*\t)?\ufeff?\d{4}-\d\d-\d\dT[\d:.]+Z ?")
GITHUB_ROOT = re.compile(r"/(?:home|Users)/runner/work/([^/\s]+)/\1/")

XCODE_MARK = re.compile(r"^(?:\*\* (?:BUILD|TEST) \w+ \*\*|xcodebuild: error: )")
XCODE_CALL = "Command line invocation:"
SOURCE_ERROR = re.compile(r"^(\S[^:]*):(\d+):(\d+): (?:fatal )?error: (.+)$")
PLANNER_ERROR = re.compile(r"^error: (/[^:]+):(\d+):(\d+) (.+)$")
XCTEST_ERROR = re.compile(r"^(\S[^:]*):(\d+): error: -\[(\S+) (\S+)\] : (.+)$")
SWIFT_ISSUE = re.compile(
    r"^\S+ +Test (.+?) recorded an issue (?:with \d+ arguments? .+? )?at (\S[^:]*):(\d+):(\d+): (.+)$"
)
XCODE_ERROR = re.compile(r"^xcodebuild: error: (.+)$")
TSC_ERROR = re.compile(r"^(\S[^():]*)(?:\((\d+),(\d+)\):|:(\d+):(\d+) -) error (TS\d+: .+)$")
NODE_AT = re.compile(r"^test at (.+):(\d+):(\d+)$")
NODE_NAME = re.compile(r"^\s*✖ (.+?)(?: \([\d.]+ms\))?$")
NODE_SIDE = re.compile(r"^\s+(actual|expected): (.+?),?$")
UNITTEST_HEAD = re.compile(r"^(?:FAIL|ERROR): (\S+) \(([\w.]+)\)")
PYTHON_FRAME = re.compile(r'^\s+File "([^"]+)", line (\d+)')
PYTHON_LIBRARY = re.compile(r"/lib/python[\d.]+/")
PYTEST_HEAD = re.compile(r"^_{3,} (.+?) _{3,}$")
PYTEST_AT = re.compile(r"^(\S[^:]*):(\d+): ")
PYTEST_SUMMARY = re.compile(r"^(?:FAILED|ERROR) ([^\s-]\S*\.py(?:::\S.*?)?)(?: - (.*))?$")
GO_TEST = re.compile(r"^\s*--- FAIL: (\S+) \([\d.]+s\)$")
GO_AT = re.compile(r"^\s+(\S+\.go):(\d+): (.+)$")
GO_BUILD = re.compile(r"^(?:vet: )?(\S+\.go):(\d+):(\d+): (.+)$")
GO_PACKAGE = re.compile(r"^FAIL\t(\S+)(?:\s|$)")
RUST_ERROR = re.compile(r"^error(?:\[(E\d+)\])?: (.+)$")
RUST_AT = re.compile(r"^\s*--> (\S[^:]*):(\d+):(\d+)$")
RUST_PANIC = re.compile(r"^thread '(.+?)'(?: \(\d+\))? panicked at (\S[^:]*):(\d+):(\d+):$")
RUST_SIDE = re.compile(r"^\s+(left|right): (.+)$")
MYPY_ERROR = re.compile(r"^(\S[^:]*\.pyi?):(\d+): error: (.+)$")
HEADRON_EVENT = re.compile(r"^FAIL (\S+) / (\S+) \[\w+\]: (.+)$")
HEADRON_VERDICT = re.compile(r": FAIL \(\d+ errors\)$")
HEADRON_FINDING = re.compile(r"^- (?:([\w./-]+?)(?::(\d+))?: )?(.+)$")
BUN_FAIL = re.compile(r"^\(fail\) (.+?)(?: \[[\d.]+m?s\])?$")
BUN_AT = re.compile(r"^\s+at .*?\(?(\S+?):(\d+):(\d+)\)?$")
BUN_SIDE = re.compile(r"^(Expected|Received): (.+)$")
ESLINT_FILE = re.compile(r"^(\S+\.(?:[cm]?[jt]sx?|vue|svelte))$")
ESLINT_ROW = re.compile(r"^\s+(\d+):(\d+)\s+error\s+(.+?)\s{2,}(\S+)$")
RUFF_HEAD = re.compile(r"^([A-Z]{1,4}\d{3,4}) (?:\[\*\] )?(.+)$")
RUFF_AT = re.compile(r"^\s*--> (\S[^:]*\.pyi?):(\d+):(\d+)$")
JAVAC_ERROR = re.compile(r"^(\S[^:]*\.java):(\d+): error: (.+)$")
JAVAC_SYMBOL = re.compile(r"^\s+symbol:\s+(.+)$")
LINK_UNDEFINED = re.compile(r"^(\S+?):\(\.[^)]*\): undefined reference to [`'](.+)'$")
MISSING_MODULE = re.compile(
    r"No module named|unresolved import|no required module provides|unable to resolve module dependency|no such module|Cannot find module",
    re.IGNORECASE,
)


@dataclass
class Failure:
    """One failure, as the log states it."""

    tool: str
    kind: str
    message: str
    file: str | None = None
    line: int | None = None
    column: int | None = None
    test: str | None = None
    expected: str | None = None
    observed: str | None = None
    package: str | None = None

    def record(self) -> dict[str, Any]:
        return asdict(self)


def clean_lines(log: str) -> list[str]:
    """Drop color codes, carriage returns, and what a GitHub runner adds."""
    lines = []
    for raw in ANSI.sub("", log).replace("\r", "").split("\n"):
        line = GITHUB_PREFIX.sub("", raw[:MAX_LINE])
        lines.append(GITHUB_ROOT.sub("", line).rstrip())
    return lines


def _xcode_setup(tool: str, message: str, after: list[str]) -> Failure:
    if "does not contain a scheme named" in message:
        return Failure(tool, "scheme", message)
    if "Unable to find a" in message and "destination" in message:  # the one it was asked for is on the next line
        asked = next((row.strip() for row in after if row.strip()), "")
        return Failure(tool, "destination", f"{message} {asked}")
    return Failure(tool, "setup", message)


def _apple(lines: list[str]) -> list[Failure]:
    tool = "xcodebuild" if any(XCODE_MARK.match(line) or line == XCODE_CALL for line in lines) else "swift"
    found = []
    for index, line in enumerate(lines):
        if match := XCTEST_ERROR.match(line):
            path, row, owner, method, message = match.groups()
            test = f"{owner}/{method}"
            found.append(Failure(tool, "test", message, path, int(row), test=test))
        elif match := SWIFT_ISSUE.match(line):
            test, path, row, column, message = match.groups()
            found.append(Failure(tool, "test", message, path, int(row), int(column), test.strip('"')))
        elif match := SOURCE_ERROR.match(line) or PLANNER_ERROR.match(line):
            path, row, column, message = match.groups()
            # clang and gcc print the same shape; the file says which toolchain a rerun would need.
            of = tool if tool == "xcodebuild" or path.endswith(".swift") else "cc"
            found.append(Failure(of, "compile", message, path, int(row), int(column)))
        elif match := XCODE_ERROR.match(line):
            found.append(_xcode_setup(tool, match[1], lines[index + 1 :]))
    return found


def _typescript(lines: list[str]) -> list[Failure]:
    found = []
    for line in lines:
        if match := TSC_ERROR.match(line):
            path, row, column, message = match[1], match[2] or match[4], match[3] or match[5], match[6]
            found.append(Failure("tsc", "compile", message, path, int(row), int(column)))
    return found


def _node(lines: list[str]) -> list[Failure]:
    """Read the closing section only: each failure is also listed earlier without its place."""
    if "✖ failing tests:" not in lines:
        return []
    found: list[Failure] = []
    current: Failure | None = None
    for line in lines[lines.index("✖ failing tests:") + 1 :]:
        if match := NODE_AT.match(line):
            current = Failure("node", "test", "", match[1], int(match[2]), int(match[3]))
            found.append(current)
        elif current is None:
            continue
        elif current.test is None:
            if match := NODE_NAME.match(line):
                current.test = match[1]
        elif not current.message and line.strip():
            current.message = line
        elif match := NODE_SIDE.match(line):
            side = "observed" if match[1] == "actual" else "expected"
            setattr(current, side, match[2][:MAX_MESSAGE])
    return found


def _python_trace(lines: list[str]) -> tuple[str | None, int | None, str]:
    """Return the deepest frame outside installed Python, and the exception line."""
    path, row, message = None, None, ""
    for line in lines:
        if match := PYTHON_FRAME.match(line):
            message = ""
            if not PYTHON_LIBRARY.search(match[1]):
                path, row = match[1], int(match[2])
        elif line and not line[0].isspace() and not message and not line.startswith("Traceback ("):
            message = line
    return path, row, message


def _unittest(lines: list[str]) -> list[Failure]:
    heads = [index for index, line in enumerate(lines) if UNITTEST_HEAD.match(line)]
    found = []
    for start in heads:
        name, owner = UNITTEST_HEAD.findall(lines[start])[0]
        rules = 0
        block = []
        for line in lines[start + 1 :]:
            if re.match(r"^(?:-{70}|={70})$", line):
                rules += 1
                if rules == 2:
                    break
            elif rules:
                block.append(line)
        path, row, message = _python_trace(block)
        if "._FailedTest" in owner:
            test: str | None = name
        elif name in ("setUpClass", "tearDownClass", "setUpModule", "tearDownModule"):
            test = owner
        else:
            # Python before 3.11 names only the class in the brackets.
            test = owner if owner.endswith(f".{name}") else f"{owner}.{name}"
        found.append(Failure("unittest", "test", message, path, row, test=test))
    return found


def _pytest_detail(current: Failure, line: str) -> None:
    if line.startswith("E  ") and not current.message:
        current.message = line[1:]
    elif match := PYTEST_AT.match(line):
        current.file, current.line = match[1], int(match[2])


def _pytest(lines: list[str]) -> list[Failure]:
    details: dict[str, Failure] = {}
    summary: list[Failure] = []
    current: Failure | None = None
    for line in lines:
        if match := PYTEST_HEAD.match(line):
            current = details[match[1]] = Failure("pytest", "test", "", test=match[1])
        elif match := PYTEST_SUMMARY.match(line):
            node, message = match[1], match[2] or ""
            path, _, inner = node.partition("::")
            detail = (
                details.pop(inner.replace("::", "."), None)
                or details.pop(f"ERROR collecting {path}", None)
                or Failure("pytest", "test", "")
            )
            detail.file, detail.test = detail.file or path, node
            detail.message = detail.message or message
            summary.append(detail)
        elif re.match(r"^={3,} .+ ={3,}$", line):
            current = None
        elif current is not None:
            _pytest_detail(current, line)
    return summary + list(details.values())


def _go(lines: list[str]) -> list[Failure]:
    """A failed subtest fails its parents too, so only a test with a line of its own is reported."""
    found: list[Failure] = []
    pending: list[Failure] = []
    test: str | None = None
    for line in lines:
        if match := GO_TEST.match(line):
            test = match[1]
        elif match := GO_PACKAGE.match(line):
            for failure in pending:
                failure.package = match[1]
            found += pending
            pending, test = [], None
        elif test and (match := GO_AT.match(line)):
            pending.append(Failure("go", "test", match[3], match[1], int(match[2]), test=test))
        elif match := GO_BUILD.match(line):
            pending.append(Failure("go", "compile", match[4], match[1], int(match[2]), int(match[3])))
    return found + pending


def _go_rerun(failure: Failure) -> list[str] | None:
    if not failure.package:
        return ["go", "vet", "./..."] if failure.kind != "test" else None
    if not failure.test:
        return ["go", "vet", failure.package]
    pattern = "/".join(f"^{re.escape(part)}$" for part in failure.test.split("/"))
    return ["go", "test", "-run", pattern, failure.package]


def _rust(lines: list[str]) -> list[Failure]:
    found: list[Failure] = []
    error: str | None = None
    panic: Failure | None = None
    for line in lines:
        if match := RUST_ERROR.match(line):
            error, panic = f"{match[1]}: {match[2]}" if match[1] else match[2], None
        elif error and (match := RUST_AT.match(line)):
            found.append(Failure("cargo", "compile", error, match[1], int(match[2]), int(match[3])))
            error = None
        elif match := RUST_PANIC.match(line):
            panic = Failure("cargo", "test", "", match[2], int(match[3]), int(match[4]), match[1])
            found.append(panic)
        elif panic and not panic.message and line.strip():
            panic.message = line
        elif panic and (match := RUST_SIDE.match(line)):
            # assert_eq! does not say which side was expected, so both go in the message as printed.
            panic.message += f"; {match[1]}: {match[2]}"
    return found


def _mypy(lines: list[str]) -> list[Failure]:
    hits = (MYPY_ERROR.match(line) for line in lines)
    return [Failure("mypy", "compile", hit[3], hit[1], int(hit[2])) for hit in hits if hit]


def _headron(lines: list[str]) -> list[Failure]:
    """Headron's own three shapes: a live CI event, a contract check's finding list, a suite's last FAIL line."""
    found = []
    for line in lines:
        if match := HEADRON_EVENT.match(line):
            found.append(Failure("headron", "test", match[3], test=f"{match[1]}/{match[2]}"))
    if any(HEADRON_VERDICT.search(line) for line in lines):
        for match in filter(None, map(HEADRON_FINDING.match, lines)):
            found.append(Failure("headron", "contract", match[3], match[1], int(match[2]) if match[2] else None))
    if not found and lines and (last := next((ln for ln in reversed(lines) if ln.strip()), "")).startswith("FAIL "):
        found.append(Failure("headron", "test", last.removeprefix("FAIL ")))
    return found


def _bun(lines: list[str]) -> list[Failure]:
    """bun test prints the error, its labelled sides and the stack, then `(fail) <name>`."""
    found: list[Failure] = []
    pending = Failure("bun", "test", "")
    for line in lines:
        if line.startswith("error: ") and not pending.message:
            pending.message = line.removeprefix("error: ")
        elif match := BUN_SIDE.match(line):
            setattr(pending, "expected" if match[1] == "Expected" else "observed", match[2][:MAX_MESSAGE])
        elif pending.message and pending.file is None and (match := BUN_AT.match(line)):
            pending.file, pending.line, pending.column = match[1], int(match[2]), int(match[3])
        elif line.startswith(("(pass) ", "(skip) ", "(todo) ")):
            pending = Failure("bun", "test", "")
        elif match := BUN_FAIL.match(line):
            pending.test = match[1]
            found.append(pending)
            pending = Failure("bun", "test", "")
    return found


def _eslint(lines: list[str]) -> list[Failure]:
    """The stylish format: a file on its own line, then one indented row per problem. Warnings are left out."""
    found = []
    path: str | None = None
    for line in lines:
        if match := ESLINT_FILE.match(line):
            path = match[1]
        elif path and (match := ESLINT_ROW.match(line)):
            found.append(Failure("eslint", "lint", f"{match[4]}: {match[3]}", path, int(match[1]), int(match[2])))
        elif not line.strip():
            path = None
    return found


def _ruff(lines: list[str]) -> list[Failure]:
    """ruff's full format: `CODE message`, then ` --> file:line:column` on the next line."""
    found = []
    for head, at in zip(lines, lines[1:], strict=False):
        if (rule := RUFF_HEAD.match(head)) and (place := RUFF_AT.match(at)):
            found.append(Failure("ruff", "lint", f"{rule[1]}: {rule[2]}", place[1], int(place[2]), int(place[3])))
    return found


def _javac(lines: list[str]) -> list[Failure]:
    found: list[Failure] = []
    for index, line in enumerate(lines):
        if match := JAVAC_ERROR.match(line):
            message = match[3]
            # `cannot find symbol` names the symbol two or three lines on, under the caret.
            for after in lines[index + 1 : index + 4]:
                if symbol := JAVAC_SYMBOL.match(after):
                    message = f"{message}: {symbol[1]}"
                    break
            found.append(Failure("javac", "compile", message, match[1], int(match[2])))
    return found


def _linker(lines: list[str]) -> list[Failure]:
    """GNU ld, through gcc or clang: the object's source file, but no line, and no command to rerun."""
    found = []
    for line in lines:
        if match := LINK_UNDEFINED.match(line):
            found.append(Failure("ld", "link", f"undefined reference to `{match[2]}'", match[1]))
    return found


def _crash(lines: list[str]) -> list[Failure]:
    """A Python program that died outside any test runner: its last traceback."""
    if any(UNITTEST_HEAD.match(line) or PYTEST_SUMMARY.match(line) for line in lines):
        return []
    starts = [index for index, line in enumerate(lines) if line == "Traceback (most recent call last):"]
    if not starts:
        return []
    path, row, message = _python_trace(lines[starts[-1] :])
    return [Failure("python", "crash", message, path, row)] if message else []


READERS = (
    _apple,
    _typescript,
    _node,
    _go,
    _rust,
    _mypy,
    _pytest,
    _unittest,
    _bun,
    _eslint,
    _ruff,
    _javac,
    _linker,
    _headron,
    _crash,
)


def read_failures(lines: list[str]) -> list[Failure]:
    """Return each distinct failure once, tool by tool, in log order within a tool."""
    unique: dict[tuple[Any, ...], Failure] = {}
    for reader in READERS:
        for item in reader(lines):
            item.message = item.message.strip()[:MAX_MESSAGE]
            if MISSING_MODULE.search(item.message):
                item.kind = "missing_module"
            key = (item.tool, item.file, item.line, item.column, item.test, item.message)
            unique.setdefault(key, item)
    return list(unique.values())


def _xcode_call(lines: list[str]) -> list[str] | None:
    """Return the logged xcodebuild command as an argument list."""
    if XCODE_CALL not in lines[:-1]:
        return None
    try:
        args = shlex.split(lines[lines.index(XCODE_CALL) + 1])
    except ValueError:
        return None
    if not args or not args[0].endswith("/xcodebuild"):
        return None
    return ["xcodebuild", *args[1:]]


def _xcode_rerun(failure: Failure, lines: list[str]) -> list[str] | None:
    test = failure.test or ""
    if failure.kind == "scheme":
        return ["xcodebuild", "-list"]
    call = _xcode_call(lines)
    if call is None:
        return None
    if failure.kind == "destination":
        if "-scheme" not in call[:-1]:
            return None
        return ["xcodebuild", "-showdestinations", "-scheme", call[call.index("-scheme") + 1]]
    if failure.kind == "test" and re.fullmatch(r"[\w]+\.[\w]+/\w+", test):
        return [*call, f"-only-testing:{test.replace('.', '/', 1)}"]
    return call


def _discover(folder: str, test: str) -> list[str]:
    module = test.partition(".")[0]
    return ["python3", "-m", "unittest", "discover", "-s", folder, "-p", f"{module}.py", "-k", test]


def _unittest_rerun(test: str, lines: list[str]) -> list[str] | None:
    """Name the test the way it was loaded: from its own folder, or as a dotted module."""
    parts = test.split(".")
    for line in lines:
        if not (match := PYTHON_FRAME.match(line)):
            continue
        folder, _, name = match[1].rpartition("/")
        if name == f"{parts[0]}.py":
            return _discover(folder or ".", test)
        if any(match[1].endswith("/".join(parts[:end]) + ".py") for end in range(2, len(parts))):
            return ["python3", "-m", "unittest", test]
    return None


def rerun_command(failure: Failure, lines: list[str]) -> list[str] | None:
    """Return the narrowest command the log supports, or None instead of a guess."""
    test = failure.test or ""
    if failure.tool == "xcodebuild":
        return _xcode_rerun(failure, lines)
    if failure.tool == "swift":
        if failure.kind != "test":
            return ["swift", "build"]
        narrow = re.fullmatch(r"[\w.]+/\w+", test)
        return ["swift", "test", "--filter", test] if narrow else ["swift", "test"]
    if failure.tool == "tsc":
        return ["tsc", "--noEmit"]
    if failure.tool == "node":
        # Node cannot be assumed to run TypeScript; that log came from another runner.
        if not re.search(r"\.[cm]?js$", failure.file or ""):
            return None
        return ["node", "--test", "--test-name-pattern", f"^{re.escape(test)}$", failure.file or ""]
    if failure.tool == "pytest":
        return ["python3", "-m", "pytest", test] if ".py" in test else None
    if failure.tool == "go":
        return _go_rerun(failure)
    if failure.tool == "cargo":
        return ["cargo", "test", test, "--", "--exact"] if test else ["cargo", "check"]
    if failure.tool == "bun":
        if not failure.file or not failure.test:
            return None
        if " > " in failure.test:  # a test inside describe: -t matches the full name, so run the file
            return ["bun", "test", failure.file]
        return ["bun", "test", failure.file, "-t", f"^{re.escape(failure.test)}$"]
    if failure.tool in {"eslint", "javac"}:
        return [failure.tool, failure.file] if failure.file else None
    if failure.tool == "ruff":
        return ["ruff", "check", failure.file] if failure.file else None
    if failure.tool == "mypy":
        return ["mypy", failure.file] if failure.file else None
    if failure.tool != "unittest":
        return None
    return _unittest_rerun(test, lines)


MAX_LOG_CHARS = 2_000_000
MAX_FAILURES = 20
TAIL_LINES = 5
RUNNER_END = "##[error]Process completed"
# WHERE THE FIX BELONGS. A missing module is a typo or a missing install, and the log cannot say which.
FIX_IN: dict[str, tuple[str, str]] = {
    "test": ("code", "fix the cause there"),
    "crash": ("code", "fix the cause there"),
    "compile": ("code", "fix the cause there"),
    "contract": ("code", "make the declaration and the tree agree"),
    "lint": ("code", "fix the flagged lines; a rule the project wants off belongs in its config, not a suppression"),
    "link": ("unclear", "check whether the symbol is defined nowhere or its library is not linked"),
    "missing_module": ("unclear", "check whether the module name is wrong or the module is not installed"),
    "scheme": ("setup", "fix the command or the machine; a code change will not help"),
    "destination": ("setup", "fix the command or the machine; a code change will not help"),
    "setup": ("setup", "fix the command or the machine; a code change will not help"),
}


def _bounded(log: str) -> tuple[str, bool]:
    """Keep both ends: compilers fail early in a log and test runners fail late."""
    if len(log) <= MAX_LOG_CHARS:
        return log, False
    half = MAX_LOG_CHARS // 2
    return f"{log[:half]}\n[log cut]\n{log[-half:]}", True


def _tail(lines: list[str]) -> list[str]:
    """The last lines the failed step printed, before any runner cleanup."""
    ends = [index for index, line in enumerate(lines) if line.startswith(RUNNER_END)]
    return [line[:MAX_MESSAGE] for line in lines[: ends[-1] if ends else None] if line.strip()][-TAIL_LINES:]


def place(failure: Failure) -> str:
    where = [str(part) for part in (failure.file, failure.line, failure.column) if part]
    return ":".join(where) or failure.test or failure.tool


def diagnose(log: str, exit_code: int) -> dict[str, Any]:
    """The failures a log holds, whose fix they are, the narrow rerun, and one sentence on what to do next."""
    text, truncated = _bounded(log)
    lines = clean_lines(text)
    failures = read_failures(lines)
    first = failures[0] if failures else None
    fix_in, advice = FIX_IN[first.kind] if first else (None, "")
    step: str | None
    if first and exit_code:
        step = f"open {place(first)}, {advice}, then run the original command again and judge its exit code"
    elif first:
        step = "the log shows a failure but the exit code is 0; a pipe can hide the real code, so rerun with pipefail"
    else:
        step = "read the tail, then run the failed command alone and pass its full output" if exit_code else None
    return {
        "tool": first.tool if first else None,
        "kind": first.kind if first else None,
        "fix_in": fix_in,
        "failures": [failure.record() for failure in failures[:MAX_FAILURES]],
        "dropped": max(0, len(failures) - MAX_FAILURES),
        "rerun": rerun_command(first, lines) if first and exit_code else None,
        "truncated": truncated,
        "tail": _tail(lines),
        "next": step,
    }


class Diagnose:
    """`failure.diagnose <log file> <exit code>`, or {"log": str, "exit_code": int}. It runs nothing."""

    name = "failure.diagnose"
    version = "1"
    timeout_s = 5.0
    declared = Declared({"read"})

    def run(self, context: Mapping[str, Any]) -> MicroResult:
        log, code = context.get("log"), context.get("exit_code")
        args = list(context.get("args") or ())
        if log is None and len(args) == 2 and Path(args[0]).is_file() and re.fullmatch(r"-?\d{1,5}", str(args[1])):
            log, code = text_of(Path(args[0]), errors="replace"), int(args[1])
        if not isinstance(log, str) or not log.strip() or type(code) is not int:
            why = "needs the failed command's full output, as a file or as `log`, and its integer exit code"
            return MicroResult(self.name, self.version, "refused", evidence_refs=(why,), next=f"pass both: it {why}")
        found = diagnose(log, code)
        refs = tuple(
            f"{row['file'] or row['tool']}:{row['line'] or ''} {row['message']}" for row in found["failures"][:3]
        )
        # Known failures with a failing code, or neither, is an answer; one without the other is a contradiction.
        status = "ok" if bool(found["failures"]) == bool(code) else "unknown"
        return MicroResult(self.name, self.version, status, found, evidence_refs=refs, next=found["next"])
