#!/usr/bin/env python3
"""Hold a landing until the commit's own cloud runs pass, where the forge would not.

WHY. Arming auto-merge waits only for checks the base branch REQUIRES. On a base that requires none it merges
at once: five pull requests in a row merged 14 to 28 minutes before their own cloud run finished (3.70.1).
A base that requires checks, or has a merge queue, is left to the forge.

RUNS, NOT CHECKS. A job behind `needs:` has no check until its turn, so a list of checks can read as finished
and green between two jobs. A workflow run is not completed until its last job is.

NEVER STARTED IS NOT FAILED. MEASURED at 3.71.0: the forge refused every job over a payment, each ended "failure"
with no runner and no step, and no landing could pass. Such a run, or one that never appeared, is settled by a
pass recorded on this machine for the same workflow, tree and base. A job that started and failed still refuses.

closed_by: mergehold_test.py, which plants a red run, a run still going, no run, a silent forge, a moved base and
a job that never started, with and without a local pass.
"""

from __future__ import annotations

import json
import subprocess
import time
from collections.abc import Callable

import yaml
from atlasparse import strict_yaml

FILTERS = {"paths", "paths-ignore", "branches", "branches-ignore", "types"}
RUN_WAIT, RUN_GRACE, RUN_POLL = 3000.0, 120.0, 20.0  # seconds: for the runs, for the first to appear, per ask
MOVED = "the base moved during the wait, so what passed is not what would merge"
PASSED = ("success", "skipped", "neutral")
NO_RUN = "no workflow ran on this commit, though one is declared for pull requests"
UNSTARTED = " (the forge never started a job, and no local pass is recorded for this workflow, tree and base)"
REPO = "repos/{owner}/{repo}"

Gh = Callable[..., subprocess.CompletedProcess]
Git = Callable[..., str]
Proved = Callable[[str], bool]  # whether this machine passed the checks of the workflow at a path, on this landing


def runs_verdict(runs: list[dict]) -> str | None:
    """What a commit's workflow runs say: "" all passed, None still going, else the first failure."""
    for run in runs:
        if run["status"] == "completed" and run["conclusion"] not in PASSED:
            return f"{run['name']} answered {run['conclusion']} on this commit: {run['html_url']}"
    return "" if runs and all(run["status"] == "completed" for run in runs) else None


def forge_holds(base: str, gh: Gh) -> bool | None:
    """Whether the forge itself keeps a red commit off `base`; None when it did not answer."""
    classic = gh("api", f"{REPO}/branches/{base}", "--jq", ".protection.required_status_checks.contexts | length")
    rules = gh("api", f"{REPO}/rules/branches/{base}", "--jq", ".[].type")
    if classic.returncode or rules.returncode:
        return None
    return classic.stdout.strip() not in ("", "0") or bool(
        {"required_status_checks", "merge_queue"} & set(rules.stdout.split())
    )


def armable(prs: list[dict], base: str, gh: Gh) -> list[dict]:
    """The open pull requests a sweep may arm: none where arming would merge at once instead of waiting."""
    if not prs or forge_holds(base, gh):
        return prs
    print(f"  keep {len(prs)} open pull request(s) unarmed: {base} requires no checks, so arming would merge them now")
    return []


def base_moved(base: str, head: str, git: Git) -> bool:
    """Whether `base` gained a commit `head` does not hold."""
    git("fetch", "origin", base)
    return git("merge-base", f"origin/{base}", head) != git("rev-parse", f"origin/{base}")


def run_list(asked: subprocess.CompletedProcess) -> list[dict] | None:
    """The workflow runs an answer lists; None when the forge failed or sent something else."""
    try:
        return json.loads(asked.stdout)["workflow_runs"] if asked.returncode == 0 else None
    except (ValueError, KeyError, TypeError):
        return None


