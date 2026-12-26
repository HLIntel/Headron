#!/usr/bin/env python3
"""preflight.py: each need is seen when it is missing, holds only its own gates, and its fix is one that works."""

from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import preflight
from atlascore import atlas

GATES = [{"id": gate["id"], "argv": gate["argv"]} for gate in atlas()["verification_policy"]["done_set"]]


def _git(tree: Path, *args: str) -> None:
    who = ("-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "core.hooksPath=/dev/null")
    subprocess.run(["git", *who, *args], cwd=tree, check=True, capture_output=True, timeout=60)


def _origin(folder: Path) -> Path:
    tree = folder / "origin"
    tree.mkdir()
    _git(tree, "init", "-q")
    for subject in ("one", "two"):
        _git(tree, "commit", "-q", "--allow-empty", "-m", subject)
    return tree


def _lacking(tree: Path) -> list[str]:
    return [need.id for need in preflight.missing(tree)]


def test_every_named_gate_is_declared() -> None:
    declared = {gate["id"] for gate in GATES}
    assert {gate for need in preflight.NEEDS for gate in need.gates} <= declared


def test_each_missing_need_holds_its_own_gates_and_no_other() -> None:
    with tempfile.TemporaryDirectory() as scratch, mock.patch.object(shutil, "which", return_value="/bin/x"):
        origin = _origin(Path(scratch))
        assert _lacking(origin) == [] and preflight.rows(GATES, origin) == {}
        clone = Path(scratch) / "clone"
        _git(Path(scratch), "clone", "-q", "--depth", "1", f"file://{origin}", str(clone))
        module = origin / preflight.NPM_MODULE
        module.mkdir(parents=True)
        (module / "package-lock.json").write_text("{}")
        for tree, need in ((clone, preflight.NEEDS[0]), (origin, preflight.NEEDS[1])):
            held = preflight.rows(GATES, tree)
            assert set(held) == set(need.gates), (need.id, sorted(held))
            assert all(row["verdict"] == "NOT RUN" and need.fix in row["why"] for row in held.values())
        with mock.patch.object(shutil, "which", return_value=None):
            assert _lacking(clone) == ["full_history", "ssh_keygen"]


def test_the_history_fix_repairs_a_shallow_clone() -> None:
    with tempfile.TemporaryDirectory() as scratch, mock.patch.object(shutil, "which", return_value="/bin/x"):
        clone = Path(scratch) / "clone"
        _git(Path(scratch), "clone", "-q", "--depth", "1", f"file://{_origin(Path(scratch))}", str(clone))
        preflight.repair(clone)
        assert _lacking(clone) == []


def test_the_hosted_gate_supplies_its_needs_before_it_verifies() -> None:
    workflow = (Path(__file__).resolve().parents[1] / ".github/workflows/headron-gate.yml").read_text(encoding="utf-8")
    npm = next(need.fix for need in preflight.NEEDS if need.id == "npm_packages")
    supply, checks = workflow.find(npm), workflow.find("scripts/verify.py")
    assert 0 <= supply < checks, "headron-gate.yml verifies before it supplies what the gates need"


def main() -> int:
    cases = (
        test_every_named_gate_is_declared,
        test_each_missing_need_holds_its_own_gates_and_no_other,
        test_the_history_fix_repairs_a_shallow_clone,
        test_the_hosted_gate_supplies_its_needs_before_it_verifies,
    )
    for case in cases:
        case()
    print(f"preflight_test: {len(cases)} cases, {len(preflight.NEEDS)} needs")
    return 0


if __name__ == "__main__":
    sys.exit(main())
