#!/usr/bin/env python3
"""forbidden_calls_are_refused: "no module outside X may call Y" is a declared ROW, not a function.

WHY (3.31.0). Three guards in this tree were the same guard: the bare-sleep and YAML-bypass guards
measured 0.859 similar after AST normalisation, with the subprocess-timeout guard
at 0.67 (measured at 3.31.0, by difflib over normalised syntax trees). Each walked a list of Python sources, skipped an owner file, and matched
`Call -> Attribute` on a `Name` in an alias set with `attr` in a name set. `allowed_duplicate_structures: 0`
missed all three because it requires AST IDENTITY, and these differed only in their literals.

Three copies of one rule is three places for it to drift, and the copies HAD drifted: one exempted
test harnesses by suffix, one exempted a single file, one exempted nothing; two swept `scripts/` and
`fuzz/`, the third only `scripts/`. Two constants that agree because someone typed the same digit
disagree the first time one is edited, and so do two copies of a predicate.

SO THE LOGIC LIVES ONCE AND THE RULES ARE DATA. A new "nothing may call X" rule is now a row in
atlas.yaml/forbidden_calls, reviewed like the declaration it is, and it cannot be added without a
planted case: `callshape.coverage` reports a row no case exercises and the planted suite fails on it, which is how the
denied_commands floor is already held.

WHAT IT DOES NOT PROVE. That the call is wrong at that line — only that it is reachable where the
declaration says it must not be. An exemption carries its reason in the ROW, never in this file, so
the reason travels with the rule instead of ageing in code nobody reads.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

from atlascore import ROOT, atlas, text_of
from syntaxfacts import facts


def rules() -> dict:
    """The declared rows. Empty is a defect, not a clean pass."""
    return dict(atlas().get("forbidden_calls") or {})


def _sources(roster: list) -> list:
    """Every Python source in the declared directories, sorted so findings are stable."""
    found = []
    for directory in roster or []:
        found += sorted((ROOT / str(directory)).glob("*.py"))
    return sorted(found)


def _row(rule: dict) -> tuple:
    """A row reduced to what the walk needs, so the declaration is read once and not per file."""
    return (
        {str(a) for a in rule.get("aliases") or []},
        {str(a) for a in rule.get("attrs") or []},
        str(rule.get("requires_keyword") or ""),
        int(rule.get("any_receiver_positional") or 0),
        bool(rule.get("any_receiver")),
    )


def covers(rule: dict, path: str) -> bool:
    """Whether a row judges this tree-relative path: a Python file directly in a list directory, not exempted,
    and one of `only_files` when the row names them.
    The call walk below and `reflex` both ask here, so a diff and a scan cannot disagree about one file."""
    where = Path(path)
    suffix = str(rule.get("exempt_suffix") or "")
    only = {str(name) for name in rule.get("only_files") or []}
    return (
        where.suffix == ".py"
        and str(where.parent) in {str(directory) for directory in rule.get("roster") or []}
        and (not only or where.name in only)
        and where.name not in {str(name) for name in rule.get("exempt_files") or []}
        and not (suffix and where.name.endswith(suffix))
    )


def matches(name: str, rule: dict) -> list[tuple[str, int]]:
    """(path, line) for every call this row forbids. Kept for callers that want one row's findings."""
    return findings({name: rule}).get(name, [])


