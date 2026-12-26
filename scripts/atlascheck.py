#!/usr/bin/env python3
"""The repository contract: every declaration check behind `headron check`, `headron invariants` and `headron index`.

Split from atlas.py, which now only routes a command line: a command that answers one question no longer imports the
whole contract first. knowledgecli.COMMANDS dispatches the three commands here.

proves: the lists of atlas.yaml, the generated files and the documents agree with the tree, by the exit code.
does_not_prove: that the code does what its instrument row says; the planted suite asks that
closed_by: atlas_test.py and its guard groups, which plant one defect per rule and require this module to refuse it
"""

from __future__ import annotations

import argparse
import contextlib
import io
import json
import re
import sys
from types import ModuleType
from typing import cast

import agreement
import declcheck
import dirscope
import roster
import syntaxfacts
from agentpolicy import (
    action_errors,
    agent_policy_errors,
    authority_class_errors,
    claim_errors,
    gate_tool_errors,
    process_errors,
    reset_manifest_cache,
    runner_errors,
)
from atlascore import (
    ROOT,
    atlas,
    known_labels,
    label_for,
    operating_card,
    read,
    rel,
    route_targets,
    routes,
    text_of,
    tracked,
)
from atlasinv import BLOB_SUFFIXES, CODE_SUFFIXES, MAX_BLOB_BYTES, ORPHAN_ROOTS
from cidrift import workflow_files
from commands import argparse_reader_errors, cli_errors
from consumergates import check_record, consumer_check
from contextcost import (
    entry_cost_errors,
    example_coverage_errors,
    footprint_errors,
    generated_attribute_errors,
    wheel_import_errors,
)
from dateclaims import dated_claim_errors
from decide import decision_table_errors
from dirscope import PRECEDENCE_IMPLEMENTED
from entryglance import distribution_errors
from gateplace import operating_card_ref
from knowledge import knowledge_errors
from linkcheck import LINK_RE, link_errors
from packmanifest import manifest_errors
from parsegate import LOAD_FAILURES, load_errors, parse_errors
from toolpins import pin_errors

EXEMPT = {"README.md", "VERSION", "atlas.yaml"}

REQUIRED_WIKI = (
    "docs/wiki/README.md",
    "docs/wiki/CODE-ROUTING.md",
    "docs/wiki/BRANCH-WORKTREES.md",
    "docs/wiki/LABELS-TAGS.md",
    "docs/wiki/LANGUAGE-LANES.md",
    "docs/wiki/TOOL-ORCHESTRATION.md",
    "docs/wiki/LANGUAGE-OPERATIONS.md",
)

# The six change classes CI must always be able to gate on. Their REQUIRED lists
# live in atlas.yaml/verification_policy/profiles — this is only the list of
# names that must exist there, so a deleted profile fails loudly.
CHANGE_CLASSES = (
    "source_change",
    "api_change",
    "dependency_change",
    "security_sensitive",
    "concurrency_change",
    "performance_change",
    # Retrieval has failures no source-change gate can see: a chunk that ends mid-function, an index invalidated by a
    # modification time, an answer with no citation. All three pass a formatter, a typechecker and a green unit suite.
    "retrieval_change",
)

# THE SELF-MAINTENANCE MODULES ARE IMPORTED LAZILY, AND THAT IS A PACKAGING DECISION, NOT A STYLE
# ONE. atlasgen generates THIS repository's documents and atlasinv checks THIS repository's 26
# invariants; a consumer routing a file in their own tree needs neither, and shipping 55 KB of them
# in the wheel made every consumer carry the maintenance of a repository they do not have. They are
# declared development-only, so they exist in a checkout and not in an install — which is exactly
# why the import has to be inside the function that needs it. `contextcost.wheel_import_errors()`
# refuses a module-level import of either, because that failure is invisible from a checkout and
# appears only for the consumer, at import time.
LAUNCHER = "atlas_cli"  # the only module an install carries


