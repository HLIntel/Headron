#!/usr/bin/env python3
"""The typed MCP tool tables: per-file FEATURED, changed-set MIND_API, and the pre-3.66 names RENAMED.

Split out of headron_mcp.py so that server stays under MAX_CODE_LINES. Data only: each entry is the tool's
description, its public arguments and the verb they map to; headron_mcp.py builds schemas and argv from them.
"""

from __future__ import annotations

import extension

# THE TYPED TOOLS (3.60.0): one named tool per question an agent asks before it edits, read off the verb's parser,
# never typed twice. `args` maps each public name to the CLI's dest (`--for` reads badly as `for_`); `required`
# and `scope` are the refusals a verb's own parser does not make; `paths` maps each path-like argument to whether
# it must exist (a place or task name is not a path). Every entry's verb offers --json, so the verdict is always data;
# a `text` entry is answered as text.
FEATURED: dict[str, dict] = {
    **getattr(extension.load("parts"), "TOOLS", {}),
    "brief_file": {
        "verb": "port",
        "about": "Per-file: pre-edit brief for ONE file, combining its route, tier, owed gates and relevant lessons. For the rules alone use route_context; for an ordered plan use plan_file_steps.",
        "args": {"target": "target", "runtime": "runtime"},
        "required": ["target"],
        "paths": {"target": False},
    },
    "route_context": {
        "verb": "route",
        "about": "Per-file: resolve ONE file path to its language pack, rules, guide and precedence. For agent and model choice across changed files use recommend_agent.",
        "args": {"path": "path"},
        "required": ["path"],
        "paths": {"path": True},
    },
    "get_file_gate": {
        "verb": "gate",
        "about": "Per-file: look up the command and verification state of ONE named gate of a file, without executing it. For every gate a change owes use list_file_gates.",
        "args": {"path": "path", "gate": "gate", "change": "change"},
        "required": ["path"],
        "paths": {"path": True},
    },
    "plan_file_steps": {
        "verb": "steps",
        "about": "Per-file: build the ordered edit-and-check plan for ONE file, without executing it. For a set of changed files use plan_changed_files.",
        "args": {"path": "path", "runtime": "runtime", "change": "change", "tier": "tier"},
        "required": ["path"],
        "paths": {"path": True},
    },
    "search_failures": {
        "verb": "failures",
        "about": "Search recorded failure patterns and anti-drift rules by file (`for`), error text (`match`) or `id`; one scope is required. For the fixes that worked use search_practices.",
        "args": {"id": "id", "for": "for_", "match": "match", "limit": "limit"},
        "required": [],
        "scope": ["id", "for", "match"],
        "paths": {"for": False},
        "none_found": 1,  # `--match` with no hit: the CLI's exit 1, answered over MCP as a result, not an error
    },
    "search_practices": {
        "verb": "successes",
        "about": "Search proven practices that resolved recorded failure patterns, scoped by `id` or file (`for`). For the failures themselves use search_failures.",
        "args": {"id": "id", "for": "for_", "limit": "limit"},
        "required": [],
        "scope": ["id", "for"],
        "paths": {"for": False},
    },
    "list_file_gates": {
        "verb": "proof",
        "about": "Per-file: list the verification gates owed by ONE changed file, given its path, change class and risk modifiers. For one gate's command use get_file_gate; run verification in the CLI.",
        "args": {"path": "path", "task": "task", "change": "change", "modifier": "modifiers"},
        "required": ["path"],
        "paths": {"path": True},
    },
}

# MIND API TOOLS (3.60.0): orchestration layer exposed as MCP tools. Each calls the hosted
# Mind REST API when HEADRON_MIND_URL is set; otherwise use local `headron mind` execution.
MIND_API: dict[str, dict] = {
    "classify_changed_files": {
        "verb": "mind",
        "about": "Changed-file set: classify files by category and risk only, without gates or verification. For the gates they owe use plan_changed_files.",
        "args": {"files": "files"},
        "required": [],
        "paths": {"files": True},
        "flag": "--classify",
    },
    "plan_changed_files": {
        "verb": "mind",
        "about": "Changed-file set: classify files and return the gates and isolation they owe. For one file's ordered steps use plan_file_steps.",
        "args": {"files": "files"},
        "required": [],
        "paths": {"files": True},
        "flag": "--plan",
    },
    "recommend_agent": {
        "verb": "mind",
        "about": "Changed-file set: recommend the agent and model tier policy assigns to these files. For one file's language pack use route_context.",
        "args": {"files": "files"},
        "required": [],
        "paths": {"files": True},
        "flag": "--route",
    },
    "get_health": {
        "verb": "mind",
        "about": "Report Mind API health telemetry, cache statistics and system status.",
        "args": {},
        "required": [],
        "paths": {},
        "flag": "--health",
    },
    "list_receipts": {
        "verb": "mind",
        "about": "List recent verification receipts and their validation verdicts. To plan verification use list_file_gates.",
        "args": {"limit": "limit"},
        "required": [],
        "paths": {},
        "flag": "--receipts",
    },
    # SEARCH IS ALWAYS LOCAL: it reads the caller's own index, which a hosted service has never seen, and
    # the hosted contract (integrations/API-CONTRACTS.md) declares no search route to call.
    "search_code": {
        "verb": "mind",
        "about": "Search this repository's local code index for a symbol, path or phrase; returns ranked file hits.",
        "args": {"query": "query"},
        "required": ["query"],
        "paths": {},
        "flag": "--search",
        "value": "query",
        "local": True,
    },
}

# ONE NAMING CONVENTION (3.66.0): every typed tool is verb_noun, the convention the hosted Mind MCP already
# uses; per-file tools say `file`, changed-set tools say `changed_files`, lookups say `search_`. Glama scored
# the old mix (bare verbs beside a `mind_*` family, `route` beside `mind_route`) 2/5 for naming. The old
# names still CALL — a client wired to them keeps working — but are never listed, so they cost no schema.
RENAMED: dict[str, str] = {
    "port": "brief_file",
    "route": "route_context",
    "gate": "get_file_gate",
    "steps": "plan_file_steps",
    "failures": "search_failures",
    "successes": "search_practices",
    "proof": "list_file_gates",
    "mind_classify": "classify_changed_files",
    "mind_plan": "plan_changed_files",
    "mind_route": "recommend_agent",
    "mind_health": "get_health",
    "mind_receipts": "list_receipts",
    "mind_search": "search_code",
    "discover": "search_sources",
    "retrieve": "fetch_source",
    "read": "read_source",
}

TOOL = "headron"
# A VERB THAT RUNS ITS OWN ARGV IS NOT READ-ONLY (3.54.x): `slot` executes whatever follows it, so
# `["slot", "touch", "x"]` wrote a file through the "read-only" route. Such a verb is not offered at all.
# `verify` runs declared gates (and may write evidence / field events); keep it on the explicit CLI.
UNOFFERED = {
    "slot": "it runs the rest of its argv as a command",
    "run": "it runs the rest of its argv as a command",
    "verify": "it runs declared gates; use the CLI, not read-only MCP",
    "init": "it writes agent wiring files and runs declared checks; use the CLI",
}