def findings(rules_by_name: dict) -> dict[str, list[tuple[str, int]]]:
    """name -> [(path, line)] for every row, from ONE parse and ONE walk per file.

    MEASURED at 3.34.0: the per-row version parsed every source once per row — three rows, three full
    passes, 0.89s of a 4.37s contract run. The rows differ only in which names they match, and that is a
    set lookup on a node the walk already holds, so the file is parsed once, walked once, and every row
    is decided on the way past. The tree itself comes from the content-addressed cache, so an instrument
    that already parsed it does not parse it again.

    The AST is the identity, never a regular expression over the line: `subprocess.run(x, timeout=1)` and
    `subprocess.run(x)  # timeout=1` differ only in the tree.
    """
    prepared = {name: _row(rule) for name, rule in rules_by_name.items()}
    out: dict[str, list[tuple[str, int]]] = {name: [] for name in prepared}
    by_source: dict[str, set[str]] = {}
    for name, rule in rules_by_name.items():
        for source in _sources(rule.get("roster") or []):
            if covers(rule, str(source.relative_to(ROOT))):
                by_source.setdefault(str(source), set()).add(name)
    for path, names in sorted(by_source.items()):
        source = Path(path)
        try:
            text = text_of(source)
        except (OSError, UnicodeDecodeError):
            continue
        # A file that does not parse calls nothing here: that is the parse check's finding, never this one's.
        active = [(n, *prepared[n]) for n in names]
        for line, receiver, attr, positional, keywords in facts(text).get("calls", ()):
            if receiver is None:
                continue
            for name, aliases, attrs, needs, arity, anywhere in active:
                # `any_receiver_positional`: `path.replace(other)` names no module, so the shape is the identity.
                # str.replace takes two, so one positional and no keyword is never a string edit.
                # `any_receiver`: the method name alone is the identity, so `spec.read_text()` is caught whatever the name.
                by_shape = anywhere or (arity and positional == arity and not keywords)
                if attr not in attrs or not (receiver in aliases or by_shape):
                    continue
                if needs and needs in keywords:
                    continue  # the row forbids the call only when it OMITS this keyword
                out[name].append((str(source.relative_to(ROOT)), line))
    return out


# A forty-only object id, as text: shell and JSON hold these too, so no syntax tree reaches them. Forty hex with the
# optional twenty-four more is the one shape that names both formats. A bare slice of forty is NOT here: prose is
# clipped the same way, so `sha(value, 40)` and a slice stay review's to catch.
OID_LITERAL = re.compile(r"""0{40,}|["']0["']\s*\*\s*40\b|\{40\}(?!\(\??:?\[0-9a-f\]\{24\}\)\?)""")
OID_LITERAL_GLOBS = ("scripts/*.py", "fuzz/*.py", ".githooks/*", "tools/*.json")


def oid_literal_errors() -> list[str]:
    """object_ids_are_format_agnostic: five sites assumed SHA-1, and one refused every new branch under SHA-256 for the
    wrong reason. `gitobject.is_oid` and `absent` own the shape; shell, which cannot import them, tests for all zeros."""
    errors = []
    for pattern in OID_LITERAL_GLOBS:
        for path in sorted(ROOT.glob(pattern)):
            if path.name.endswith("_test.py"):
                continue
            try:
                lines = text_of(path).splitlines()
            except (OSError, UnicodeDecodeError):
                continue
            errors += [
                f"{path.relative_to(ROOT)}:{number} assumes a forty-character object id — "
                "use gitobject.is_oid or absent; an all-zero glob in shell"
                for number, line in enumerate(lines, 1)
                if OID_LITERAL.search(line)
            ]
    return errors


LISTS_NAMES = {"--name-only", "--name-status"}


def quoted_name_errors(source: str, where: str) -> list[str]:
    """A git argv that lists file names asks for them as they are: `-z`, or core.quotePath off.

    FOUND FOUR TIMES in one tree: git quotes a name with a non-ASCII letter, so the guard on deleted tests, the commit
    hook and a landing's gate list each read a path that does not exist, and passed. `ls-tree` is left out: every
    call here asks about one declared path."""
    return [
        f"{where}:{line} lists file names as git quotes them — pass -z and split on NUL"
        for line, given in facts(source).get("argv", ())
        if LISTS_NAMES & set(given) and not {"-z", "core.quotePath=off", "ls-tree"} & set(given)
    ]


