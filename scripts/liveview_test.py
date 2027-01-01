#!/usr/bin/env python3
"""liveview: every byte a frame writes, on a fake terminal and on a pipe."""

from __future__ import annotations

import contextlib
import io
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import liveview


class Tty(io.StringIO):
    def isatty(self) -> bool:
        return True


def _screen(out: io.StringIO) -> tuple[liveview.Screen, list[float]]:
    now = [0.0]
    return liveview.Screen(out, fps=10, clock=lambda: now[0]), now


def test_frame_redraws_from_first_change_only() -> None:
    out = Tty()
    screen, now = _screen(out)
    screen.draw(["head", "a 1", "b 1"])
    assert out.getvalue() == "\x1b[?25l\x1b[Jhead\na 1\nb 1\n"
    out.truncate(0), out.seek(0)
    screen.draw(["head", "a 1", "b 2"])  # inside the frame cap: nothing
    assert out.getvalue() == ""
    now[0] = 1
    screen.draw(["head", "a 1", "b 1"])  # unchanged: nothing
    assert out.getvalue() == ""
    screen.draw(["head", "a 2", "b 1", "c 1"])
    assert out.getvalue() == "\x1b[?25l\x1b[2F\x1b[Ja 2\nb 1\nc 1\n"
    out.truncate(0), out.seek(0)
    screen.draw(["head"], now=True)  # forced inside the cap; a shorter frame clears what it left
    assert out.getvalue() == "\x1b[?25l\x1b[3F\x1b[J"


def test_said_text_lands_above_the_frame() -> None:
    out = Tty()
    screen, _ = _screen(out)
    screen.draw(["head", "a 1"])
    out.truncate(0), out.seek(0)
    with contextlib.redirect_stdout(liveview.Said(screen)):
        print("FAIL a", end="")
        print(": why")
    assert out.getvalue() == "\x1b[?25l\x1b[2F\x1b[JFAIL a: why\nhead\na 1\n"
    screen.close()
    assert out.getvalue().endswith("\x1b[?25h")


def test_off_a_terminal_only_said_text_is_written() -> None:
    out = io.StringIO()
    screen, _ = _screen(out)
    screen.draw(["head", "a 1"], now=True)
    screen.say("FAIL a: why")
    screen.close()
    assert out.getvalue() == "FAIL a: why\n"


if __name__ == "__main__":
    test_frame_redraws_from_first_change_only()
    test_said_text_lands_above_the_frame()
    test_off_a_terminal_only_said_text_is_written()
    print("liveview_test: PASS")
