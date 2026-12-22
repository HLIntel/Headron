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
from dataclasses import dataclass
from pathlib import Path
from typing import Final

from atlascore import ROOT, route_targets, text_of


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


def get_capability(cap_id: int) -> CapabilityDefinition | None:
    """Retrieve capability definition by permanent ID."""
    return CAPABILITY_REGISTRY.get(cap_id)


def is_valid_capability(cap_id: int) -> bool:
    """Check if capability ID is registered."""
    return cap_id in CAPABILITY_REGISTRY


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
        {"id": op["id"], "cli": op["cli"] and op["cli"]["argv"], "mcp": op["mcp"] and op["mcp"]["tool"]} for op in held
    ]
    record = {"schema": "headron-capabilities/1", "version": version, "file": str(path), "operations": rows}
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