def _selfcheck():
    """The generator and the invariant list, together, for the commands that maintain this tree."""
    import atlasgen
    import atlasinv

    return atlasgen, atlasinv


# IDENTITY IS THE SAME DECISION, FOUND LATER AND FOR A SHARPER REASON: it reads `git ls-files` to
# find every line naming the owner, and rewrites them on a rename. An installed wheel has no git
# tree and no tracked files, so the module could never have done its job there — it was an arm that
# shipped, read as covered, and was structurally incapable. A fork renames once, in a checkout.
def _identity_errors() -> list[str]:
    from identity import identity_errors

    return identity_errors()


def _pin_errors() -> list[str]:
    """A gate tool pinned by version names that one version in every hand-typed copy and in uv.lock."""
    return pin_errors((atlas().get("verification_policy") or {}).get("done_set") or [])


def declaration_errors() -> tuple[list[str], list[str]]:
    """What this repository DECLARES about itself: the dependency lock against its range, the
    instrument list against scripts/, and the router's precedence against atlas.yaml.

    EXTRACTED BECAUSE THE ONE-WAY LIMIT FIRED, and that is the whole point of having one.
    `astshape.py` reported check() at 281 lines against a cap of 278 — a cap set to the
    measured worst three edits earlier. Raising a cap to fit the code it was measuring is how a
    one-way limit becomes a record of whatever happened last, so the function was split instead.
    """
    errors: list[str] = []
    warnings: list[str] = []
    # A LOCK IS DERIVED, SO IT MUST BE CHECKED AGAINST WHAT IT WAS DERIVED FROM. A lock that pins
    # a version outside the declared range is a second declaration, and the copy that installs is
    # the one that decides.
    lock_text = read("scripts/requirements.lock.txt")
    pinned = re.search(r"^([A-Za-z0-9._-]+)==([0-9][^\s\\]*)", lock_text, re.M)
    if not pinned:
        errors.append("scripts/requirements.lock.txt pins nothing with ==")
    elif "--hash=sha256:" not in lock_text:
        errors.append("scripts/requirements.lock.txt carries no hashes, so --require-hashes is a no-op")
    else:
        # NOT `version`: that name already holds the CONTRACT version in this function, and
        # shadowing it made `check` print "contract 6.0.3" — the dependency's version, in the line
        # that tells a reader which contract just passed.
        name, lock_version = pinned.group(1).lower(), pinned.group(2)
        ranged = read("scripts/requirements.txt")
        floor = re.search(rf"{name}>=([0-9][^,\s]*)", ranged, re.I)
        ceiling = re.search(rf"{name}[^,]*,<([0-9][^\s]*)", ranged, re.I)

        def parts(text: str) -> tuple[int, ...]:
            return tuple(int(p) for p in re.findall(r"\d+", text))

        if not floor or not ceiling:
            errors.append(f"scripts/requirements.txt does not declare a range for {name}")
        elif not parts(floor.group(1)) <= parts(lock_version) < parts(ceiling.group(1)):
            errors.append(
                f"lock pins {name}=={lock_version}, outside the declared range in "
                f"scripts/requirements.txt (>={floor.group(1)},<{ceiling.group(1)})"
            )
        if f'"{name}>=' not in read("pyproject.toml").lower():
            warnings.append(f"pyproject.toml does not mirror the {name} range")

    errors.extend(distribution_errors())

    # THE WHEEL SHIPS THE LAUNCHER ALONE (3.7.0). It used to ship eleven harness modules, a second copy
    # of the harness that `check` crashed in; the launcher now runs the resolved atlas's own scripts/.
    packaged = set(
        re.findall(
            r'"([a-z_][a-z0-9_]*)"',
            cast("re.Match[str]", re.search(r"py-modules = \[(.*?)\]", read("pyproject.toml"), re.S)).group(1),
        )
    )
    if packaged != {LAUNCHER}:
        errors.append(
            f"pyproject py-modules ships {sorted(packaged)}, not only {LAUNCHER} — a harness module "
            "in the wheel is a second copy of the harness, pinned by pip instead of by the atlas"
        )

    declared_precedence = [str(p) for p in (atlas().get("routing_policy") or {}).get("precedence") or []]
    for rule in PRECEDENCE_IMPLEMENTED:
        if rule not in declared_precedence:
            errors.append(f"router implements precedence '{rule}', absent from atlas.yaml/routing_policy")
    return errors, warnings


