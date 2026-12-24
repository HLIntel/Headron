#!/usr/bin/env python3
"""The tool a project installed for itself, found where its package manager put it.

A project's tsc or eslint lives in node_modules/.bin and its pytest or ruff in .venv/bin, and neither is on
PATH. Looking on PATH alone read them as "not installed here", or ran a global copy at some other version than
the one the project pinned. So a project-local copy wins, the way npx and uv run choose.

TRUST: a commit hook runs what this returns, so a clone must not be able to choose it. A directory counts only
inside a git repository, and only when git tracks nothing that is the same directory on disk, so what it holds
came from this machine's own install. The comparison is by file identity, not by name: on a case-folding disk
a tracked Node_Modules IS node_modules. gradlew and mvnw are always tracked, so they are not handled here.

IDENTITY: a cache that reuses a gate's PASS must know the program is the same one. program_identity names a
file by realpath, device, inode, size, mtime and ctime: a swapped symlink changes the realpath, and a rewrite
that keeps size and mtime still moves ctime. A script's interpreter is part of what runs, so the whole shebang
chain folds in (mix > elixir > sh: a rewritten elixir is a new mix), up to SHEBANG_DEPTH; a cycle or a deeper
chain has no identity. A version-manager shim (pyenv, asdf, mise, rustup, the macOS /usr/bin stubs) picks its program at run
time from state no path shows, so it has no identity: None, and a caller caches nothing under it.

proves: a project-local tool is found first, and a tracked directory is never trusted; a moved, swapped or
  rewritten program, any interpreter under it, or a changed lockfile, is a new identity; a shim has none
does_not_prove: that the local copy matches the lockfile, anything about Windows Scripts directories, or
  what a program loads or imports at run time (a console script's upgraded dependency changes neither the
  script nor its interpreter), or a script handed to an interpreter as an argument
closed_by: localtools_test.py, which plants a tracked directory, a tracked symlink and a case-variant name,
  swaps a symlink, rewrites a file in place and plants a shim
"""

from __future__ import annotations

import hashlib
import os
import shutil
import subprocess
import sys
from pathlib import Path

from atlascore import ls_files

LOCAL_DIRS = ("node_modules/.bin", ".venv/bin", "venv/bin", "vendor/bin")


def _untracked(base: Path, name: str) -> bool:
    """git tracks nothing that is base/name on disk. An answer git cannot give is not trust."""
    env = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
    try:
        listed = ls_files(base, env=env)
    except (SystemExit, OSError, subprocess.TimeoutExpired):
        return False
    tops = {path.split("/", 1)[0] for path in listed}
    here = base / name
    return not any((base / top).exists() and os.path.samefile(base / top, here) for top in tops)


def local_bin_dirs(start: Path) -> list[Path]:
    """Trusted tool directories from start up to its repository's top, nearest first; none outside a repository."""
    here = start.resolve()
    if not here.is_dir():
        here = here.parent
    chain = [here, *here.parents]
    tops = [index for index, place in enumerate(chain) if (place / ".git").exists()]
    if not tops:
        return []
    found = []
    for base in chain[: tops[0] + 1]:
        for local in LOCAL_DIRS:
            candidate = base / local
            if candidate.is_dir() and _untracked(base, local.split("/", 1)[0]):
                found.append(candidate)
    return found


def find_tool(name: str, start: Path | str | None = None, local: list[Path] | None = None) -> str | None:
    """Where name runs from for a file or directory at start: its project's copy, else PATH's, else None. A caller
    asking for several tools at one place passes its local_bin_dirs: finding them asks git once per call."""
    local = local_bin_dirs(Path(start) if start else Path.cwd()) if local is None else local
    return shutil.which(name, path=os.pathsep.join([*map(str, local), os.environ.get("PATH", os.defpath)]))


DEPENDENCY_LOCK_FILES = (
    "scripts/requirements.lock.txt",
    "uv.lock",
    "pyproject.toml",
    "poetry.lock",
    "Pipfile.lock",
    "package-lock.json",
    "pnpm-lock.yaml",
    "yarn.lock",
    "bun.lock",
    "Cargo.lock",
    "go.sum",
)


def dependency_digest(root: Path) -> str:
    """Digest of the lock files and toolchain config under root: a gate that passes on one dependency set may fail on another."""
    digest = hashlib.sha256()
    for lock_name in DEPENDENCY_LOCK_FILES:
        lock_path = root / lock_name
        if lock_path.is_file():
            digest.update(lock_name.encode() + b"\0" + lock_path.read_bytes() + b"\0")
    return digest.hexdigest()


def _is_shim(real: str, stat: os.stat_result) -> bool:
    """A launcher that chooses its program at run time, read from its path alone: no subprocess, no install prompt."""
    place = Path(real)
    if place.parent.name == "shims" or place.name == "rustup":
        return True
    # macOS /usr/bin developer stubs are one hard-linked binary (xcode-select picks the tool); a real /usr/bin tool has nlink 1.
    return sys.platform == "darwin" and place.parent == Path("/usr/bin") and stat.st_nlink > 1


def _interpreter(real: str) -> str | None:
    """The program a script's shebang runs, `env` resolved on PATH; None for a binary or an unreadable file."""
    try:
        with open(real, "rb") as handle:
            head = handle.read(256)
    except OSError:
        return None
    if not head.startswith(b"#!"):
        return None
    words = head[2:].split(b"\n", 1)[0].decode("utf-8", "replace").split()
    if words and Path(words[0]).name == "env":
        words = [word for word in words[1:] if not word.startswith("-") and "=" not in word]
        return shutil.which(words[0]) if words else None
    return words[0] if words else None


def _file_identity(path: str) -> tuple[str, str] | None:
    """(realpath, identity) of one file, or None for a shim or a file that cannot be read."""
    try:
        real = os.path.realpath(path)
        stat = os.stat(real)
    except OSError:
        return None
    if _is_shim(real, stat):
        return None
    return real, f"{real}:{stat.st_dev}:{stat.st_ino}:{stat.st_size}:{stat.st_mtime_ns}:{stat.st_ctime_ns}"


SHEBANG_DEPTH = 4  # interpreters a script may stand on; the deepest seen on a dev PATH is 2 (mix > elixir > sh)


def program_identity(path: str) -> str | None:
    """What runs when path runs: the file and every interpreter its shebang chain stands on, joined by "|".
    None = no identity, cache nothing: a shim or unreadable link anywhere, or a chain past SHEBANG_DEPTH (a cycle
    never ends, so it is one)."""
    parts: list[str] = []
    current: str | None = path
    while current is not None and len(parts) <= SHEBANG_DEPTH:
        own = _file_identity(current)
        if own is None:
            return None
        parts.append(own[1])
        current = _interpreter(own[0])
    return "|".join(parts) if current is None else None
