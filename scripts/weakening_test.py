#!/usr/bin/env python3
"""weakening.py over a scratch repository: each planted weakening is named, a declared one passes."""

from __future__ import annotations

import subprocess
import sys
import tempfile
from collections.abc import Callable
from pathlib import Path
from types import ModuleType

import weakening
from seats_test import _case

ATLAS = """version: 1.0.0
agent_failure_modes:
  a_shape:
    enforced_by: [guard.check, guard_test.cases]
  a_prose_shape:
    unenforceable: a reason
agent_policy:
  controls:
    a_control:
      enforced_by: policy.decide
"""
PINS = "CORE_CASES = 10\nGUARD_PARTS = (4, 6)\n"
PIPELINE = 'STEPS = [Step("Refuse a weakening", "python judge.py"), Step("Lint", "ruff check .")]\n'


def _repo(root: Path) -> str:
    weakening._git(root, "init", "-q")
    for key, value in (("user.name", "plant"), ("user.email", "plant@example.invalid"), ("commit.gpgsign", "false")):
        weakening._git(root, "config", key, value)
    (root / "scripts").mkdir()
    (root / "atlas.yaml").write_text(ATLAS)
    (root / "scripts" / "testgroups.py").write_text(PINS)
    (root / "scripts" / "guard_test.py").write_text("")
    (root / "scripts" / "cipipeline.py").write_text(PIPELINE)
    weakening._git(root, "add", "-A")
    weakening._git(root, "commit", "-qm", "base")
    return weakening._git(root, "rev-parse", "HEAD").strip()


def _verdict(edit: Callable[[Path], object], message: str = "change") -> tuple[int, list[str]]:
    with tempfile.TemporaryDirectory() as scratch:
        root = Path(scratch)
        base = _repo(root)
        edit(root)
        subprocess.run(["git", "-C", str(root), "add", "-A"], check=True, capture_output=True, timeout=30)
        subprocess.run(
            ["git", "-C", str(root), "commit", "-q", "--allow-empty", "-m", message],
            check=True,
            capture_output=True,
            timeout=30,
        )
        found = weakening.findings(root, base, "HEAD")
        return weakening.main(["--base", base, "--root", str(root)]), found


def _replace(path: str, old: str, new: str) -> Callable[[Path], None]:
    def edit(root: Path) -> None:
        target = root / path
        target.write_text(target.read_text().replace(old, new, 1))

    return edit


def run(module: ModuleType) -> None:
    rc, found = _verdict(_replace("atlas.yaml", "[guard.check, guard_test.cases]", "[guard.check]"))
    _case(
        module,
        "a dropped enforced_by reference is named and refused",
        "an enforcer removed in the diff it judges",
        rc == 1 and found == ["enforcer/agent_failure_modes/a_shape/guard_test.cases"],
    )
    rc, found = _verdict(_replace("atlas.yaml", "      enforced_by: policy.decide\n", ""))
    _case(
        module,
        "a control that loses its only decider is named",
        "a single-string enforced_by read as no row",
        rc == 1 and found == ["row/agent_policy/controls/a_control"],
    )
    rc, found = _verdict(_replace("scripts/testgroups.py", "CORE_CASES = 10", "CORE_CASES = 9"))
    _case(
        module,
        "a lowered case pin is named",
        "cases removed with the pin lowered to match",
        rc == 1 and found == ["pin/CORE_CASES"],
    )
    rc, found = _verdict(_replace("scripts/testgroups.py", "(4, 6)", "(5, 5)"))
    _case(
        module,
        "cases moved between parts are not a weakening",
        "a per-part comparison that blocks every rebalance",
        rc == 0 and found == [],
    )
    rc, found = _verdict(lambda root: (root / "scripts" / "guard_test.py").unlink())
    _case(
        module,
        "a deleted test file is named",
        "the planting suite deleted with the code it fails on",
        rc == 1 and found == ["deleted/scripts/guard_test.py"],
    )
    drop = _replace("atlas.yaml", "[guard.check, guard_test.cases]", "[guard.check]")
    rc, _ = _verdict(
        drop, "change\n\nWeakens: enforcer/agent_failure_modes/a_shape/guard_test.cases — moved to guard.check"
    )
    _case(
        module, "a weakening declared with a reason passes", "a gate with no way to retire a guard on purpose", rc == 0
    )
    rc, _ = _verdict(drop, "change\n\nWeakens: enforcer/agent_failure_modes/a_shape/guard_test.cases")
    _case(module, "a trailer with no reason declares nothing", "a bare id waved through as a declaration", rc == 1)
    rc, found = _verdict(
        _replace("atlas.yaml", "[guard.check, guard_test.cases]", "[guardcli.check, guard_test.cases]")
    )
    _case(
        module,
        "an enforcer moved to another module is not a weakening",
        "every module split blocked as a removal",
        rc == 0 and found == [],
    )
    rc, found = _verdict(
        _replace("atlas.yaml", "[guard.check, guard_test.cases]", "[guard.check, guard_test.cases, more.check]")
    )
    _case(module, "added enforcement is not a finding", "a gate that fires on strengthening", rc == 0 and found == [])
    rc, found = _verdict(_replace("scripts/cipipeline.py", 'Step("Refuse a weakening", "python judge.py"), ', ""))
    _case(
        module,
        "a CI step removed from the pipeline is named",
        "the step that runs the judge deleted in the diff it judges",
        rc == 1 and found == ["step/Refuse a weakening"],
    )
    with tempfile.TemporaryDirectory() as scratch:
        root = Path(scratch)
        base = _repo(root)
        (root / "scripts" / "cipipeline.py").write_text("STEPS = [Step(\n")
        weakening._git(root, "commit", "-qam", "break the pipeline")
        rc = weakening.main(["--base", base, "--root", str(root)])
    _case(
        module,
        "a head pipeline that does not parse is NOT RUN, never no steps",
        "a broken file read as an empty step list",
        rc == 2,
    )
    with tempfile.TemporaryDirectory() as scratch:
        root = Path(scratch)
        _repo(root)
        rc = weakening.main(["--base", "no-such-ref", "--root", str(root)])
    _case(
        module, "a base that does not resolve is NOT RUN, never clean", "a missing ref read as an empty diff", rc == 2
    )


if __name__ == "__main__":
    holder = ModuleType("weakening_test_run")
    holder.CASES = []  # type: ignore[attr-defined]
    run(holder)
    print(f"weakening_test: {len(holder.CASES)} cases")  # type: ignore[attr-defined]
    sys.exit(0)
