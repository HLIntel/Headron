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

A PROCESS GROUP IS NOT CONTAINMENT: a child that calls setsid leaves it and outlives the check. `contain=True` runs
the check in a process namespace of its own where the kernel gives one, so everything it started ends when it does.
`containment()` says which of the two this machine gives, and a caller records it: it is never assumed.
"""

from __future__ import annotations

import contextlib
import functools
import hashlib
import math
import os
import shutil
import signal
import subprocess
import threading
import time
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import IO

# What a git hook exports to say which repository it runs in. Git obeys these over `-C` and the working directory, so a
# check that inherited them would act on the committer's clone: a fixture's `git init` and commits have landed there.
GIT_ENV = ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_OBJECT_DIRECTORY", "GIT_COMMON_DIR")
NAMESPACE, GROUP, PROCESS = "pid_namespace", "process_group", "process"
# A GATE'S OUTPUT IS READ BOUNDED (3.54.x): a landing held 45 GB of one gate's output and was killed.
# The head carries the self-report, the tail carries the verdict.
HEAD_BYTES, TAIL_BYTES = 64 << 10, 256 << 10
# The check runs under a shell that is the namespace's first process: the kernel ends every other process there with
# it, and a check that signals itself still behaves, which it would not as the first process.
_INIT = ("sh", "-c", '"$@"; exit $?', "sh")


@dataclass
class Result:
    returncode: int
    stdout: str
    stderr: str
    output_bytes: int
    output_sha256: tuple[str, ...] = ()  # of everything each stream wrote, the part not kept included
    stopped: str = ""  # "time" or "output" when the runner ended it, whatever its exit code says


class _Stream:
    """One pipe of a child, read as it is written, so a limit stops the child and not the report about it."""

    def __init__(self, pipe: IO[bytes], keep: int, keep_head: bool, wrote: Callable[[bytes], bool]) -> None:
        self.tail, self.count, self.ended, self._sha = bytearray(), 0, threading.Event(), hashlib.sha256()
        self._pipe, self._keep, self._keep_head, self._wrote = pipe, keep, keep_head, wrote
        threading.Thread(target=self._drain, daemon=True).start()

    def _drain(self) -> None:
        try:
            while chunk := self._pipe.read(65536):
                self.count += len(chunk)
                self._sha.update(chunk)
                if self._keep_head:
                    self.tail.extend(chunk[: max(0, self._keep - len(self.tail))])
                else:
                    self.tail.extend(chunk)
                    del self.tail[: -self._keep]
                if not self._wrote(chunk):
                    break
        except ValueError:  # closed by `capture`, which stopped waiting for a process it could not reach
            pass
        finally:
            self._pipe.close()
            self.ended.set()

    def text(self) -> str:
        return bytes(self.tail).decode("utf-8", errors="replace")

    def sha256(self) -> str:
        return self._sha.copy().hexdigest()


@functools.cache
def _namespace() -> tuple[str, ...]:
    """The command prefix that gives a check its own process namespace, or () where this machine refuses one."""
    unshare = shutil.which("unshare")
    if os.name != "posix" or not unshare or not shutil.which("sh"):
        return ()
    user = () if os.geteuid() == 0 else ("--user", "--map-current-user")
    prefix = (unshare, *user, "--pid", "--fork", "--kill-child", "--mount-proc", "--", *_INIT)
    try:  # asked by running it: a kernel, a container or a policy may each refuse, and only the answer counts
        probe = subprocess.run(
            [*prefix, "sh", "-c", "test $PPID = 1"],
            capture_output=True,
            timeout=10,
            check=False,
            start_new_session=True,
        )
    except (OSError, subprocess.TimeoutExpired):
        return ()
    return prefix if probe.returncode == 0 else ()


def containment() -> str:
    """What holds a contained check here. Only NAMESPACE also ends a process that detached itself."""
    if _namespace():
        return NAMESPACE
    return GROUP if os.name == "posix" else PROCESS


def _contained(argv: Sequence[str], cwd: str | Path | None, env: Mapping[str, str]) -> list[str]:
    """argv inside a namespace, or itself. A missing program raises here, as starting it directly would."""
    prefix = _namespace()
    if not prefix:
        return list(argv)
    program = argv[0]
    where = str(Path(cwd or ".") / program) if os.path.dirname(program) else program
    if not shutil.which(where, path=env.get("PATH", os.defpath)):
        raise FileNotFoundError(2, os.strerror(2), program)
    return [*prefix, *argv]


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


def bounded_read(stream: IO[bytes]) -> tuple[str, int]:
    """One spooled stream as (head and tail, bytes written)."""
    size = stream.seek(0, 2)
    stream.seek(0)
    if size <= HEAD_BYTES + TAIL_BYTES:
        return stream.read().decode(errors="replace"), size
    head = stream.read(HEAD_BYTES).decode(errors="replace")
    stream.seek(size - TAIL_BYTES)
    cut = f"\n[verify: {size - HEAD_BYTES - TAIL_BYTES} bytes of output not read]\n"
    return head + cut + stream.read().decode(errors="replace"), size


def _kill(process: subprocess.Popen) -> None:
    try:
        if os.name == "posix":
            os.killpg(process.pid, signal.SIGKILL)
        else:
            process.kill()
    except (ProcessLookupError, PermissionError):  # macOS answers EPERM for a group of zombies
        pass


def _stop(process: subprocess.Popen) -> None:
    _kill(process)
    process.wait(timeout=5)


def capture(
    argv: Sequence[str],
    *,
    cwd: str | Path | None = None,
    timeout: float,
    env: Mapping[str, str] | None = None,
    keep: int = 65536,
    merge: bool = False,
    keep_head: bool = False,
    contain: bool = False,
    max_output: int | None = None,
    watch: Callable[[bytes], None] | None = None,
) -> Result:
    """The real exit code and bounded UTF-8 tails (or heads if keep_head). A command stopped at `timeout` seconds or
    past `max_output` bytes is stopped while it runs and says so in `stopped`, with what it had written.
    `watch` is handed every byte as it is read, the part not kept included; it needs `merge`, so one thread calls it."""
    if not math.isfinite(keep) or keep <= 0 or not math.isfinite(timeout) or timeout <= 0:
        raise ValueError("capture size and timeout must be finite and positive")
    if watch and not merge:
        raise ValueError("watch reads one merged stream")
    child_env = {k: v for k, v in (os.environ if env is None else env).items() if k not in GIT_ENV}
    # Every caller uses this runner for a check. A check that creates .pyc beside
    # source is a write, and enforcement must not manufacture its own refusal.
    child_env["PYTHONDONTWRITEBYTECODE"] = "1"
    command = _contained(argv, cwd, child_env) if contain else argv
    deadline = time.monotonic() + timeout
    streams: list[_Stream] = []
    over = threading.Event()
    with (
        stop_children_on_sigterm(),
        _signals_held() as release,
        subprocess.Popen(
            command,
            bufsize=0,  # a read returns what is there, and closing the pipe never waits for a reader
            cwd=cwd,
            env=child_env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT if merge else subprocess.PIPE,
            start_new_session=os.name == "posix",
        ) as process,
    ):

        def within() -> bool:
            if max_output is None or sum(stream.count for stream in tuple(streams)) <= max_output:
                return True
            over.set()
            if process.returncode is None:
                _kill(process)
            return False

        def wrote(chunk: bytes) -> bool:
            if watch:
                watch(chunk)
            return within()

        stopped = ""
        try:
            release()
            for pipe in (process.stdout, process.stderr):
                if pipe is not None:
                    streams.append(_Stream(pipe, keep, keep_head, wrote))
            process.wait(timeout=max(0.001, deadline - time.monotonic()))
            if contain:  # what it left behind in its group ends with it, as a namespace would end it
                _kill(process)
            for stream in streams:
                if not stream.ended.wait(max(0, deadline - time.monotonic())):
                    raise subprocess.TimeoutExpired(argv, timeout)
        except BaseException as error:
            _stop(process)
            for stream in streams:
                stream.ended.wait(1)
            if not isinstance(error, subprocess.TimeoutExpired):
                raise
            stopped = "time"
        # Counted again here: a stream can start writing before the one after it is in the list.
        if over.is_set() or not within():
            stopped = "output"
        text = [stream.text() for stream in streams]
        return Result(
            process.returncode,
            text[0],
            "" if merge else text[1],
            sum(stream.count for stream in streams),
            tuple(stream.sha256() for stream in streams),
            stopped,
        )


def run(
    argv: Sequence[str],
    *,
    cwd: str | Path | None = None,
    timeout: float,
    env: Mapping[str, str] | None = None,
    keep: int = 65536,
    merge: bool = False,
    keep_head: bool = False,
    watch: Callable[[bytes], None] | None = None,
) -> Result:
    """`capture`, for a caller with nothing to do with a stopped command: the timeout raises, and never means PASS."""
    done = capture(argv, cwd=cwd, timeout=timeout, env=env, keep=keep, merge=merge, keep_head=keep_head, watch=watch)
    if done.stopped:
        raise subprocess.TimeoutExpired(argv, timeout, done.stdout, done.stderr)
    return done
