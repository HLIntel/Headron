"""Terminal presentation only. Records and exit codes belong to their producers."""

from __future__ import annotations

import difflib
import io
import os
import shutil
import sys
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Callable

MODES = {
    "--line": "compact single line",
    "--plain": "disable terminal colors",
    "--quiet": "show only the target or outcome",
    "--verbose": "show diagnostics as they become available",
}


def paint(text: str, colour: str | None, on: bool) -> str:
    return f"\033[{ANSI[colour]}m{text}\033[0m" if on and colour in ANSI else text


def colors(plain: bool) -> bool:
    dumb = os.environ.get("TERM") == "dumb"
    return not plain and not dumb and sys.stdout.isatty() and os.environ.get("NO_COLOR") is None


def safe_streams() -> None:
    """A terminal that cannot encode a character gets its escape, never a traceback in place of the answer."""
    for stream in (sys.stdout, sys.stderr):
        encoding = (getattr(stream, "encoding", None) or "utf-8").lower().replace("-", "").replace("_", "")
        strict = getattr(stream, "errors", "strict") == "strict"  # UTF-8 too: a non-UTF-8 argument is a lone surrogate
        if (strict or not encoding.startswith("utf")) and isinstance(stream, io.TextIOWrapper):
            stream.reconfigure(errors="backslashreplace")


def closest(word: str, known: list[str]) -> str:
    """The tail of a refusal: the nearest declared spelling, or nothing when none is near."""
    near = difflib.get_close_matches(word, list(dict.fromkeys(known)), n=2, cutoff=0.6)
    return f" (did you mean {' or '.join(near)}?)" if near else ""


class Progress:
    """One transient stderr line for a person waiting. Off a terminal it writes nothing, so a pipe, a log and
    a JSON reader see the same bytes as before; every verdict still comes from the report."""

    def __init__(self, tree: str, argv: list[str]) -> None:
        self.on = sys.stderr.isatty() and os.environ.get("TERM") != "dumb" and not {"--json", "--quiet"} & set(argv)
        self.tree, self.done, self.shown = tree, 0, False
        self.say("starting")

    def say(self, text: str) -> None:
        if self.on:
            width = shutil.get_terminal_size().columns - 1
            print(f"\r\033[K{f'verify {self.tree}: {text}'[:width]}", end="", file=sys.stderr, flush=True)
            self.shown = True

    def clear(self) -> None:
        if self.shown:
            print("\r\033[K", end="", file=sys.stderr, flush=True)
            self.shown = False

    def row(self, row: dict) -> None:
        self.done += 1
        self.say(f"{self.done} checked, last {row['id']} {row['verdict']}")


LIVE: list[Progress] = []  # the one line now on the terminal, so the report can remove it before it prints


def row_sink(argv: list[str], tree: str) -> tuple[Callable[[dict], None], bool]:
    """What `verify` does with each row as it lands, and whether that already printed it.
    A row handed over twice is shown once, so a caller may flush its whole list at the end."""
    clear_progress()
    progress = Progress(tree, argv)
    LIVE.append(progress)
    streamed = "--verbose" in argv and not {"--json", "--line", "--quiet"}.intersection(argv)
    first_seen: dict[str, str] = {}
    shown: list[dict] = []

    def on_row(row: dict) -> None:
        if any(row is one for one in shown):
            return
        shown.append(row)
        progress.clear()
        if streamed:
            print_row(row, first_seen, "--plain" in argv)
        progress.row(row)

    return on_row, streamed


def clear_progress() -> None:
    while LIVE:
        LIVE.pop().clear()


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
