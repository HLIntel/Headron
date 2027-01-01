"""`headron agent <contract> [--json]`: does a `headron.agent/1` contract name only what this registry can do?

A proof agent declares what it is for and the capabilities it uses, by their names in tools/operations.json, the
registry every CLI verb and MCP tool comes from. Nothing here runs the agent: this checks the contract against the
registry and fails closed.

    schema: headron.agent/1
    name: test-integrity
    purpose: find the tests a change weakened
    capabilities: [change.review, tests.for_file]
    read_only: true

- FAIL: a wrong schema, an unknown or repeated capability, an empty field, or a key the contract does not define
- NOT RUN: a capability no operation serves, or `read_only: true` over one the registry never declares read-only. A capability is
  read-only when its measured permissions hold only read, Headron's own state and git (scripts/opeffects.py samples each git
  subcommand), or, where it declares none, when every operation is on the read-only MCP route; the claim is not refuted,
  it is unproven, so never a PASS
- PASS: every capability resolves, and every claim the contract makes is one the registry backs

proves: each capability a contract names is one this registry holds, with its id, pathway and evidence schema
does_not_prove: what the agent does when it runs; that is its receipts' to show
closed_by: agentcontract_test.py, which plants each refusal
"""

from __future__ import annotations

import difflib
import json
import re
from collections import Counter
from pathlib import Path
from typing import Any

from atlascore import ROOT, strict_yaml, text_of

SCHEMA = "headron.agent/1"
KEYS = {"schema", "name", "purpose", "capabilities", "read_only"}
NAME = re.compile(r"[a-z][a-z0-9-]{1,47}")
CODES = {"PASS": 0, "FAIL": 1, "NOT RUN": 2}


READ_ONLY_EFFECTS = frozenset({"read", "state", "spawn"})
READ_ONLY_EXECUTABLES = frozenset({"git"})


def _read_only(permissions: Any, ops: list[dict]) -> bool:
    """Measured permissions decide when declared; otherwise every operation must be on the read-only MCP route."""
    if isinstance(permissions, dict):
        return (
            set(permissions["effects"]) <= READ_ONLY_EFFECTS
            and set(permissions["executables"]) <= READ_ONLY_EXECUTABLES
        )
    return bool(ops) and all(
        o.get("effect") in ("read", "undeclared") and (o.get("mcp") or {}).get("effect") == "read" for o in ops
    )


def registry(root: Path = ROOT) -> dict[str, dict[str, Any]]:
    """Each capability by name, with the operations that serve it and whether every operation declares read access."""
    held = json.loads(text_of(root / "tools" / "operations.json"))
    ops: dict[int, list[dict]] = {}
    for op in held["operations"]:
        ops.setdefault(op.get("capability"), []).append(op)
    return {
        c["name"]: {
            "id": c["capability"],
            "pathway": c["pathway"],
            "evidence": c["evidence"],
            "operations": [o["id"] for o in ops.get(c["capability"], [])],
            "permissions": c.get("permissions", "undeclared"),
            "read_only": _read_only(c.get("permissions"), ops.get(c["capability"], [])),
        }
        for c in held["capabilities"]
    }


def check(contract: Any, known: dict[str, dict[str, Any]]) -> dict[str, Any]:
    """The verdict, its findings, and each named capability resolved. Pure: the registry is passed in."""
    fail: list[str] = []
    unproven: list[str] = []
    given = contract if isinstance(contract, dict) else {}
    if not isinstance(contract, dict):
        fail.append("the contract is not a mapping")
    if given.get("schema") != SCHEMA and isinstance(contract, dict):
        fail.append(f"schema is not {SCHEMA}")
    fail += [f"{key}: not a key of {SCHEMA}" for key in sorted(set(given) - KEYS, key=str)]
    if isinstance(contract, dict) and (not isinstance(given.get("name"), str) or not NAME.fullmatch(given["name"])):
        fail.append("name: lowercase letters, digits and dashes, 2 to 48, starting with a letter")
    if isinstance(contract, dict) and (not isinstance(given.get("purpose"), str) or not given["purpose"].strip()):
        fail.append("purpose: say in one line what the agent is for")
    named = given.get("capabilities")
    if isinstance(contract, dict) and (not isinstance(named, list) or not named):
        fail.append("capabilities: a list of at least one capability name")
    names = [n for n in named if isinstance(n, str)] if isinstance(named, list) else []
    if isinstance(named, list) and len(names) != len(named):
        fail.append("capabilities: each name must be a string")
    fail += [f"capabilities: {n} is named twice" for n in sorted(n for n, count in Counter(names).items() if count > 1)]
    resolved = []
    for name in dict.fromkeys(names):
        if name not in known:
            near = difflib.get_close_matches(name, known, n=1)
            fail.append(f"capabilities: {name} is not in the registry" + (f"; did you mean {near[0]}?" if near else ""))
            continue
        resolved.append({"name": name, **known[name]})
    if "read_only" in given and not isinstance(given["read_only"], bool):
        fail.append("read_only: true or false")
    unproven += [f"{c['name']}: no operation serves it here" for c in resolved if not c["operations"]]
    if given.get("read_only") is True:
        unproven += [f"{c['name']}: the registry does not declare it read-only" for c in resolved if not c["read_only"]]
    verdict = "FAIL" if fail else "NOT RUN" if unproven else "PASS"
    return {"verdict": verdict, "findings": fail + unproven, "capabilities": resolved}


def main(argv: list[str]) -> int:
    paths = [a for a in argv if not a.startswith("--")]
    if len(paths) != 1:
        raise SystemExit("agent: name one headron.agent/1 contract (YAML or JSON)")
    path = Path(paths[0])
    try:
        contract = strict_yaml(text_of(path), str(path))  # JSON is YAML
    except (OSError, ValueError) as error:
        print(f"agent: FAIL: cannot read {path}: {error}")
        return CODES["FAIL"]
    record = {"command": "agent", "contract": str(path), **check(contract, registry())}
    if "--json" in argv:
        print(json.dumps(record, indent=2))
    else:
        print(f"agent {record['verdict']}: {path}")
        for finding in record["findings"]:
            print(f"  {finding}")
        for cap in record["capabilities"]:
            print(f"  {cap['id']} {cap['name']} -> {', '.join(cap['operations']) or 'no operation'}")
    return CODES[record["verdict"]]
