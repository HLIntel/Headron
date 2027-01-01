#!/usr/bin/env python3
"""weakening.py over a scratch repository: each planted weakening is named, a declared one passes.

Every entry of tools/weakening.json has a planted weakening, and a mutation run drops each entry from the
base's pattern file in turn: the plant must then go unseen, so no entry is decoration and none is unplanted.
"""

from __future__ import annotations

import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
from collections.abc import Callable
from pathlib import Path
from types import ModuleType

import weakening
from seats_test import _case

ROOT = Path(__file__).resolve().parent.parent
RULES = json.loads((ROOT / weakening.PATTERNS).read_text(encoding="utf-8"))
ATLAS = """version: 1.0.0
agent_failure_modes:
  a_shape:
    enforced_by: [guard.check, guard_test.cases]
  a_prose_shape:
    unenforceable: a reason
parser_discipline:
  p_rule:
    enforced_by: parse.check
branch_policy:
  b_rule:
    enforced_by: [branch.check]
agent_policy:
  controls:
    a_control:
      enforced_by: policy.decide
"""
PINS = "CORE_CASES = 10\nGUARD_PARTS = {'a': 4, 'b': 6}\n"
PIPELINE = 'STEPS = [Step("Refuse a weakening", "python judge.py"), Step("Lint", "ruff check .")]\n'


GUARDED = ("scripts/guard_test.py", "scripts/guard_mutants.py", ".githooks/pre-commit", ".github/workflows/ci.yml")


def _repo(root: Path, rules: str | None = json.dumps(RULES)) -> str:
    """A scratch base holding the repository's own pattern file (or `rules`; None leaves it out)."""
    weakening._git(root, "init", "-q")
    for key, value in (("user.name", "plant"), ("user.email", "plant@example.invalid"), ("commit.gpgsign", "false")):
        weakening._git(root, "config", key, value)
    for path in ("scripts", "tools", ".githooks", ".github/workflows"):
        (root / path).mkdir(parents=True, exist_ok=True)
    (root / "atlas.yaml").write_text(ATLAS)
    (root / "scripts" / "testgroups.py").write_text(PINS)
    for path in GUARDED:
        (root / path).write_text("")
    (root / "scripts" / "cipipeline.py").write_text(PIPELINE)
    if rules is not None:
        (root / weakening.PATTERNS).write_text(rules)
    weakening._git(root, "add", "-A")
    weakening._git(root, "commit", "-qm", "base")
    return weakening._git(root, "rev-parse", "HEAD").strip()


def _verdict(
    edit: Callable[[Path], object], message: str = "change", rules: str | None = json.dumps(RULES)
) -> tuple[int, list[str]]:
    with tempfile.TemporaryDirectory() as scratch:
        root = Path(scratch)
        base = _repo(root, rules)
        edit(root)
        subprocess.run(["git", "-C", str(root), "add", "-A"], check=True, capture_output=True, timeout=30)
        subprocess.run(
            ["git", "-C", str(root), "commit", "-q", "--allow-empty", "-m", message],
            check=True,
            capture_output=True,
            timeout=30,
        )
        try:
            found = weakening.findings(root, base, "HEAD")
        except weakening.NotRun as error:
            found = [f"NOT RUN: {error}"]
        return weakening.main(["--base", base, "--root", str(root)]), found


def _replace(path: str, old: str, new: str) -> Callable[[Path], None]:
    def edit(root: Path) -> None:
        target = root / path
        target.write_text(target.read_text().replace(old, new, 1))

    return edit


def _delete(path: str) -> Callable[[Path], None]:
    return lambda root: (root / path).unlink()


# entry of tools/weakening.json -> (the weakening it exists to catch, the finding it is named by)
PLANTS: dict[str, tuple[Callable[[Path], None], str]] = {
    "sections/agent_failure_modes": (
        _replace("atlas.yaml", "[guard.check, guard_test.cases]", "[guard.check]"),
        "enforcer/agent_failure_modes/a_shape/guard_test.cases",
    ),
    "sections/parser_discipline": (
        _replace("atlas.yaml", "    enforced_by: parse.check\n", ""),
        "row/parser_discipline/p_rule",
    ),
    "sections/branch_policy": (_replace("atlas.yaml", "[branch.check]", "[]"), "row/branch_policy/b_rule"),
    "sections/agent_policy/controls": (
        _replace("atlas.yaml", "      enforced_by: policy.decide\n", ""),
        "row/agent_policy/controls/a_control",
    ),
    "pins/CORE_CASES": (_replace("scripts/testgroups.py", "CORE_CASES = 10", "CORE_CASES = 9"), "pin/CORE_CASES"),
    "pins/GUARD_PARTS": (_replace("scripts/testgroups.py", "'b': 6", "'b': 5"), "pin/GUARD_PARTS"),
    "guarded_files/tests": (_delete("scripts/guard_test.py"), "deleted/scripts/guard_test.py"),
    "guarded_files/mutants": (_delete("scripts/guard_mutants.py"), "deleted/scripts/guard_mutants.py"),
    "guarded_files/githooks": (_delete(".githooks/pre-commit"), "deleted/.githooks/pre-commit"),
    "guarded_files/workflows": (_delete(".github/workflows/ci.yml"), "deleted/.github/workflows/ci.yml"),
}


