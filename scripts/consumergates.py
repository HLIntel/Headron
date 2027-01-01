"""Consumer gate discovery, shared by landing and verification."""

import json
import os
import subprocess
import sys
from pathlib import Path
from typing import NoReturn

from atlascore import ROOT, atlas
from changeclass import infer_classes
from verifyinputs import is_atlas_checkout, target_tree


def enter_lane(lane: Path, script: str, argv: list[str]) -> NoReturn:
    """Hand this command to a branch's own copy of `script`, with that copy as its own atlas.

    SIGHTED (3.63.0): the installed CLI exports HEADRON_ROOT, so a branch's gates read the installed tree while running
    in the branch, and `headron verify` raised ValueError on a path outside it. Inherited, the root also never equals
    the branch, so the hand-off would repeat forever."""
    for name in ("HEADRON_ROOT", "CODE_DEVELOPMENT_ROOT"):
        os.environ.pop(name, None)
    os.chdir(lane)
    os.execv(sys.executable, [sys.executable, str(lane / "scripts" / script), *argv])  # noqa: S606


def consumer_records(tree: Path, files: list[str], change: str, base: str | None = None) -> list[dict]:
    """Every gate record this atlas routes for each changed file of a CONSUMER's tree, as `atlas.py gate --json`
    prints it; a file the atlas gave no record for is one record with state `no_record`. ONE producer for the
    landing and for `verify` run in a consumer."""
    from consumerimpact import dependents  # noqa: PLC0415

    out: list[dict] = []
    deleted = [path for path in files if not (tree / path).is_file()]
    candidates, complete = dependents(tree, deleted, base)
    why = "deleted or missing file: dependent gates unresolved"
    if not complete:
        why = "deleted or missing file: base or imports unresolved, dependents not fully inspected"
    for rel in dict.fromkeys(files + candidates):
        if not (tree / rel).is_file():
            out.append({"path": rel, "gate": "atlas", "state": "no_record", "why": why})
            continue
        done = subprocess.run(
            [sys.executable, str(ROOT / "scripts" / "atlas.py"), "gate", rel, "--change", change, "--json"],
            cwd=tree,
            stdin=subprocess.DEVNULL,  # a consumer's tool that reads stdin must not wait on the caller's terminal
            capture_output=True,
            text=True,
            check=False,
            timeout=600,
        )
        try:
            records = json.loads(done.stdout)
        except json.JSONDecodeError:
            records = None
        if not isinstance(records, list) or not records or not all(isinstance(rec, dict) for rec in records):
            out.append({"path": rel, "gate": "atlas", "state": "no_record", "why": "the atlas gave no gate record"})
            continue
        for rec in records:
            argv = rec.get("argv")
            if rec.get("state") == "runnable" and (
                not isinstance(argv, list) or not argv or not all(isinstance(arg, str) and arg for arg in argv)
            ):
                out.append({"path": rel, "gate": rec.get("gate"), "state": "no_record", "why": "invalid gate argv"})
            else:
                out.append(rec | {"path": rel})
        if done.returncode and all(rec.get("state") in ("runnable", "absent") for rec in records):
            out.append({"path": rel, "gate": "atlas", "state": "no_record", "why": "gate discovery failed"})
    return out


def consumer_gates(
    clean: Path, files: list[str], change: str, base: str | None = None
) -> tuple[list[tuple[list[str], str]], list[str]]:
    """The gates this atlas routes for each changed file of a CONSUMER's tree: ((argv, cwd) runnable, not-run notes).

    The atlas is the filter between an agent and its repository: it decides WHAT proves a change, and the
    change is proven and landed in the consumer's own clean checkout, each gate in the directory its record
    names (a per-project runner in its project). A gate the route leaves undeclared, absent or unplaced is
    reported, never invented. An identical (argv, cwd) — one test runner for many files — runs once.
    """
    runnable: list[tuple[list[str], str]] = []
    notes: list[str] = []
    for rec in consumer_records(clean, files, change, base):
        argv, cwd = rec.get("argv"), str(rec.get("cwd") or ".")
        if rec.get("state") == "runnable" and argv:
            if (placed := (list(argv), cwd)) not in runnable:
                runnable.append(placed)
        elif rec.get("state") == "no_record":
            notes.append(f"{rec['path']}: {rec['why']}")
        elif rec.get("state") != "absent":
            notes.append(f"{rec['path']}: {rec.get('gate')} {rec.get('state')}")
    return runnable, notes


