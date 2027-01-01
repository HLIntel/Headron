#!/usr/bin/env python3
"""A CI run's failures as they happen: the runner appends them, `headron ci --watch` answers at the first one.

The log is JSON lines at `<git common dir>/headron/ci-<HEAD, 12 hex>.jsonl`, so the throwaway worktree a landing
runs in and the branch that started it name the same file. Any runner may write it. Every event names its `run`,
`<HEAD, 12 hex>-<anything unique>`, so runs that overlap on one commit stay apart:
  start    pid, whole, jobs    a run began, still waiting for the machine; whole: the full contract, on the commit
  running                      it has the machine
  unit     unit, state         a unit began (state: running) or answered (state: its status)
  failed   unit, step, status, why, next    one failure, written when it is known
  end      rc                  the run answered; every failure is above this line
Runs append, so an earlier failure stays on record beside a later pass.

Watch exits 1 at the first failure while the run goes on, 0 only when a WHOLE run ended with rc 0 and no failure,
and 2 when nothing can be said: no whole run began, it is still queued, or its process went without an `end`.
A clean partial run, or one of a tree with edits, says nothing about the commit, so the watch goes on.

proves: a failure recorded by a live run is answered before that run ends; a killed, partial or edited run is no pass
does_not_prove: that a runner records every failure
closed_by: cilocal_test.py, which plants an early failure in a slow run, a killed run, a partial one and an overlap
"""

from __future__ import annotations

import argparse
import contextlib
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import liveview
from atlascore import text_of
from resilience import wait_until

WHY = 900  # characters of a failure kept: its last lines, where a tool says what is wrong
KEPT_S = 7 * 86400  # a week of runs: long enough to see a flake, short enough that nobody cleans it by hand
POLL_S = 0.5
RUN_S = 4 * 3600  # no run lasts this long (a landing's replay stops at 7200 s), so a watcher never waits for good
Event = dict[str, object]


def _git(tree: Path, *args: str) -> str:
    """git's answer, or nothing where it has none."""
    try:
        asked = subprocess.run(
            ["git", "-C", str(tree), "rev-parse", *args], capture_output=True, text=True, timeout=60, check=False
        )
    except (OSError, subprocess.TimeoutExpired):
        return ""
    return "" if asked.returncode else asked.stdout.strip()


def log_path(tree: Path, commit: str = "") -> Path | None:
    """The log of `commit` (default: HEAD) in the repository holding `tree`; None where git cannot name both."""
    common, commit = _git(tree, "--git-common-dir"), commit or _git(tree, "--verify", "HEAD^{commit}")
    return (tree / common).resolve() / "headron" / f"ci-{commit[:12]}.jsonl" if common and commit else None


def read(path: Path) -> list[Event]:
    """Every whole event; a line still being written is left for the next read."""
    try:
        lines = text_of(path, errors="replace").splitlines()
    except OSError:
        return []
    events: list[Event] = []
    for line in lines:
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if isinstance(event, dict):
            events.append(event)
    return events


def _named(events: list[Event], name: str) -> list[Event]:
    return [event for event in events if event.get("event") == name]


def _runs(events: list[Event]) -> list[list[Event]]:
    """Each run's own events, `start` first, in the order the runs began."""
    return [
        [start, *(e for e in events if e.get("run") == start.get("run") and e is not start)]
        for start in _named(events, "start")
    ]


def _append(path: Path, event: str, run: str, **fields: object) -> None:
    """One write per event, so two units' lines never interleave. A full disk costs the alert, never the run."""
    line = json.dumps({"event": event, "run": run, "at": round(time.time(), 1), **fields}) + "\n"
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as log:
            log.write(line)
    except OSError as exc:
        print(f"ci: no alert recorded: {exc}", file=sys.stderr)


def begin(tree: Path, *, whole: bool, jobs: str) -> str:
    """Open a run on this commit's log and return its name; drop the logs nobody will read. Empty outside git."""
    path = log_path(tree)
    if path is None:
        return ""
    for old in path.parent.glob("ci-*.jsonl"):
        try:
            if time.time() - old.stat().st_mtime > KEPT_S:
                old.unlink()
        except OSError:
            continue
    run = f"{path.stem.removeprefix('ci-')}-{os.getpid()}-{time.time_ns()}"
    _append(path, "start", run, pid=os.getpid(), whole=whole, jobs=jobs)
    return run


