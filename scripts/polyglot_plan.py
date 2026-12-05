"""Headron polyglot capability negotiation and verification planning engine (contract v1).

Resolves project-native toolchains for capabilities (200, 210, 220, 230), negotiates execution
readiness, constructs fallback chains, and plans cross-language contract verification.
"""

from __future__ import annotations

import shlex
import shutil
from pathlib import Path
from typing import Any

from agentpolicy import gate_resolution
from atlascore import ROOT, resolved_once, route_for, route_targets
from capability_catalog import ANALYZE_SECURITY, COMPILE_OR_TYPECHECK, EXECUTE_TESTS, FORMAT_CODE, TRACE_BOUNDARY
from gateplace import placement
from polyglot_boundary import detect_cross_language_contracts, project_languages

# Capability-to-gate mapping; gate commands remain owned by Atlas and language packs.
_CAPABILITY_GATES = {
    COMPILE_OR_TYPECHECK: "compiler_or_typechecker",
    FORMAT_CODE: "formatter",
    EXECUTE_TESTS: "unit_tests",
    ANALYZE_SECURITY: "security",
}


def negotiate_capability(
    capability_id: int, project_root: Path, route: str | None = None, target_file: Path | None = None
) -> dict[str, Any]:
    """Describe evidence for a gate; never claim the unexecuted gate is verified."""
    root = project_root.resolve()
    gate = _CAPABILITY_GATES.get(capability_id)
    result: dict[str, Any] = {
        "capability": capability_id,
        "route": route,
        "status": "unsupported",
        "selected_tool": None,
        "command": None,
        "fallback_chain": [],
    }
    if not root.is_dir():
        return result | {"reason": "Project root must be an existing directory."}
    if gate is None:
        return result | {"reason": "No gate is mapped to this capability."}
    target = None
    if target_file is not None:
        target = (root / target_file).resolve() if not target_file.is_absolute() else target_file.resolve()
        if not target.is_file() or not target.is_relative_to(root):
            return result | {"reason": "Target must be an existing file within the project root."}
        detected = route_for(str(target))
        if route and route != detected:
            return result | {"reason": "Requested route does not match the target's Atlas route."}
        route = detected
    elif route is None:
        languages = project_languages(root)
        route = languages[0] if len(languages) == 1 else None
    result["route"] = route
    if not route or route not in route_targets():
        return result | {"reason": "A single known language route is required."}
    try:
        resolution = gate_resolution(route, gate)
    except (OSError, ValueError, SystemExit) as error:
        return result | {"reason": f"Gate declaration is unavailable: {error}"}
    argv = resolution.get("argv")
    if not argv:
        return result | {"reason": resolution.get("why", "Gate has no declared command.")}
    tool = argv[0]
    result.update(selected_tool=tool, status="declared", reason="Gate command is declared; installation is unproven.")
    if not shutil.which(tool):
        return result
    result.update(
        status="installed", reason="Gate binary is installed; project configuration and execution are unproven."
    )
    if target is None:
        return result
    if root != resolved_once(ROOT):
        return result | {"reason": "Gate placement for an external project is unproven."}
    placed = placement(str(target), gate, argv)
    if placed.get("why"):
        return result | {"reason": str(placed["why"])}
    placed_argv = placed.get("argv")
    if not placed_argv:
        return result | {"reason": "Gate placement did not produce a command."}
    cwd = (Path.cwd() / placed.get("cwd", ".")).resolve()
    if not cwd.is_relative_to(root):
        return result | {"reason": "Gate placement is outside the project root."}
    return result | {
        "status": "installed",
        "command": shlex.join(placed_argv),
        "cwd": str(cwd),
        "reason": "Gate placement is known; project configuration, dependencies and execution remain unproven.",
    }


def plan_cross_language_verification(target_file: Path, project_root: Path) -> dict[str, Any]:
    """Plan verification sequence when a file intersects cross-language contract boundaries."""
    root = project_root.resolve()
    target = (root / target_file).resolve() if not target_file.is_absolute() else target_file.resolve()
    try:
        rel_target = target.relative_to(root).as_posix()
    except ValueError:
        rel_target = target.as_posix()

    if not target.is_relative_to(root) or not target.is_file():
        return {
            "target": rel_target,
            "is_cross_language": None,
            "affected_contracts": [],
            "plan_steps": [],
            "status": "unknown",
            "reason": "Target must be an existing file within the project root.",
        }
    contracts = detect_cross_language_contracts(root)
    affected_contracts = []
    for contract in contracts:
        evidence = Path(contract.evidence_path)
        if Path(rel_target) == evidence or (root / evidence).is_dir() and evidence in Path(rel_target).parents:
            affected_contracts.append(contract.to_dict())
    # A discovered schema does not identify producer/consumer components or compatible tests.
    steps = (
        [
            {
                "step": 1,
                "capability": TRACE_BOUNDARY,
                "action": "inspect_contract",
                "targets": [c["evidence_path"] for c in affected_contracts],
                "description": "Inspect the discovered contract; relationships and compatibility are unproven.",
            }
        ]
        if affected_contracts
        else []
    )
    return {
        "target": rel_target,
        "is_cross_language": None,
        "affected_contracts": affected_contracts,
        "plan_steps": steps,
        "status": "unknown",
        "reason": "Discovery alone does not establish cross-language relationships or required tests.",
    }


def main(argv: list[str] | None = None) -> int:
    """CLI dispatcher for capability negotiation and verification planning."""
    import argparse
    import json

    parser = argparse.ArgumentParser(description="Headron polyglot capability negotiation engine")
    parser.add_argument("target", help="Capability ID (int) or target file path")
    parser.add_argument("--root", default=".", help="Project root directory")
    parser.add_argument("--route", help="Language route override (python, rust, go, typescript)")
    parser.add_argument("--json", action="store_true", help="Print structured JSON result")
    args = parser.parse_args(argv)

    root = Path(args.root).resolve()

    if args.target.isdigit():
        cap_id = int(args.target)
        try:
            res = negotiate_capability(cap_id, root, route=args.route)
        except OSError as error:
            res = {
                "capability": cap_id,
                "route": args.route,
                "status": "unknown",
                "reason": f"scan_incomplete: {error}",
            }
        if args.json:
            print(json.dumps(res, indent=2))
        else:
            print(f"Capability {cap_id} [{res['route']}]: {res['status'].upper()} ({res['reason']})")
            if res.get("command"):
                print(f"Command: {res['command']}")
        return 0 if res["status"] in ("declared", "installed") else 1

    try:
        plan = plan_cross_language_verification(Path(args.target), root)
    except OSError as error:
        plan = {
            "target": args.target,
            "is_cross_language": None,
            "affected_contracts": [],
            "plan_steps": [],
            "status": "unknown",
            "reason": f"scan_incomplete: {error}",
        }
    if args.json:
        print(json.dumps(plan, indent=2))
    else:
        boundary_label = (
            "UNKNOWN"
            if plan["is_cross_language"] is None
            else "CROSS-LANGUAGE"
            if plan["is_cross_language"]
            else "LOCAL"
        )
        print(f"Target: {plan['target']} [{boundary_label}] | Steps: {len(plan['plan_steps'])}")
        for step in plan["plan_steps"]:
            print(f"  Step {step['step']}: {step['action']} (cap: {step['capability']})")
    return 0 if plan["status"] == "verified" else 1


if __name__ == "__main__":
    raise SystemExit(main())
