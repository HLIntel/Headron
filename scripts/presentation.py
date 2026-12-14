"""Terminal presentation only. Records and exit codes belong to their producers."""

import os
import sys

MODES = {
    "--line": "compact single line",
    "--plain": "disable terminal colors",
    "--quiet": "show only the target or outcome",
    "--verbose": "show diagnostics as they become available",
}


def paint(text: str, colour: str | None, on: bool) -> str:
    return f"\033[{ANSI[colour]}m{text}\033[0m" if on and colour in ANSI else text


def colors(plain: bool) -> bool:
    return not plain and sys.stdout.isatty() and os.environ.get("NO_COLOR") is None


def heading(name: str, color: bool) -> str:
    return paint(f"HEADRON / {name}", "bright_blue", color)


ANSI = {
    "red": 31,
    "green": 32,
    "yellow": 33,
    "blue": 34,
    "magenta": 35,
    "cyan": 36,
    "grey": 90,
    "bright_blue": 94,
    "bright_magenta": 95,
}


def print_row(r: dict, first_seen: dict[str, str] | None = None, plain: bool = False) -> None:
    """Format and print one gate verdict immediately to provide real-time verification feedback."""
    why = r.get("why") or ""
    if first_seen is not None:
        if why and why in first_seen:
            why = f"same {'evidence' if r['verdict'] == 'REUSED' else 'cause'} as {first_seen[why]}"
        elif why:
            first_seen[why] = r["id"]
    local = "  [this machine only]" if r.get("machine_dependent") and r["verdict"] == "PASS" else ""
    state = r["verdict"]
    label = paint(f"{state:<8}", {"PASS": "green", "FAIL": "red", "NOT RUN": "yellow"}.get(state), colors(plain))
    duration = "-" if r.get("seconds") is None else f"{r['seconds']}s"
    print(f"{label}{r['id']:<20}{duration:>8}  {why}{local}", flush=True)
    for said in r.get("self_report") or []:
        print(f"{'':<24}{said[:110]}", flush=True)
