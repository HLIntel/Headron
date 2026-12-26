#!/usr/bin/env python3
"""The one content-addressed caching contract: how an input is identified, and when a kept answer may stand in for work.

WHY. Verification, test selection, retrieval and compilation each hashed files and decided staleness their own way,
so one run read one file many times and a hardening fix reached one of them. The rules live here once:

  1. A KEY IS EVERY INPUT. `identity` frames each part by length under a named domain, so no two input lists share a
     key by concatenation and no two caches share one by accident. The code that derives is an input (`code_identity`).
  2. CONTENT, NEVER A CLOCK. A file is identified by its bytes, kind and mode, read when asked. Age only evicts.
  3. ANYTHING DOUBTFUL IS A MISS. An absent, torn, edited or misplaced entry is derived again, never repaired or served.
  4. A VERDICT IS NOT A DERIVATION. A store keeps what a pure function made of its inputs. It refuses to hold a gate's
     verdict: those stay in verify's evidence and crosscache, which also bind the tool, the environment and the tree.

proves: a kept value is returned only for the exact inputs it was made from, and only if its bytes are the bytes stored
does_not_prove: that a caller named every input it reads; each caller's own test plants a change per input
closed_by: contentcache_test.py
"""

from __future__ import annotations

import contextlib
import functools
import hashlib
import json
import marshal
import os
import stat
import sys
import time
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import Any, NamedTuple, TypeVar

import atomicfile

CHUNK_BYTES = 65536
SEAL_CHARS = 64
VERDICT_KEYS = frozenset({"verdict", "exit_code", "receipt_id"})
STORE = ".agent/index"
RELEASE_MARKER = ".headron-release.sha256"  # atlas_cli.MARKER; fetch_test fails if the two part
LOADED_NS = time.time_ns()
FRESH = "HEADRON_FRESH"  # set, no kept derivation is read: the run derives everything from the tree
T = TypeVar("T")


def store_dir(root: Path) -> Path:
    """Where derived files live: in a checkout, or beside a downloaded release, whose own files are checksummed.

    Written inside the release, one read as a file added after download and refused every later command (3.69.0)."""
    return root.with_name(f"{root.name}.index") if (root / RELEASE_MARKER).is_file() else root / STORE


def identity(domain: str, *parts: bytes | str) -> str:
    """One key over every part, each framed by its length, under a domain no other cache uses."""
    digest = hashlib.sha256()
    for part in (domain, *parts):
        raw = part.encode("utf-8", "surrogateescape") if isinstance(part, str) else part
        digest.update(len(raw).to_bytes(8, "big"))
        digest.update(raw)
    return digest.hexdigest()


def code_identity(*made_by: Callable[..., Any]) -> str:
    """The files that define these functions, plus the interpreter: an answer is only as current as what derived it.

    Asked of the function, not of a file name, so a function that moves to another module takes its identity along.
    Ask while the module loads: later, the file may have been edited under a process still running the old code."""
    files = sorted({str(sys.modules[made.__module__].__file__) for made in made_by})
    return identity("code", ".".join(map(str, sys.version_info[:3])), *(Path(name).read_bytes() for name in files))


@functools.cache
def code_beside(directory: Path) -> str | None:
    """Every Python file in one directory, for a derivation that reaches too many modules to name.

    None when one was written after this process loaded: the code on disk is then not surely the code that is running,
    so what it derives must not be kept under the new code's name."""
    parts = [".".join(map(str, sys.version_info[:3]))]
    for path in sorted(directory.glob("*.py")):
        seen = path.stat()
        if max(seen.st_mtime_ns, seen.st_ctime_ns) >= LOADED_NS:
            return None
        parts += [path.name, _streamed(path, seen.st_size)]
    return identity("code-beside", *parts)


class FileState(NamedTuple):
    """What one path is: its kind, its mode, where a link points, and the sha256 of its bytes (None: it has none)."""

    kind: str
    mode: int
    target: bytes
    content: str | None


def _streamed(path: Path, expected: int) -> str:
    """The sha256 of a file's bytes, refused when it changes size under the read."""
    digest, seen = hashlib.sha256(), 0
    with path.open("rb") as handle:
        while chunk := handle.read(CHUNK_BYTES):
            seen += len(chunk)
            if seen > expected:
                raise OSError(f"verification input grew while reading: {path}")
            digest.update(chunk)
    if seen != expected:
        raise OSError(f"verification input shrank while reading: {path}")
    return digest.hexdigest()


def file_state(path: Path) -> FileState:
    """One path, read now. A directory, a device or a link to either is refused: it has no bytes to answer for."""
    try:
        info = path.lstat()
    except (FileNotFoundError, NotADirectoryError):
        return FileState("missing", 0, b"", None)
    mode = stat.S_IMODE(info.st_mode)
    if stat.S_ISREG(info.st_mode):
        return FileState("file", mode, b"", _streamed(path, info.st_size))
    if not stat.S_ISLNK(info.st_mode):
        raise ValueError(f"unsupported verification input: {path}")
    target = os.fsencode(os.readlink(path))
    if path.is_file():
        seen = path.stat()
        return FileState("symlink", stat.S_IMODE(seen.st_mode), target, _streamed(path, seen.st_size))
    if path.exists():
        raise ValueError(f"unsupported verification symlink target: {path}")
    return FileState("symlink", mode, target, None)


