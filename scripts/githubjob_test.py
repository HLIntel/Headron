"""Planted cases for the GitHub App's queue (githubjob.py): one claimant, crashes, leases, unreadable records."""

from __future__ import annotations

import json
import os
import threading
from collections.abc import Callable
from pathlib import Path
from types import ModuleType
from typing import Any, cast
from unittest import mock

import atomicfile
from githubjob import STATES, Job, Queue, QueuedJob, job_id

CASES = cast(Any, None)
TIMEOUT = 60


def run(module: ModuleType, work: Path) -> None:
    global CASES
    CASES = module.CASES
    queue_case(work)
    interrupted_case(work)
    two_workers_case(work)
    corrupt_record_case(work)


def _job(**fields: object) -> Job:
    """A whole job, as `githubapp.job` builds one: a case names only the fields it is about."""
    whole = {
        "repo": "o/r",
        "clone_url": "fixture",
        "head_sha": "a" * 40,
        "base_sha": "b" * 40,
        "pr": 1,
        "installation_id": 1,
        "owner": "o",
        "event": "pull_request.opened",
        "delivery": "",
    }
    return cast(Job, {**whole, **fields})


def _claimed(queue: Queue) -> QueuedJob:
    """The next record, for a case that has just enqueued one: an empty queue here is the failure."""
    record = queue.claim()
    if record is None:
        raise SystemExit("FAIL the queue had nothing to claim after an enqueue")
    return record


def queue_case(work: Path) -> None:
    queue = Queue(work / "queue-case")
    job = _job()
    if not queue.enqueue(job) or queue.enqueue(job.copy()):
        raise SystemExit("FAIL the queue is not idempotent on (repo, head sha, base sha)")
    first = queue.claim()
    if not first or queue.claim() is not None:
        raise SystemExit("FAIL one pending job was claimed twice or not at all")
    if not queue.release(first, "transient") or queue.counts() != {"pending": 1, "running": 0, "done": 0}:
        raise SystemExit(f"FAIL release did not return the job to pending: {queue.counts()}")
    again = _claimed(queue)
    if queue.recover(lease=0, now=float("inf")) != 1 or int(again.get("attempts") or 0) != 1:
        raise SystemExit("FAIL an expired lease was not recovered to pending")
    ghost = queue.root / "pending" / "ghost.json"
    ghost.symlink_to(queue.root / "pending" / "moved-by-another-worker.json")
    recovered = _claimed(queue)
    alone = queue.claim()  # only the vanished record is left: the read must skip it, not raise
    ghost.unlink()
    if alone is not None or recovered.get("id") != again.get("id") or "lease" not in recovered.get("last_error", ""):
        raise SystemExit(f"FAIL claim did not skip a vanished record or recover() did not count the lease: {recovered}")
    CASES.append(
        ("claim skips a record another worker moved; an expired lease counts as an attempt", "a crashed drain")
    )
    queue.complete(recovered, {"verdict": "PASS"})
    if queue.enqueue(job.copy()) or not queue.requeue(job.copy()) or queue.requeue(job.copy()):
        raise SystemExit("FAIL a done head must refuse enqueue, accept one rerequest, refuse a second while pending")
    import githubapp

    forgetting = Queue(work / "forget-case")
    forgetting.enqueue(job.copy())
    done = _claimed(forgetting)
    forgetting.complete(done, {"verdict": "PASS"})
    kept = forgetting.forget()
    os.utime(forgetting.root / "done" / f"{done['id']}.json", (0, 0))  # graded in 1970: past any keep
    githubapp.drain(forgetting, cast(Any, None), cast(Any, None))  # nothing pending: only recover + forget run
    if kept != 0 or forgetting.counts()["done"] != 0 or not forgetting.enqueue(job.copy()):
        raise SystemExit(f"FAIL drain must forget an old done head with its key and keep a fresh one: kept {kept}")
    CASES.append(
        ("queue: a done head past DONE_KEEP_SECONDS is forgotten and can be queued again", "done/ grows forever")
    )
    CASES.append(
        (
            "queue: idempotent per (repo, sha, base), one claimant, release, lease recovery, rerequest",
            "double runs, lost jobs",
        )
    )


def _where(queue: Queue) -> dict[str, list[str]]:
    return {state: sorted(p.stem for p in (queue.root / state).glob("*.json")) for state in STATES}


