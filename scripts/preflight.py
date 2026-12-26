#!/usr/bin/env python3
"""What this clone lacks, found before the first gate: a gate that cannot pass here is NOT RUN with its fix, not a FAIL.

A shallow clone, packages never installed and a missing ssh-keygen each used to surface minutes into a verify, inside
a gate, as a failure that blamed the change. `verify.py` reads `rows` first and starts only the gates that can answer.

  python scripts/preflight.py          exit 0 nothing missing, 2 something is
  python scripts/preflight.py --fix    run the fixes that change only this clone, then look again

proves: each need below holds in this clone, and every gate it names is a declared one
does_not_prove: that an installed package is the locked version, or that a gate has no other need
closed_by: preflight_test.py, which removes each need in a scratch repository
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path
from typing import NamedTuple

from atlascore import ROOT, git_run

NPM_MODULE = "integrations/obsidian"
FIX_TIMEOUT_S = 600


class Need(NamedTuple):
    id: str
    gates: tuple[str, ...]
    absent: Callable[[Path], bool]
    fix: str
    repairs_here: bool  # the fix changes only this clone, so --fix may run it


def shallow(tree: Path) -> bool:
    return git_run(tree, "rev-parse", "--is-shallow-repository", timeout=120).stdout.strip() != "false"


def _unpackaged(tree: Path) -> bool:
    module = tree / NPM_MODULE
    return (module / "package-lock.json").is_file() and not (module / "node_modules/.package-lock.json").is_file()


NEEDS = (
    Need("full_history", ("contract", "planted_suite", "published_surface"), shallow, "git fetch --unshallow", True),
    Need("npm_packages", ("own_enforcement",), _unpackaged, f"npm ci --prefix {NPM_MODULE}", True),
    Need(
        "ssh_keygen",
        ("own_enforcement", "planted_suite"),
        lambda _tree: shutil.which("ssh-keygen") is None,
        "install OpenSSH's client, which provides ssh-keygen",
        False,
    ),
)


def missing(tree: Path) -> list[Need]:
    return [need for need in NEEDS if need.absent(tree)]


def rows(gates: list[dict], tree: Path) -> dict[str, dict]:
    """{gate id: its NOT RUN row} for each gate here that a missing need would fail."""
    held: dict[str, dict] = {}
    for need in missing(tree):
        for gate in gates:
            if gate["id"] in need.gates and gate["id"] not in held:
                held[str(gate["id"])] = {
                    "id": gate["id"],
                    "argv": gate["argv"],
                    "mutates": bool(gate.get("mutates")),
                    "machine_dependent": bool(gate.get("machine_dependent")),
                    "verdict": "NOT RUN",
                    "why": f"this clone lacks {need.id}: {need.fix}",
                    "reason_code": "missing_need",
                }
    return held


def hooks_row(root: Path | None = None) -> dict:
    """THE HOOKS ARE ACTIVE OR THIS ROW SAYS SO. `.githooks/pre-push` refuses a bare branch push and
    the tracked pre-commit runs the fast steps, but git reads them only when core.hooksPath names that
    directory. Unset, a bare push passes silently in this clone. A missing hook or a non-executable one is
    the same silence, so both are FAIL. Machine dependent: the setting is per clone, shared by its worktrees."""
    root = root or Path.cwd()
    configured = git_run(root, "config", "--get", "core.hooksPath", timeout=60).stdout.strip()
    problems = [] if configured == ".githooks" else [f"core.hooksPath is {configured or 'unset'}, not .githooks"]
    problems += [
        f"{name} is missing or not executable"
        for name in ("pre-push", "pre-commit")
        if not (root / ".githooks" / name).is_file() or not os.access(root / ".githooks" / name, os.X_OK)
    ]
    return {
        "id": "hooks_active",
        "argv": ["git", "config", "--get", "core.hooksPath"],
        "mutates": False,
        "machine_dependent": True,
        "verdict": "FAIL" if problems else "PASS",
        "calls": 1,
        "why": (
            (" ; ".join(problems) + " — activate with: git config core.hooksPath .githooks")
            if problems
            else "core.hooksPath is .githooks; pre-push and pre-commit are executable"
        )[:160],
    }


def repair(tree: Path) -> None:
    for need in missing(tree):
        if need.repairs_here:
            print(f"preflight: {need.fix}", flush=True)
            try:
                subprocess.run(need.fix.split(), cwd=tree, check=False, timeout=FIX_TIMEOUT_S)  # noqa: S603
            except (OSError, subprocess.TimeoutExpired) as exc:
                print(f"preflight: the fix did not finish ({exc})", file=sys.stderr)


def main(argv: list[str]) -> int:
    if {"-h", "--help"} & set(argv):
        print((__doc__ or "").strip())
        return 0
    if set(argv) - {"--fix"}:
        raise SystemExit("usage: python scripts/preflight.py [--fix]")
    if "--fix" in argv:
        repair(ROOT)
    left = missing(ROOT)
    for need in left:
        print(f"preflight: lacks {need.id}, so {', '.join(need.gates)} cannot run: {need.fix}")
    print(f"preflight: {len(NEEDS) - len(left)}/{len(NEEDS)} needs met")
    return 2 if left else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
