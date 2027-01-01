#!/usr/bin/env python3
"""What a diff takes away from enforcement, read as DATA from both commits, judged by the base's copy.

WHY (3.65.0). Every gate here ran from the commit under review: `verify.py`, the atlas invariants, the case
pins in testgroups, the hooks. So one diff could drop an `enforced_by` reference, delete the test that
plants the defect, lower the case pin that would have noticed, and pass every gate it had just edited.
That is the shape the agent literature measures, not a hypothetical: agents edit the evaluator, delete
failing tests and remove the defence a test was failing on (RewardHackingAgents, ImpossibleBench,
SpecGuard). A rule the change under review can rewrite is a suggestion.

  python scripts/weakening.py --base <ref> [--head <ref>]

reads atlas.yaml and scripts/testgroups.py at each ref with `git show` and compares them. It NEVER imports
or runs the head's code: the head is the thing being judged, so it is parsed (the strict loader, ast), never
executed. The workflow that runs this checks out the BASE and fetches the head as objects only, so a
pull request cannot edit the copy that judges it. The CI step copies the BASE's weakening.py, atlascore.py and its two parts
to a scratch directory and runs them there; a hosted pull_request_target workflow is the maintainer's call.

A finding is one of:
  enforcer/<section>/<row>/<ref>   a row lost an enforced_by reference
  row/<section>/<row>              a row that named an enforcer is gone
  pin/<name>                       a case pin went DOWN (cases were removed, not moved)
  deleted/<path>                   a test, mutant, hook or workflow file was deleted or renamed unguarded, or the pattern file itself
  step/<name>                      a CI step scripts/cipipeline.py declared is gone, this one included
  pattern/<kind>/<entry>           the head's tools/weakening.json dropped or changed an entry the base had

WHAT COUNTS AS ENFORCEMENT IS DATA: tools/weakening.json names the atlas sections, the case pins and the
guarded-file patterns (each a full-match regex). It is read at the BASE with `git show`, never from beside
this script: CI copies only weakening.py, atlascore.py and its two parts to the judge directory, so a file found by __file__
would be missing there, and a copy read from the head would let the diff choose what counts. A pattern file
that is missing at base, is not JSON, has an unknown or missing key, an empty list or a regex that does not
compile is NOT RUN, never "nothing to guard".

A WEAKENING CAN BE DELIBERATE, SO IT IS DECLARED, NEVER SILENT. A commit in base..head may carry a trailer
`Weakens: <finding> — <reason>`; a finding named with a reason is printed as DECLARED and passes. The
trailer is visibility, not permission: a reviewer reads it in the pull request. What enforces is that the
base's copy of this script, not the diff's, is the one that runs.

Exit 0 nothing undeclared, 1 an undeclared weakening, 2 NOT RUN (a ref that does not resolve, an atlas
that does not parse). WHAT IT DOES NOT SEE: a guard made weaker by editing its body while every name,
file and pin stays — that is what the planted suites and their pins catch, run from the base's checkout.
"""

from __future__ import annotations

import argparse
import ast
import json
import re
import sys
from pathlib import Path

from atlascore import git_run, parsed_python, strict_yaml, walked, worktree

PATTERNS = "tools/weakening.json"
KINDS = ("sections", "pins", "guarded_files")
TRAILER = re.compile(r"^Weakens:\s*(\S+)\s+(?:[—-]+\s*)?((?=.*\w)\S.*)$", re.M)


class NotRun(Exception):
    """A ref or file this check needs did not answer; reported as NOT RUN, never as clean."""


def _git(root: Path, *args: str) -> str:
    done = git_run(None, "-C", str(root), *args, errors="replace", timeout=60)
    if done.returncode:
        raise NotRun(f"git {' '.join(args)}: {done.stderr.strip()[:200]}")
    return done.stdout


def _caller() -> Path:
    try:
        return worktree()
    except ValueError as error:
        raise NotRun(str(error)) from error


def _rules_at(root: Path, base: str) -> dict:
    """The base's own pattern file. A repository that has none is told so: nothing here can judge it."""
    _git(root, "rev-parse", "--verify", "--quiet", f"{base}^{{commit}}")
    if not _git(root, "ls-tree", "--name-only", base, "--", PATTERNS).strip():
        raise NotRun(
            f"{root} has no {PATTERNS} at {base}, so it names no enforcement for this check to guard; "
            "`headron review` reads what any repository's change breaks"
        )
    return patterns(_show(root, base, PATTERNS))


def _show(root: Path, ref: str, path: str) -> str:
    return _git(root, "show", f"{ref}:{path}")


def _tree(text: str, where: str) -> ast.Module:
    """The head's Python as data. A file that does not parse is NOT RUN: unknown is never read as empty."""
    tree = parsed_python(text, where)
    if tree is None:
        raise NotRun(f"{where} does not parse")
    return tree