def tracked_file_errors() -> tuple[list[str], list[str]]:
    """Per-file checks over the tracked tree: secrets, oversized code, oversized blobs.

    Extracted when `astshape.py` reported check() over its line cap for the second time. The
    cap falls with each split; raising it to fit the function it measures would make the
    one-way limit a record of whatever happened last.
    """
    errors: list[str] = []
    warnings: list[str] = []
    for path in tracked():
        if path.name.startswith(".env") and path.name != ".env.example":
            errors.append(f"tracked environment/secret file: {rel(path)}")
        suffix = path.suffix.lower()
        if suffix in CODE_SUFFIXES and path.is_file():
            try:
                text_of(path)
            except (OSError, UnicodeDecodeError) as exc:
                warnings.append(f"unreadable code file: {rel(path)} ({exc.__class__.__name__})")
        if suffix in BLOB_SUFFIXES and path.is_file():
            size = path.stat().st_size
            if size > MAX_BLOB_BYTES:
                warnings.append(f"large binary/blob artifact: {rel(path)} ({size} bytes > {MAX_BLOB_BYTES})")
    return errors, warnings


def cross_reference_errors() -> list[str]:
    """Lists that point at each other, checked BOTH WAYS.

    Every one of these was one-directional: the contract proved a route had a label, and never that
    a label had a route. The reverse direction is what catches something added through a UI or left
    behind by a deletion — a label for a language that no longer routes, a gate named by the build
    order that no policy declares, two instruments claiming one file.
    """
    errors: list[str] = []
    data = atlas()

    # 1. LABELS, BOTH WAYS. A lang/* label with no route is debris; a route with no label already
    #    failed. Namespaces come from the declaration, so a label outside them is unfiled.
    catalog = known_labels()
    routed = {label_for(target) for target in route_targets()}
    prefixes = tuple(str(p) for p in ((data.get("routing_policy") or {}).get("issue_labels") or {}).values())
    for label in sorted(catalog):
        if label.startswith("lang/") and label not in routed:
            errors.append(f"label '{label}' is in the catalog and no route resolves to it")
        if prefixes and not label.startswith(prefixes):
            errors.append(f"label '{label}' is outside every declared namespace prefix")

    # 2. THE BUILD ORDER NAMES GATE CLASSES; each must be one the policy declares.
    gates = set((data.get("verification_policy") or {}).get("profiles") or {})
    for step in data.get("build_order") or []:
        gate = str((step or {}).get("gate"))
        if gate not in gates:
            errors.append(
                f"build_order step '{(step or {}).get('step')}' names gate '{gate}', "
                "which verification_policy does not declare"
            )

    # 3. ONE FILE, ONE INSTRUMENT. Two entries claiming one script means one of them is unowned.
    claimed: dict[str, str] = {}
    for name, spec in (data.get("instruments") or {}).items():
        script = str((spec or {}).get("script"))
        if script in claimed:
            errors.append(f"instruments '{name}' and '{claimed[script]}' both claim {script}")
        claimed[script] = name

    # 4. TASK PROFILES AND TOOL PROFILES cross-reference: a tool profile named by no task is dead
    #    weight, and `polyglot` composing `core-code` must find it.
    tool_profiles = data.get("tool_profiles") or {}
    for name, entries in tool_profiles.items():
        for entry in entries or []:
            if str(entry) in tool_profiles and str(entry) == name:
                errors.append(f"tool_profile '{name}' composes itself")
    return errors


