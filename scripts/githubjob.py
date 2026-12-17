#!/usr/bin/env python3
"""The GitHub App's jobs: their wire and check-run shapes, and the durable queue that holds them on disk."""

from __future__ import annotations

import contextlib
import hashlib
import json
import os
import secrets
import sys
import time
from collections.abc import Mapping
from pathlib import Path
from typing import NotRequired, TypedDict, cast

import atomicfile
from atlascore import text_of

VERIFY_SECONDS = 1800
# A job whose worker died goes back to pending after the lease; a real run is bounded by VERIFY_SECONDS.
LEASE_SECONDS, MAX_ATTEMPTS = 2 * VERIFY_SECONDS, 3
DONE_KEEP_SECONDS = 30 * 86400  # a done head older than this is forgotten (Queue.forget); a redelivery re-verifies
STATES = ("pending", "running", "done")
JOB_TEXT = ("id", "repo", "clone_url", "head_sha", "owner")  # what a worker reads from a record without asking


class Job(TypedDict):
    """What a webhook asks to have graded. Everything here came from the event; `owner` is the HEAD's, never the base's."""

    repo: str
    clone_url: str
    head_sha: str
    base_sha: str | None  # None for a push with no PR: a full verify, no diff
    pr: int | None
    installation_id: int
    owner: str
    event: str
    delivery: str


class QueuedJob(Job):
    """A job on disk. `enqueue` writes `id`; the rest arrive as the record moves between pending, running and done."""

    id: str
    attempts: NotRequired[int]
    queued_at: NotRequired[float]
    not_before: NotRequired[float]
    last_error: NotRequired[str]
    finalize: NotRequired[str]
    superseded: NotRequired[bool]
    claim: NotRequired[str]  # the owning worker's token; absent while pending
    result: NotRequired[dict]
    done_at: NotRequired[float]
    check_run_id: NotRequired[int]


class CheckOutput(TypedDict):
    title: str
    summary: str
    text: str


class CheckRunBody(TypedDict):
    """POST /repos/{repo}/check-runs."""

    name: str
    head_sha: str | None
    status: str
    conclusion: str
    output: CheckOutput


def job_id(repo: str, sha: str, base: str | None) -> str:
    return hashlib.sha256(f"{repo}@{base or ''}...{sha}".encode()).hexdigest()[:24]


class LostLease(Exception):
    """This worker's lease expired and the job moved on. Never transient: retrying would undo the new owner's work."""


def _queued_at(record: Mapping) -> float:
    return float(record.get("queued_at") or 0)


def replaces(newer: Mapping, older: Mapping) -> bool:
    """Whether `older` no longer needs a verdict: the same pull request, or the same head before it had one."""
    if newer["repo"] != older["repo"] or newer.get("pr") is None or _queued_at(older) >= _queued_at(newer):
        return False
    return older.get("pr") == newer["pr"] or (older.get("pr") is None and older["head_sha"] == newer["head_sha"])


def _write_atomic(path: Path, record: Mapping[str, object]) -> None:
    atomicfile.write_text(path, json.dumps(record, sort_keys=True, indent=1) + "\n")


def _mtime(path: Path) -> float:
    """A listed record's age; one another worker moved since the listing sorts last instead of raising."""
    try:
        return path.stat().st_mtime
    except FileNotFoundError:
        return float("inf")


def _append(path: Path, row: dict) -> None:
    """One line, O_APPEND, fsynced: a row is wholly present or absent after a crash. Nothing here truncates."""
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
    try:
        os.write(fd, (json.dumps(row, sort_keys=True) + "\n").encode())
        os.fsync(fd)
    finally:
        os.close(fd)


def state_root() -> Path:
    explicit = os.environ.get("HEADRON_GITHUB_APP_STATE")
    xdg = os.environ.get("XDG_STATE_HOME") or str(Path.home() / ".local" / "state")
    return Path(explicit) if explicit else Path(xdg) / "headron-github-app"


