#!/usr/bin/env python3
"""Hold a landing until the commit's own cloud runs pass, where the forge would not.

WHY. Arming auto-merge waits only for checks the base branch REQUIRES. On a base that requires none it merges
at once: five pull requests in a row merged 14 to 28 minutes before their own cloud run finished (3.70.1).
A base that requires checks, or has a merge queue, is left to the forge.

RUNS, NOT CHECKS. A job behind `needs:` has no check until its turn, so a list of checks can read as finished
and green between two jobs. A workflow run is not completed until its last job is.

closed_by: mergehold_test.py, which plants a red run, a run still going, no run, a silent forge and a moved base.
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
REPO = "repos/{owner}/{repo}"

Gh = Callable[..., subprocess.CompletedProcess]
Git = Callable[..., str]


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


def waited_out(head: str, gh: Gh, git: Git, sleep: Callable, now: Callable) -> str:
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
        if runs == [] and waited > RUN_GRACE:
            return "no workflow ran on this commit, though one is declared for pull requests" if declared else ""
        verdict = runs_verdict(runs or [])
        if verdict:
            return verdict
        if runs:
            seen = {(run["path"].split("@", 1)[0], run["event"]) for run in runs}
            missing = declared.keys() - seen
            if verdict == "" and not any(declared[key] or waited < RUN_GRACE for key in missing):
                return ""
        sleep(RUN_POLL)
    absent = sorted({path for path, event in missing if declared[path, event]})
    if absent:
        return "missing pull request runs for " + ", ".join(absent)
    return f"the runs of this commit did not finish in {RUN_WAIT:.0f}s"


def refusal(
    base: str, head: str, gh: Gh, git: Git, sleep: Callable = time.sleep, now: Callable = time.monotonic
) -> str:
    """Why `head` must not merge into `base` yet, or "" once it may."""
    held = forge_holds(base, gh)
    if held:
        return ""
    why = "the forge did not say which checks the base requires"
    if held is False:
        print(f"  ..  {base} requires no checks, so waiting here for the runs of {head[:12]}", flush=True)
        why = waited_out(head, gh, git, sleep, now) or (MOVED if base_moved(base, head, git) else "")
    if why:
        print(f"land: {why} — REFUSING to merge")
    return why