def _live(tree: Path, run: str) -> tuple[Path, list[Event]] | None:
    """The log holding `run` and its events, while it has not ended. By the run's own name, never by HEAD, which
    moves; a planted repository inherits the name and holds no such run, so nothing is written there."""
    path = log_path(tree, run.partition("-")[0]) if run else None
    mine = next((r for r in _runs(read(path)) if r[0].get("run") == run), None) if path else None
    return (path, mine) if path and mine and not _named(mine, "end") else None


def running(tree: Path, run: str) -> None:
    if held := _live(tree, run):
        _append(held[0], "running", run)


def end(tree: Path, run: str, rc: int) -> None:
    if held := _live(tree, run):
        _append(held[0], "end", run, rc=rc)


def unit(tree: Path, run: str, name: str, state: str) -> None:
    """A unit of a live run began (`running`) or answered (its status): what `--board` draws."""
    if held := _live(tree, run):
        _append(held[0], "unit", run, unit=name, state=state)


def board(run: list[Event], now: float) -> list[str]:
    """One run as lines: a head with its count and age, then each unit with its state and seconds."""
    rows: dict[str, list[object]] = {}
    for event in _named(run, "unit"):
        row = rows.setdefault(str(event.get("unit")), [event.get("state"), event.get("at"), None])
        row[0], row[2] = event.get("state"), None if event.get("state") == "running" else event.get("at")
    ok = sum(state == "ok" for state, _, _ in rows.values())
    head = f"{_label(run)}: {ok}/{len(rows)} ok, {now - float(str(run[0].get('at'))):.0f}s"
    return [head] + [
        f"  {state!s:<8} {name:<32} {float(str(end or now)) - float(str(began)):>5.0f}s"
        for name, (state, began, end) in rows.items()
    ]


def failed(tree: Path, run: str, unit: str, step: str, status: str, why: str, again: str) -> None:
    """Record one failure of a live run: a suite run by hand has nobody watching, and leaves no log."""
    if held := _live(tree, run):
        _append(held[0], "failed", run, unit=unit, step=step, status=status, why=why[-WHY:], next=again)


def recorded(tree: Path, run: str, unit: str) -> bool:
    """Whether the live run already holds a failure of `unit`: a child that died before saying so has none."""
    held = _live(tree, run)
    return bool(held) and any(event.get("unit") == unit for event in _named(held[1], "failed"))


def _alive(pid: object) -> bool:
    if not isinstance(pid, int) or pid <= 0:
        return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def _say(event: Event) -> None:
    print(f"FAIL {event.get('unit')} / {event.get('step')} [{event.get('status')}]: {event.get('why')}")
    print(f"  next: {event.get('next')}", flush=True)


def watch(argv: list[str], tree: Path) -> int:
    """Answer at the first failure of the newest run on this commit; the run itself is never touched."""
    parser = argparse.ArgumentParser(
        prog="headron ci --watch",
        description="exit 1 at a run's first failure while it goes on, 0 when it ends clean, 2 when nothing can be said",
    )
    parser.add_argument(
        "rev", nargs="?", default="HEAD", help="the commit under CI; default: HEAD, followed as it moves"
    )
    parser.add_argument("--all", action="store_true", help="print every failure, and answer when the run ends")
    parser.add_argument("--wait", type=float, default=3600, help="seconds to wait for a run to begin and be admitted")
    parser.add_argument("--board", action="store_true", help="on a terminal, every unit of the run live as it goes")
    args = parser.parse_args(argv)
    watcher = _Watch(tree, args)
    screen = liveview.Screen() if args.board else None

    def looked() -> bool:
        done = watcher.answered()
        if screen and watcher.latest:
            screen.draw(board(watcher.latest, time.time()), now=done)
        return done

    with contextlib.redirect_stdout(liveview.Said(screen) if screen and screen.live else sys.stdout):
        try:
            if not wait_until(looked, timeout=args.wait + RUN_S, interval=POLL_S):
                print(f"watch: no answer in {args.wait + RUN_S:g}s; NOT RUN")
                return 2
        finally:
            if screen:
                screen.close()
    return watcher.answer


