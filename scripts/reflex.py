#!/usr/bin/env python3
"""Command classification primitives — single-pass diff and command classification.

Groups commands into orthogonal categories based on command_categories from decision_tables.
Classifies a diff's metadata (files touched, AST delta depth, dependency scope) against
constraints in one forward pass, producing a verdict vector.

Integrates with callshape.py for forbidden call pattern matching.

proves: a diff or command is classified against all declared categories in one pass
does_not_prove: that the classification is correct for the task — only that the pattern matched
closed_by: reflex_test.py, which plants forbidden paths and asserts isolation
"""

from __future__ import annotations

import ast
from pathlib import Path
from typing import Any

import dirscope
from atlascore import atlas, parsed_python, text_of
from callshape import covers, rules
from decide import GateVerdict
from importgraph import import_nodes, statement_imports


def rules_covering(file_path: str) -> list[str]:
    """The forbidden-call rows that judge this file, by the same reading the call walk uses."""
    return [name for name, rule in rules().items() if covers(rule, file_path)]


def classify_diff(diff_metadata: dict[str, Any]) -> dict[str, str]:
    """Classify a diff's metadata against all gate constraints in one pass.

    Args:
        diff_metadata: dict with keys:
            - files: list of changed file paths
            - ast_delta: estimated AST depth change (optional)
            - dependency_scope: 'none', 'local', 'external' (optional)

    Returns:
        Verdict vector mapping gate names to verdict types.
    """
    verdicts: dict[str, str] = {}
    files = diff_metadata.get("files", [])
    dep_scope = diff_metadata.get("dependency_scope", "none")

    # Check for forbidden paths — isolate if touched
    for file_path in files:
        verdicts |= dict.fromkeys(rules_covering(file_path), "isolate")

    # Dependency scope classification
    if dep_scope == "external":
        verdicts["dependency_graph"] = "fail"
    elif dep_scope == "local":
        verdicts["dependency_graph"] = "pass"

    # AST delta classification — large changes need more scrutiny
    ast_delta = diff_metadata.get("ast_delta", 0)
    if ast_delta > 10:
        verdicts["code_shape"] = "isolate"
    elif ast_delta > 5:
        verdicts["code_shape"] = "pass"

    # Default: pass for gates not explicitly classified
    tables = atlas().get("decision_tables") or {}
    for category, gates in (tables.get("gate_categories") or {}).items():
        for gate in gates:
            if gate not in verdicts:
                verdicts[gate] = "pass"

    return verdicts


def classify_change(change_class: str, files: list[str], diff_metadata: dict[str, Any] | None = None) -> GateVerdict:
    """Classify a change by its class and affected files.

    Returns a GateVerdict indicating the overall risk level.

    proves: a change class and file set map to a verdict type
    does_not_prove: that the change is correct — only its risk category
    closed_by: reflex_test.py, which plants a forbidden path and asserts isolate
    """
    if diff_metadata is None:
        diff_metadata = {"files": files}
    elif "files" not in diff_metadata:
        diff_metadata["files"] = files
    verdicts = classify_diff(diff_metadata)

    # If any gate isolates, the whole change is isolated
    if "isolate" in verdicts.values():
        return GateVerdict.ISOLATE

    # If any gate fails, the whole change fails
    if "fail" in verdicts.values():
        return GateVerdict.FAIL

    # Check verification_policy profiles for fast-track eligibility
    policy = atlas().get("verification_policy")
    profiles = policy.get("profiles") if isinstance(policy, dict) else None
    if not isinstance(profiles, dict):
        return GateVerdict.FAIL
    if change_class not in profiles:
        return GateVerdict.PASS
    profile = profiles[change_class]

    # A profile whose required gates cannot be read is refused, as `atlas.py invariants` refuses it at
    # check time; reading it as "nothing required" would fast-track the change past verification.
    required = profile.get("required") if isinstance(profile, dict) else None
    if not isinstance(required, list) or not required or not all(isinstance(g, str) and g.strip() for g in required):
        return GateVerdict.FAIL

    return GateVerdict.PASS


def forbidden_path_touched(file_path: str) -> bool:
    """Check if a file path is in a forbidden call roster.

    proves: a file path is checked against forbidden_calls rosters
    does_not_prove: that the file should be excluded — only that it is in a roster
    closed_by: reflex_test.py, which plants a forbidden path touch
    """
    return bool(rules_covering(file_path))


SIGNAL_READ_BYTES = 1_000_000  # a source file larger than this is not parsed for imports; the floor still applies


def _imports(path: str) -> set[str]:
    """Every module a Python file imports, dotted names and their parents, or none when it cannot be parsed."""
    file = Path(path)
    try:
        if file.suffix != ".py" or file.stat().st_size > SIGNAL_READ_BYTES:
            return set()
        tree = parsed_python(text_of(file, errors="replace"), path)
    except OSError:
        return set()
    names: set[str] = set()
    for node in import_nodes(tree) if tree is not None else ():
        names.update(statement_imports(node))
        if isinstance(node, ast.ImportFrom) and node.module and not node.level:
            names.update(f"{node.module}.{a.name}" for a in node.names)
    return {".".join(n.split(".")[: i + 1]) for n in names for i in range(n.count(".") + 1)}


def infer_classes(files: list[str] | tuple[str, ...]) -> tuple[str, ...]:
    """The change classes the files carry, read off atlas `class_signals` and the consumer's own pin.

    proves: a manifest or a declared import names its class; a code file matching none takes source_change
    does_not_prove: anything about non-Python imports (no parser yet) or a class a file implies by behaviour alone
    closed_by: mind_test.py, which plants an http.server import, a manifest and a mixed pair
    """

    signals = (atlas().get("verification_policy") or {}).get("class_signals") or {}
    found: list[str] = []
    code = False
    for f in files:
        imports = _imports(f)
        code = code or dirscope.tier_of(f) != "none"
        for cls, spec in signals.items():
            spec = spec or {}
            if Path(f).name in (spec.get("manifests") or []) or imports & set(spec.get("imports") or []):
                found.append(cls)
    pin = dirscope.consumer_pin() if files else None
    if pin and pin != "source_change":
        found.append(pin)
    if not found and (code or pin):
        found.append("source_change")
    return tuple(dict.fromkeys(found))
