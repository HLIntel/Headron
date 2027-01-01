#!/usr/bin/env python3
"""Directory scopes: what a PLACE in this repository is, what a change here must prove, and the
traps already met in it.

WHY (3.36.0). Routing had two axes and needed three. `headron route scripts/doctor.py` answers with a
language, a guide, a card and a manifest; `headron route scripts` answered `route: null,
resolved_by: none`. Every `.headron` program names `allowed_paths`, so every task already works in
terms of PLACES, and no place declared anything — the third axis was used everywhere and stated
nowhere.

AND THE LEDGER WAS GLOBAL WHEN THE TRAPS ARE LOCAL. `agent_failure_modes` records shapes actually
committed here, and an agent editing one directory had to read all of them or none of them. A trap
named where it bites is a trap that gets read; a list of every trap in the repository is a document.

NOTHING HERE IS NEW PROSE. `proves` names gates `verification_policy/done_set` already declares,
`never` names paths, and `traps` names keys of `agent_failure_modes` — each resolved against its own
list, so a scope that drifts from the tree fails the build rather than rotting quietly. Only `is`
is free text, and it is one sentence.

IT IS ESSENTIAL, NOT DOCUMENTATION. `contract_scope_errors` refuses a task contract whose
`allowed_paths` reach a scoped directory without carrying that scope's proofs and its forbidden
paths, and `headronlang.program_from_plan` fills both in — so a declared scope changes what a program
is allowed to be, which is the difference between a control and a README.

WHAT IT DOES NOT PROVE: that a scope is WISE, or that its trap list is complete. It proves every
name in it resolves, that every top-level directory has one, and that a contract working in a place
carries what that place declares.
"""

from __future__ import annotations

import functools
import posixpath
import re
import sys
from collections.abc import Iterable
from pathlib import Path

from atlascore import ROOT, atlas, known_labels, strict_yaml, text_of, tracked, worktree

# Precedence rules this ROUTER resolves. atlas.yaml declares six; four are resolved by the caller (an override, a
# project manifest, an issue label, the generic fallback) and naming them here keeps the difference legible instead of
# implied. atlascheck asserts this is a subset of the declared list, so a typo cannot invent a precedence level.
PRECEDENCE_IMPLEMENTED = ("shebang_interpreter", "artifact_extension", "project_manifest", "language_directory")


def scopes() -> dict:
    """atlas.yaml/directory_scopes — the one list of what a place is."""
    return atlas().get("directory_scopes") or {}


def tree_directories() -> list[str]:
    """Every top-level directory, FROM THE TREE. Derived rather than listed, so a directory added
    beside these fails loudly until it is scoped, instead of being silently unscoped."""
    # DOT-DIRECTORIES COUNT WHEN THEY ARE TRACKED, and leaving them out was a real hole: `.github`,
    # `.githooks`, `.vscode` and `.agent` are where the ENFORCEMENT lives, and `headron route
    # .vscode/tasks.json` answered with nothing at all. A cache directory is not tracked and so is not
    # counted — the git index decides, not a name.
    from atlascore import ls_files, tracked
    from atlascore import rel as _rel  # noqa: PLC0415

    rel = _rel
    # GITIGNORED DIRECTORIES DO NOT COUNT EITHER (3.51.0). Read off the disk, an install's leftover
    # `build/` failed the contract for every consumer of the runtime checkout; git lists what is tracked
    # or untracked-and-not-ignored, so a NEW directory still fails loudly until it is scoped.
    listed = ls_files(ROOT, flags=("--cached", "--others", "--exclude-standard", "--directory"))
    plain = {n.split("/", 1)[0] for n in listed if "/" in n and not n.startswith(".")} - {"__pycache__"}
    dotted = {rel(p).split("/", 1)[0] for p in tracked() if rel(p).startswith(".") and "/" in rel(p)}
    return sorted(plain | dotted)


