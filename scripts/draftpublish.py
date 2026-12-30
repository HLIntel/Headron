"""Publish a fast-verified branch as a draft pull request, without a merge operation."""

from __future__ import annotations

import json
import os
import sys
import tempfile
from pathlib import Path
from typing import Any


def _prepare_draft(branch: str, base: str, state: Any) -> int | str:
    """Validate tree, sync with origin/base, run fast gates, and return verified head SHA or exit code."""
    if not branch or branch == base or branch == "HEAD":
        print(f"draft publish: refusing empty or base branch {branch!r}")
        return 2
    if state._git("status", "--porcelain"):
        print("draft publish: the tree has uncommitted changes — REFUSING")
        return 1
    print(f"  ok  tagged the tip {state.tag_rescue(branch, state._git)}")
    fetched = state.subprocess.run(
        ["git", "fetch", "--prune", "origin"], cwd=state._tree(), capture_output=True, text=True, timeout=600
    )
    if fetched.returncode:
        print(f"draft publish: fetch failed — {(fetched.stderr or fetched.stdout).strip()[:300]}")
        return 1
    pins = state.pinguard.verdict(state._git("diff", "-U0", f"origin/{base}...HEAD", "--", "scripts/"))
    if pins and os.environ.get("HEADRON_PINS_HELD") != "1":
        print(f"draft publish: {pins}")
        return state.refuse("gate", "`scripts/pinguard.py --staged`")
    ref = state.subprocess.run(
        ["git", "show-ref", "--verify", "--quiet", f"refs/remotes/origin/{branch}"], cwd=state._tree(), timeout=600
    )
    if ref.returncode not in (0, 1):
        print("draft publish: cannot inspect the published branch — REFUSING")
        return state.refuse("uninspectable")
    published = ref.returncode == 0
    if (
        published
        and state.subprocess.run(
            ["git", "merge-base", "--is-ancestor", f"origin/{branch}", "HEAD"], cwd=state._tree(), timeout=600
        ).returncode
    ):
        print("draft publish: published branch diverged — reconcile it without force")
        return state.refuse("diverged")
    if state.update_onto(base, published, state._tree(), state.subprocess.run, state._git):
        return state.refuse("update_base")
    if not state._git("rev-parse", "--verify", "--quiet", f"refs/remotes/origin/{base}"):
        print(f"draft publish: base branch origin/{base} is unavailable — REFUSING")
        return state.refuse("base")
    return _verify_draft_head(branch, base, state)


def _verify_draft_head(branch: str, base: str, state: Any) -> int | str:
    """Regenerate derived files, check policy/push/fast gates, and return verified head SHA or exit code."""
    if state._is_atlas():
        regen = state.regenerate_derived(base, state._tree(), state.subprocess.run, state._git)
        if regen:
            return state.refuse("gate", regen)
        policy_issue = state.policy_refused(base, state._tree(), state._git)
        if policy_issue:
            return state.refuse("gate", policy_issue)
    if state._git("rev-list", "--count", f"origin/{base}..{branch}") == "0":
        print("draft publish: nothing to publish — branch already matches its base")
        return 0
    head = state._git("rev-parse", "HEAD")
    if not head:
        return state.refuse("gate", "cannot resolve draft commit")
    unpushable = state.push_refused(head, branch, state._tree(), state.subprocess.run)
    if unpushable:
        print(f"draft publish: remote would refuse this push — {unpushable}")
        return state.refuse("push")
    gates = (
        [[sys.executable if arg == "{python}" else arg for arg in gate] for gate in state.CLEAN_GATES]
        if state._is_atlas()
        else None
    )
    refused = state.clean_checkout_errors(gates, head)
    if refused:
        print(f"draft publish: fast gates failed or were NOT RUN — {refused}")
        return 75 if refused.startswith("NOT RUN") else state.refuse("gate", refused)
    return head


def _resolve_repo(base: str, state: Any) -> str | None:
    """Resolve and validate the GitHub repository nameWithOwner for `base`."""
    repository = state._gh("repo", "view", "--json", "nameWithOwner,defaultBranchRef")
    if repository.returncode:
        print("draft publish: GitHub repository identity is unavailable — REFUSING")
        return None
    try:
        identity = json.loads(repository.stdout)
    except json.JSONDecodeError:
        print("draft publish: GitHub returned malformed repository identity — REFUSING")
        return None
    repo = identity.get("nameWithOwner") if isinstance(identity, dict) else None
    default_ref = identity.get("defaultBranchRef") if isinstance(identity, dict) else None
    if (
        not isinstance(repo, str)
        or "/" not in repo
        or not isinstance(default_ref, dict)
        or default_ref.get("name") != base
    ):
        print("draft publish: repository identity or default base does not match the verified target — REFUSING")
        return None
    return repo