def _unique_keys(pairs: list[tuple[str, object]]) -> dict[str, object]:
    keys = [key for key, _ in pairs]
    if len(keys) != len(set(keys)):
        raise NotRun(f"{PATTERNS} repeats a key: {sorted({k for k in keys if keys.count(k) > 1})}")
    return dict(pairs)


def _names(value: object, where: str) -> list[str]:
    if not isinstance(value, list) or not value or not all(isinstance(v, str) and v for v in value):
        raise NotRun(f"{where} must be a non-empty list of non-empty strings")
    if len(value) != len(set(value)):
        raise NotRun(f"{where} repeats an entry")
    return value


def patterns(text: str) -> dict:
    """tools/weakening.json validated: {sections, pins, guarded_files {name: compiled full-match regex}}.
    Anything malformed is NOT RUN: a pattern list that does not load never reads as nothing to guard."""
    try:
        data = json.loads(text, object_pairs_hook=_unique_keys)
    except ValueError as error:
        raise NotRun(f"{PATTERNS} is not JSON: {str(error)[:160]}") from error
    if not isinstance(data, dict) or set(data) != set(KINDS):
        found = sorted(data) if isinstance(data, dict) else type(data).__name__
        raise NotRun(f"{PATTERNS} must hold exactly {list(KINDS)}, has {found}")
    files = data["guarded_files"]
    if not isinstance(files, dict) or not files:
        raise NotRun(f"{PATTERNS} guarded_files must be a non-empty object of name -> regex")
    compiled = {}
    for name, rx in files.items():
        if not name or not isinstance(rx, str) or not rx:
            raise NotRun(f"{PATTERNS} guarded_files/{name or '?'} must be a non-empty regex string")
        try:
            compiled[name] = re.compile(rx)
        except re.error as error:
            raise NotRun(f"{PATTERNS} guarded_files/{name} does not compile: {error}") from error
    return {
        "sections": _names(data["sections"], f"{PATTERNS} sections"),
        "pins": _names(data["pins"], f"{PATTERNS} pins"),
        "guarded_files": compiled,
    }


def entries(rules: dict) -> set[str]:
    """Every entry as `<kind>/<entry>`; a guarded-file pattern is named with its regex, so editing one drops it."""
    out = {f"sections/{name}" for name in rules["sections"]} | {f"pins/{name}" for name in rules["pins"]}
    return out | {f"guarded_files/{name}={rx.pattern}" for name, rx in rules["guarded_files"].items()}


def _dropped_patterns(root: Path, base: str, head: str, rules: dict) -> list[str]:
    """What the head's pattern file no longer guards. A head without the file deleted it; one that does not
    load is NOT RUN, never an empty list."""
    if not _git(root, "ls-tree", "--name-only", head, "--", PATTERNS).strip():
        return [f"deleted/{PATTERNS}"]
    theirs = entries(patterns(_show(root, head, PATTERNS)))
    return [f"pattern/{entry.split('=', 1)[0]}" for entry in sorted(entries(rules) - theirs)]


def _table(data: dict, section: str) -> object:
    """A section path such as `agent_policy/controls`, walked one mapping at a time."""
    node: object = data
    for part in section.split("/"):
        node = node.get(part) if isinstance(node, dict) else None
    return node


def enforcers(atlas_text: str, sections: list[str]) -> dict[str, set[str]]:
    """`<section>/<row>` -> its enforced_by references, for every row that names one."""
    try:
        data = strict_yaml(atlas_text, "atlas.yaml") or {}
    except Exception as error:  # noqa: BLE001 — any parse failure is NOT RUN, never clean
        raise NotRun(f"atlas.yaml does not parse: {str(error)[:160]}") from error
    out: dict[str, set[str]] = {}
    for section in sections:
        rows = _table(data, section)
        for row, spec in (rows if isinstance(rows, dict) else {}).items():
            refs = (spec or {}).get("enforced_by") if isinstance(spec, dict) else None
            refs = [refs] if isinstance(refs, str) else list(refs or [])
            if refs:
                out[f"{section}/{row}"] = {str(ref).split(",")[0].strip() for ref in refs}
    return out


def pins(testgroups_text: str, names: list[str]) -> dict[str, int]:
    """Each case pin's total, read with ast: the head's module is data here, never imported."""
    found: dict[str, int] = {}
    for node in _tree(testgroups_text, "scripts/testgroups.py").body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            name = node.targets[0].id
            if name in names:
                value = ast.literal_eval(node.value)
                value = value.values() if isinstance(value, dict) else value
                found[name] = value if isinstance(value, int) else sum(value)
    return found


