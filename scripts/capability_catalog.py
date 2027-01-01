"""Headron permanent numerical capability catalog (contract v1).

Maps stable numerical operations to capability semantics independent of tool release cycles.
IDs are permanent, unique, and never recycled.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from copy import deepcopy
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Final

import extension
from atlascore import ROOT, atlas, route_targets, text_of


@dataclass(frozen=True)
class CapabilityDefinition:
    capability: int
    name: str
    contract_version: int
    description: str
    requires: tuple[str, ...]
    result_schema: str


# Permanent numerical capability registry
IDENTIFY_LANGUAGE: Final[int] = 100
IDENTIFY_PROJECT_BOUNDARY: Final[int] = 110
IDENTIFY_DIALECT: Final[int] = 120
COMPILE_OR_TYPECHECK: Final[int] = 200
FORMAT_CODE: Final[int] = 210
EXECUTE_TESTS: Final[int] = 220
TESTS_FOR_FILE: Final[int] = 225
ANALYZE_SECURITY: Final[int] = 230
EXECUTE_FUZZ: Final[int] = 240
RESOLVE_DEPS: Final[int] = 300
TRACE_BOUNDARY: Final[int] = 310
PRODUCE_EVIDENCE: Final[int] = 400
VALIDATE_PROOF: Final[int] = 410
EXPLAIN_RESULT: Final[int] = 500

CAPABILITY_REGISTRY: Final[dict[int, CapabilityDefinition]] = {
    IDENTIFY_LANGUAGE: CapabilityDefinition(
        capability=IDENTIFY_LANGUAGE,
        name="language.identify",
        contract_version=1,
        description="Identify language and route from file content and directory structure.",
        requires=("file_path",),
        result_schema="headron.route-result/1",
    ),
    IDENTIFY_PROJECT_BOUNDARY: CapabilityDefinition(
        capability=IDENTIFY_PROJECT_BOUNDARY,
        name="project.boundary",
        contract_version=1,
        description="Identify project boundary and build root from manifests and lockfiles.",
        requires=("directory_path",),
        result_schema="headron.boundary-result/1",
    ),
    IDENTIFY_DIALECT: CapabilityDefinition(
        capability=IDENTIFY_DIALECT,
        name="dialect.identify",
        contract_version=1,
        description="Distinguish dialect and language variants (e.g. JSON vs JSONC, TS vs TSX).",
        requires=("file_path",),
        result_schema="headron.dialect-result/1",
    ),
    COMPILE_OR_TYPECHECK: CapabilityDefinition(
        capability=COMPILE_OR_TYPECHECK,
        name="code.compile_or_typecheck",
        contract_version=1,
        description="Compile, type-check, or statically analyze code using adopted native tools.",
        requires=("project_boundary", "native_tool"),
        result_schema="headron.operation-result/1",
    ),
    FORMAT_CODE: CapabilityDefinition(
        capability=FORMAT_CODE,
        name="code.format",
        contract_version=1,
        description="Check or apply code formatting according to adopted repository style.",
        requires=("project_boundary", "native_tool"),
        result_schema="headron.operation-result/1",
    ),
    EXECUTE_TESTS: CapabilityDefinition(
        capability=EXECUTE_TESTS,
        name="tests.execute",
        contract_version=1,
        description="Execute applicable test suites using discovered native test runners.",
        requires=("project_boundary", "native_test_runner", "execution_authorization"),
        result_schema="headron.operation-result/1",
    ),
    TESTS_FOR_FILE: CapabilityDefinition(
        capability=TESTS_FOR_FILE,
        name="tests.for_file",
        contract_version=1,
        description="Plan required checks and report measured test dependencies for a file.",
        requires=("file_path", "project_boundary"),
        result_schema="headron.tests-for-file/1",
    ),
    ANALYZE_SECURITY: CapabilityDefinition(
        capability=ANALYZE_SECURITY,
        name="security.analyze",
        contract_version=1,
        description="Run security analysis, vulnerability scans, and secret scanning.",
        requires=("project_boundary", "native_security_tool"),
        result_schema="headron.operation-result/1",
    ),
    EXECUTE_FUZZ: CapabilityDefinition(
        capability=EXECUTE_FUZZ,
        name="fuzz.execute",
        contract_version=1,
        description="Run fuzz targets against native fuzzing engines.",
        requires=("project_boundary", "fuzz_harness", "execution_authorization"),
        result_schema="headron.operation-result/1",
    ),
    RESOLVE_DEPS: CapabilityDefinition(
        capability=RESOLVE_DEPS,
        name="deps.resolve",
        contract_version=1,
        description="Resolve and validate package dependencies from lockfiles and manifests.",
        requires=("manifest_path",),
        result_schema="headron.deps-result/1",
    ),
    TRACE_BOUNDARY: CapabilityDefinition(
        capability=TRACE_BOUNDARY,
        name="boundary.trace",
        contract_version=1,
        description="Trace cross-language contracts across API schemas, databases, and bindings.",
        requires=("project_boundary",),
        result_schema="headron.cross-contract-result/1",
    ),
    PRODUCE_EVIDENCE: CapabilityDefinition(
        capability=PRODUCE_EVIDENCE,
        name="evidence.produce",
        contract_version=1,
        description="Produce structured verification evidence and gate status records.",
        requires=("verification_suite",),
        result_schema="headron.receipt/1",
    ),
    VALIDATE_PROOF: CapabilityDefinition(
        capability=VALIDATE_PROOF,
        name="proof.validate",
        contract_version=1,
        description="Validate cryptographic verification receipts and provenance signatures.",
        requires=("receipt_bytes",),
        result_schema="headron.proof-result/1",
    ),
    EXPLAIN_RESULT: CapabilityDefinition(
        capability=EXPLAIN_RESULT,
        name="result.explain",
        contract_version=1,
        description="Generate deterministic explanations of verification and capability states.",
        requires=("operation_result",),
        result_schema="headron.explanation-result/1",
    ),
}


# Operation capabilities: what a CLI verb or MCP tool does, numbered in the same permanent space. Kept apart
# from CAPABILITY_REGISTRY, whose entries are the project capabilities polyglot reports as available or not,
# so adding one here never changes a published availability record.
def _op(capability: int, name: str, description: str) -> CapabilityDefinition:
    return CapabilityDefinition(capability, name, 1, description, (), "headron.operation-result/1")


OPERATION_CAPABILITIES: Final[dict[int, CapabilityDefinition]] = {
    c.capability: c
    for c in (
        _op(130, "route.resolve", "Resolve the pack, card, lane, tier and gates that govern a path."),
        _op(140, "language.choose", "Choose a language along a declared axis."),
        _op(150, "language.learn", "Load the guide, card and tools one language needs."),
        _op(160, "repo.init", "Set up a repository: machine, languages, checks and agent wiring."),
        _op(250, "pack.action", "Run or print a language pack's build, test or run action for a file."),
        _op(420, "contract.check", "Check a declared contract: atlas, invariants, Markdown, scheduled targets."),
        _op(430, "gate.resolve", "Name the one command a gate runs for a file."),
        _op(440, "shell.check", "Refuse a shell command whose verdict or effect differs from what its writer reads."),
        _op(450, "run.observe", "Run a command or agent and record what changed while it ran."),
        _op(460, "file.inspect", "Read an office or archive file into findings and a receipt without extracting it."),
        _op(470, "data.check", "Read tables, check one against a schema and trace a report's numbers."),
        _op(480, "branch.landed", "Answer whether every change on a branch is in its base."),
        _op(490, "change.review", "Judge whether a branch may merge from its findings and a checks receipt."),
        _op(510, "environment.check", "Report local prerequisites and the health of the planning service."),
        _op(600, "plan.gates", "Plan the gates and ordered steps a task and change class need."),
        _op(610, "task.intake", "Turn a prompt or change into a task: file, role, change class and gates."),
        _op(620, "task.contract", "Compile, open, close, run or inspect a .headron task contract."),
        _op(630, "task.handoff", "Bound what a handoff to another agent must carry."),
        _op(640, "process.describe", "Describe a process, role or session clock: steps, limits and when to stop."),
        _op(650, "decision.explain", "Answer a declared decision or judgment with its options, bar and proof."),
        _op(670, "agent.route", "Route a change to the agent that should make it."),
        _op(700, "index.search", "Search the repository index; every hit carries its citation."),
        _op(710, "code.slice", "Cut the smallest whole-statement slice that answers for named symbols."),
        _op(720, "source.retrieve", "Find a keyless public source and retrieve one answer with evidence."),
        _op(730, "release.links", "List this release's addresses and what each companion reads."),
        _op(740, "knowledge.answer", "Answer a plain question from policy, evidence and capabilities."),
        _op(750, "capability.discover", "List every operation, tool and command this release offers."),
        _op(760, "docs.generate", "Regenerate the generated documents or show their drift."),
        _op(800, "memory.failures", "Recall recorded agent failures and the moves that replaced them."),
        _op(810, "claims.revise", "Trace and draft revisions for refuted claims and what rests on them."),
        _op(820, "work.resume", "Say where interrupted work stands and the one next action."),
        _op(900, "design.route", "Route design work: intake, briefs, page and contrast checks."),
    )
}

UNDECLARED: Final = "undeclared"
# The areas of Mind's chip. Each capability sits in exactly one, so a chip control is a query on this registry.
PATHWAYS: Final[dict[str, str]] = {
    "domains": "focus the task",
    "language": "translate, summarize, write",
    "reasoning": "plan and run steps",
    "memory": "choose what is remembered",
    "knowledge": "find and read sources",
    "verification": "checks and receipts",
}
RUNS_ON: Final = ("local", "hosted")
ENTITLEMENTS: Final = ("open", "trust", "pro")
# What an operation may do besides compute, as scripts/opeffects.py measures it. A capability declares the union
# over its operations; "read" is always among them.
PERMISSION_EFFECTS: Final[dict[str, str]] = {
    "read": "reads files in the repository or Headron's own state",
    "state": "writes only Headron's own state: HEADRON_HOME, its caches and the repository's .agent/index",
    "output": "writes only a file the caller named in its arguments",
    "write": "creates, changes or deletes any other file",
    "spawn": "starts a process, only the executables it names",
    "net": "opens a network connection",
}


@dataclass(frozen=True)
class Binding:
    """What the shared registry declares beside a capability's identity.

    `verification` is a done-set gate id whose instrument exercises the capability. `permissions` holds the
    PERMISSION_EFFECTS its operations were measured to cause, with `executables` naming what "spawn" may start;
    it and `budget` stay "undeclared" until a measurement backs them, and a reader must never take that as "none".
    """

    pathway: str
    operations: tuple[str, ...] = ()
    verification: str = UNDECLARED
    runs_on: str = "local"
    entitlement: str = "open"
    permissions: tuple[str, ...] | str = UNDECLARED
    executables: tuple[str, ...] = ()
    budget: str = UNDECLARED


def permissions_record(bound: Binding) -> dict | str:
    """A binding's permissions as tools/operations.json publishes them, or "undeclared"."""
    if bound.permissions == UNDECLARED:
        return UNDECLARED
    return {"effects": sorted(bound.permissions), "executables": sorted(bound.executables)}