def pr_workflows(head: str, git: Git) -> dict[tuple[str, str], bool]:
    """Only the landing commit knows which workflows shipped and which can be filtered out."""
    required = {}
    for path in git("ls-tree", "-z", "--name-only", head, "--", ".github/workflows/").split("\0"):
        if not path.endswith((".yml", ".yaml")):
            continue
        try:
            doc = strict_yaml(git("show", f"{head}:{path}"), path)
            on = doc.get("on", doc.get(True)) if isinstance(doc, dict) else None
            if isinstance(on, str):
                on = [on]
            if isinstance(on, list):
                on = dict.fromkeys(on)
            if not isinstance(on, dict):
                raise ValueError("expected an on block")
        except (ValueError, TypeError, yaml.YAMLError) as exc:
            raise ValueError(f"cannot parse workflow {path}: {exc}") from exc
        for event in ("pull_request", "pull_request_target"):
            if event in on:
                filters = on[event]
                required[path, event] = not (isinstance(filters, dict) and FILTERS.intersection(filters))
    return required


def never_started(run: dict, gh: Gh) -> bool:
    """Whether the forge left a job of `run` without a runner and no job that had one failed, in any attempt.

    An unreadable or partial answer is no, and so is a run without jobs: that is a workflow the forge cannot read.
    """
    asked = gh("api", f"{REPO}/actions/runs/{run.get('id')}/jobs?filter=all&per_page=100")
    try:
        answer = json.loads(asked.stdout) if asked.returncode == 0 else {}
        jobs = answer["jobs"]
        idle = [job for job in jobs if job["conclusion"] not in PASSED and not job["runner_id"] and not job["steps"]]
        ended = [job for job in jobs if job["conclusion"] in PASSED]
        return bool(idle) and len(idle) + len(ended) == len(jobs) == answer["total_count"]
    except (ValueError, KeyError, TypeError):
        return False


def settled(run: dict, gh: Gh, proved: Proved, waited: float) -> bool:
    """Whether a local pass answers for `run`: the forge never started it, and a queued one had RUN_GRACE to start."""
    if run["conclusion"] in PASSED or not run["event"].startswith("pull_request"):
        return False
    if run["status"] != "completed" and waited < RUN_GRACE:
        return False
    return proved(run["path"].split("@", 1)[0]) and never_started(run, gh)


def waited_out(head: str, gh: Gh, git: Git, proved: Proved, sleep: Callable, now: Callable) -> str:
    """Wait for the runs of `head`, up to RUN_WAIT: "" once all passed, else what refuses the merge."""
    try:
        declared = pr_workflows(head, git)
    except ValueError as exc:
        return str(exc)
    missing = set(declared)
    began = now()
    while (waited := now() - began) < RUN_WAIT:
        asked = gh("api", f"{REPO}/actions/runs?head_sha={head}&per_page=100")
        runs = run_list(asked)
        if runs is None:
            sleep(RUN_POLL)
            continue
        seen = {(run["path"].split("@", 1)[0], run["event"]) for run in runs}
        missing = {key for key in declared.keys() - seen if waited < RUN_GRACE or not proved(key[0])}
        if not runs and waited > RUN_GRACE:
            unanswered = len(missing) == len(declared) or any(declared[key] for key in missing)
            return NO_RUN if missing and unanswered else ""
        left = [run for run in runs if not settled(run, gh, proved, waited)]
        verdict = runs_verdict(left) if left or not runs else ""
        if verdict:
            idle = any(never_started(run, gh) for run in left if run["status"] == "completed")
            return verdict + (UNSTARTED if idle else "")
        if runs and verdict == "" and not any(declared[key] or waited < RUN_GRACE for key in missing):
            return ""
        sleep(RUN_POLL)
    absent = sorted({path for path, event in missing if declared[path, event]})
    if absent:
        return "missing pull request runs for " + ", ".join(absent)
    return f"the runs of this commit did not finish in {RUN_WAIT:.0f}s"


def refusal(
    base: str, head: str, gh: Gh, git: Git, proved: Proved, sleep: Callable = time.sleep, now: Callable = time.monotonic
) -> str:
    """Why `head` must not merge into `base` yet, or "" once it may."""
    held = forge_holds(base, gh)
    if held:
        return ""
    why = "the forge did not say which checks the base requires"
    if held is False:
        print(f"  ..  {base} requires no checks, so waiting here for the runs of {head[:12]}", flush=True)
        why = waited_out(head, gh, git, proved, sleep, now) or (MOVED if base_moved(base, head, git) else "")
    if why:
        print(f"land: {why} — REFUSING to merge")
    return why