def steps(cipipeline_text: str) -> set[str]:
    """The name of every `Step("<name>", ...)` the pipeline declares, read with ast, never imported."""
    return {
        node.args[0].value
        for node in walked(_tree(cipipeline_text, "scripts/cipipeline.py"))
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id == "Step"
        and node.args
        and isinstance(node.args[0], ast.Constant)
        and isinstance(node.args[0].value, str)
    }


def _steps_at(root: Path, ref: str) -> set[str]:
    try:
        text = _show(root, ref, "scripts/cipipeline.py")
    except NotRun:
        return set()  # no pipeline at this ref: a base without one has no step to lose
    return steps(text)  # a pipeline that does not parse is NOT RUN, never "no steps"


def _lost_files(root: Path, base: str, head: str, guarded: list[re.Pattern[str]]) -> list[str]:
    """Guarded paths the head deleted, or renamed to a path nothing guards. NUL-split: a name with a space or a
    non-ASCII letter comes back quoted or in pieces otherwise, and matches no guard."""
    fields = iter(_git(root, "diff", "--name-status", "-M", "-z", "--diff-filter=DR", base, head).split("\0"))
    lost = []
    for status in fields:
        if not status:
            continue
        path, kept = next(fields), next(fields) if status.startswith("R") else None
        if any(rx.fullmatch(path) for rx in guarded) and not (kept and any(rx.fullmatch(kept) for rx in guarded)):
            lost.append(path)
    return lost


def findings(root: Path, base: str, head: str) -> list[str]:
    """Every enforcement the head has that the base had more of. A space in a path or a step's name is written %20,
    so a `Weakens:` trailer, which ends the finding at a space, can name it."""
    rules = _rules_at(root, base)  # the BASE decides what counts; never the head, never __file__
    out = _dropped_patterns(root, base, head, rules)
    sections = rules["sections"]
    ours = enforcers(_show(root, base, "atlas.yaml"), sections)
    theirs = enforcers(_show(root, head, "atlas.yaml"), sections)
    for key, refs in sorted(ours.items()):
        if key not in theirs:
            out.append(f"row/{key}")
            continue
        # A MOVE IS NOT A REMOVAL (measured on main: knowledge.resume became knowledgecli.resume in a
        # compaction). A dropped reference whose function the row still names under another module moved.
        kept = {ref.rsplit(".", 1)[-1] for ref in theirs[key] - refs}
        out += [f"enforcer/{key}/{ref}" for ref in sorted(refs - theirs[key]) if ref.rsplit(".", 1)[-1] not in kept]
    names = rules["pins"]
    before = pins(_show(root, base, "scripts/testgroups.py"), names)
    after = pins(_show(root, head, "scripts/testgroups.py"), names)
    out += [f"pin/{name}" for name in names if name in before and after.get(name, 0) < before[name]]
    # THE STEP THAT RUNS THIS CHECK IS ITSELF A FINDING TO DROP: without it, one diff deletes the step and
    # nothing reports that the judge stopped running.
    out += [f"step/{name}" for name in sorted(_steps_at(root, base) - _steps_at(root, head))]
    out += [f"deleted/{path}" for path in _lost_files(root, base, head, list(rules["guarded_files"].values()))]
    return [re.sub(r"\s", lambda space: f"%{ord(space[0]):02X}", item) for item in out]


def declared(root: Path, base: str, head: str) -> dict[str, str]:
    """`Weakens:` trailers in base..head, finding -> reason. A trailer with no reason declares nothing."""
    return dict(TRAILER.findall(_git(root, "log", "--format=%B", f"{base}..{head}")))


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--base", required=True)
    parser.add_argument("--head", default="HEAD")
    parser.add_argument("--root", type=Path, help="the repository to judge; the one you stand in when not given")
    args = parser.parse_args(argv)
    try:
        # NEVER THE TREE THIS FILE IS INSTALLED IN: that default compared the installed atlas with itself, so every
        # other repository read "0 finding(s)" about a change nobody had looked at.
        root = args.root or _caller()
        found, reasons = findings(root, args.base, args.head), declared(root, args.base, args.head)
    except NotRun as error:
        print(f"weakening: NOT RUN — {error}")
        return 2
    undeclared = [item for item in found if item not in reasons]
    for item in found:
        print(
            f"{'DECLARED' if item in reasons else 'WEAKENS'}  {item}"
            + (f"  ({reasons[item]})" if item in reasons else "")
        )
    print(f"weakening: {len(found)} finding(s), {len(undeclared)} undeclared, {args.base}..{args.head}")
    if undeclared:
        print(
            "  each needs a commit trailer `Weakens: <finding> — <reason>`, read by the reviewer, or the enforcement back"
        )
    return 1 if undeclared else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