def interrupted_case(work: Path) -> None:
    """A crash between a transition's write and its rename leaves one record, and recover() finishes the step."""

    def crashed(step: Callable[[], object], seam: str) -> None:
        with mock.patch.object(atomicfile, seam, side_effect=KeyboardInterrupt):
            try:
                step()
            except KeyboardInterrupt:
                return
        raise SystemExit(f"FAIL the planted crash in {seam} never happened")

    queue, job = Queue(work / "interrupted"), _job()
    crashed(lambda: queue.enqueue(job), "write_text")
    if any(_where(queue).values()) or not queue.enqueue(job):
        raise SystemExit(f"FAIL a delivery lost to a crash cannot be redelivered: {_where(queue)}")
    crashed(queue.claim, "move")
    jid = job_id(job["repo"], job["head_sha"], job["base_sha"])
    if _where(queue) != {"pending": [jid], "running": [], "done": []}:
        raise SystemExit(f"FAIL a crash during claim lost or doubled the job: {_where(queue)}")
    claimed = _claimed(queue)
    crashed(lambda: queue.defer(claimed, "transient"), "move")
    if queue.recover() != 1 or _where(queue)["pending"] != [jid]:
        raise SystemExit(f"FAIL a crash during defer was not finished: {_where(queue)}")
    again = _claimed(queue)
    if int(again.get("attempts") or 0) != 1:
        raise SystemExit(f"FAIL an interrupted defer lost or doubled its attempt: {again}")
    crashed(lambda: queue.complete(again, {"verdict": "PASS"}), "move")
    if queue.recover() != 1 or _where(queue) != {"pending": [], "running": [], "done": [jid]}:
        raise SystemExit(f"FAIL a crash during complete would grade the head again: {_where(queue)}")
    if queue.result("o/r", job["head_sha"]) != {"verdict": "PASS"}:
        raise SystemExit("FAIL a crash during complete lost the verdict")
    CASES.append(("a crash at any queue step leaves one record and recover() finishes it", "a head lost to a crash"))


def two_workers_case(work: Path) -> None:
    """Workers in separate processes share only the directory: each job still has one claimant."""
    root, claims = work / "two-workers", []
    for number in range(24):
        Queue(root).enqueue(_job(pr=number))
        Queue(root).enqueue(_job(pr=number, head_sha=f"{number:040x}"))

    def worker() -> None:
        queue = Queue(root)
        while (record := queue.claim()) is not None:
            claims.append(record["id"])

    threads = [threading.Thread(target=worker) for _ in range(6)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(TIMEOUT)
    if len(claims) != 25 or len(set(claims)) != 25:  # 24 heads, and the one head all 24 deliveries share
        raise SystemExit(f"FAIL {len(claims)} claims of {len(set(claims))} jobs, want 25 of 25")
    CASES.append(("concurrent workers claim each job once", "one head graded twice at the same time"))


def corrupt_record_case(work: Path) -> None:
    """One unreadable record is set aside; the jobs beside it still run."""
    queue = Queue(work / "corrupt")
    queue.enqueue(_job())
    whole = json.loads(next((queue.root / "pending").glob("*.json")).read_text(encoding="utf-8"))
    bad = {
        "truncated": '{"id": "trunc',
        "list": "[]",
        "renamed": json.dumps(whole),
        "no-repo": json.dumps({"id": "no-repo", "head_sha": "a" * 40}),
        "bad-time": json.dumps({**whole, "id": "bad-time", "queued_at": "soon"}),
    }
    for name, text in bad.items():
        (queue.root / "pending" / f"{name}.json").write_text(text, encoding="utf-8")
    (queue.root / "running" / "half.json").write_text("{", encoding="utf-8")
    if queue.recover() != 0 or _claimed(queue)["id"] != whole["id"] or queue.claim() is not None:
        raise SystemExit("FAIL an unreadable record stopped the queue or was claimed")
    aside = sorted(p.stem for p in (queue.root / "bad").glob("*.json"))
    if aside != sorted([*bad, "half"]):
        raise SystemExit(f"FAIL unreadable records were not all set aside: {aside}")
    CASES.append(("an unreadable record is set aside and the queue goes on", "one bad file stops every later head"))
