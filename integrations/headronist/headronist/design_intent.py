"""Validate a design-intent record: a brief plus classified design decisions.

Validation only. Nothing is rendered, fetched or executed, and the check ids a
decision links to are not run.
"""

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

from . import intake, quality_gate

_PROFILE = json.loads(
    (Path(__file__).resolve().parent.parent / "contracts/reference-profile.v1.json").read_text(encoding="utf-8")
)
CLASSIFICATIONS = tuple(_PROFILE["evidence"]["classification"])
CONFIDENCE = tuple(_PROFILE["evidence"]["confidence"])
REFERENCE_TYPES = tuple(_PROFILE["inputs"]["allowed"])
MAX_REFERENCES = _PROFILE["inputs"]["maxReferences"]
DIMENSIONS = ("layout", "hierarchy", "typography", "color", "assets")
CHECK_IDS = tuple(
    sorted(
        set(intake.DEFAULT_CHECKS)
        | {check for checks in intake.CHECKS.values() for check in checks}
        | set(quality_gate.SURFACE_CHECKS)
    )
)
MAX_DECISIONS = 40
MAX_BYTES = 32768


def _object(value, name, required, optional=()):
    if not isinstance(value, dict):
        raise ValueError(name + " must be an object")
    if set(value) - set(required) - set(optional):
        raise ValueError("Unknown fields in " + name)
    if set(required) - set(value):
        raise ValueError("Missing fields in " + name)


def _text(value, name, max_len):
    if not isinstance(value, str) or not 0 < len(value) <= max_len:
        raise ValueError("Invalid " + name)


def _array(value, name, limit):
    if not isinstance(value, list) or len(value) > limit:
        raise ValueError("Invalid " + name)


def validate(payload):
    _object(payload, "input", ("version", "brief", "decisions"))
    if payload["version"] != "1":
        raise ValueError("Unsupported version")

    brief = payload["brief"]
    _object(brief, "brief", ("purpose", "audience"), ("constraints", "references"))
    _text(brief["purpose"], "purpose", 500)
    _text(brief["audience"], "audience", 500)
    intake.check_constraints(brief.get("constraints", {}))

    references = brief.get("references", [])
    _array(references, "references", MAX_REFERENCES)
    source_ids = set()
    for reference in references:
        _object(reference, "reference", ("sourceId", "type"), ("location",))
        _text(reference["sourceId"], "sourceId", 80)
        if reference["type"] not in REFERENCE_TYPES:
            raise ValueError("Invalid reference type")
        if "location" in reference:
            _text(reference["location"], "location", 512)
        if reference["sourceId"] in source_ids:
            raise ValueError("Duplicate sourceId")
        source_ids.add(reference["sourceId"])

    decisions = payload["decisions"]
    _array(decisions, "decisions", MAX_DECISIONS)
    linked = set()
    for decision in decisions:
        _object(decision, "decision", ("dimension", "claim", "classification"), ("confidence", "sourceId", "checks"))
        if decision["dimension"] not in DIMENSIONS:
            raise ValueError("Invalid dimension")
        _text(decision["claim"], "claim", 1200)
        classification = decision["classification"]
        if classification not in CLASSIFICATIONS:
            raise ValueError("Invalid classification")
        if "confidence" in decision and decision["confidence"] not in CONFIDENCE:
            raise ValueError("Invalid confidence")
        if "sourceId" in decision:
            _text(decision["sourceId"], "sourceId", 80)
            if classification == "user-specified":
                raise ValueError("A user-specified decision cites no sourceId")
            if decision["sourceId"] not in source_ids:
                raise ValueError("Unknown sourceId")
        elif classification == "observed":
            raise ValueError("An observed decision needs a sourceId")
        checks = decision.get("checks", [])
        _array(checks, "checks", len(CHECK_IDS))
        if any(check not in CHECK_IDS for check in checks):
            raise ValueError("Unknown check id")
        if len(set(checks)) != len(checks):
            raise ValueError("Duplicate check id")
        linked.update(checks)

    counts = Counter(decision["classification"] for decision in decisions)
    return {
        "version": "1",
        "ok": True,
        "decisions": {name: counts[name] for name in CLASSIFICATIONS},
        "linkedChecks": sorted(linked),
        "unlinkedDecisions": sum(1 for decision in decisions if not decision.get("checks")),
        "note": "Record validated only; no design rendered and no linked check run.",
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description="Validate a design-intent record")
    parser.add_argument("--input", default="-", help="JSON path or stdin")
    args = parser.parse_args(argv)
    try:
        if args.input == "-":
            raw = sys.stdin.buffer.read(MAX_BYTES + 1)
        else:
            with open(args.input, "rb") as handle:
                raw = handle.read(MAX_BYTES + 1)
        if len(raw) > MAX_BYTES:
            raise ValueError("Input too large")
        print(json.dumps(validate(json.loads(raw)), sort_keys=True, separators=(",", ":")))
        return 0
    except (ValueError, OSError, RecursionError) as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, separators=(",", ":")))
        return 2


if __name__ == "__main__":
    sys.exit(main())