def _canonical(path_value: str) -> str:
    """One spelling per place. `./scripts/x`, `scripts//x` and `scripts\\x` are `scripts/x`, and
    `examples/../scripts/x` is in `scripts`, not `examples`: read off the raw text, the scope was the
    first directory written rather than the place the path lands. A path that climbs out keeps its
    `..`, and no scope matches it."""
    folded = posixpath.normpath(str(path_value).replace("\\", "/").strip("/") or ".")
    return "" if folded == "." else folded


def _reaches(allow: str, prefix: str) -> bool:
    """Does an allowed path touch this prefix — as it, inside it, or containing it?"""
    allow, prefix = _canonical(allow), _canonical(prefix)
    return allow == prefix or prefix.startswith(allow + "/") or allow.startswith(prefix + "/")


def scope_for(path_value: str) -> tuple[str, dict]:
    """The DEEPEST declared scope containing this path, or ('', {}).

    Deepest rather than first: `languages/python` is more specific than `languages`, and a router
    that returned the shallower one would answer with the less useful of two true answers.
    """
    candidate, row = "", {}
    cleaned = _canonical(path_value)
    for name, spec in scopes().items():
        if (cleaned == name or cleaned.startswith(name + "/")) and len(name) > len(candidate):
            candidate, row = name, spec or {}
    return candidate, row


def page_of(name: str) -> str | None:
    """The page a place gets. A dot folder belongs to the tool that reads it, so it keeps its scope record and gets no page."""
    return None if name.startswith(".") else f"{name}/HEADRON.md"


def scope_record(path_value: str) -> dict | None:
    """The place a path works in, as the record `headron route` embeds. None when nothing covers it —
    an absent scope and an empty one are not the same answer, and only one of them is a finding."""
    name, row = scope_for(path_value)
    if not name:
        return None
    return {
        "name": name,
        "is": str(row.get("is") or ""),
        "label": str(row.get("label") or ""),
        "proves": [str(g) for g in row.get("proves") or []],
        "never": [str(p) for p in row.get("never") or []],
        "traps": [str(t) for t in row.get("traps") or []],
        "reference": page_of(name) or f"atlas.yaml/directory_scopes/{name}",
    }


def declaration_errors() -> list[str]:
    """Every scope says what its place is, and every directory in the tree has a scope.

    A list that does not measure itself against the tree narrows silently the moment a directory is
    added beside it (code-quality §8). A row pointing at nothing is refused by atlas.yaml/pointers.
    """
    errors: list[str] = []
    declared = scopes()
    gates = {str(g.get("id")) for g in (atlas().get("verification_policy") or {}).get("done_set") or []}
    traps = set(atlas().get("agent_failure_modes") or {})
    for name, row in declared.items():
        row = row or {}
        if not str(row.get("is") or "").strip():
            errors.append(
                f"directory_scopes/{name} says nothing about what the place IS — a scope "
                "with no subject is a gate list wearing a directory name"
            )
        for gate in row.get("proves") or []:
            if str(gate) not in gates:
                errors.append(
                    f"directory_scopes/{name}/proves names '{gate}', which "
                    "verification_policy/done_set does not declare"
                )
        for trap in row.get("traps") or []:
            if str(trap) not in traps:
                errors.append(
                    f"directory_scopes/{name}/traps names '{trap}', which "
                    "agent_failure_modes does not record — a trap nobody can look up"
                )
        label = str(row.get("label") or "")
        if label and label not in known_labels():
            errors.append(
                f"directory_scopes/{name}/label '{label}' is not in the label catalog — "
                "a label a program emits and no repository carries files nothing"
            )
        if not label:
            errors.append(
                f"directory_scopes/{name} carries no label, so a change here cannot be "
                "filed under the place it was made"
            )
    for directory in tree_directories():
        if directory not in declared:
            errors.append(
                f"{directory}/ is in the tree and no directory_scopes entry covers it — "
                "an unscoped place answers 'none' to every question asked about it"
            )
    return errors


def generated_references() -> set[str]:
    """The per-directory reads, DERIVED from the scopes rather than listed beside them.

    `a_derived_roster_written_out_by_hand` is a shape already committed here: the moment this set
    is typed into `generated_files` it is a second declaration of `directory_scopes`, free to
    disagree with it. It is computed in one place and read by the generator, by the equality check
    and by `never_writable`, so no contract can hand-edit a page the build rewrites.
    """
    return {page for name in scopes() if (page := page_of(name))}