def _b(pathway: str, *operations: str, verification: str = UNDECLARED) -> Binding:
    return Binding(pathway, operations, verification)


BINDINGS: Final[dict[int, Binding]] = {
    IDENTIFY_LANGUAGE: _b("language", verification="polyglot_tests"),
    IDENTIFY_PROJECT_BOUNDARY: _b("domains", "polyglot", verification="polyglot_tests"),
    IDENTIFY_DIALECT: _b("language", verification="polyglot_tests"),
    COMPILE_OR_TYPECHECK: _b("verification"),
    FORMAT_CODE: _b("verification"),
    EXECUTE_TESTS: _b("verification", "slot"),
    TESTS_FOR_FILE: _b("verification"),
    ANALYZE_SECURITY: _b("verification"),
    EXECUTE_FUZZ: _b("verification"),
    RESOLVE_DEPS: _b("domains"),
    TRACE_BOUNDARY: _b("domains", verification="polyglot_tests"),
    PRODUCE_EVIDENCE: _b("verification", "verify", "proof", "pipeline"),
    VALIDATE_PROOF: _b("verification", "mind.receipts"),
    EXPLAIN_RESULT: _b("reasoning", "why"),
    130: _b("domains", "port", "route"),
    140: _b("language", "pick"),
    150: _b("language", "learn"),
    160: _b("domains", "init"),
    250: _b("verification", "do"),
    420: _b("verification", "agent", "check", "invariants", "md", "schedtargets", verification="contract"),
    430: _b("verification", "gate"),
    440: _b("verification", "shell"),
    450: _b("verification", "run"),
    460: _b("verification", "inspect"),
    470: _b("verification", "data"),
    480: _b("verification", "landed"),
    490: _b("verification", "review"),
    510: _b("verification", "doctor", "mind.health"),
    600: _b("reasoning", "mind", "mind.plan", "plan", "steps"),
    610: _b("reasoning", "intake", "mind.classify"),
    620: _b("reasoning", "compile", "task"),
    630: _b("reasoning", "delegate", "handoff"),
    640: _b("reasoning", "cadence", "process", "role"),
    650: _b("reasoning", "brainstorm", "decide", "decide-engine", "judge", "model"),
    670: _b("reasoning", "mind.route"),
    700: _b("knowledge", "find", "index-search", "mind.search", "sweep", verification="index_check"),
    710: _b("knowledge", "slice"),
    720: _b("knowledge", "bridge", "bridge.discover", "bridge.read", "bridge.retrieve"),
    730: _b("knowledge", "links"),
    740: _b("knowledge", "ask"),
    750: _b("knowledge", "capabilities", "commands", "completion", "headron"),
    760: _b("language", "index"),
    800: _b("memory", "failures", "successes"),
    810: _b("memory", "propose", "revise"),
    820: _b("memory", "resume"),
    900: _b("domains", "design", verification="design_module"),
}