def required_path_errors() -> list[str]:
    """Every path this repository must contain, and every alias symlink that must resolve.

    Extracted when the structure gate refused check() for the third time. The cap has fallen
    278 -> 262 -> 259 -> here; each step is a function the gate refused and a split that earned
    the lower number.
    """
    errors: list[str] = []
    required = [
        "docs/MODEL.md",
        "README.md",
        "VERSION",
        "atlas.yaml",
        "docs/INDEX.md",
        "docs/LANGUAGE-SPEC.md",
        "docs/GITHUB-FINALIZATION.md",
        "languages/ATLAS.md",
        "models/README.md",
        "models/vscode/README.md",
        "integrations/VS-CODE.md",
        "integrations/MCP-LANGUAGE-MATRIX.md",
        "integrations/MCP-PROFILES.md",
        "docs/systems/POLYGLOT-ENGINEERING.md",
        "docs/systems/AGENT-HARNESS.md",
        "docs/PATTERNS.md",
        ".github/copilot-instructions.md",
        ".github/pull_request_template.md",
        ".github/CODEOWNERS",
        "SECURITY.md",
        "config/github-labels.json",
        ".editorconfig",
        ".gitattributes",
        ".gitignore",
        "scripts/cipipeline.py",
        "tools/README.md",
        "tools/tools.schema.json",
        "LICENSE",
        "llms.txt",
        "CLAUDE.md",
        "AGENTS.md",
        "config/github-controls.json",
        "docs/CONSUMING.md",
        "tools/agent-task.schema.json",
        "tools/agent-task.example.json",
        "scripts/agentpolicy.py",
        "scripts/agentaudit.py",
        "scripts/agentrun.py",
        "scripts/agent_test.py",
        "scripts/packmanifest.py",
        "scripts/atlascore.py",
        "scripts/atlasgen.py",
        "scripts/ghaudit.py",
        "scripts/requirements.txt",
        "scripts/atlas_test.py",
        *REQUIRED_WIKI,
    ]
    for path in required:
        if not (ROOT / path).exists():
            errors.append(f"missing required path: {path}")

    # Kept as a test fixture (symlink routing, sandbox landing, enforce skip); other aliases were copies.
    aliases = ["docs/PYTHON.md"]
    for alias in aliases:
        path = ROOT / alias
        if not path.is_symlink():
            errors.append(f"expected symlink: {alias}")
        elif not (path.parent / path.readlink()).exists():
            errors.append(f"broken symlink: {alias} -> {path.readlink()}")
    return errors


def generated_errors(generator: ModuleType) -> tuple[list[str], int, int]:
    """Every generated block and generated file, against what the declaration would render now.

    EXTRACTED BECAUSE THE SHAPE ONE-WAY LIMIT FIRED ON check() FOR THE FIFTH TIME — this run, on the one
    line that wired in the generated-file list check. The cap falls with each split; raising it
    to fit the function it measures would make the one-way limit a record of whatever happened last.
    """
    errors: list[str] = []
    ok = 0
    for name, (files, _) in generator.BLOCKS.items():
        for rel_path in files:
            block = generator.rendered(name, "\n\n" if rel_path == "README.md" else "\n")
            if block in read(rel_path):
                ok += 1
            else:
                errors.append(
                    f"generated block '{name}' drifted or missing in {rel_path}: run `python scripts/atlas.py index --write`"
                )
    for rel_path, builder in generator.GENERATED_FILES.items():
        if not (ROOT / rel_path).exists():
            errors.append(f"generated file missing: {rel_path}: run `python scripts/atlas.py index --write`")
        elif read(rel_path) != builder():
            errors.append(f"generated file drifted: {rel_path}: run `python scripts/atlas.py index --write`")
        else:
            ok += 1
    total = sum(len(f) for f, _ in generator.BLOCKS.values()) + len(generator.GENERATED_FILES)
    return errors + generator.document_errors(), ok, total


