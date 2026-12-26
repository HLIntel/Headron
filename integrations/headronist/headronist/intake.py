"""Compact deterministic agent/chat handoff; Python stdlib only; never executes tasks."""

import argparse
import json
import sys

from . import registry

TASK_ROUTES = {
    "landing": ("landing", "navigation", "typography", "visualQuality"),
    "web": ("web", "responsive", "navigation", "visualQuality"),
    "mobile": ("responsive", "navigation", "typography", "visualQuality"),
    "presentation": ("typography", "palette", "universal", "visualQuality"),
    "slides": ("typography", "palette", "universal", "visualQuality"),
    "pdf": ("docs", "typography", "universal", "visualQuality"),
    "document": ("docs", "typography", "universal", "visualQuality"),
    "diagram": ("composition", "graphIntelligence", "universal"),
    "graph": ("graphIntelligence", "universal"),
    "chart": ("graphIntelligence", "universal"),
    "logo": ("image", "visualGeneration", "universal"),
    "website": ("web", "responsive", "navigation", "visualQuality", "universal"),
    "landing_page": ("landing", "navigation", "typography", "visualQuality", "universal"),
    "dashboard_quick_create": ("dashboard", "responsive", "graphIntelligence", "universal", "visualQuality"),
    "dashboard": ("dashboard", "responsive", "graphIntelligence", "universal", "visualQuality"),
    "visual_asset": ("image", "visualQuality"),
    "docs": ("docs", "typography", "visualQuality"),
    "motion": ("motion", "visualQuality"),
    "reference": ("referenceProfile", "compositionLibrary"),
    "visual_review": ("visualInspection", "visualQuality", "responsive"),
    "repair": ("repair", "visualInspection", "antiPatterns", "qualityGate"),
    "design_memory": ("designMemory", "referenceProfile", "expertise"),
    "asset_sourcing": ("assetSourcing", "image", "visualQuality"),
    "mcp_server": ("mcp", "localApi"),
    "design_system": ("tokens", "palette", "typography", "compat", "qualityGate"),
}
DEFAULT_CHECKS = (
    "no-overlap",
    "no-horizontal-overflow",
    "semantic-navigation",
    "reduced-motion",
    "no-fabricated-claims",
)
WEB_CHECKS = (*DEFAULT_CHECKS, "whole-page-swap")
# Each of these is explained in docs/PLATFORM-ADAPTATION.md; a test holds the two together.
PHONE_CHECKS = ("keyboard-open-and-close", "safe-area-insets", "touch-targets", "input-focus-zoom")
CHECKS = {
    "slides": ["narrative-and-reading-order", "text-legibility", "export-and-speaker-notes"],
    "presentation": ["narrative-and-reading-order", "text-legibility", "export-and-speaker-notes"],
    "pdf": ["page-breaks-and-margins", "reading-order-and-links", "export-and-print"],
    "document": ["heading-structure", "reading-order-and-links", "export-and-print"],
    "diagram": ["relationship-accuracy", "labels-and-reading-order", "text-alternative"],
    "graph": ["data-and-units", "appropriate-encoding", "text-or-table-alternative"],
    "chart": ["data-and-units", "appropriate-encoding", "text-or-table-alternative"],
    "web": list(WEB_CHECKS),
    "website": list(WEB_CHECKS),
    "mobile": [*WEB_CHECKS, *PHONE_CHECKS],
    "mcp_server": [
        "tool-descriptions",
        "bounded-input-schema",
        "errors-answer-the-request",
        "protocol-only-stdout",
        "read-only-annotations",
    ],
    "design_system": ["single-token-source", "contrast-in-both-themes", "component-states", "compatible-names"],
    "logo": ["originality-and-rights", "small-size-legibility", "light-dark-and-monochrome"],
}
MAX_BYTES = 32768


def check_constraints(c):
    if not isinstance(c, dict) or set(c) - {"viewport", "theme", "motion", "offline", "noExternalAssets"}:
        raise ValueError("Invalid constraints")
    for key, values in {
        "viewport": ("auto", "mobile", "tablet", "desktop", "split"),
        "theme": ("auto", "light", "dark"),
        "motion": ("off", "subtle", "enhanced"),
    }.items():
        if key in c and c[key] not in values:
            raise ValueError("Invalid " + key)
    for key in ("offline", "noExternalAssets"):
        if key in c and not isinstance(c[key], bool):
            raise ValueError("Invalid " + key)


def route(payload):
    if not isinstance(payload, dict):
        raise ValueError("Input must be a JSON object")
    if set(payload) - {"version", "task", "target", "intent", "content", "constraints", "evidence"}:
        raise ValueError("Unknown input fields")
    if payload.get("version") != "1":
        raise ValueError("Unsupported version")
    task = payload.get("task")
    if not isinstance(task, str) or task not in TASK_ROUTES:
        raise ValueError("Unsupported task")
    target = payload.get("target")
    if not isinstance(target, str) or not 0 < len(target) <= 160:
        raise ValueError("Invalid target")
    if not isinstance(payload.get("intent", ""), str) or len(payload.get("intent", "")) > 500:
        raise ValueError("Invalid intent")
    for key, limit, max_len in (("content", 24, 1200), ("evidence", 12, 256)):
        value = payload.get(key, [])
        if (
            not isinstance(value, list)
            or len(value) > limit
            or any(not isinstance(x, str) or len(x) > max_len for x in value)
        ):
            raise ValueError("Invalid " + key)
    check_constraints(payload.get("constraints", {}))
    reg = registry.load()
    constraints = payload.get("constraints", {})
    extra = []
    checks = list(CHECKS.get(task, DEFAULT_CHECKS))
    if constraints.get("viewport") == "mobile":
        extra.append("responsive")
        checks = list(dict.fromkeys((*checks, *PHONE_CHECKS)))
    if constraints.get("theme") in ("light", "dark"):
        extra.append("palette")
    if "motion" in constraints:
        extra.append("motion")
    if constraints.get("offline") or constraints.get("noExternalAssets"):
        extra.append("assetSourcing")
    routes = tuple(dict.fromkeys((*TASK_ROUTES[task], *extra)))
    paths = list(dict.fromkeys(p for r in routes for p in registry.resolve(r, reg)[1]))
    return {
        "version": "1",
        "task": task,
        "target": target,
        "routes": list(routes),
        "paths": paths,
        "status": {r: reg["status"].get(r, "unknown") for r in routes},
        "checks": checks,
        "note": "Routing only; no design rendered or verified.",
    }


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", default="-", help="JSON path or stdin")
    args = parser.parse_args(argv)
    try:
        if args.input == "-":
            raw = sys.stdin.buffer.read(MAX_BYTES + 1)
        else:
            with open(args.input, "rb") as source:
                raw = source.read(MAX_BYTES + 1)
        if len(raw) > MAX_BYTES:
            raise ValueError("Input too large")
        print(json.dumps(route(json.loads(raw)), sort_keys=True, separators=(",", ":")))
        return 0
    except (ValueError, UnicodeError, OSError, RecursionError) as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, separators=(",", ":")))
        return 2


if __name__ == "__main__":
    sys.exit(main())