class Snapshot:
    """One look at a tree: each file is read at most once, and every question asked of this object gets that answer.

    Make a new one for each moment a decision is about. Holding one across a command that may write is the stale read
    this class exists to prevent, so nothing here is kept between two snapshots."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self._seen: dict[str, FileState] = {}

    def state(self, name: str) -> FileState:
        if name not in self._seen:
            self._seen[name] = file_state(self.root / name)
        return self._seen[name]

    def content(self, name: str) -> str | None:
        """The sha256 of the bytes a reader of this path gets, or None when no file is there to read."""
        try:
            return self.state(name).content
        except ValueError:
            return None

    def digest(self, names: Iterable[str]) -> str:
        """One identity for a set of paths: name, kind, mode, link target and content of each."""
        parts: list[bytes | str] = []
        for name in sorted(set(names), key=os.fsencode):
            seen = self.state(name)
            parts += [name, seen.kind, str(seen.mode), seen.target, seen.content or ""]
        return identity("headron-verification-inputs-v3", *parts)


def by_value(derive: Callable[[Any], T]) -> Callable[[Any], T]:
    """`derive`, run again only when its argument's VALUE changes: a rule edited in place is a new key.

    One answer is held. The value is compared with its types (1 is not True), and one marshal cannot write is not held."""
    held: list[tuple[bytes, T]] = []

    @functools.wraps(derive)
    def ask(value: Any) -> T:
        try:
            key = marshal.dumps(value, 2)  # version 2 writes no back-references, so equal values give equal bytes
        except ValueError:
            return derive(value)
        if not held or held[0][0] != key:
            held[:] = [(key, derive(value))]
        return held[0][1]

    return ask


class Store:
    """Derived bytes on disk, one file per key. Losing the whole directory costs time and nothing else."""

    def __init__(self, directory: Path, kind: str) -> None:
        self.directory, self.kind = directory, kind

    def path(self, key: str) -> Path:
        return self.directory / f"{self.kind}-{key}"

    def _seal(self, key: str, body: bytes) -> bytes:
        return identity("seal", self.kind, key, body).encode()

    def get(self, key: str) -> bytes | None:
        """The bytes kept under this key, or None. The seal covers the key too, so an entry renamed onto another misses."""
        try:
            raw = self.path(key).read_bytes()
        except OSError:
            return None
        body = raw[SEAL_CHARS:]
        return body if raw[:SEAL_CHARS] == self._seal(key, body) else None

    def put(self, key: str, body: bytes) -> None:
        """Keep `body`. A directory this process may not write costs the next caller a derivation, never this one's answer."""
        with atomicfile.optional(self.path(key)):
            self.directory.mkdir(parents=True, exist_ok=True)
            atomicfile.write_bytes(self.path(key), self._seal(key, body) + body)

    def record(self, key: str, derive: Callable[[], dict]) -> dict:
        """The JSON record kept under `key`, else derived and kept. What `derive` raises is raised and never kept."""
        if (kept := self.get(key)) is not None:
            return json.loads(kept)
        made = derive()
        if held := VERDICT_KEYS & made.keys():
            raise ValueError(f"a derivation store holds no verdict, and this record carries {sorted(held)}")
        body = json.dumps(made, separators=(",", ":")).encode()
        self.put(key, body)
        return json.loads(body)  # the shape a later hit returns, so a first answer and a kept one cannot differ

    def keep(self, keys: Iterable[str] = (), at_most: int | None = None) -> int:
        """Drop entries of this kind: all but `keys`, or with `at_most` the oldest past that many. Returns how many went."""
        wanted = {self.path(key).name for key in keys}
        found = [p for p in self.directory.glob(f"{self.kind}-*") if p.name not in wanted]
        if at_most is not None:
            aged: list[tuple[int, str, Path]] = []
            for path in found:
                with contextlib.suppress(FileNotFoundError):
                    aged.append((path.stat().st_mtime_ns, path.name, path))
            found = [path for _, _, path in sorted(aged)[: max(0, len(aged) - at_most)]]
        for path in found:
            with contextlib.suppress(OSError):
                path.unlink(missing_ok=True)
        return len(found)


class ByText:
    """What `derive` makes of one text, kept across processes in one file per version of the deriving code.

    For a question asked of every file in a tree: a file per answer would cost more to open than most answers cost to
    make. The text is the whole key, so `derive` may read nothing else; `code` is `code_identity` of all it runs."""

    def __init__(self, directory: Path, kind: str, derive: Callable[[str], dict], code: str) -> None:
        self.store, self.derive, self.code = Store(directory, kind), derive, code
        self.before: dict[str, dict] | None = None  # read on the first question: most commands ask none
        self.asked: dict[str, dict] = {}
        self.made = 0

    def of(self, text: str) -> dict:
        key = hashlib.sha256(text.encode("utf-8", "surrogatepass")).hexdigest()
        if (known := self.asked.get(key)) is not None:
            return known
        if (before := self.before) is None:
            kept = None if os.environ.get(FRESH) else self.store.get(self.code)
            before = self.before = json.loads(kept) if kept is not None else {}
        if (found := before.get(key)) is None:
            self.made += 1
            found = json.loads(json.dumps(self.derive(text)))  # the shape a later process reads
        self.asked[key] = found
        return found

    def save(self) -> None:
        """Keep what this process asked for, and drop the rest: a text nobody asked about is one no file holds now."""
        if self.made:
            self.store.put(self.code, json.dumps(self.asked, separators=(",", ":")).encode())
            self.store.keep([self.code])
            self.made = 0
