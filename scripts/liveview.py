"""A frame of lines kept live on a terminal: redrawn in place from the first changed line, never faster than a cap.

The caller holds the state and hands `draw` the whole frame each time; the screen works out what changed. Text
`say` writes lands ABOVE the frame and stays in the scrollback, so a log and a live view share one terminal. Off a
terminal (a pipe, CI, a file) `draw` writes nothing and `say` is a plain print: the lines that matter are said,
and no escape code reaches a log.

proves: an unchanged frame writes nothing; a change rewrites from its first changed line; said text is kept
does_not_prove: how a terminal that ignores ANSI cursor codes renders the frame
closed_by: liveview_test.py, which draws on a fake terminal and on a pipe and reads back every byte
"""

from __future__ import annotations

import shutil
import sys
import time
from collections.abc import Callable
from typing import TextIO

FPS = 10  # a person reads no faster; a faster redraw only spends the terminal


class Screen:
    """One live frame on `out`; `close` leaves the last frame and the cursor as they should stay."""

    def __init__(
        self, out: TextIO | None = None, *, fps: float = FPS, clock: Callable[[], float] = time.monotonic
    ) -> None:
        self.out = out or sys.stdout
        self.live = self.out.isatty()
        self.frame: list[str] = []
        self.gap, self.clock, self.last = 1 / fps, clock, float("-inf")

    def draw(self, lines: list[str], *, now: bool = False) -> None:
        """Show `lines`; inside the frame cap only a forced draw writes."""
        width = shutil.get_terminal_size().columns - 1  # a wrapped line would break the count of lines to go up
        lines = [line[:width] for line in lines]
        if not self.live or lines == self.frame or (not now and self.clock() - self.last < self.gap):
            return
        same = next((n for n, (a, b) in enumerate(zip(self.frame, lines, strict=False)) if a != b), None)
        same = min(len(self.frame), len(lines)) if same is None else same
        self._write(self._up(len(self.frame) - same) + "".join(f"{line}\n" for line in lines[same:]), lines)

    def say(self, text: str) -> None:
        """Print `text` above the frame, which is drawn again beneath it."""
        if not self.live:
            print(text, file=self.out, flush=True)
            return
        self._write(self._up(len(self.frame)) + f"{text}\n" + "".join(f"{line}\n" for line in self.frame), self.frame)

    def close(self) -> None:
        if self.live:
            self.out.write("\x1b[?25h")  # the cursor comes back however the view ended
            self.out.flush()

    @staticmethod
    def _up(n: int) -> str:
        """To the start of the line `n` above, and clear from there down."""
        return (f"\x1b[{n}F" if n else "") + "\x1b[J"

    def _write(self, text: str, lines: list[str]) -> None:
        self.out.write("\x1b[?25l" + text)
        self.out.flush()
        self.frame, self.last = lines, self.clock()


class Said:
    """A stream whose every whole line goes through `screen.say`, so a print never tears the frame."""

    def __init__(self, screen: Screen) -> None:
        self.screen, self.held = screen, ""

    def write(self, text: str) -> int:
        *whole, self.held = (self.held + text).split("\n")
        for line in whole:
            self.screen.say(line)
        return len(text)

    def flush(self) -> None:
        return None
