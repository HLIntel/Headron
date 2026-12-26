"""Why a gate failed: one line for a person, and a record a tool can act on.

`cause` is the line verify prints as `why`. `record` reads the gate's output for findings a program can
locate (path, line, column, rule code, message) and the repairs the gate's own tool performs. It parses
three measured output shapes: ruff's `CODE msg` then ` --> path:line:col` (zizmor's `error[rule]: msg`
is the same shape), basedpyright's `path:line:col - error: msg (rule)`, and actionlint's
`path:line:col: msg [rule]`. A tool whose output names no location (gitleaks) gives no record: no finding
is ever guessed from prose.

A failed test, compile or crash has no rule code and often no column, so it is not a finding: failurelog reads
it into a `diagnosis` (file, line, test, whose fix it is, the narrowest rerun and the next step).

A candidate is only a repair the failing tool performs itself, deterministically: `ruff check --fix` when
the output marks a finding fixable, `ruff format` without `--check`. No other repair is offered.
"""

from __future__ import annotations

import re
from pathlib import Path

import failurelog

MAX_FINDINGS = 20
CUT = re.compile(r"^\[verify: \d+ bytes of output not read\]$")
HEADER = re.compile(
    r"^(?:(?:error|warning)\[(?P<rule>[\w-]+)\]|(?P<code>[A-Z]+\d+|unformatted)):? (?P<fix>\[\*\] )?(?P<msg>.+)$"
)
ARROW = re.compile(r"^\s*--> (?:\./)?(?P<path>.+?):(?P<line>\d+):(?P<col>\d+)$")
# Indent optional: under GITHUB_ACTIONS basedpyright 1.40.2 prints its rows unindented (measured); `^\s+` read
# zero findings on every CI run while the local suite passed.
PYRIGHT = re.compile(r"^\s*(?P<path>.+?):(?P<line>\d+):(?P<col>\d+) - error: (?P<msg>.+?)(?: \((?P<code>\w+)\))?$")
TAIL_RULE = re.compile(r"\((?P<code>report\w+)\)$")
ACTIONLINT = re.compile(r"^(?P<path>[^\s:][^:]*):(?P<line>\d+):(?P<col>\d+): (?P<msg>.+?)(?: \[(?P<code>[\w-]+)\])?$")


def cause(lines: list[str]) -> str:
    """The one line that names why a gate failed, from its non-blank output lines."""
    # ADVICE IS NOT A CAUSE: uv ends a failed resolve with `hint: ...`, and verify printed that hint as the reason.
    lines = [ln for ln in lines if not re.match(r"\s*hint:", ln)] or lines
    # THE CAUSE, NOT THE FIRST ALARMING LINE (3.9.0): a suite that crashed printed an expected
    # "- WRONG ROUTE" from a passing case first, and verify blamed that. A traceback's last line is the cause.
    crashed = any(ln.startswith("Traceback") for ln in lines)
    # A suite's own verdict comes LAST, as a FAIL line or a guard's verdict word (DUPLICATE, CASE COUNT
    # MOVED); a "- " line is a check's finding list. SECOND OCCURRENCE: preferring any FAIL line over a later
    # shouted one blamed a passing case's expected "FAIL empty list" for a suite that died on its count.
    alarms = [ln for ln in lines if re.match(r"(?!SCOPE|COVERAGE|SKIP|PASS)[A-Z]{4,}\b", ln)]
    return (
        lines[-1]
        if crashed and lines
        else alarms[-1]
        if alarms
        else next((ln for ln in lines if ln.startswith("- ")), lines[-1] if lines else "")
    )


def _where(path: str, cwd: Path) -> str:
    """A path relative to the gate's directory when it lies inside it; tools print absolute and `./` forms."""
    try:
        return Path(path).resolve().relative_to(cwd.resolve()).as_posix() if Path(path).is_absolute() else path
    except ValueError:
        return path


def findings(lines: list[str], cwd: Path) -> tuple[list[dict], bool]:
    """(located findings, whether the output held more than was read). Order is the tool's own."""
    found: list[dict] = []
    partial = False
    header: re.Match | None = None
    for ln in lines:
        partial = partial or bool(CUT.match(ln))
        if m := HEADER.match(ln):
            header = m
            continue
        if (m := ARROW.match(ln)) and header:
            found.append(_finding(m, cwd, header["rule"] or header["code"], header["msg"], fixable=bool(header["fix"])))
            header = None
            continue
        if m := PYRIGHT.match(ln) or ACTIONLINT.match(ln):
            found.append(_finding(m, cwd, m["code"], m["msg"]))
        # basedpyright: a long message's rule on its last line, indented "  \xa0\xa0"
        elif found and not found[-1]["code"] and (rule := TAIL_RULE.search(ln)) and ln[:1].isspace():
            found[-1]["code"] = rule["code"]
    return found[:MAX_FINDINGS], partial or len(found) > MAX_FINDINGS


def _finding(m: re.Match, cwd: Path, code: str | None, msg: str, fixable: bool = False) -> dict:
    row = {"path": _where(m["path"], cwd), "line": int(m["line"]), "column": int(m["col"])}
    return row | {"code": code, "message": msg.strip()[:200]} | ({"fixable": True} if fixable else {})


def candidates(argv: list[str], tool: str, found: list[dict]) -> list[dict]:
    """The repairs the failing tool performs itself, as argv; none is invented for any other tool."""
    if tool == "ruff" and "check" in argv and any(f.get("fixable") for f in found):
        codes = sorted({f["code"] for f in found if f.get("fixable")})
        return [{"argv": [*argv, "--fix"], "repairs": codes}]
    if tool == "ruff" and "format" in argv and "--check" in argv:
        return [{"argv": [a for a in argv if a != "--check"], "repairs": ["unformatted"]}]
    return []


def program(argv: list[str]) -> str:
    """The tool a gate runs, past its launcher: `uvx --from ruff==X ruff check` and `uvx zizmor@X` name ruff, zizmor."""
    rest = list(argv)
    if rest and rest[0] in {"uvx", "pipx"}:
        rest = rest[1:]
        while rest and rest[0].startswith("-"):
            rest = rest[2:] if rest[0] in {"--from", "--with", "--python"} else rest[1:]
    elif rest[:2] == ["python", "-m"]:
        rest = rest[2:]
    return Path(rest[0]).name.split("@")[0] if rest else ""


def record(argv: list[str], lines: list[str], cwd: Path, exit_code: int = 1) -> dict:
    """`{"refusal": ...}` for output that located a finding, else `{"diagnosis": ...}` for a known failure, else `{}`."""
    tool = program(argv)
    found, partial = findings(lines, cwd)
    if found:
        repairs = candidates(argv, tool, found)
        return {"refusal": {"tool": tool, "findings": found, "partial": partial, "candidates": repairs}}
    diagnosis = failurelog.diagnose("\n".join(lines), exit_code)
    return {"diagnosis": diagnosis} if diagnosis["failures"] else {}