def forbidden_call_errors() -> list[str]:
    """forbidden_calls_are_refused — every declared row, over the list the row itself names."""
    errors: list[str] = []
    for path in sorted((ROOT / "scripts").glob("*.py")):
        if not path.name.endswith("_test.py"):
            errors += quoted_name_errors(text_of(path), str(path.relative_to(ROOT)))
    declared = rules()
    hits = findings(declared) if declared else {}
    if not declared:
        return [
            "forbidden_calls declares no row at all — three rules were folded into this table, "
            "so an empty one means the declaration was lost, not that the tree is clean"
        ]
    for name, rule in sorted(declared.items()):
        if not (rule.get("aliases") and rule.get("attrs") and rule.get("roster")):
            errors.append(
                f"forbidden_calls/{name} must name aliases, attrs and a list; a row "
                f"missing any of them matches nothing and reads as enforcement"
            )
            continue
        if (rule.get("exempt_files") or rule.get("exempt_suffix")) and not rule.get("exempt_reason"):
            errors.append(
                f"forbidden_calls/{name} exempts something and states no exempt_reason — "
                f"an exemption without its reason inline is a snooze button"
            )
        missing = [
            f
            for f in rule.get("only_files") or []
            if not any((ROOT / str(d) / str(f)).is_file() for d in rule.get("roster") or [])
        ]
        if missing:
            errors.append(
                f"forbidden_calls/{name} names only_files {missing} that no list directory holds — "
                f"a row narrowed to a file that is not there covers nothing and reads as enforcement"
            )
        errors += [
            f"{path}:{line} {rule.get('message') or f'is forbidden by forbidden_calls/{name}'}"
            for path, line in (hits.get(name) or [])
        ]
    return errors


def blind_skips() -> list[tuple[str, str, int]]:
    """(file, function, line) for every guard that answers a MISSING input with a clean result.

    A guard is a hard-invariant check (`_inv_*`) or an error list (`*_errors`). Test harnesses are out
    of scope: a plant that skips is plantcheck's finding, and a harness skip is not a verdict.
    """
    found: list[tuple[str, str, int]] = []
    for source in _sources(["scripts"]):
        if source.name.endswith("_test.py"):
            continue
        found += [
            (source.name, name, line)
            for name, line in facts(text_of(source)).get("skips", ())
            if name.startswith("_inv_") or name.endswith("_errors")
        ]
    return sorted(found)


def blind_skip_errors() -> list[str]:
    """guards_see_their_input — a guard that skips a missing input names who refuses the absence.

    A check that `continue`s past a file that is not there prints exactly what it prints when the
    file is there and clean, so deleting the input turns the guard into a pass. The skip is kept only
    where atlas.yaml/absent_input_owners names the function that DOES refuse the absence, resolved
    against the tree, or states why absence is the valid state.
    """
    from agentpolicy import _resolves  # noqa: PLC0415 — agentpolicy imports nothing from here

    owners = dict(atlas().get("absent_input_owners") or {})
    errors: list[str] = []
    hits = blind_skips()
    for key in sorted(set(owners) - {f"{f}:{fn}" for f, fn, _ in hits}):
        errors.append(
            f"absent_input_owners/{key} names a skip that is no longer in the tree — a stale "
            f"exemption waits for the next guard to borrow it"
        )
    for file, function, line in hits:
        row = owners.get(f"{file}:{function}")
        if not isinstance(row, dict) or not str(row.get("reason") or "").strip():
            errors.append(
                f"scripts/{file}:{line} {function} passes when its input is missing — refuse the "
                f"absence, or name its owner in atlas.yaml/absent_input_owners with a reason"
            )
        elif row.get("owned_by") and not _resolves(str(row["owned_by"])):
            errors.append(
                f"absent_input_owners/{file}:{function} is owned_by {row['owned_by']}, which is "
                f"not in this tree — a skip whose owner is gone is a blind pass again"
            )
    return errors


def coverage() -> str:
    """The list size beside the refusal count: 0 of 0 and 0 of many print the same 0."""
    declared = rules()
    swept = {
        s
        for rule in declared.values()
        for s in _sources(rule.get("roster") or [])
        if covers(rule, str(s.relative_to(ROOT)))
    }
    return f"{len(declared)} forbidden-call row(s) over {len(swept)} Python source(s)"


def main() -> int:
    errors = forbidden_call_errors()
    for line in errors:
        print(f"- {line}")
    print(coverage())
    return 1 if errors else 0


if __name__ == "__main__":
    if {"-h", "--help"} & set(sys.argv[1:]):  # a script with no parser would RUN on --help
        print((__doc__ or sys.argv[0]).strip())
        sys.exit(0)
    sys.exit(main())