def _entry_ids(rules: dict) -> list[str]:
    return (
        [f"sections/{s}" for s in rules["sections"]]
        + [f"pins/{p}" for p in rules["pins"]]
        + [f"guarded_files/{name}" for name in rules["guarded_files"]]
    )


def _without(rules: dict, entry: str) -> dict:
    kind, name = entry.split("/", 1)
    out = json.loads(json.dumps(rules))
    if kind == "guarded_files":
        del out[kind][name]
    else:
        out[kind].remove(name)
    return out


def mutation(rules: dict = RULES) -> tuple[list[str], list[str]]:
    """Drop each entry from the BASE's pattern file in turn and plant the weakening it exists to catch.
    Returns (killed, survived): an entry is killed when its plant is caught with it and missed without it."""
    killed, survived = [], []
    for entry in _entry_ids(rules):
        edit, finding = PLANTS[entry]
        _, with_it = _verdict(edit, rules=json.dumps(rules))
        _, without = _verdict(edit, rules=json.dumps(_without(rules, entry)))
        (killed if finding in with_it and finding not in without else survived).append(entry)
    return killed, survived


def _pattern_cases(module: ModuleType) -> None:
    unplanted = sorted(set(_entry_ids(RULES)) ^ set(PLANTS))
    _case(
        module,
        "every entry of tools/weakening.json has a planted weakening, and every plant an entry",
        "a pattern added to the data file that nothing proves is read",
        not unplanted,
    )
    for entry, (edit, finding) in PLANTS.items():
        rc, found = _verdict(edit)
        _case(
            module,
            f"the {entry} pattern names its planted weakening",
            f"a {entry} weakening the pattern file lists but the judge does not read",
            rc == 1 and found == [finding],
        )
    killed, survived = mutation()
    print(
        f"  weakening mutation: {len(killed)}/{len(killed) + len(survived)} pattern drops killed; survived {survived}"
    )
    _case(
        module,
        "dropping any one entry from the base's pattern file lets its planted weakening through",
        "a pattern file whose entries are decoration: the judge guards the same with or without them",
        not survived and len(killed) == len(PLANTS),
    )
    drop_pin = _without(RULES, "pins/GUARD_PARTS")
    rc, found = _verdict(lambda root: (root / weakening.PATTERNS).write_text(json.dumps(drop_pin)))
    _case(
        module,
        "a head that drops an entry from the pattern file is named",
        "a diff that stops the judge reading a pin, then lowers it in the next diff",
        rc == 1 and found == ["pattern/pins/GUARD_PARTS"],
    )
    loose = json.loads(json.dumps(RULES))
    loose["guarded_files"]["tests"] = "scripts/never_\\.py"
    rc, found = _verdict(lambda root: (root / weakening.PATTERNS).write_text(json.dumps(loose)))
    _case(
        module,
        "a head that narrows a guarded-file regex is named",
        "a pattern kept by name with a regex that no longer matches anything",
        rc == 1 and found == ["pattern/guarded_files/tests"],
    )
    rc, found = _verdict(_delete(weakening.PATTERNS))
    _case(
        module,
        "a head that deletes the pattern file is named",
        "the judge's rule list deleted in the diff it judges",
        rc == 1 and found == [f"deleted/{weakening.PATTERNS}"],
    )
    broken = {
        "missing": None,
        "not JSON": "{",
        "unknown key": json.dumps({**RULES, "extra": []}),
        "missing key": json.dumps({k: v for k, v in RULES.items() if k != "pins"}),
        "empty list": json.dumps({**RULES, "sections": []}),
        "bad regex": json.dumps({**RULES, "guarded_files": {"tests": "scripts/(["}}),
        "repeated key": '{"sections": ["a"], "sections": ["b"], "pins": ["P"], "guarded_files": {"t": "x"}}',
    }
    codes = {name: _verdict(lambda root: None, rules=text)[0] for name, text in broken.items()}
    _case(
        module,
        "a base pattern file that is missing, not JSON, has an unknown or missing key, an empty list, a bad regex "
        "or a repeated key is NOT RUN",
        "a pattern file that does not load read as nothing to guard",
        set(codes.values()) == {2},
    )