# Each declaration is the union of what scripts/opeffects.py measured over every operation of the capability; that
# instrument refuses a sample that does more, and a declaration with an operation it never samples.
_READ, _GIT = ("read",), ("git",)
PERMISSIONS: Final[dict[int, tuple[tuple[str, ...], tuple[str, ...]]]] = {
    IDENTIFY_PROJECT_BOUNDARY: (("read", "spawn"), _GIT),
    EXPLAIN_RESULT: (_READ, ()),
    130: (("read", "spawn"), _GIT),
    150: (_READ, ()),
    # doctor asks an installed `headron` its version, and platform.platform() asks `file` on macOS.
    510: (("read", "spawn"), ("file", "gh", "git", "headron", "ruff", "uname")),
    610: (("read", "spawn"), _GIT),
    630: (_READ, ()),
    640: (_READ, ()),
    670: (("read", "spawn"), _GIT),
    700: (("read", "state", "spawn"), _GIT),
    710: (_READ, ()),
    730: (_READ, ()),
    820: (("read", "spawn"), _GIT),
}
for _capability, (_effects, _executables) in PERMISSIONS.items():
    BINDINGS[_capability] = replace(BINDINGS[_capability], permissions=_effects, executables=_executables)

for _operation, _capability in getattr(extension.load("parts"), "CAPABILITIES", {}).items():
    _bound = BINDINGS[_capability]
    BINDINGS[_capability] = replace(_bound, operations=(*_bound.operations, _operation))