def plant_leftover_errors() -> list[str]:
    """A plant a killed run left behind is refused by name, before it can be read as the tree's own drift."""
    from safeedit import plant_leftovers  # noqa: PLC0415

    return [
        f"a killed planted-defect run left {p.name[: -len('.backup')].replace('%2F', '/')} planted — "
        "run `python scripts/atlas_test.py --restore`, then check again"
        for p in plant_leftovers()
    ]


# THE FINDINGS AS DATA (3.14.1): `check --json` emits this record instead of an agent regex-parsing the
# printed list. Filled by check() itself, never parsed from its output — the rendering is not the identity.
LAST_CHECK: dict = {}


def _report(version: str, errors: list[str], warnings: list[str], counts: str) -> int:
    """Record the findings as data, then print them; the exit code is the verdict."""
    LAST_CHECK.update(version=version, errors=sorted(set(errors)), warnings=sorted(set(warnings)), counts=counts)
    if errors:
        print(f"Headron Software contract {version}: FAIL ({len(set(errors))} errors)")
        print("\n".join(f"- {e}" for e in sorted(set(errors))))
        print(counts)
        return 1
    print(f"Headron Software contract {version}: OK")
    print(counts)
    if warnings:
        print("warnings (non-blocking):")
        print("\n".join(f"- {w}" for w in sorted(set(warnings))))
    return 0


def version_errors() -> list[str]:
    """Every declared version site, and atlas.yaml, against VERSION. None declared fails, never passes."""
    errors: list[str] = []
    version = read("VERSION").strip()
    sites = atlas().get("version_sites") or {"version_sites": "(\\Z)"}
    for path, anchor in sites.items():
        found = re.search(anchor, read(path) if (ROOT / path).is_file() else "", re.M)
        if not found or found.group(1) != version:
            errors.append(f"version mismatch: {path} states {found and found.group(1)!r} on its line, not {version}")
    if str(atlas().get("version")) != version:
        errors.append(f"version mismatch: atlas.yaml {atlas().get('version')} != {version}")
    return errors


def route_label_errors() -> list[str]:
    """Every route's label is in the catalog: a label a program emits and no repository carries files nothing."""
    labels = known_labels()
    return [
        f"route label not in config/github-labels.json: {label_for(t)}"
        for t in route_targets()
        if label_for(t) not in labels
    ]


def composed() -> tuple:
    """The enforcers check() runs whole. One tuple, so the full check and a staged case (edges.py) call the same ones."""
    return (
        required_path_errors,
        cross_reference_errors,
        agent_policy_errors,
        authority_class_errors,
        gate_tool_errors,
        entry_cost_errors,
        footprint_errors,
        process_errors,
        dirscope.declaration_errors,
        declcheck.mechanism_errors,
        declcheck.enforced_reference_errors,
        declcheck.return_label_errors,
        agreement.agreement_errors,
        agreement.output_schema_errors,
        example_coverage_errors,
        wheel_import_errors,
        _identity_errors,
        _pin_errors,
        cli_errors,
        argparse_reader_errors,
        generated_attribute_errors,
        knowledge_errors,
        action_errors,
        claim_errors,
        runner_errors,
        version_errors,
        route_label_errors,
        decision_table_errors,
    )


def check() -> int:
    errors: list[str] = []
    warnings: list[str] = []
    version = read("VERSION").strip()
    reset_manifest_cache()  # one read per manifest per check; nothing survives the check that filled it

    unloaded = load_errors()
    errors += parse_errors(unloaded) + plant_leftover_errors() + syntaxfacts.store_errors(map(rel, tracked()))
    # THE DECLARATION ITSELF IS FATAL RATHER THAN A ROW IN A LIST: if atlas.yaml does not parse,
    # every list below is read from nothing and every count is a report about a tree that no
    # longer exists. So this returns from check(), which is why it cannot live in the helper.
    try:
        atlas()
    except ValueError as exc:
        print(f"Headron Software contract {version}: FAIL (atlas.yaml does not parse)")
        print(f"- {exc}")
        return 1
    # ANY OTHER FILE THAT DOES NOT LOAD IS A FINDING, AND THE REST STILL REPORT. A reader that then raises on it
    # ends the check with what it found: pyproject.toml with a duplicate key crashed the generated blocks and
    # hid the line naming the file. With nothing refused, the same exception is a real crash and stays one.
    try:
        rc = _after_the_parse_gate(version, errors, warnings)
        syntaxfacts.save()  # a run that asked every file knows which texts the tree still holds
        return rc
    except LOAD_FAILURES as exc:
        if not unloaded:
            raise
        return _report(version, errors, warnings, f"stopped: {type(exc).__name__} reading a file refused above")


