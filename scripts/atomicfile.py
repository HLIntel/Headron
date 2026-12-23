#!/usr/bin/env python3
"""Replace one file whole: a reader sees the old bytes or the new ones, never a torn file.

WHY. Six writers rolled this by hand and only one had the whole shape. `githubjob._write_atomic` wrote to a FIXED
scratch name, so two workers on one job could rename each other's half-written bytes into place, and five skipped
the fsync, so a rename could land ahead of its data after a crash. Forbidden_calls/hand_rolled_atomic_write holds
the line now: this module owns `os.replace`.

THE SHAPE. A private temporary beside the destination (same filesystem, or the rename is a copy), written, flushed
and fsynced, renamed over the destination, then the directory fsynced. The temporary never outlives the call unless
the process is killed, and the `.tmp` suffix leaves that orphan to the sweeps that already look for it. New files
are 0600: nothing here is read by another user. A replaced file keeps its mode: the temporary is born 0600, so
without the copy every rewrite silently made a 0644 file private and stripped an executable's x bit.

WHAT IT DOES NOT PROVE. That concurrent writers are serialised: last rename wins, and an update can still be lost.
Or that the bytes reached the platter: on macOS fsync stops at the drive cache, and F_FULLFSYNC is not used.
"""

from __future__ import annotations

import contextlib
import errno
import os
import stat
import sys
import tempfile
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import resilience

fcntl: Any
msvcrt: Any = None
try:
    import fcntl
except ImportError:  # pragma: no cover - Windows
    fcntl = None
    import msvcrt


def _sync_directory(directory: Path) -> None:
    """Make the rename itself durable. Best effort: some filesystems refuse to fsync a directory."""
    with contextlib.suppress(OSError):
        descriptor = os.open(directory, os.O_RDONLY)
        try:
            os.fsync(descriptor)
        finally:
            os.close(descriptor)


def write_bytes(path: Path | str, data: bytes) -> None:
    """Replace `path` with exactly `data`. Its directory must exist; a failure leaves the old file untouched."""
    target = Path(path)
    descriptor, name = tempfile.mkstemp(dir=target.parent, prefix=".atomic-", suffix=".tmp")
    scratch = Path(name)
    try:
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        with contextlib.suppress(FileNotFoundError):
            os.chmod(scratch, stat.S_IMODE(os.stat(target).st_mode))
        os.replace(scratch, target)
        _sync_directory(target.parent)
    finally:
        scratch.unlink(missing_ok=True)


def write_text(path: Path | str, text: str) -> None:
    """`write_bytes` for UTF-8 text."""
    write_bytes(path, text.encode("utf-8"))


def move(source: Path | str, target: Path | str) -> None:
    """Rename `source` onto `target`, durably. A missing source raises FileNotFoundError: a lost claim race says so."""
    src_dir, dst_dir = Path(source).parent, Path(target).parent
    os.replace(source, target)
    _sync_directory(dst_dir)
    if src_dir != dst_dir:
        _sync_directory(src_dir)


UNKEPT: set[Path] = set()


@contextlib.contextmanager
def optional(store: Path) -> Iterator[None]:
    """Skip a record whose folder this process may not write, and say so once per folder.

    SIGHTED: `headron verify` over a repository mounted read-only had its verdict and died in a traceback storing
    it. For records about a run only: a file the caller asked for must still fail."""
    try:
        yield
    except OSError as error:
        if error.errno not in (errno.EACCES, errno.EPERM, errno.EROFS):
            raise
        if store.parent not in UNKEPT:
            UNKEPT.add(store.parent)
            print(f"not recorded: {store.parent} cannot be written here; the next run measures again", file=sys.stderr)


@contextlib.contextmanager
def locked(lock_path: Path | str, timeout: float = 10.0) -> Iterator[None]:
    """Serialize one read-modify-write cycle on a sidecar lock file (flock or Windows byte lock)."""
    lock = Path(lock_path)
    lock.parent.mkdir(parents=True, exist_ok=True)
    with lock.open("a+b") as handle:

        def acquire() -> bool:
            try:
                if fcntl is None:
                    handle.seek(0)
                    msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
                else:
                    fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
                return True
            except (BlockingIOError, PermissionError):
                return False

        if not resilience.wait_until(acquire, timeout=timeout, interval=0.01):
            raise TimeoutError(f"write lock is held elsewhere: {lock}")
        try:
            yield
        finally:
            if fcntl is None:
                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(handle, fcntl.LOCK_UN)