class _Watch:
    """What one watcher has seen: `answered` looks once, prints what is new, and sets `answer` when it knows."""

    def __init__(self, tree: Path, args: argparse.Namespace) -> None:
        self.tree, self.args, self.answer = tree, args, 2
        self.began, self.since = time.monotonic(), time.time()
        self.said: set[str] = set()
        self.failures = 0
        self.latest: list[Event] = []  # the newest run on the commit, which `--board` draws

    def answered(self) -> bool:
        rc = self._look()
        if rc is not None:
            self.answer = rc
        return rc is not None

    def _once(self, key: str, line: str) -> None:
        if key not in self.said:
            self.said.add(key)
            print(line, flush=True)

    def _show(self, run: list[Event]) -> bool:
        """Print this run's new failures; True when the watch answers at the first."""
        for n, event in enumerate(_named(run, "failed")):
            if (key := f"{event.get('run')} {n}") in self.said:
                continue
            self.said.add(key)
            self.failures += 1
            _say(event)
            if not self.args.all:
                goes = "the run has ended" if _named(run, "end") else "the run goes on"
                print(f"watch: first failure; {goes}, and `headron ci --watch --all` prints every one")
                return True
        return False

    def _heard(self, run: list[Event], dead: set[object]) -> bool:
        """Say what is new in one run; True when its failure answers the watch. A partial run that was over, or
        whose process was gone, before the watch asked is named and says nothing more."""
        name, whole, ended = run[0].get("run"), run[0].get("whole") is True, _named(run, "end")
        age = self.since - float(str(ended[0].get("at"))) if ended else 0.0
        if age > 0:
            self._once(f"old {name}", f"watch: {_label(run)} had already ended {age:.0f}s before this watch")
        if not whole and (age > 0 or name in dead):
            return False
        if self._show(run):
            return True
        if ended and not whole:
            self._once(f"part {name}", f"watch: {_label(run)} ended; it says nothing about the commit")
        return False

    def _look(self) -> int | None:
        commit = _git(self.tree, "--verify", f"{self.args.rev}^{{commit}}")
        path = log_path(self.tree, commit) if commit else None
        if path is None:
            print(f"watch: git cannot name {self.args.rev!r} here; NOT RUN", file=sys.stderr)
            return 2
        # ASKED BEFORE THE READ: a run that ends between the two is read whole, never taken for a dead one.
        dead = {run[0].get("run") for run in _runs(read(path)) if not _alive(run[0].get("pid"))}
        runs = _runs(read(path))
        self.latest = runs[-1] if runs else []
        wholes = [run for run in runs if run[0].get("whole") is True]
        if any(self._heard(run, dead) for run in runs if run in wholes[-1:] or run not in wholes):
            return 1
        if wholes and (ended := _named(wholes[-1], "end")):
            return self._close(path.stem, ended[0].get("rc"), wholes)
        if wholes and wholes[-1][0].get("run") in dead:
            print(f"watch: {path.stem} stopped without an answer (pid {wholes[-1][0].get('pid')} is gone); NOT RUN")
            return 2
        if not (wholes and _named(wholes[-1], "running")) and time.monotonic() - self.began > self.args.wait:
            state = "is still queued" if wholes else "has not begun"
            print(f"watch: a whole run of {path.stem} {state} after {self.args.wait:g}s; NOT RUN")
            return 2
        return None

    def _close(self, name: str, rc: object, wholes: list[list[Event]]) -> int:
        """The answer at a run's end; an earlier failure of the same commit is said beside a pass, never erased."""
        if self.failures or rc != 0:
            print(f"watch: {name} ended with rc {rc}, {self.failures} failure(s) recorded")
            return 1 if self.failures or rc == 1 else 2
        if earlier := [event for run in wholes[:-1] for event in _named(run, "failed")]:
            print(
                f"watch: passed now, but an earlier run of this commit failed {len(earlier)} time(s): not fixed by it"
            )
            _say(earlier[-1])
        print(f"watch: {name} ended clean")
        return 0


def _label(run: list[Event]) -> str:
    kind = "a whole run" if run[0].get("whole") is True else "a partial run, or one of a tree with edits"
    return f"{kind} ({run[0].get('jobs')})"