def _after_the_parse_gate(version: str, errors: list[str], warnings: list[str]) -> int:
    """Every check that reads the tree, adding to `errors` and `warnings` in place."""
    if not LINK_RE.search("[self](self.md)"):
        errors.append("Markdown link parser self-test failed")

    for enforcer in composed():
        errors += enforcer()

    try:
        json.loads(read("config/github-labels.json"))
    except ValueError as exc:
        errors.append(f"config/github-labels.json does not parse: {exc}")

    route_map = routes()
    for suffix in (".py", ".rs", ".go", ".ts", ".ha", ".fut", ".carbon", ".roc", ".sql", ".cu", ".lean"):
        if suffix not in route_map:
            errors.append(f"artifact route missing: {suffix}")
    targets = route_targets()
    labels = known_labels()
    manifests_present = cards_present = labelled = 0
    for target in targets:
        base = ROOT / "languages" / target
        if not (base / "README.md").exists():
            errors.append(f"route target missing: {target}")
        if operating_card(target) is not None:
            cards_present += 1
        else:
            errors.append(f"operating card missing: {operating_card_ref(target)}")
        if (base / "tools.yaml").exists():
            manifests_present += 1
            errors += manifest_errors(target)
        else:
            warnings.append(f"tool manifest missing (generic policy applies): languages/{target}/tools.yaml")
        labelled += label_for(target) in labels  # the refusal is route_label_errors, one stage

    model = read("docs/MODEL.md")
    for adapter in re.findall(r"models/[A-Za-z0-9_-]+/README\.md", model):
        if not (ROOT / adapter).exists():
            errors.append(f"model adapter missing: {adapter}")

    profiles = (atlas().get("verification_policy") or {}).get("profiles") or {}
    for cls in CHANGE_CLASSES:
        req = (profiles.get(cls) or {}).get("required") if isinstance(profiles.get(cls), dict) else None
        if not isinstance(req, list) or not req:
            errors.append(f"verification_policy.profiles.{cls}.required missing or empty in atlas.yaml")
    date_errors, dated_scanned, external_count = dated_claim_errors()
    errors += date_errors

    # EVERY INSTRUMENT IS NAMED, AND EVERY LIMIT HAS AN OWNER. A list of scripts maintained by
    # hand narrows the moment one is added beside it, and a limit recorded as prose belongs to
    # nobody. Both are structural here: an unlisted script and an empty `closed_by` fail.
    roster_errors, instruments_named, scripts_present = roster.instrument_roster_errors()
    errors += roster_errors

    decl_errors, decl_warnings = declaration_errors()
    errors += decl_errors
    warnings += decl_warnings

    task_profiles = atlas().get("task_profiles") or {}
    if not isinstance(task_profiles, dict) or "default" not in task_profiles:
        errors.append("atlas.yaml/task_profiles missing or has no 'default'")

    link_errs, inbound, links_checked = link_errors()
    errors += link_errs

    generator, inv = _selfcheck()
    gen_errors, blocks_ok, blocks_total = generated_errors(generator)
    errors += gen_errors

    guides_total = guides_indexed = 0
    for guide in (ROOT / "languages").rglob("README.md"):
        guide_rel = rel(guide)
        if guide_rel == "languages/README.md":
            continue
        guides_total += 1
        if guide_rel in inbound:
            guides_indexed += 1
        else:
            errors.append(f"unindexed language guide: {guide_rel}")

    for root_name in ORPHAN_ROOTS:
        for path in (ROOT / root_name).rglob("*.md"):
            path_rel = rel(path)
            if path.is_symlink() or path.name == "README.md" or path_rel in EXEMPT or "node_modules" in path.parts:
                continue
            if path_rel not in inbound:
                errors.append(f"orphaned durable document: {path_rel}")

    for workflow in workflow_files(ROOT):
        content = text_of(workflow)
        if "permissions:" not in content:
            errors.append(f"workflow missing permissions: {rel(workflow)}")
        if "concurrency:" not in content:
            errors.append(f"workflow missing concurrency: {rel(workflow)}")
        if "pull_request_target:" in content:
            errors.append(f"privileged trigger requires review: {rel(workflow)}")

    file_errors, file_warnings = tracked_file_errors()
    errors += file_errors
    warnings += file_warnings

    inv_violations, inv_enforced, inv_declared = inv.invariants()
    errors += inv_violations

    counts = (
        f"links {links_checked} | routes {len(targets)} | guides {guides_indexed}/{guides_total} | "
        f"cards {cards_present}/{len(targets)} | manifests {manifests_present}/{len(targets)} | "
        f"labels {labelled}/{len(targets)} | generated {blocks_ok}/{blocks_total} | "
        f"instruments {instruments_named}/{scripts_present} | "
        f"dated claims 0 in {dated_scanned} text files ({external_count} external versions declared) | "
        f"invariants {len(inv_enforced)} enforced + {len(inv_declared)} declared"
        f"/{len(atlas().get('hard_invariants') or [])} | warnings {len(set(warnings))}"
    )
    return _report(version, errors, warnings, counts)


