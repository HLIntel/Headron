"""Read-only applicable checks, derived from the existing policy and impact map."""

from __future__ import annotations

from pathlib import Path

import impact
from agentpolicy import required_gates
from atlascore import ROOT, resolved_once, route_for
from gateplace import gate_record


def tests_for_file(path: str, project_root: Path = ROOT) -> dict:
    """Plan checks for a file in this Headron checkout; never execute or reuse a verdict."""
    root = project_root.resolve()
    if root != resolved_once(ROOT) or root != resolved_once(impact.ROOT):
        raise ValueError("test impact evidence is scoped to this Headron checkout")
    candidate = Path(path)
    if not path or candidate.is_absolute() or ".." in candidate.parts:
        raise ValueError("path must be repository-relative")
    target = (root / candidate).resolve()
    if not target.is_relative_to(root) or not target.is_file():
        raise ValueError("path must resolve to a file within the repository")
    relative = target.relative_to(root).as_posix()
    if not route_for(relative):
        raise ValueError("no route for file")
    checks = [gate_record(relative, gate) for gate in required_gates({"change_class": "source_change"})]
    unavailable = [
        {"gate": row["gate"], "reason": row["why"], "verdict": "NOT RUN"}
        for row in checks
        if row["state"] != "runnable"
    ]
    measured = []
    data = impact.load()
    if data is None:
        unavailable.append({"gate": "impact map", "reason": "no valid impact map", "verdict": "NOT RUN"})
    else:
        records = data["groups"]
        for name in impact.groups():
            record = records.get(name)
            if not impact.valid_record(record):
                unavailable.append({"gate": name, "reason": "missing or invalid impact record", "verdict": "NOT RUN"})
            else:
                moved = [p for p, digest in record["deps"].items() if impact.digest(p) != digest]
                if moved:
                    unavailable.append({"gate": name, "reason": "impact record is stale", "verdict": "NOT RUN"})
                elif relative in record["deps"]:
                    measured.append({"group": name, "dependency": relative, "status": "measured"})
    return {
        "path": relative,
        "change_class": "source_change",
        "scope": "Baseline source-change gates only; other change classes may require additional gates.",
        "required_checks": checks,
        "measured_affected_tests": measured,
        "plausible_related_tests": [],
        "unavailable_checks": unavailable,
    }
