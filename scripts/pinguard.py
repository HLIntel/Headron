"""A diff that adds or removes a counted case must move a shard pin in the same branch.

MEASURED twice: a new case landed without its CORE_CASES / GUARD_PARTS bump and the land refused
late with CASE COUNT MOVED, after a full rebase and suite run. `branchstate --land` asks this before
it rebases and `--staged` asks it before a commit; the refusal names the command that measures the
shard. A move that keeps every count sets HEADRON_PINS_HELD=1.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys

PINS = "scripts/testgroups.py"
PIN_LINE = re.compile(r"""^[+-](CORE_CASES = |    "(guards-[01]|\w+_test)": \d)""")
SIGNALS = (
    re.compile(r"^[+-]\s*def \w+_case\("),
    re.compile(r"^[+-]\s*\w+_cases\(\)\s*$"),
    re.compile(r"^[+-].*\bCASES\.append\("),
    re.compile(r"^[+-]\s*case\("),
)
MEASURE = "python scripts/impact.py run <group>, or ATLAS_SHARD=core python scripts/atlas_test.py"


def verdict(diff: str) -> str | None:
    """Return the refusal for a unified diff, or None when it holds the pins."""
    path, moved, signal = "", False, ""
    for line in diff.splitlines():
        if line.startswith("+++ "):
            path = line[6:] if line.startswith("+++ b/") else ""
            continue
        if line.startswith(("--- ", "diff ", "@@")):
            continue
        if path == PINS and PIN_LINE.match(line):
            moved = True
        elif not signal and re.fullmatch(r"scripts/\w+_test\.py", path) and any(s.match(line) for s in SIGNALS):
            signal = f"{path}: {line[:100]}"
    if signal and not moved:
        return (
            f"pinguard: REFUSED — the diff changes a counted case but no shard pin in {PINS}\n"
            f"  first: {signal}\n  measure it: {MEASURE}\n"
            "  then set CORE_CASES, or the group's row in GUARD_PARTS, to the measured count in this commit"
            " (a move that keeps every count: HEADRON_PINS_HELD=1)"
        )
    return None


def main(argv: list[str]) -> int:
    if argv[1:] in (["-h"], ["--help"]):
        print(f"{__doc__}\nusage: pinguard.py --staged")
        return 0
    if os.environ.get("HEADRON_PINS_HELD") == "1":
        return 0
    if argv[1:] != ["--staged"]:
        print("usage: pinguard.py --staged", file=sys.stderr)
        return 2
    diff = subprocess.run(
        ["git", "diff", "--cached", "-U0", "--", "scripts/"],
        capture_output=True,
        text=True,
        errors="replace",
        check=True,
        timeout=60,
    ).stdout
    refusal = verdict(diff)
    if refusal:
        print(refusal, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
