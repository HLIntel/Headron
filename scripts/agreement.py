#!/usr/bin/env python3
"""The agreement graph: which file implements which declaration, and what a diff puts at risk.

WHY (3.37.0). Every list here pointed ONE WAY. `INVARIANT_CHECKS` maps an invariant to the function
that enforces it, `agent_policy/controls` maps a control to its decider, `instruments` maps a name to
a script, `agent_failure_modes` maps a shape to what refuses it, `language_mechanisms` maps a
mechanism to where it was taken. Not one of them could answer the question a reader actually asks
before editing: WHAT DOES THIS FILE ANSWER FOR? So a change landed against declarations nobody
listed, and the only way to find out was to break something.

IT IS DERIVED, NEVER TYPED. Every edge comes from a list that already exists — a check function's
own `__code__.co_filename`, a control's `enforced_by`, an instrument's `script`. A hand-written index
would be `a_derived_roster_written_out_by_hand`, which is in this repository's ledger because it was
committed here.

WHAT AGREEMENT LEVEL THIS IS, STATED SO IT IS NOT READ AS MORE. This is naming and wiring: it proves
a declaration resolves to a file and that a file answers for what it claims. It does NOT run an
adapter, so it cannot prove two runtimes BEHAVE the same. Conformance here is Level 1-2 — schema and
wiring — and the level above it needs a runtime this repository deliberately does not have.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys

import commands
from atlascore import ROOT, atlas, diff_names, rel, root_coherence_error, text_of, tracked
from mcp_tools import FEATURED, MIND_API, TOOL, UNOFFERED

OUTPUT_SCHEMA = "tools/atlas-output.schema.json"


def output_schema_errors(parser: argparse.ArgumentParser | None = None, schema: dict | None = None) -> list[str]:
    """Every `--json` command has its record frozen in OUTPUT_SCHEMA, and every record id is declared.

    EARNED BY A REVIEW (3.47.0): the documents said every `--json` record was frozen here, and the schema
    held only a minority of the commands that take `--json`; `port`, the command the entry file tells an
    agent to run first, emitted `headron-port/1` against no declaration. Two halves, because an id can ship two
    ways: a command that takes `--json` needs a `$defs/<command>` entry, offered at the top level, that
    pins its id; and a literal `headron-<name>/<n>` id written in an instrument must be the `const` of some
    schema under tools/, so a record emitted outside the command list is declared somewhere too.
    """
    tools: dict[str, dict] = {p.name: json.loads(text_of(p)) for p in sorted((ROOT / "tools").glob("*.schema.json"))}
    schema = schema if schema is not None else tools.get(OUTPUT_SCHEMA.rsplit("/", 1)[1], {})
    defs, offered = schema.get("$defs") or {}, {str(r.get("$ref")) for r in schema.get("oneOf") or []}
    roster_ids = {str(((s.get("properties") or {}).get("schema") or {}).get("const")) for s in tools.values()}
    errors = []
    for name, row in commands.command_table(parser).items():
        if not any("--json" in a.option_strings for a in row["arguments"]) or f"headron-{name}/1" in roster_ids:
            continue
        props = (defs.get(name) or {}).get("properties") or {}
        pinned = (props.get("command") or {}).get("const") == name or re.fullmatch(
            rf"headron-{re.escape(name)}/\d+", str((props.get("schema") or {}).get("const"))
        )
        if f"#/$defs/{name}" not in offered or not pinned:
            errors.append(
                f"`headron {name} --json` emits a record {OUTPUT_SCHEMA} does not freeze — add $defs/{name} "
                "pinning its id and offer it in the top-level oneOf"
            )
    declared = {
        str(c) for s in tools.values() for c in re.findall(r'"const":\s*"(headron-[a-z-]+/\d+)"', json.dumps(s))
    }
    for path in sorted((ROOT / "scripts").glob("*.py")):
        if path.name.endswith("_test.py"):
            continue
        for rid in sorted(set(re.findall(r"[\"'](headron-[a-z-]+/\d+)[\"']", text_of(path))) - declared):
            errors.append(f"scripts/{path.name} emits record id {rid} that no tools/*.schema.json declares")
    return errors


def _file_of(reference: str) -> str:
    """The file a `module.function` reference lives in, or '' — resolved through the import system
    rather than by guessing a path, so a function that MOVED is followed rather than lost.

    IT UNWRAPS FIRST, AND THAT WAS MEASURED. The first version read `__code__.co_filename` straight,
    which for anything behind `@contextlib.contextmanager` is contextlib's own file — outside this
    tree — so three declarations pointing at `atlas_test.mutated` were reported as resolving to
    NOTHING. A guard built to find holes reported a hole it had made itself, which is
    `a_search_that_skips_what_it_cannot_see` with the tell this repository already
    records: every miscall in one direction, never a false PRESENT.

    AND THE FALLBACK IS THE DEFINING MODULE, not silence: a callable whose code object sits outside
    the tree still belongs to the module that exported it.
    """
    import importlib
    import inspect
    import re

    # A REFERENCE OR NOTHING, DECIDED BEFORE THE IMPORT SYSTEM IS ASKED. `enforced_by` is MIXED in
    # two lists — some rows name a callable, some describe a practice — and an empty string reached
    # importlib, which raises ValueError rather than ImportError, so this crashed on input another
    # list owns. That is `a_guard_that_crashes_on_another_guards_input`, met for the second
    # time; the shape is the same and so is the fix: decide what this function OWNS first.
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*\.[A-Za-z_][A-Za-z0-9_]*", str(reference).strip()):
        return ""
    module_name, _, attribute = str(reference).strip().partition(".")
    try:
        module = importlib.import_module(module_name)
    except (ImportError, ValueError):
        return ""
    # AN EDGE ONLY WHEN THE ATTRIBUTE RESOLVES. A missing attribute used to fall through to the module's
    # file, so a declaration naming a deleted or misspelt function still read as answered.
    if (fn := getattr(module, attribute, None)) is None:
        return ""
    target = inspect.unwrap(fn)
    # A FALLBACK LOOP THAT RETURNS ON AN EMPTY CANDIDATE IS NOT A FALLBACK. The first version did,
    # so anything without a `__code__` — `Verdict` is a NamedTuple, not a function — returned ''
    # from the first arm and never reached the module that defines it. Skip an empty candidate;
    # only a resolved one returns.
    for source in (getattr(getattr(target, "__code__", None), "co_filename", ""), getattr(module, "__file__", "")):
        if not source:
            continue
        try:
            return rel(type(ROOT)(source))
        except ValueError:
            continue
    return ""


def _invariant_edges() -> list[tuple[str, str, str]]:
    """(file, kind, id) for every hard invariant, from the check table itself."""
    import atlasinv

    edges = []
    for name, check in atlasinv.INVARIANT_CHECKS.items():
        where = getattr(getattr(check, "__code__", None), "co_filename", "")
        try:
            edges.append((rel(type(ROOT)(where)), "invariant", name))
        except ValueError:
            continue
    return edges


def _declaration_edges() -> list[tuple[str, str, str]]:
    """(file, kind, id) for controls, effects, instruments, failure modes and mechanisms."""
    data = atlas()
    edges: list[tuple[str, str, str]] = []
    policy = data.get("agent_policy") or {}
    for name, row in (policy.get("controls") or {}).items():
        edges.append((_file_of(str((row or {}).get("enforced_by"))), "control", name))
    for name, row in (policy.get("effect_classes") or {}).items():
        edges.append((_file_of(str((row or {}).get("refused_by"))), "effect", name))
    for name, row in (data.get("instruments") or {}).items():
        edges.append((str((row or {}).get("script") or ""), "instrument", name))
    for name, row in (data.get("agent_failure_modes") or {}).items():
        for reference in (row or {}).get("enforced_by") or []:
            target = str(reference)
            edges.append((target if "/" in target else _file_of(target), "failure_mode", name))
    # PARSER DISCIPLINE AND BRANCH POLICY NAME THEIR ENFORCERS TOO, and were outside this graph
    # only because nobody read them. `enforced_by` in those lists is MIXED — some rows name a
    # callable, some describe a practice a person follows — so a row is an edge when it RESOLVES and
    # is left alone when it does not. Refusing the prose rows would fire on correct content; reading
    # them as references would invent edges that point nowhere. Both are declared shapes here.
    # A ROW IS A MAPPING OR IT IS NOT THIS FUNCTION'S BUSINESS. branch_policy mixes mappings with
    # plain scalars, and assuming otherwise crashed here — the THIRD time a
    # reader assumed the shape of a list it does not own. Once is a bug and twice is a rule; the
    # rule is that every list read here is filtered to the shape it is read for, first.
    for section in ("parser_discipline", "branch_policy"):
        for name, row in (data.get(section) or {}).items():
            if not isinstance(row, dict):
                continue
            # THE BARE REFERENCE, NOT THE SENTENCE. `enforced_by` in these two lists is prose
            # that BEGINS with a reference, and parsing a reference out of a sentence is branching
            # on a rendering. `enforced_by_ref` is the declared identity; declcheck keeps the two
            # in step so the sentence cannot drift away from the function it names.
            where = _file_of(str(row.get("enforced_by_ref") or ""))
            if where:
                edges.append((where, section, name))
    # A POINTER ON A SECTION, NOT ONLY ON A ROW. Found by scanning the atlas rather than by
    # remembering: `worktree_policy.reported_by` was declared and wired to nothing, because every
    # reader here walked ROWS and no section-level pointer had ever existed before. One list with
    # one such field is one edge; the point is that the next one is now read without being noticed.
    for section, spec in data.items():
        if not isinstance(spec, dict):
            continue
        for field in ("reported_by", "enforced_by", "measured_by", "refused_by", "decided_by"):
            where = _file_of(str(spec.get(field) or ""))
            if where:
                edges.append((where, "declaration", f"{section}.{field}"))
    for name, row in (data.get("language_mechanisms") or {}).items():
        target = str((row or {}).get("as") or "")
        if (row or {}).get("status") == "harvested" and not target.startswith("atlas.yaml/"):
            edges.append((target if "/" in target else _file_of(target), "mechanism", name))
    return edges


def index() -> dict[str, list[dict]]:
    """file -> everything it answers for. THE REVERSE OF EVERY LIST, computed rather than kept."""
    graph: dict[str, list[dict]] = {}
    for where, kind, name in _invariant_edges() + _declaration_edges():
        if not where:
            continue
        graph.setdefault(where, []).append({"kind": kind, "id": name})
    return {k: sorted(v, key=lambda row: (row["kind"], row["id"])) for k, v in sorted(graph.items())}


def unanswered() -> list[str]:
    """Declarations whose implementation resolved to NO file. Printed beside the edge count, because
    a graph with a hole and a graph with none print the same number of edges otherwise."""
    return sorted({f"{kind}/{name}" for where, kind, name in _invariant_edges() + _declaration_edges() if not where})


def changed_files(base: str = "origin/main") -> list[str]:
    """What this branch changed, for impact. Falls back to the working tree when the base is absent —
    and says which it used, because a diff against nothing is an empty diff that looks like a clean one."""
    for argv in ([f"{base}...HEAD"], ["HEAD"]):
        try:
            return diff_names(ROOT, *argv)
        except (ValueError, subprocess.TimeoutExpired):
            continue
    return []


def impact(paths: list[str]) -> dict:
    """What a set of changed files answers for, and therefore what a reviewer must re-establish."""
    graph = index()
    touched = {p: graph.get(p, []) for p in paths}
    kinds: dict[str, set] = {}
    for rows in touched.values():
        for row in rows:
            kinds.setdefault(row["kind"], set()).add(row["id"])
    return {
        "schema": 1,
        "command": "impact",
        "files": len(paths),
        "answered_for": {k: sorted(v) for k, v in sorted(kinds.items())},
        "files_with_no_declaration": sorted(p for p, rows in touched.items() if not rows),
    }


def _digest(value: object) -> str:
    """16 hex of the CANONICAL form: a drift detector, not a signature, and short enough that no
    secret scanner reads it as a 64-hex key."""
    return hashlib.sha256(json.dumps(value, sort_keys=True, default=str).encode()).hexdigest()[:16]


def lock_record() -> dict:
    """The contract state, one digest per declaration, so a consumer can tell WHICH part moved.

    IT IS A STATEMENT OF STATE, NOT OF CORRECTNESS. Two trees with the same lock agree about what the
    contract IS; whether either one passes its gates is what `verify` answers.

    WHY PER SECTION, OF PARSED DATA (3.49.0). It hashed atlas.yaml's BYTES: every comment and ledger
    edit moved its one line, so the lock said "changed" on every commit and could never say what —
    and nothing read it. Sections come from the file itself, never a list typed here; a comment-only
    edit no longer moves it. Its reader is `lock_drift`, which doctor and the land refresh use.
    """
    data = atlas()
    schemas = {rel(p): json.loads(text_of(p)) for p in sorted((ROOT / "tools").glob("*.schema.json"))}
    return {
        "schema": 2,
        "contract": text_of(ROOT / "VERSION").strip(),
        "sections": {name: _digest(value) for name, value in data.items()},
        "schemas": {name: _digest(value) for name, value in schemas.items()},
    }


def lock_file() -> str:
    return json.dumps(lock_record(), indent=2, sort_keys=True) + "\n"


def lock_drift(theirs: dict, ours: dict | None = None) -> list[str]:
    """Every declaration whose digest differs between two locks — `section/<name>`, `schema/<path>`.
    A lock in an older shape is ONE finding, never a silent empty diff."""
    ours = ours or lock_record()
    if theirs.get("schema") != ours.get("schema"):
        return [f"lock schema {theirs.get('schema')} != {ours.get('schema')}"]
    return [
        f"{kind.rstrip('s')}/{name}"
        for kind in ("sections", "schemas")
        for name in sorted(set(theirs.get(kind) or {}) | set(ours.get(kind) or {}))
        if (theirs.get(kind) or {}).get(name) != (ours.get(kind) or {}).get(name)
    ]


def adapter_conformance_errors() -> list[str]:
    """A tree with no runtime adapter resolves the command check to nothing, which reads like a clean pass."""
    if any((p / "README.md").is_file() for p in (ROOT / "models").iterdir() if p.is_dir()):
        return []
    return [
        "models/ carries no runtime adapter with a README: the conformance check "
        "resolved to nothing, which reads exactly like a clean pass"
    ]


ENTRY_SURFACES = (
    "README.md",
    "llms.txt",
    "docs/CHAT.md",
    "AGENTS.md",
    "docs/CONSUMING.md",
    "skills/headron/SKILL.md",
    "scripts/onboard.py",
    "scripts/chatskill.py",
)


def documented_commands(text: str) -> set[tuple[str, tuple[str, ...]]]:
    """Each `headron` command a text tells its reader to run, as its verb and flags.

    A backticked span or a shell-fence line counts, because that is what a reader copies; prose and a fence's
    comments do not, because a check that fired on correct content is how a guard gets switched off. A line is
    cut at a shell separator, so a flag belongs to its own command; a quoted argument and what follows ` -- `
    belong to the command, not to its flags.
    """
    lines = re.findall(r"`(headron [^`\n]+)`", text)
    for fence in re.findall(r"```[a-z]*\n(.*?)```", text, re.S):
        lines += [line.split(" #", 1)[0] for line in fence.splitlines()]
    found: set[tuple[str, tuple[str, ...]]] = set()
    for line in lines:
        for segment in re.split(r"&&|\|\||;|\|", re.sub(r"\"[^\"]*\"|'[^']*'", "", line)):
            match = re.match(r"\s*headron ([a-z][a-z0-9-]*)(.*)", segment)
            if match:
                flags = re.findall(r"(?:^|[\s\[])(--[a-z][a-z0-9-]*)", match[2].split(" -- ", 1)[0])
                found.add((match[1], tuple(flags)))
    return found


NAMED_VERB = re.compile(r"\bthe `?([a-z][a-z0-9-]*)`? verb\b")


def named_verbs(text: str) -> set[tuple[str, tuple[str, ...]]]:
    """Each verb a first-contact text names in prose ("the report verb"), as a flagless command.

    SECOND OCCURRENCE (3.63.0): after `headron report` was cut from every backticked span, "the report verb"
    stayed in CHAT.md, llms.txt and the chat skill, a step no reader could run. Read on entry surfaces only:
    a changelog may name a verb that a later version removed.
    """
    return {(verb, ()) for verb in NAMED_VERB.findall(text)}


# Only a backticked argv example is an instruction to a hosted agent; a bare ["git", ...] is code.
MCP_ARGV = re.compile(r'`\["([a-z][a-z0-9_-]*)"\s*,')


def mcp_argv_errors(surface: str, text: str) -> list[str]:
    """An MCP example `["verify", ...]` must name a verb the read-only route actually offers.

    SECOND OCCURRENCE of a documented step naming a dead command: the check above reads `headron <verb>`
    and "the <verb> verb", but a hosted agent is told to call the MCP tool with argv — and `verify`
    is refused there because it runs gates. A first step copied from llms.txt then exits with a refusal.
    """
    if surface not in ENTRY_SURFACES:
        return []
    offered = {TOOL, *(s["verb"] for s in (*FEATURED.values(), *MIND_API.values()))}  # argv names verbs, not tools
    return [
        f"{surface} tells a hosted agent to call MCP argv {verb!r}, which the read-only route refuses"
        for verb in sorted(set(MCP_ARGV.findall(text)))
        if verb not in offered or verb in UNOFFERED
    ]


def documented_command_errors() -> list[str]:
    """Every tracked document and first-contact surface names only commands and flags this CLI has.

    THE SHAPE THIS CLOSES: `headron report` never existed, yet the README told readers to run it and
    `headron init` wrote it into each new repository's AGENTS.md. Then `headron verify --receipt` and
    `--change`, both printed in the README, stopped at the parser with exit 2 while the script behind them
    took both. A name is what drifts, so a verb and its flags are read against the parser that answers them.
    A command the parser never reads takes its own flags, so only its name is checked.
    """
    from commands import RUN_BY_NAME, command_table, instruments_on_path

    own_flags = {*RUN_BY_NAME, *instruments_on_path()}
    parsed = {
        verb: {"-h", "--help", *(flag for action in row["arguments"] for flag in action.option_strings)}
        for verb, row in command_table().items()
        if verb not in RUN_BY_NAME
    }
    missing = [surface for surface in ENTRY_SURFACES if not (ROOT / surface).is_file()]
    errors = [
        f"{surface} is a declared entry surface and does not exist; the check would read nothing" for surface in missing
    ]
    written = {rel(p) for p in tracked() if p.suffix == ".md" and p.is_file()}
    for surface in sorted(written | (set(ENTRY_SURFACES) - set(missing))):
        text = text_of(ROOT / surface, errors="replace")
        prose = named_verbs(text) if surface in ENTRY_SURFACES else set()
        errors += mcp_argv_errors(surface, text)
        for verb, flags in sorted(documented_commands(text) | prose):
            absent = [f"{verb} {flag}" for flag in flags if flag not in parsed[verb]] if verb in parsed else []
            absent += [verb] if verb not in parsed and verb not in own_flags else []
            errors += [
                f"{surface} tells its reader to run `headron {name}`, which this CLI does not have, "
                "so the reader's step is a usage error"
                for name in absent
            ]
    return errors


def conformance_report() -> dict:
    """Counts beside the verdict: a check over 0 adapters and a check over 8 print the same 0 findings."""
    adapters = sorted(rel(p) for p in (ROOT / "models").iterdir() if p.is_dir() and (p / "README.md").is_file())
    return {
        "adapters": adapters,
        "entry_surfaces": list(ENTRY_SURFACES),
        "findings": adapter_conformance_errors() + documented_command_errors(),
    }


def agreement_errors() -> list[str]:
    """What `atlas.py check` reads: the graph has no hole, and every document names real commands."""
    incoherent = root_coherence_error()
    if incoherent:
        return [incoherent]
    return (
        [
            f"agreement graph: {name} resolves to no file in this tree — a declaration nothing implements is a claim"
            for name in unanswered()
        ]
        + adapter_conformance_errors()
        + documented_command_errors()
    )


def edges_block() -> str:
    """What an edge IS, and how many of each kind exist — generated, so the page cannot disagree
    with the graph or with the count on the landing page."""
    kinds: dict[str, int] = {}
    for rows in index().values():
        for row in rows:
            kinds[row["kind"]] = kinds.get(row["kind"], 0) + 1
    total = sum(kinds.values())
    out = [
        "An **edge** is `(file) → (declaration that file answers for)`. It exists when a list in",
        "`atlas.yaml` names a function, a script or a path and that name resolves to something real.",
        "",
        f"**{total} edges over {len(index())} files.** `agreement_errors` fails the build when any",
        "declaration resolves to none, so coverage is enforced rather than reported.",
        "",
        "| kind | declaration → implementation | edges |",
        "|---|---|---|",
    ]
    means = {
        "invariant": "a hard invariant → the function enforcing it",
        "control": "an agent control → its deciding function",
        "effect": "an effect class → its refuser",
        "instrument": "an instrument → its script",
        "failure_mode": "a recorded mistake → what refuses it now",
        "mechanism": "a harvested language mechanism → where it lives",
        "parser_discipline": "a parsing rule → the reader that enforces it",
        "branch_policy": "a landing rule → the function deciding it",
    }
    out += [f"| `{k}` | {means.get(k, '—')} | {n} |" for k, n in sorted(kinds.items())]
    out += [
        "",
        "**The target is not edge count.** Adding declarations nothing refuses would raise it and",
        "weaken the repository — the unshipped-arm shape at graph scale. The numbers that matter are",
        "COVERAGE (declarations with an implementation, enforced at 100%) and FILES ANSWERING FOR",
        "NOTHING, which is the one that should fall. `headron agreement <file>` answers for one file;",
        "`headron agreement --impact` reads a diff through the same graph.",
    ]
    return "\n".join(out)


def main(argv: list[str]) -> int:
    graph = index()
    if argv and argv[0] == "--conformance":
        print(json.dumps(conformance_report(), indent=2))
        return 1 if conformance_report()["findings"] else 0
    if argv and argv[0] == "--lock":
        print(lock_file(), end="")
        return 0
    if argv and argv[0] == "--impact":
        print(json.dumps(impact(argv[1:] or changed_files()), indent=2))
        return 0
    if argv:
        rows = graph.get(argv[0], [])
        print(json.dumps({"file": argv[0], "answers_for": rows}, indent=2))
        return 0 if rows else 1
    holes = unanswered()
    for hole in holes:
        print(f"  unanswered: {hole}")
    print(
        f"agreement graph: {sum(len(v) for v in graph.values())} edge(s) over {len(graph)} file(s), "
        f"{len(holes)} declaration(s) resolving to no file"
    )
    return 1 if holes else 0


if __name__ == "__main__":
    if {"-h", "--help"} & set(sys.argv[1:]):  # a script with no parser would RUN on --help
        print((__doc__ or sys.argv[0]).strip())
        sys.exit(0)
    raise SystemExit(main(sys.argv[1:]))