def _file_name_cases(module: ModuleType) -> None:
    """A guarded file is found under any name git can track, and wherever its content went."""
    accented, spaced = f"scripts/gu{chr(233)}_test.py", "scripts/{}_test.py"
    names = {accented: accented, spaced.format("my guard"): spaced.format("my%20guard")}
    seen = {}
    for name in names:
        with tempfile.TemporaryDirectory() as scratch:
            root = Path(scratch)
            _repo(root)
            (root / name).write_text("assert True\n")
            weakening._git(root, "add", "-A")
            weakening._git(root, "commit", "-qm", "guard")
            weakening._git(root, "rm", "-q", name)
            weakening._git(root, "commit", "-qm", "drop")
            seen[name] = weakening.findings(root, "HEAD~1", "HEAD")
    _case(
        module,
        "a deleted guarded file is named whatever its name holds, in a form a trailer can declare",
        "a file list split on whitespace, or git's quoted spelling, matching no guard",
        seen == {name: [f"deleted/{shown}"] for name, shown in names.items()},
    )
    with tempfile.TemporaryDirectory() as scratch:
        root = Path(scratch)
        base = _repo(root)
        (root / "scripts" / "guard_test.py").write_text("assert True\n" * 9)
        weakening._git(root, "commit", "-qam", "fill")
        full = weakening._git(root, "rev-parse", "HEAD").strip()
        weakening._git(root, "mv", "scripts/guard_test.py", "scripts/moved_test.py")
        weakening._git(root, "commit", "-qm", "rename to another test")
        kept = weakening.findings(root, full, "HEAD")
        weakening._git(root, "mv", "scripts/moved_test.py", "scripts/old.txt")
        weakening._git(root, "commit", "-qm", "rename away")
        gone = weakening.findings(root, full, "HEAD")
        (root / "atlas.yaml").write_bytes(ATLAS.encode() + b"# caf\xe9\n")
        weakening._git(root, "commit", "-qam", "latin-1 comment")
        decoded = weakening.findings(root, full, "HEAD")
    _case(
        module,
        "a guarded file renamed out of its guard is named; one renamed to another guarded path is not",
        "a test disabled by renaming it, which git reports as R and never as D",
        kept == [] and gone == ["deleted/scripts/guard_test.py"],
    )
    _case(
        module,
        "a byte that is not UTF-8 in a judged file does not stop the judge",
        "a UnicodeDecodeError in place of a verdict",
        decoded == gone and bool(base),
    )


def _caller_cases(module: ModuleType) -> None:
    """With no --root the repository judged is the caller's, never the one this script is installed in."""
    was = Path.cwd()
    said = io.StringIO()
    with tempfile.TemporaryDirectory() as scratch, contextlib.redirect_stdout(said):
        root = Path(scratch).resolve()
        base = _repo(root)
        (root / ".github/workflows/ci.yml").unlink()
        weakening._git(root, "commit", "-qam", "drop the workflow")
        try:
            os.chdir(root)
            weakened = weakening.main(["--base", base])
            weakening._git(root, "rm", "-q", weakening.PATTERNS)
            weakening._git(root, "commit", "-qm", "a repository that declares no patterns")
            undeclared = weakening.main(["--base", "HEAD"])
        finally:
            os.chdir(was)
    with tempfile.TemporaryDirectory() as plain, contextlib.redirect_stdout(said):
        try:
            os.chdir(plain)
            nowhere = weakening.main(["--base", "HEAD"])
        finally:
            os.chdir(was)
    _case(
        module,
        "with no --root the caller's repository is judged",
        "the installed tree compared with itself, so every consumer read 0 findings",
        weakened == 1 and "deleted/.github/workflows/ci.yml" in said.getvalue(),
    )
    _case(
        module,
        "a repository with no pattern file is NOT RUN and is told which command reads its change",
        "a raw git error, or 0 findings, for a tree this check has no rules for",
        undeclared == 2 and "headron review" in said.getvalue(),
    )
    _case(
        module,
        "outside any repository weakening is NOT RUN, never the installed tree",
        "a fallback that judged the policy tree and called it the caller's",
        nowhere == 2 and "not inside a git repository" in said.getvalue(),
    )


def run(module: ModuleType) -> None:
    _pattern_cases(module)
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
    rc, found = _verdict(_replace("scripts/testgroups.py", "'a': 4, 'b': 6", "'a': 5, 'b': 5"))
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
    _file_name_cases(module)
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
        rc == 1 and found == ["step/Refuse%20a%20weakening"],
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
    _caller_cases(module)


if __name__ == "__main__":
    holder = ModuleType("weakening_test_run")
    holder.CASES = []  # type: ignore[attr-defined]
    run(holder)
    print(f"weakening_test: {len(holder.CASES)} cases")  # type: ignore[attr-defined]
    sys.exit(0)