def all_capabilities() -> list[CapabilityDefinition]:
    """Project and operation capabilities together, sorted by permanent ID."""
    both = {**CAPABILITY_REGISTRY, **OPERATION_CAPABILITIES}
    return [both[k] for k in sorted(both)]


def capability_of(operation: str) -> int | None:
    """The capability an operation belongs to, or None when the registry binds it to none."""
    return next((cid for cid, b in BINDINGS.items() if operation in b.operations), None)


def registry_errors(operation_ids: list[str]) -> list[str]:
    """Every operation bound exactly once, every binding valid, every capability and pathway in use."""
    gates = {g["id"] for g in (atlas().get("verification_policy") or {}).get("done_set") or []}
    ids = {c.capability for c in all_capabilities()}
    errors = [f"capability {cid} is declared twice" for cid in CAPABILITY_REGISTRY if cid in OPERATION_CAPABILITIES]
    errors += [f"capability {cid} has no binding" for cid in sorted(ids - set(BINDINGS))]
    errors += [f"binding {cid} names no capability" for cid in sorted(set(BINDINGS) - ids)]
    bound = [op for b in BINDINGS.values() for op in b.operations]
    errors += [f"operation {op} is bound more than once" for op in sorted({o for o in bound if bound.count(o) > 1})]
    errors += [f"operation {op} is bound to no capability" for op in operation_ids if op not in bound]
    errors += [f"binding names unknown operation {op}" for op in sorted(set(bound) - set(operation_ids))]
    for cid, b in sorted(BINDINGS.items()):
        errors += [f"capability {cid}: pathway {b.pathway!r} is not a chip pathway"] * (b.pathway not in PATHWAYS)
        errors += [f"capability {cid}: runs_on {b.runs_on!r} is not one of {RUNS_ON}"] * (b.runs_on not in RUNS_ON)
        errors += [f"capability {cid}: entitlement {b.entitlement!r} is unknown"] * (b.entitlement not in ENTITLEMENTS)
        if b.verification != UNDECLARED and b.verification not in gates:
            errors.append(f"capability {cid}: verification {b.verification!r} is not a done-set gate")
        errors += _permission_errors(cid, b)
    used = {b.pathway for b in BINDINGS.values()}
    return errors + [f"pathway {p} holds no capability" for p in PATHWAYS if p not in used]


def _permission_errors(cid: int, bound: Binding) -> list[str]:
    if bound.permissions == UNDECLARED:
        return [f"capability {cid}: names executables with undeclared permissions"] * bool(bound.executables)
    held = set(bound.permissions)
    errors = [f"capability {cid}: unknown permission {p!r}" for p in sorted(held - set(PERMISSION_EFFECTS))]
    errors += [f"capability {cid}: permissions must include read"] * ("read" not in held)
    if ("spawn" in held) != bool(bound.executables):
        errors.append(f"capability {cid}: spawn and executables go together")
    return errors