def owed_checks(tree: Path, files: list[str], change: str, rows: list[dict]) -> list[dict]:
    """The checks a CONSUMER's change owes that no row of this run names: [{check, paths}].

    `verify` runs the caller's one class, source_change by default, so a changed lock never asked for a scan. The
    classes here are read off each file (atlas `class_signals`), and only a gate atlas marks `outside` is named.
    Never a verdict: whether the repository runs the check elsewhere is not something this run can read."""
    from agentpolicy import required_gates  # noqa: PLC0415

    outside = {gate for gate, spec in (atlas().get("gate_tools") or {}).items() if (spec or {}).get("outside")}
    named = {name for row in rows for name in (row.get("id"), *row.get("covers", ()))}
    owed: dict[str, list[str]] = {}
    for rel in files:
        classes = dict.fromkeys((change, *infer_classes([str(tree / rel)])))
        for gate in dict.fromkeys(g for name in classes for g in required_gates({"change_class": name})):
            if gate in outside and f"{gate}:{rel}" not in named:
                owed.setdefault(gate, []).append(rel)
    return [{"check": gate, "paths": paths} for gate, paths in owed.items()]


def owed_text(owed: list[dict]) -> str:
    """One line for the verdict: each check and the first file that owes it."""
    said = []
    for entry in owed:
        first, *rest = entry["paths"]
        said.append(f"{entry['check']} ({first}{f' +{len(rest)}' if rest else ''})")
    return f"Not run here: {', '.join(said)}. Headron did not check whether this repository runs them elsewhere."


def check_record(version: object, rc: int, errors: list[str], warnings: list[str], counts: object) -> dict:
    """The `check --json` record: every finding with its severity and what that severity blocks."""
    severity = (atlas().get("verification_policy") or {}).get("severity") or {}
    found = [(level, m) for level, said in (("error", errors), ("warning", warnings)) for m in said]
    return {
        "schema": 1,
        "command": "check",
        "atlas_version": version,
        "exit": rc,
        "findings": [{"severity": s, "blocks": severity.get(s), "message": m} for s, m in found],
        "counts": counts,
    }


def consumer_check(fix: bool, as_json: bool) -> int | None:
    """`headron check` in a CONSUMER's tree: what it answers there, or None in an atlas checkout (a branch included).

    SIGHTED (polyglot benchmark): run in eight consumer checkouts, `check` proved Headron's own contract against
    the installed tool's environment and exited 1 in every one on `dependency_count_is_the_closure`, a lock the
    consumer never had. Headron's contract and its locked dependencies are checked in Headron's repository; a
    consumer's change is proven by `headron verify`. `--fix` rewrites Headron's generated files, so it is refused.
    SIGHTED (3.69.0): outside any repository the target falls back to the installed copy, which has no .git, so
    bare `headron` on a new machine exited 1 on `git ls-files`. A branch's .git is a file, so it still counts."""
    tree = target_tree()
    installed = is_atlas_checkout(tree) and not (tree / ".git").exists()
    if is_atlas_checkout(tree) and not installed:
        return None
    if fix:
        rc, said = 2, f"REFUSED check --fix: {tree} is not Headron's repository, and --fix rewrites Headron's files"
    elif installed:
        rc, said = 0, "NOT RUN here: this folder is not in a git repository. Run `headron` inside your project"
    else:
        rc, said = (
            0,
            (
                f"NOT RUN here: {tree} is not Headron's repository, so Headron's contract and its locked "
                "dependencies are checked there; this tree's change is proven by `headron verify`"
            ),
        )
    if as_json:
        print(
            json.dumps(
                check_record(str(atlas().get("version")), rc, [said] if rc else [], [] if rc else [said], None),
                indent=2,
            )
        )
    else:
        print(said, file=sys.stderr if rc else sys.stdout)
    return rc
