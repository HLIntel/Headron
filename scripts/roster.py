#!/usr/bin/env python3
"""instrument_roster: which scripts are instruments, and which instrument no gate reaches.

Split out of atlasinv.py at 3.31.0, which reached its line cap — a cap is never raised to fit new code.

TWO MEASUREMENTS EARNED THIS FILE. The list's denominator was `scripts/*.py`, an enumeration BY
SUFFIX, and a declared `.mjs` instrument sat OUTSIDE its own completeness check, so a
second non-Python script needed no row and nothing would have fired. And five instruments were
reachable by no gate and no invariant while not one of them said so anywhere — an unshipped arm reads
as covered, which is the shape this repository refuses in every other list.

BOTH LISTS ARE DERIVED, NOT TYPED. The scripts come from the directory by exclusion, so a new script
of any language is counted and fails loudly until declared. The reachable set is the transitive import
closure of the gates themselves plus every script a workflow names, so it cannot narrow by hand.

WHAT THIS DOES NOT PROVE. That a reached instrument is reached USEFULLY — only that a path to it
exists. The closure errs toward calling something reached, because over-counting hides a finding while
under-counting fires on correct code and gets the guard switched off.
"""

from __future__ import annotations

import functools
import sys
from pathlib import Path

import cipipeline
import orphans
from atlascore import ROOT, atlas, rel, text_of
from cidrift import workflow_files
from syntaxfacts import facts, imported


def instrument_scripts() -> list:
    """Every file under scripts/ that is a script, by EXCLUSION rather than by suffix.

    The suffix version excluded a declared `.mjs` instrument from its own completeness
    check — so a second non-Python script needed no row and nothing fired. Excluding declared data
    files instead means a new script of ANY language is counted and fails loudly until it is declared,
    and a new data file fails loudly until it is named with its reason. Loud both ways beats an
    extension list that silently stops looking (code-quality §8).
    """
    import dirscope  # noqa: PLC0415

    claimed = {
        str(spec.get("script")) for spec in (atlas().get("instruments") or {}).values() if isinstance(spec, dict)
    }
    excluded = set((atlas().get("instrument_roster") or {}).get("not_a_script") or {})
    # A GENERATED PER-DIRECTORY READ IS NOT AN UNDECLARED SCRIPT. Excluded by DERIVATION from
    # directory_scopes rather than by a typed row: a hand-written exclusion here would be a second
    # declaration of that list, and this file exists because the first version of this denominator
    # enumerated by suffix and stopped looking.
    generated = {ref.split("/", 1)[1] for ref in dirscope.generated_references() if ref.startswith("scripts/")}
    return sorted(
        p
        for p in (ROOT / "scripts").iterdir()
        if p.is_file()
        and not p.name.startswith(".")
        and p.name not in excluded
        and p.name not in generated
        and (rel(p) in claimed or not _held_elsewhere(p))
    )


def _held_elsewhere(path: Path) -> bool:
    """A test, a planted-fault table or a module nobody runs: orphans.py, mutants.py and the layers hold those."""
    if path.name.endswith(("_test.py", "_mutants.tsv")):
        return True
    return path.suffix == ".py" and "if __name__ ==" not in text_of(path)


def instrument_roster_errors() -> tuple[list[str], int, int]:
    """(errors, declared instruments resolving to a script here, scripts present) — both counts travel
    with the verdict, because refusing 0 of 0 and 0 of many print the same 0."""
    errors: list[str] = []
    instruments = atlas().get("instruments") or {}
    claimed = {str(spec.get("script")) for spec in instruments.values() if isinstance(spec, dict)}
    for name, spec in instruments.items():
        if not isinstance(spec, dict):
            errors.append(f"atlas.yaml/instruments/{name} is not a mapping")
            continue
        for field in ("script", "proves", "does_not_prove", "closed_by"):
            if not str(spec.get(field) or "").strip():
                errors.append(
                    f"instrument '{name}' leaves '{field}' empty — a limit with no owner "
                    "is the blind spot this list exists to make unrepresentable"
                )
    present = instrument_scripts()
    for path in present:
        if rel(path) not in claimed:
            errors.append(
                f"{rel(path)} is in the tree and named by no atlas.yaml/instruments entry "
                f"(declare it, or name it under instrument_roster/not_a_script with its reason)"
            )
    for excluded, reason in sorted(((atlas().get("instrument_roster") or {}).get("not_a_script") or {}).items()):
        if not str(reason or "").strip():
            errors.append(
                f"instrument_roster/not_a_script/{excluded} states no reason — an exemption "
                f"without its reason inline is a snooze button"
            )
    return errors, len(claimed & {rel(p) for p in present}), len(present)


@functools.lru_cache(maxsize=512)
def _import_candidates(text: str) -> frozenset[str]:
    """Every name one module could reach: static imports, and any string constant naming a file or stem.
    Cached by the module's TEXT, so a planted edit is a different key and can never read a stale answer."""
    # A SUBPROCESS NAMES ITS SCRIPT AS A STRING: a path built from parts, a bare module stem, or a path prefixed by a
    # checkout directory. Any constant naming a stem under scripts/ counts — this errs toward REACHED, the safe
    # direction: under-counting would fire on correct code.
    return frozenset({name.split(".")[0] for name in imported(text)}.union(facts(text).get("stems", ())))