def registry_record() -> dict:
    """The capabilities and chip pathways, as tools/operations.json publishes them."""
    caps = [
        {
            "capability": c.capability,
            "name": c.name,
            "description": c.description,
            "evidence": c.result_schema,
            **{k: v for k, v in vars(BINDINGS[c.capability]).items() if k not in ("operations", "executables")},
            "permissions": permissions_record(BINDINGS[c.capability]),
        }
        for c in all_capabilities()
    ]
    pathways = [
        {"id": p, "tip": tip, "capabilities": [c["capability"] for c in caps if c["pathway"] == p]}
        for p, tip in PATHWAYS.items()
    ]
    return {"capabilities": caps, "pathways": pathways}


def get_capability(cap_id: int) -> CapabilityDefinition | None:
    """Retrieve capability definition by permanent ID."""
    return CAPABILITY_REGISTRY.get(cap_id)


def list_capabilities() -> list[CapabilityDefinition]:
    """Return all registered capabilities sorted by ID."""
    return [CAPABILITY_REGISTRY[k] for k in sorted(CAPABILITY_REGISTRY)]


def core_inventory(roster: dict, microprograms: list[dict]) -> dict:
    """Describe the installed Core contract. Listing a definition grants no authority to execute it."""
    return {
        "schema": "headron-core-inventory/1",
        "location": "local",
        "contract_version": roster["version"],
        "policy_sha256": hashlib.sha256((ROOT / "atlas.yaml").read_bytes()).hexdigest(),
        "roster": roster,
        "microprograms": microprograms,
        "capability_definitions": [
            {
                "schema": 1,
                "kind": "headron.capability",
                "capability": c.capability,
                "name": c.name,
                "contract_version": c.contract_version,
                "description": c.description,
                "requires": list(c.requires),
                "result": {"schema": c.result_schema},
            }
            for c in list_capabilities()
        ],
        "schema_files": [p.relative_to(ROOT).as_posix() for p in sorted((ROOT / "tools").glob("*.schema.json"))],
        "language_routes": route_targets(),
    }


def catalog_schema(schema: dict) -> dict:
    """Derive allowed capability identity pairs from the permanent registry."""
    generated = deepcopy(schema)
    generated["properties"]["capability"].pop("enum", None)
    generated["properties"]["name"].pop("enum", None)
    generated["oneOf"] = [
        {"properties": {"capability": {"const": cap.capability}, "name": {"const": cap.name}}}
        for cap in list_capabilities()
    ]
    return generated


def answer(as_json: bool, root: Path = ROOT) -> int:
    """`headron capabilities`: a compact projection of the generated file, which is all it reads."""
    path = root / "tools" / "operations.json"
    try:
        held = json.loads(text_of(path))["operations"]
        version = text_of(root / "VERSION").strip()
    except (OSError, ValueError, KeyError) as exc:
        print(f"REFUSED: cannot read {path} ({type(exc).__name__})", file=sys.stderr)
        return 2
    rows = [
        {
            "id": op["id"],
            "cli": op["cli"] and op["cli"]["argv"],
            "mcp": op["mcp"] and op["mcp"]["tool"],
            "capability": op.get("capability"),
        }
        for op in held
    ]
    record = {"schema": "headron-capabilities/1", "version": version, "file": str(path), "operations": rows}
    record["pathways"] = [
        {"id": p["id"], "operations": [r["id"] for r in rows if r["capability"] in p["capabilities"]]}
        for p in json.loads(text_of(path)).get("pathways") or []
    ]
    if as_json:
        print(json.dumps(record, separators=(",", ":")))
        return 0
    print(f"headron {version}: {len(rows)} operations, described in {path}")
    for row in rows:
        print(f"  {row['id']:<20} {row['mcp'] or ''}".rstrip())
    return 0


def main() -> int:
    """Update or check the catalog-derived portion of the published schema."""
    parser = argparse.ArgumentParser(description="Generate or check catalog schema identities")
    parser.add_argument("--write", action="store_true", help="Write generated schema identities")
    args = parser.parse_args()
    path = ROOT / "tools" / "capabilities.schema.json"
    existing = json.loads(text_of(path))
    generated = catalog_schema(existing)
    if args.write:
        path.write_text(json.dumps(generated, indent=2) + "\n", encoding="utf-8")
        print("capability schema updated")
        return 0
    if existing != generated:
        print("capability schema drift: run capability_catalog.py --write")
        return 1
    print("capability schema matches catalog")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