def labels_for(contract: dict) -> list[str]:
    """The labels a program carries: its route, and the place every allowed path works in.

    Only labels the catalog already declares, and NOTHING inferred. A change class or a risk
    modifier could each be mapped to a `kind/` or `risk/` row by guessing, and a guessed label is
    the one a reader trusts and nobody set — so those are left out until a mapping is declared.
    """
    known = known_labels()
    found = set()
    route = str(contract.get("route") or "")
    if route and f"lang/{route}" in known:
        found.add(f"lang/{route}")
    for allow in contract.get("allowed_paths") or []:
        label = str((scope_for(str(allow))[1] or {}).get("label") or "")
        if label in known:
            found.add(label)
    return sorted(found)


def contract_scope_errors(contract: dict) -> list[str]:
    """A contract working in a place carries what that place declares. THIS is the reader.

    Without it a scope is a document, and a document nothing reads is the arm this repository
    refuses everywhere else: built, measured, and never wired.
    """
    errors: list[str] = []
    checks = {str(c) for c in (contract.get("acceptance") or {}).get("required_checks") or []}
    forbidden = [str(p) for p in contract.get("forbidden_paths") or []]
    for allow in (str(a) for a in contract.get("allowed_paths") or []):
        name, row = scope_for(allow)
        if not name:
            continue
        for gate in (row or {}).get("proves") or []:
            if str(gate) not in checks:
                errors.append(
                    f"contract.allowed_paths {allow!r} works in '{name}', which requires "
                    f"'{gate}' — acceptance.required_checks does not name it"
                )
        for prefix in (row or {}).get("never") or []:
            if _reaches(allow, str(prefix)) and not any(_reaches(f, str(prefix)) for f in forbidden):
                errors.append(
                    f"contract.allowed_paths {allow!r} reaches {prefix!r}, which '{name}' "
                    "declares must never be written, and forbidden_paths does not cover it"
                )
    return errors


def reference(name: str) -> str:
    """The generated per-directory read — the whole point being that it is GENERATED.

    A hand-written README per directory is N documents no gate can tell are wrong, which is why the
    obvious version of this idea is refused here. Every line below is composed from lists that
    already exist, so drift is a failed build rather than a stale page.
    """
    row = scopes().get(name) or {}
    modes = atlas().get("agent_failure_modes") or {}
    out = [f"# `{name}/` — what this place is", "", str(row.get("is") or ""), ""]
    out += ["## A change here proves", ""]
    out += [f"- `{gate}`" for gate in row.get("proves") or []] or ["- nothing beyond the repository floor"]
    if row.get("never"):
        out += ["", "## Never written by any task contract", ""]
        out += [f"- `{path_value}`" for path_value in row["never"]]
    out += ["", "## Traps already met here (ledger: `headron failures`)", ""]
    import knowledge  # noqa: PLC0415 — the ledger's success side, read where the trap is read

    for trap in row.get("traps") or []:
        out.append(f"- **{trap}** — {str((modes.get(trap) or {}).get('looks_like') or '').strip()}")
        out += [f"  - do: {' '.join(str(move.get('move') or '').split())}" for _, move in knowledge.moves_for(trap)[:1]]
    out += read_here(name)
    out += ["", f"Declared in `atlas.yaml/directory_scopes/{name}`; `headron route {name}` prints it as a record."]
    return "\n".join(out) + "\n"


@functools.lru_cache(maxsize=1)
def _docs_by_place(paths: tuple[Path, ...]) -> dict[str, list[Path]]:
    """Tracked Markdown bucketed by top-level place, ONCE per tracked set: `read_here` ran a
    `base in p.parents` sweep over every path for every place (#5, about 0.4s per check)."""
    out: dict[str, list[Path]] = {}
    for p in sorted(paths):
        parts = p.relative_to(ROOT).parts
        if p.suffix == ".md" and p.name != "HEADRON.md" and len(parts) > 1:
            out.setdefault(parts[0], []).append(p)
    return out


