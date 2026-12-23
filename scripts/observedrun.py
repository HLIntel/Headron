"""`headron run -- <command>`: run any command or agent in this terminal and record what it changed.

It OBSERVES. Nothing here restricts the command, and a change made by anyone else while it ran is counted too;
only `headron verify` proves the result. The command keeps the terminal, the caller's environment and its own
exit code. The record holds the program's name, never its arguments: those can carry a key."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import signal
import subprocess
import sys
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import TextIO

from atlascore import diff_names, git_run, ls_files, text_of
from atomicfile import locked, write_text
from slot import missing_command
from verifyinputs import caller_tree

RECORDS = "headron-runs.jsonl"  # in this worktree's own git directory, so it is never committed
KEEP = 50
NAMED = 200  # paths one record holds; `changed` is always the full count


def _git(tree: Path, *args: str) -> str:
    done = git_run(tree, *args, errors="replace")
    if done.returncode:
        raise ValueError(done.stderr.strip()[:300])
    return done.stdout.strip()


def _base(tree: Path) -> str:
    """The commit checked out, or the empty tree before a repository's first commit."""
    head = git_run(tree, "rev-parse", "--verify", "-q", "HEAD").stdout.strip()
    return head or _git(tree, "hash-object", "-t", "tree", os.devnull)


def _names(tree: Path, *revs: str) -> list[str]:
    return diff_names(tree, "--no-relative", "--no-renames", *revs)


def _content(path: Path) -> str:
    """What `path` holds and whether it runs; a missing file and an unreadable one are answers of their own."""
    try:
        if path.is_symlink():
            return f"link {os.readlink(path)}"
        if path.is_dir():
            return "directory"
        with path.open("rb") as handle:
            return f"{path.stat().st_mode & 0o111} {hashlib.file_digest(handle, 'sha256').hexdigest()}"
    except FileNotFoundError:
        return "absent"
    except OSError as error:
        return f"unreadable {error.errno}"


def snapshot(tree: Path) -> tuple[str, dict[str, str]]:
    """The commit, and the content of every path that differs from it."""
    base = _base(tree)
    paths = [*_names(tree, base), *ls_files(tree, flags=("--others", "--exclude-standard"))]
    return base, {path: _content(tree / path) for path in paths}


def changed_since(tree: Path, before: tuple[str, dict[str, str]]) -> tuple[str, list[str]]:
    """The commit now, and every path whose content is not what `before` saw: edited, committed or put back."""
    base, now = snapshot(tree)
    moved = _names(tree, before[0], base) if base != before[0] else []
    paths = {*before[1], *now, *moved}
    return base, sorted(p for p in paths if p not in before[1] or before[1][p] != _content(tree / p))


def _execute(command: list[str]) -> int:
    """The command's own exit code, as a shell reports it. Ctrl-C is the command's to answer: it shares this
    terminal and an agent uses it to cancel a turn, so this process only waits. A stop sent here is passed on,
    and so is the Ctrl-C signal when it can only have come here: process 1 of a container with no terminal."""
    cli = sys.modules.get("atlas_cli")  # the variables the person set, not the ones atlas_cli set for itself
    env = dict(getattr(cli, "CALLER_ENV", None) or os.environ)
    old = {}
    try:
        old[signal.SIGINT] = signal.signal(signal.SIGINT, lambda *_: None)
        child = subprocess.Popen([shutil.which(command[0]) or command[0], *command[1:]], env=env)  # noqa: S603
        alone = os.getpid() == 1 and not os.isatty(0)
        for name in ("SIGTERM", "SIGHUP", *(["SIGINT"] if alone else [])):
            if number := getattr(signal, name, None):
                before = signal.signal(number, lambda got, _: child.send_signal(got))
                old.setdefault(number, before)
        code = child.wait()
    finally:
        for number, handler in old.items():
            signal.signal(number, handler)
    return 128 - code if code < 0 else code


def _store(tree: Path) -> Path:
    return tree / _git(tree, "rev-parse", "--git-path", RECORDS)


def _keep(tree: Path, row: dict) -> None:
    store = _store(tree)
    with locked(store.with_name(f"{RECORDS}.lock")):
        lines = text_of(store).splitlines() if store.is_file() else []
        write_text(store, "\n".join([*lines[1 - KEEP :], json.dumps(row)]) + "\n")


def _last(tree: Path) -> dict | None:
    store = _store(tree)
    if not store.is_file():
        return None
    try:
        return json.loads(text_of(store).splitlines()[-1])
    except (IndexError, ValueError) as error:
        raise ValueError(f"REFUSED: {store} is damaged ({error}); delete it, the next run starts a new one") from error


def _said(row: dict | None) -> str:
    if row is None:
        return "run: nothing recorded in this worktree; `headron run -- <command>` records one"
    ended = f"run: {row['program']} exited {row['exit']} after {row['seconds']}s"
    if row["changed"] is None:
        return f"{ended}; what it changed is unknown"
    if not row["changed"]:
        return f"{ended}; no file changed"
    names = ", ".join(row["paths"][:5]) + (f" and {row['changed'] - 5} more" if row["changed"] > 5 else "")
    return f"{ended}; {row['changed']} changed while it ran: {names}\n  observed, not proven: `headron verify`"


def cli(words: list[str], as_json: bool) -> int:
    command = words[1:] if words[:1] == ["--"] else words
    tree = caller_tree()

    def show(row: dict | None, stream: TextIO) -> None:
        print(json.dumps({"schema": 1, "command": "run", "run": row}) if as_json else _said(row), file=stream)

    if not command:
        show(_last(tree), sys.stdout)
        return 0
    if missing := missing_command(command[0]):
        print(f"run: NOT RUN — {missing}", file=sys.stderr)
        return 127
    before = snapshot(tree)
    row = {
        "program": Path(command[0]).name,
        "branch": _git(tree, "branch", "--show-current"),
        "started": datetime.now(UTC).isoformat(timespec="seconds"),
    }
    sys.stdout.flush()
    clock = time.monotonic()
    try:
        code = _execute(command)
    except OSError as error:
        print(f"run: NOT RUN — {error}", file=sys.stderr)
        return 126
    row |= {"seconds": round(time.monotonic() - clock, 1), "exit": code, "head_before": before[0]}
    # from here the command has ended: nothing below may replace its exit code
    try:
        after, paths = changed_since(tree, before)
        row |= {"head_after": after, "changed": len(paths), "paths": paths[:NAMED]}
    except (OSError, ValueError, SystemExit, subprocess.TimeoutExpired) as error:
        row |= {"head_after": None, "changed": None, "paths": []}
        print(f"run: cannot read what changed: {error}", file=sys.stderr)
    try:
        _keep(tree, row)
    except (OSError, ValueError, subprocess.TimeoutExpired) as error:
        print(f"run: not recorded: {error}", file=sys.stderr)
    show(row, sys.stderr)
    return code