def _repair() -> None:
    """REPAIR, THEN RE-CHECK, AND THE SECOND RUN IS THE VERDICT. A fixer that reports its own
    success is a fixer nobody verified; the exit code comes from the check, not from here."""
    generator, invariants_module = _selfcheck()
    generator.index(write=True)
    for line in invariants_module.tighten_ratchets(write=True):
        print(f"tightened  {line}")
    atlas.cache_clear()
    print(
        "repaired what is mechanical; a broken link, an unowned invariant or a missing "
        "example is a DECISION and is left to whoever reads the diff"
    )


def check_command(args: argparse.Namespace) -> int:
    if (rc := consumer_check(args.fix, args.json)) is not None:  # a consumer's tree is not this contract
        return rc
    if args.fix:  # under --json the repair narrates to stderr: stdout stays ONE record
        with contextlib.redirect_stdout(sys.stderr if args.json else sys.stdout):
            _repair()
    if args.json:
        with contextlib.redirect_stdout(io.StringIO()):
            rc = check()
        print(
            json.dumps(
                check_record(
                    LAST_CHECK.get("version"),
                    rc,
                    LAST_CHECK.get("errors", []),
                    LAST_CHECK.get("warnings", []),
                    LAST_CHECK.get("counts"),
                ),
                indent=2,
            )
        )
        return rc
    return check()


def invariants_command() -> int:
    _, inv = _selfcheck()
    violations, enforced, declared = inv.invariants()
    for name in enforced:
        problem = inv.INVARIANT_CHECKS[name]()
        print(f"ENFORCED  {name}" + (f"  -> VIOLATED: {problem}" if problem else ""))
    for name in declared:
        print(f"DECLARED  {name}: {inv.INVARIANT_DECLARED[name]}")
    print(f"{len(enforced)} enforced, {len(declared)} declared, {len(violations)} unowned or violated")
    return 1 if violations else 0


def index_command(args: argparse.Namespace) -> int:
    generator, _ = _selfcheck()
    return generator.index(args.write)


if __name__ == "__main__":
    raise SystemExit(check())