def read_here(name: str) -> list[str]:
    """THE SUBTREE'S DOCUMENTS, LINKED FROM ITS ENTRY (3.44.0). Every Markdown file directly in the place,
    and each subdirectory's own entry, so the flow root -> place -> file is generated rather than hoped for
    and `mdshape.flow_errors` has a path to walk. A subdirectory with no entry lists its files instead."""
    base = ROOT / name
    docs = _docs_by_place(tuple(tracked())).get(name, [])
    lines = [f"- [{p.name}]({p.name})" for p in docs if p.parent == base]
    for sub in sorted({p.relative_to(base).parts[0] for p in docs if p.parent != base}):
        inner = [p for p in docs if (base / sub) in p.parents]
        entry = next((base / sub / e for e in ("README.md", "INDEX.md") if base / sub / e in inner), None)
        lines += [
            f"- [{(q.relative_to(base)).as_posix()}]({(q.relative_to(base)).as_posix()})"
            for q in ([entry] if entry else inner)
        ]
    return (["", "## Read here", ""] + lines) if lines else []


def places_block() -> str:
    """Every place, linked. This exists so the per-directory reads are REACHED rather than exempted:
    an orphan rule answered with an exemption list is a rule answered by switching it off, and the
    exemption would itself be a derived list written out by hand."""
    rows = ["| place | label | proves | traps |", "|---|---|---|---|"]
    for name, row in sorted(scopes().items()):
        row = row or {}
        place = f"[`{name}/`](../{page})" if (page := page_of(name)) else f"`{name}/`"
        rows.append(
            f"| {place} | `{row.get('label')}` | "
            f"{', '.join(f'`{g}`' for g in row.get('proves') or [])} | "
            f"{len(row.get('traps') or [])} |"
        )
    return "\n".join(rows)


def consumer_pin() -> str | None:
    """The change class a consumer pins in its own `.atlas.yaml`, or None when it pins none (changeclass.infer_classes reads it too)."""
    pin = worktree() / ".atlas.yaml"
    if pin.is_file():
        declared = ((strict_yaml(text_of(pin), str(pin)) or {}).get("atlas") or {}).get("change_class")
        if declared:
            return str(declared)
    return None


def own(tree: Path | None) -> dict:
    """What another repository declares in its own `.atlas.yaml`; {} here, where that file is only the example."""
    path = (tree or worktree()) / ".atlas.yaml"
    if path.is_file() and path.resolve() != (ROOT / ".atlas.yaml").resolve():
        return strict_yaml(text_of(path), ".atlas.yaml") or {}
    return {}


def stack_tiers(tree: Path | None = None) -> dict:
    """atlas.yaml/stack_tiers, REPLACED by the tree's own `.atlas.yaml/stack_tiers` when it declares one."""
    return dict(own(tree).get("stack_tiers") or atlas().get("stack_tiers") or {})


def tier_of(rel: str, tiers: dict | None = None) -> str:
    """The layer a path belongs to: the first tier whose path pattern matches, then the first whose suffix does."""
    tiers = stack_tiers() if tiers is None else tiers
    for name in tiers:
        if any(re.search(p, rel) for p in (tiers[name] or {}).get("paths") or []):
            return name
    suffix = Path(rel).suffix
    return next((n for n, t in tiers.items() if suffix and suffix in ((t or {}).get("suffixes") or [])), "none")


SHARD_RULES = (
    ("core", ("atlas.yaml", "scripts/atlascore.py", "scripts/atlas.py", "scripts/agreement.py", "scripts/slot.py")),
    (
        "mind",
        ("scripts/mind.py", "scripts/mind_test.py", "scripts/pipeline.py", "scripts/decide.py", "scripts/reflex.py"),
    ),
    ("graph", ("scripts/graph.py", "scripts/edges.py")),
    ("retrieval", ("scripts/atlasindex.py", "scripts/sweep.py", "scripts/sweep_test.py", ".agent/index")),
    (
        "verification",
        (
            "scripts/verify.py",
            "scripts/enforce.py",
            "scripts/astshape.py",
            "scripts/mdshape.py",
            "scripts/branchstate.py",
        ),
    ),
)