def _import_closure(seeds: set[str]) -> set[str]:
    """Every module stem reachable from `seeds` by a static import, plus by a subprocess that names a
    script path. Derived from the syntax tree, never from a hand-written list, because a list of
    reachable modules narrows the moment one is added beside it. The scripts/ listing is read once."""
    scripts = ROOT / "scripts"
    present = {p.stem for p in scripts.glob("*.py")} | {p.stem for p in scripts.glob("*.mjs")}
    reached, frontier = set(seeds), list(seeds)
    while frontier:
        source = scripts / f"{frontier.pop()}.py"
        if not source.is_file():
            continue
        for name in (_import_candidates(text_of(source)) & present) - reached:
            reached.add(name)
            frontier.append(name)
    return reached


def instrument_reach_errors() -> list[str]:
    """Every instrument is reached by a gate or an invariant, or says here why it is not.

    MEASURED at 3.31.0: four of the declared instruments were reachable by neither, and not one of
    them said so anywhere — an unshipped arm reads as covered, which is the shape this repository
    refuses in every other list. The seeds are the gates themselves plus the scripts named in a
    workflow or a native CI step (scripts/cipipeline.py), so the closure is derived and cannot narrow by hand.
    """
    errors: list[str] = []
    policy = atlas().get("verification_policy") or {}
    seeds: set[str] = set()
    for gate in policy.get("done_set") or []:
        for token in (gate or {}).get("argv") or []:
            text = str(token)
            if text == orphans.RUN_REST:
                seeds.update(orphans.tests_left())
            if text.startswith("scripts/"):
                seeds.add(text.rsplit("/", 1)[-1].rsplit(".", 1)[0])
    native = [step.run for job in cipipeline.JOBS for step in job.steps]
    for text in [text_of(workflow) for workflow in workflow_files(ROOT)] + native:
        for line in text.splitlines():
            for word in line.replace("'", " ").replace('"', " ").split():
                # A WORKFLOW MAY PREFIX A CHECKOUT DIRECTORY: `.atlas-checkout/scripts/atlasci.py` is
                # the same instrument as `scripts/atlasci.py`, and requiring the prefix missed it.
                if "scripts/" in word and word.endswith((".py", ".mjs")):
                    seeds.add(word.rsplit("/", 1)[-1].rsplit(".", 1)[0])
    if not seeds:
        return [
            "instrument reachability found no seed gate or workflow at all — an empty closure "
            "would report every instrument as unreached, which is a broken probe, not a finding"
        ]
    reached = _import_closure(seeds)
    declared = dict((atlas().get("instrument_roster") or {}).get("unreached") or {})
    for name, spec in sorted((atlas().get("instruments") or {}).items()):
        script = str((spec or {}).get("script") or "")
        if not script.startswith("scripts/"):
            continue
        stem, base = script.rsplit("/", 1)[-1].rsplit(".", 1)[0], script.rsplit("/", 1)[-1]
        if stem in reached or base in declared:
            continue
        errors.append(
            f"instrument '{name}' ({script}) is reached by no gate and no invariant, and "
            f"instrument_roster/unreached does not say why — wire it, delete it, or declare "
            f"what it costs and what would run it"
        )
    for base, reason in sorted(declared.items()):
        stem = base.rsplit(".", 1)[0]
        if not str(reason or "").strip():
            errors.append(
                f"instrument_roster/unreached/{base} states no reason — an exemption without "
                f"its reason inline is a snooze button"
            )
        elif stem in seeds:
            # THE EXACT SEEDS, NOT THE INFERRED CLOSURE. A declared row goes stale when a GATE or a
            # WORKFLOW names the script — both exact. The closure is deliberately loose (any constant
            # naming a script counts), and at 3.31.0 that looseness read a planted suite's own mutation
            # STRING as evidence that a `.mjs` instrument was reached, so this check fired on a correct tree.
            # Loose is right for deciding an undeclared instrument is reached, because over-counting
            # hides a finding; it is wrong for retiring a declared row, because it invents one.
            errors.append(
                f"instrument_roster/unreached names {base}, which a gate or workflow now "
                f"names directly — remove the row, or the next genuinely unreached "
                f"instrument hides behind it"
            )
    return errors


def main() -> int:
    """Both verdicts with both coverages, because 0 of 0 and 0 of many print the same 0."""
    roster, named, present = instrument_roster_errors()
    reach = instrument_reach_errors()
    for line in roster + reach:
        print(f"- {line}")
    declared = len((atlas().get("instrument_roster") or {}).get("unreached") or {})
    print(
        f"{named} of {present} script(s) under scripts/ are declared instruments; "
        f"{declared} declared unreached with a reason"
    )
    return 1 if roster or reach else 0


if __name__ == "__main__":
    if {"-h", "--help"} & set(sys.argv[1:]):  # a script with no parser would RUN on --help
        print((__doc__ or sys.argv[0]).strip())
        sys.exit(0)
    sys.exit(main())