class Queue:
    """One JSON file per job, keyed by (repo, head SHA, base SHA): a redelivery verifies once, and a pull request
    moved to another base verifies again.

    ONE LOCK, ONE RENAME. Every transition holds queue.lock, writes the record's next content where it already
    is, then renames it pending/ -> running/ -> done/. A crash leaves the job in exactly one directory, and
    recover() finishes the step. A claim stamps a token, so a worker that outlived its lease cannot overwrite
    the next worker's answer. An unreadable record moves to bad/ and the queue goes on."""

    def __init__(self, root: Path):
        self.root = Path(root)
        for name in (*STATES, "bad"):
            (self.root / name).mkdir(parents=True, exist_ok=True)

    def _lock(self) -> contextlib.AbstractContextManager[None]:
        return atomicfile.locked(self.root / "queue.lock")

    def _path(self, state: str, jid: str) -> Path:
        return self.root / state / f"{jid}.json"

    def _read(self, path: Path) -> dict | None:
        """The record, or None when it is gone or was unreadable (then moved to bad/, never raised)."""
        try:
            record = json.loads(text_of(path))
            if record["id"] != path.stem or not all(isinstance(record[k], str) for k in JOB_TEXT):
                raise ValueError("not a job record")
            for key in ("installation_id", "attempts", "queued_at", "not_before"):
                float(record.get(key) or 0)
        except FileNotFoundError:
            return None
        except (ValueError, TypeError, KeyError) as err:
            with contextlib.suppress(FileNotFoundError):
                atomicfile.move(path, self.root / "bad" / path.name)
                print(f"githubapp: unreadable job {path.name} moved to bad/: {str(err)[:120]}", file=sys.stderr)
            return None
        return record

    def _list(self, state: str) -> list[dict]:
        return [record for path in (self.root / state).glob("*.json") if (record := self._read(path))]

    def _step(self, record: Mapping, source: str, target: str) -> None:
        path = self._path(source, record["id"])
        _write_atomic(path, record)
        atomicfile.move(path, self._path(target, record["id"]))

    def _add(self, job: Job, jid: str) -> None:
        _write_atomic(self._path("pending", jid), {**job, "id": jid, "attempts": 0, "queued_at": time.time()})

    def enqueue(self, job: Job) -> bool:
        """True when queued; False when this head was already queued, running or done against this base."""
        jid = job_id(job["repo"], job["head_sha"], job.get("base_sha"))
        with self._lock():
            if any(self._path(state, jid).exists() for state in STATES):
                return False
            self._add(job, jid)
            return True

    def requeue(self, job: Job) -> bool:
        """A rerequest: verify a finished head again. False while it is still pending or running."""
        jid = job_id(job["repo"], job["head_sha"], job.get("base_sha"))
        with self._lock():
            if self._path("pending", jid).exists() or self._path("running", jid).exists():
                return False
            self._add(job, jid)
            self._path("done", jid).unlink(missing_ok=True)
            return True

    def claim(self) -> QueuedJob | None:
        """The most recently queued ready job, moved to running; None when the queue is empty or deferred.

        WHY (3.60.0). Newest first, so the worker grades the head that will actually merge. Winning a job also
        retires the older pending ones it replaces: ordered by when they were queued, because a retry rewrites
        its file and would otherwise look newer than the push that overtook it."""
        with self._lock():
            now, pending = time.time(), sorted(self._list("pending"), key=_queued_at, reverse=True)
            record = next((r for r in pending if float(r.get("not_before") or 0) <= now), None)
            if record is None:
                return None
            record["claim"] = secrets.token_hex(8)
            # GitHub shows a commit's LATEST run, so an older run completed neutral after this verdict would hide
            # it: this job takes that run over, also from a job already retired or given up on this same commit.
            # A job that itself only has a run left to complete gives no verdict, so it retires nothing.
            head, live = record["head_sha"], [] if record.get("finalize") else pending
            replaced = [r for r in live if replaces(record, r) and (r["head_sha"] == head or not r.get("finalize"))]
            for older in replaced:
                if older["head_sha"] == head and not record.get("check_run_id"):
                    record["check_run_id"] = older.pop("check_run_id", None)
            self._step(record, "pending", "running")  # the lease runs from this write, not the enqueue
            self._supersede(record, replaced)
            return cast(QueuedJob, record)

    def _supersede(self, newer: dict, replaced: list[dict]) -> None:
        """Jobs `newer` replaces stay pending only to be completed NOT RUN, never graded."""
        for older in replaced:
            by = f"newer commit {newer['head_sha'][:12]}"
            if older["head_sha"] == newer["head_sha"]:
                by = f"a run of this commit against base {str(newer.get('base_sha'))[:12]}"
            note = {"finalize": f"superseded by {by}", "superseded": True, "last_error": "obsolete", "not_before": 0}
            _write_atomic(self._path("pending", older["id"]), {**older, **note})

    def _hold(self, job: QueuedJob) -> None:
        record = self._read(self._path("running", job["id"]))
        if record is None or record.get("claim") != job.get("claim"):
            raise LostLease(f"{job['repo']}@{job['head_sha'][:7]}: the lease expired and the job moved on")

    def hold(self, job: QueuedJob) -> None:
        """Raise LostLease unless this worker still owns the job."""
        with self._lock():
            self._hold(job)

    def complete(self, job: QueuedJob, result: dict) -> None:
        with self._lock():
            self._hold(job)
            self._step({**job, "result": result, "done_at": time.time()}, "running", "done")

    def _defer(self, job: Mapping, why: str, seconds: float = 0) -> None:
        record = {k: v for k, v in job.items() if k != "claim"}
        record |= {"attempts": int(job.get("attempts") or 0) + 1, "last_error": why}
        self._step({**record, "not_before": time.time() + seconds}, "running", "pending")

    def defer(self, job: QueuedJob, why: str, seconds: float = 0) -> None:
        """Return a failed job to pending, optionally after a backoff, without losing its check-run id."""
        with self._lock():
            self._hold(job)
            self._defer(job, why, seconds)

    def finalize_later(self, job: QueuedJob, why: str, seconds: float = 0, error: str = "") -> None:
        """Pending, but only to complete its check run neutral: a drain never grades this head again."""
        self.defer({**job, "finalize": why}, error or why, seconds)

    def release(self, job: QueuedJob, why: str) -> bool:
        """Retry below the attempt cap; at the cap leave it claimed for terminal check-run finalization."""
        if int(job.get("attempts") or 0) + 1 >= MAX_ATTEMPTS:
            return False
        self.defer(job, why)
        return True

    def recover(self, lease: float = LEASE_SECONDS, now: float | None = None) -> int:
        """Finish interrupted transitions and return expired leases to pending; returns how many moved.

        An expired lease is an attempt: a head that kills its worker (OOM, a hung gate past the lease) would
        otherwise be regraded every lease, forever. At the cap it comes back only to be completed neutral.
        """
        cutoff, moved = (now if now is not None else time.time()) - lease, 0
        with self._lock():
            for path in (self.root / "running").glob("*.json"):
                claimed_at, record = _mtime(path), self._read(path)
                if record is None:
                    continue
                if "result" in record:  # complete() died between its write and its rename
                    self._step(record, "running", "done")
                elif "claim" not in record:  # _defer() did
                    self._step(record, "running", "pending")
                elif claimed_at < cutoff:
                    why = f"worker lease of {int(lease)}s expired"
                    spent = int(record.get("attempts") or 0) + 1 >= MAX_ATTEMPTS
                    self._defer({**record, "finalize": record.get("finalize") or why} if spent else record, why)
                else:
                    continue
                moved += 1
        return moved

    def forget(self, keep: float = DONE_KEEP_SECONDS, now: float | None = None) -> int:
        """Done and unreadable records older than `keep` are removed; returns how many.

        WHY (3.59.0): done/ grew one entry per head ever graded and nothing removed them. A done
        record is derivable — its check run on GitHub is the record, and a refusal is in the timeline — so
        it is forgotten, not archived; a redelivery of a forgotten head verifies it again.
        """
        cutoff, gone = (now if now is not None else time.time()) - keep, 0
        with self._lock():
            for path in [p for state in ("done", "bad") for p in (self.root / state).glob("*.json")]:
                if _mtime(path) >= cutoff:
                    continue
                path.unlink(missing_ok=True)
                gone += 1
        return gone

    def result(self, repo: str, sha: str) -> dict | None:
        """The latest verdict on this head against any base; a superseded run never gave one."""
        with self._lock():
            rows = [r for r in self._list("done") if (r["repo"], r["head_sha"]) == (repo, sha)]
        graded = [r for r in rows if not r.get("superseded")]
        return max(graded, key=lambda r: float(r.get("done_at") or 0)).get("result") if graded else None

    def counts(self) -> dict:
        return {state: len(list((self.root / state).glob("*.json"))) for state in STATES}

    def record_installation(self, event: str, payload: dict) -> dict:
        """Who installed or removed the App, appended — the account list the service serves."""
        install = payload.get("installation") or {}
        added = (payload.get("repositories") or []) + (payload.get("repositories_added") or [])
        row = {
            "schema": 1,
            "at": time.time(),
            "event": event,
            "action": payload.get("action"),
            "installation_id": install.get("id"),
            "account": (install.get("account") or {}).get("login"),
            "repositories": [r.get("full_name") for r in added],
        }
        _append(self.root / "installations.jsonl", row)
        return row

    def timeline(self, row: dict) -> dict:
        """The audit record: one appended row per refusal (a head the App blocked) and per override."""
        record = {"schema": 1, "at": time.time(), **row}
        _append(self.root / "timeline.jsonl", record)
        return record