SHARDS = ("core", "mind", "graph", "retrieval", "verification", "languages", "adapters", "docs")


def shard_of(rel: str) -> str:
    """The published search area of a file. FROZEN: Mind's route, `find` and `sweep` print these values to programs
    that match on them, so a new grouping gets its own field, as `layer` did. sweep_test holds the table."""
    rel = rel.replace("\\", "/")
    for shard_name, patterns in SHARD_RULES:
        if any(rel == p or rel.startswith(p) for p in patterns):
            return shard_name
    if rel.startswith("languages/") or rel.startswith("examples/"):
        return "languages"
    if (
        rel.startswith("models/")
        or rel.startswith("skills/")
        or rel.startswith(".agent/")
        or rel.startswith(".githooks/")
    ):
        return "adapters"
    if rel.startswith("docs/") or rel.endswith(".md"):
        return "docs"
    if rel.startswith("scripts/"):
        return "verification"
    return "core"


def layers(tree: Path) -> dict:
    """The layers `tree` declares, lowest first: atlas.yaml/layers in a checkout of this repository, a consumer's own
    `.atlas.yaml/layers` elsewhere, {} when it declares none. Headron's layers say nothing about another tree."""
    if (tree / "scripts" / "dirscope.py").is_file():
        return atlas().get("layers") or {}
    return own(tree).get("layers") or {}


def layer_of(rel: str, declared: dict | None = None) -> str:
    """The layer a file belongs to (atlas.yaml/layers unless `declared` is given), or `none` when none claims it."""
    rel = rel.replace("\\", "/")
    declared = (atlas().get("layers") or {}) if declared is None else declared
    if rel.startswith("scripts/") and rel.endswith(".py"):
        stem = rel[len("scripts/") : -len(".py")]
        for name, row in declared.items():
            if stem in (row.get("modules") or ()):
                return name
    return tier_of(rel, declared)


def layers_of(files: Iterable[str], declared: dict | None = None) -> tuple[str, ...]:
    """Every layer these files are in, lowest first: a change reaches as high as the layers above its lowest one."""
    declared = (atlas().get("layers") or {}) if declared is None else declared
    found = {layer_of(rel, declared) for rel in files}
    return tuple(name for name in declared if name in found)


def layer_gates(files: Iterable[str]) -> tuple[str, ...]:
    """The quick done-set gates a change to these files can break: each touched layer's own, and those of every module
    layer above a touched one, because only higher layers import it."""
    declared = atlas().get("layers") or {}
    touched = layers_of(files, declared)
    ranked = [name for name, row in declared.items() if row.get("modules")]
    lowest = next((at for at, name in enumerate(ranked) if name in touched), len(ranked))
    reached = [name for name in declared if name in touched or name in ranked[lowest:]]
    return tuple(dict.fromkeys(gate for name in reached for gate in declared[name].get("gates") or ()))


def layer_label(name: str, declared: dict | None = None) -> str:
    """A layer beside its symbol, as every reader prints it: one glance says how high in the stack a file is."""
    declared = (atlas().get("layers") or {}) if declared is None else declared
    return f"{(declared.get(name) or {}).get('symbol', '·')}{name}"


def main(argv: list[str]) -> int:
    if argv:
        import json

        record = scope_record(argv[0])
        print(json.dumps(record, indent=2) if record else f"no directory_scopes entry contains {argv[0]}")
        return 0 if record else 1
    problems = declaration_errors()
    for problem in problems:
        print(f"  {problem}")
    print(
        f"directory scopes: {len(scopes())} declared over {len(tree_directories())} directories, "
        f"{len(problems)} finding(s)"
    )
    return 1 if problems else 0


if __name__ == "__main__":
    if {"-h", "--help"} & set(sys.argv[1:]):  # a script with no parser would RUN on --help
        print((__doc__ or sys.argv[0]).strip())
        sys.exit(0)
    raise SystemExit(main(sys.argv[1:]))