def _find_open_pr(repo: str, branch: str, base: str, state: Any) -> tuple[int, dict | None]:
    """Query an existing open PR for `(repo, branch, base)`; returns `(status_code, pr_or_none)`."""
    query = state._gh(
        "pr",
        "list",
        "--repo",
        repo,
        "--head",
        branch,
        "--base",
        base,
        "--state",
        "open",
        "--json",
        "number,isDraft,headRefName,headRepository,baseRefName",
    )
    if query.returncode:
        print(
            "draft publish: push succeeded, but pull request lookup failed — "
            + (query.stderr or query.stdout).strip()[-500:]
        )
        return 2, None
    try:
        matches = json.loads(query.stdout or "[]")
    except json.JSONDecodeError:
        print("draft publish: push succeeded, but GitHub returned malformed pull request data — REFUSING")
        return 2, None
    invalid = (
        not isinstance(matches, list)
        or len(matches) > 1
        or any(
            not isinstance(row, dict)
            or row.get("headRefName") != branch
            or row.get("baseRefName") != base
            or not isinstance(row.get("headRepository"), dict)
            or row["headRepository"].get("nameWithOwner") != repo
            for row in matches
        )
    )
    if invalid:
        print("draft publish: push succeeded, but pull request lookup did not match the requested branch — REFUSING")
        return 2, None
    return 0, matches[0] if matches else None


def _ensure_draft_pr(repo: str, branch: str, base: str, head: str, state: Any) -> int:
    """Reuse an open PR (converting to draft if needed) or create a new draft PR."""
    status, pr = _find_open_pr(repo, branch, base, state)
    if status:
        return status
    if pr is not None:
        if not pr.get("isDraft"):
            result = state._gh("pr", "ready", "--undo", "--repo", repo, str(pr["number"]))
            if result.returncode:
                print(
                    "draft publish: pushed, but could not convert the existing PR to draft — "
                    + (result.stderr or result.stdout).strip()[-500:]
                )
                return 1
        print(f"draft publish: pushed {head[:12]} and left open draft PR #{pr['number']} without arming a merge")
        return 0
    subjects = state._git("log", "--reverse", "--format=%s", f"origin/{base}..HEAD").splitlines()
    if not subjects or not subjects[-1].strip():
        print("draft publish: cannot derive a pull request title and summary from commit subjects — REFUSING")
        return state.refuse("gate", "missing commit subjects for pull request summary")
    title = subjects[-1].strip()
    body = "## Summary\n\n" + "\n".join(f"- {subject.strip()}" for subject in subjects if subject.strip()) + "\n"
    with tempfile.TemporaryDirectory(prefix="headron-draft-pr-") as temporary:
        body_file = Path(temporary) / "summary.md"
        body_file.write_text(body, encoding="utf-8")
        created = state._gh(
            "pr",
            "create",
            "--draft",
            "--repo",
            repo,
            "--base",
            base,
            "--head",
            f"{repo.split('/', 1)[0]}:{branch}",
            "--title",
            title,
            "--body-file",
            str(body_file),
        )
    if created.returncode:
        print(
            "draft publish: pushed, but draft PR creation failed — " + (created.stderr or created.stdout).strip()[-500:]
        )
        return 1
    print(f"draft publish: pushed {head[:12]} and created a draft PR; no merge was armed")
    return 0


def publish_draft(branch: str, state: Any = None) -> int:
    """Push one verified feature head and leave its pull request draft and unarmed."""
    state = state or sys.modules["branchstate"]
    lane = state._own_checkout()
    if lane is not None:
        state.enter_lane(lane, "branchstate.py", ["--publish-draft"])
    base = str((state.atlas().get("branch_policy") or {}).get("default_base") or "main")
    prepared = _prepare_draft(branch, base, state)
    if isinstance(prepared, int):
        return prepared
    head = prepared
    repo = _resolve_repo(base, state)
    if repo is None:
        return 2
    if state._git("rev-parse", "HEAD") != head or state._git("status", "--porcelain"):
        print("draft publish: commit or worktree changed after verification — REFUSING")
        return state.refuse("gate", "draft commit or worktree changed after verification")
    env = {**os.environ, "ATLAS_DRAFT_PUBLISH": "1", "ATLAS_DRAFT_HEAD": head, "ATLAS_DRAFT_BRANCH": branch}
    pushed = state.subprocess.run(
        ["git", "push", "-u", "origin", f"{head}:refs/heads/{branch}"],
        cwd=state._tree(),
        capture_output=True,
        text=True,
        check=False,
        env=env,
        timeout=600,
    )
    if pushed.returncode:
        print("draft publish: push failed — " + (pushed.stderr or pushed.stdout).strip()[-1000:])
        return 1
    return _ensure_draft_pr(repo, branch, base, head, state)
