"""Bounded process capture shared by verification, landing and local enforcement.

Drain pipes continuously while retaining only their tails. A noisy tool cannot
grow memory or a temporary log without bound. The deadline includes descendants
holding a pipe open; on POSIX the isolated process group is stopped together.

SIGTERM (a `timeout`, a cancelled CI job) ends Python without running `finally` or `except BaseException`, and
every child here sits in its own session, so the default action orphaned the whole group (measured: a gate's
`sleep` outlived its terminated runner). `stop_children_on_sigterm` turns SIGTERM into SystemExit(143) so the
stop paths run; `run` wears it, and so does every entry point that holds children of its own.
SIGINT already raises, but raised while `run` starts a child it orphaned that child the same way, so both
signals wait until the child can be stopped (3.69.0).
"""

from __future__ import annotations

import contextlib
import math
import os
import signal
import subprocess
import threading
import time
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import IO


@dataclass
class Result:
    returncode: int
    stdout: str
    stderr: str
    output_bytes: int


def _drain(
    pipe: IO[bytes], tail: bytearray, count: list[int], keep: int, ended: threading.Event, *, keep_head: bool = False
) -> None:
    try:
        while chunk := pipe.read(65536):
            count[0] += len(chunk)
            if keep_head:
                if len(tail) < keep:
                    tail.extend(chunk[: keep - len(tail)])
            else:
                tail.extend(chunk)
                if len(tail) > keep:
                    del tail[:-keep]
    finally:
        pipe.close()
        ended.set()


_held: list[int] | None = None  # a list while `run` starts a child: a signal waits in it


def _exit_on_sigterm(signum: int, _frame: object) -> None:
    if _held is not None:
        _held.append(signum)
        return
    # A second SIGTERM (a wrapper forwarding it, a group kill) must not interrupt the stop it started.
    signal.signal(signal.SIGTERM, signal.SIG_IGN)
    raise SystemExit(128 + signum)


@contextlib.contextmanager
def stop_children_on_sigterm() -> Iterator[None]:
    """Inside, SIGTERM raises SystemExit(143) so child-stopping code runs. Main thread only; a handler already set is kept."""
    if (
        os.name != "posix"
        or threading.current_thread() is not threading.main_thread()
        or signal.getsignal(signal.SIGTERM) is not signal.SIG_DFL
    ):
        yield
        return
    previous = signal.signal(signal.SIGTERM, _exit_on_sigterm)
    try:
        yield
    finally:
        signal.signal(signal.SIGTERM, previous)


@contextlib.contextmanager
def _signals_held() -> Iterator[Callable[[], None]]:
    """Hold SIGTERM and SIGINT while a child starts: it is alive before `run` has it, so nothing could stop it yet.

    Yields the release, which delivers what was held: SIGTERM first, else SIGINT to the handler it would have met.
    The handler waits, not a signal mask: a child inherits a mask. An ignored or default SIGINT is left as it is.
    """
    global _held
    if threading.current_thread() is not threading.main_thread():  # handlers run in the main thread alone
        yield lambda: None
        return
    held: list[int] = []
    interrupt = signal.getsignal(signal.SIGINT)

    def release() -> None:
        global _held
        _held = None
        if callable(interrupt):
            signal.signal(signal.SIGINT, interrupt)
        waiting = set(held)
        held.clear()
        if signal.SIGTERM in waiting:
            _exit_on_sigterm(signal.SIGTERM, None)
        if waiting and callable(interrupt):
            interrupt(signal.SIGINT, None)

    try:
        _held = held
        if callable(interrupt):
            signal.signal(signal.SIGINT, lambda signum, _frame: held.append(signum))
        yield release
    finally:
        release()  # no child started: the signal still ends this process


def _stop(process: subprocess.Popen) -> None:
    try:
        if os.name == "posix":
            os.killpg(process.pid, signal.SIGKILL)
        else:
            process.kill()
    except ProcessLookupError:
        pass
    process.wait(timeout=5)


def run(
    argv: Sequence[str],
    *,
    cwd: str | Path | None = None,
    timeout: float,
    env: Mapping[str, str] | None = None,
    keep: int = 65536,
    merge: bool = False,
    keep_head: bool = False,
) -> Result:
    """Return the real exit code and bounded UTF-8 tails (or heads if keep_head); timeout never means PASS."""
    if not math.isfinite(keep) or keep <= 0 or not math.isfinite(timeout) or timeout <= 0:
        raise ValueError("capture size and timeout must be finite and positive")
    child_env = dict(os.environ if env is None else env)
    # Every caller uses this runner for a check. A check that creates .pyc beside
    # source is a write, and enforcement must not manufacture its own refusal.
    child_env["PYTHONDONTWRITEBYTECODE"] = "1"
    deadline = time.monotonic() + timeout
    with (
        stop_children_on_sigterm(),
        _signals_held() as release,
        subprocess.Popen(
            argv,
            cwd=cwd,
            env=child_env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT if merge else subprocess.PIPE,
            start_new_session=os.name == "posix",
        ) as process,
    ):
        tails, counts, events = [], [], []
        try:
            release()
            for pipe in (process.stdout, process.stderr):
                if pipe is None:
                    continue
                tail, count, ended = bytearray(), [0], threading.Event()
                tails.append(tail)
                counts.append(count)
                events.append(ended)
                threading.Thread(
                    target=_drain, args=(pipe, tail, count, keep, ended), kwargs={"keep_head": keep_head}, daemon=True
                ).start()
            code = process.wait(timeout=max(0.001, deadline - time.monotonic()))
            for ended in events:
                if not ended.wait(max(0, deadline - time.monotonic())):
                    raise subprocess.TimeoutExpired(argv, timeout)
        except BaseException:
            _stop(process)
            for ended in events:
                ended.wait(1)
            raise
        text = [tail.decode("utf-8", errors="replace") for tail in tails]
        return Result(code, text[0], "" if merge else text[1], sum(count[0] for count in counts))
