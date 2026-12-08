#!/usr/bin/env python3
"""The interaction bridge's MCP tools: search_sources, fetch_source, read_source; typed schemas over `headron bridge`.

Split out of headron_mcp.py so that server stays under MAX_CODE_LINES, and so a tool's input schema and the
CLI argv it runs are written once, here. The server imports these; scripts/bridge.py does the work.
"""

from __future__ import annotations

import json

# THE INTERACTION BRIDGE: keyless public sources behind three verbs. Each property is the schema an agent
# sees and the `bridge` flag its value rides on, so a tool's input and the CLI it runs are written once.
BRIDGE_API: dict[str, dict] = {
    "search_sources": {
        "about": "Search the offline catalogue for the keyless public source (vulnerabilities, packages, docs, release lifecycles) that answers a question; ranked, with each provider's operations and parameters. Then call fetch_source.",
        "mode": "--discover",
        "props": {
            "query": ("--query", {"type": "string", "description": "Words describing what you need"}),
            "category": ("--category", {"type": "string", "description": "Keep one category only"}),
        },
        "required": [],
    },
    "fetch_source": {
        "about": "Fetch one operation of a source found by search_sources, live (read-only, allowed hosts only, cached): a bounded summary, its section names, and evidence (source URL, retrieved_at, sha256). Page through it with read_source.",
        "mode": "--retrieve",
        "props": {
            "provider": (None, {"type": "string", "description": "A provider id discover returned"}),
            "query": ("--query", {"type": "string", "description": "The value of the operation's query parameter"}),
            "params": (
                "--params",
                {
                    "type": "object",
                    "additionalProperties": {"type": "string"},
                    "description": "Other declared parameters",
                },
            ),
            "operation": (
                "--operation",
                {"type": "string", "description": "Operation name; default is the provider's"},
            ),
            "refresh": (
                "--refresh",
                {"type": "boolean", "description": "Fetch even when a fresh cached answer exists"},
            ),
        },
        "required": ["provider"],
    },
    "read_source": {
        "about": "Page through a document fetch_source stored, locally: a declared section or a JSON Pointer, from an offset.",
        "mode": "--read",
        "props": {
            "resource_id": (
                None,
                {"type": "string", "pattern": "^[0-9a-f]{32}$", "description": "The resource_id retrieve returned"},
            ),
            "section": (
                "--section",
                {"type": "string", "description": "A section name retrieve listed, or a JSON Pointer such as /info"},
            ),
            "offset": (
                "--offset",
                {
                    "type": "integer",
                    "minimum": 0,
                    "description": "Character offset; next_offset from the previous page",
                },
            ),
        },
        "required": ["resource_id"],
    },
}


def bridge_schema(name: str) -> dict:
    spec = BRIDGE_API[name]
    props = {public: schema for public, (_, schema) in spec["props"].items()}
    return {"type": "object", "properties": props, "required": spec["required"], "additionalProperties": False}


def bridge_argv(name: str, arguments: dict) -> tuple[list[str], dict]:
    """`bridge <mode>` with each value as `--flag=value`, so no value is ever read as an option; it resolves no path."""
    spec = BRIDGE_API[name]
    if unknown := sorted(set(arguments) - set(spec["props"])):
        raise ValueError(f"'{name}' takes no argument(s) {unknown}")
    if missing := [p for p in spec["required"] if not arguments.get(p)]:
        raise ValueError(f"'{name}' needs {missing}")
    argv = ["bridge"]
    for public, (flag, schema) in spec["props"].items():
        value = arguments.get(public)
        if value is None:
            continue
        kind = schema["type"]
        if kind == "boolean":
            if not isinstance(value, bool):
                raise ValueError(f"'{public}' is a boolean")
            argv += [flag] if value else []
            continue
        if kind == "object":
            if not isinstance(value, dict) or not all(isinstance(v, str) for v in value.values()):
                raise ValueError(f"'{public}' is an object of strings")
            value = json.dumps(value)
        elif kind == "integer" and (isinstance(value, bool) or not isinstance(value, int) or value < 0):
            raise ValueError(f"'{public}' is a non-negative integer")
        elif kind == "string" and not isinstance(value, str):
            raise ValueError(f"'{public}' is a string")
        argv.append(f"{flag or spec['mode']}={value}")
    if not any(t.split("=", 1)[0] == spec["mode"] for t in argv):
        argv.append(spec["mode"])
    return argv + ["--json"], {}


def bridge_tools(annotations: dict) -> list[dict]:
    """The three tools as tools/list shows them; only retrieve reaches the network."""
    return [
        {
            "name": name,
            "description": spec["about"],
            "inputSchema": bridge_schema(name),
            "annotations": {**annotations, "openWorldHint": name == "fetch_source"},
        }
        for name, spec in BRIDGE_API.items()
    ]
