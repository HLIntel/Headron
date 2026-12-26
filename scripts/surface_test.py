"""Planted breaks for surface.py: each one is refused by name, and what only grows passes.

Mind's route once kept the name `shard` and changed the values under it while every check passed. Run by the
case_modules gate, or alone: python scripts/surface_test.py
"""

from __future__ import annotations

import contextlib
import io
import json
import sys
import tempfile
from collections.abc import Callable
from pathlib import Path
from typing import Any

import surface

OUTPUT, INPUT = "tools/out.schema.json", "tools/agent-task.schema.json"
SCHEMA = {
    "$defs": {
        "area": {"enum": ["core", "docs"]},
        "route": {
            "type": "object",
            "required": ["shard"],
            "properties": {"shard": {"$ref": "#/$defs/area"}, "tier": {"type": "string"}},
        },
    }
}
TREE: dict[str, Any] = {
    OUTPUT: SCHEMA,
    INPUT: SCHEMA,
    surface.OPERATIONS: {
        "operations": [
            {
                "id": "find",
                "input_schema": {
                    "properties": {"shard": {"type": "string"}, "limit": {"type": "integer"}},
                    "required": [],
                },
                "cli": {"inputs": [{"name": "shard", "flag": "--shard"}, {"name": "limit", "flag": "--limit"}]},
            }
        ]
    },
    surface.MCP_TOOLS: {
        "renamed": {},
        "tools": {"search": {"arguments": {"q": "string", "n": "integer"}, "required": ["q"]}},
    },
    surface.MODULE_MAP: {"only_falls": {"lazy_imports": 2}},
}


def _put(path: str, *keys: str | int, value: object = None) -> Callable[[dict], None]:
    """An edit that sets `keys` in one file, or deletes the last one when `value` is None."""

    def edit(tree: dict) -> None:
        node = tree[path]
        for key in keys[:-1]:
            node = node[key]
        if value is None:
            del node[keys[-1]]
        else:
            node[keys[-1]] = value

    return edit


ROUTE = ("$defs", "route", "properties")
FIND = ("operations", 0, "input_schema")
BREAKS: dict[str, Callable[[dict], None]] = {
    # the values under an unchanged name: the defect this module exists for
    'out/route.shard="docs"': _put(OUTPUT, "$defs", "area", "enum", value=["core", "base"]),
    "out/route.shard": _put(OUTPUT, *ROUTE, "shard"),
    "out/route.shard:required": _put(OUTPUT, "$defs", "route", "required", value=[]),
    "out/route.tier:type": _put(OUTPUT, *ROUTE, "tier", value={"type": ["string", "null"]}),
    "out/route": _put(OUTPUT, "$defs", "route"),
    "agent-task/route.tier:required": _put(INPUT, "$defs", "route", "required", value=["shard", "tier"]),
    "agent-task/route.tier:closed": _put(INPUT, *ROUTE, "tier", value={"type": "string", "enum": ["a"]}),
    "command/find": _put(surface.OPERATIONS, "operations", value=[]),
    "command/find.shard": _put(surface.OPERATIONS, *FIND, "properties", "shard"),
    "command/find.limit:required": _put(surface.OPERATIONS, *FIND, "required", value=["limit"]),
    "command/find.shard:flag": _put(surface.OPERATIONS, "operations", 0, "cli", "inputs", 0, "flag", value="--layer"),
    "mcp/search": _put(surface.MCP_TOOLS, "tools", "search"),
    "mcp/search.n": _put(surface.MCP_TOOLS, "tools", "search", "arguments", "n"),
    "only_falls/lazy_imports:2->3": _put(surface.MODULE_MAP, "only_falls", "lazy_imports", value=3),
    "mcp/search.n:required": _put(surface.MCP_TOOLS, "tools", "search", "required", value=["q", "n"]),
}
GROWS: dict[str, Callable[[dict], None]] = {
    "a new output field": _put(OUTPUT, *ROUTE, "layer", value={"type": "string"}),
    "a new output value": _put(OUTPUT, "$defs", "area", "enum", value=["core", "docs", "mind"]),
    "an open output closed to a list": _put(OUTPUT, *ROUTE, "tier", value={"type": "string", "enum": ["a"]}),
    "an input opened": _put(INPUT, *ROUTE, "shard", value={"type": "string"}),
    "a count that fell": _put(surface.MODULE_MAP, "only_falls", "lazy_imports", value=1),
    "a new option": _put(surface.OPERATIONS, *FIND, "properties", "layer", value={"type": "string"}),
}


def _write(root: Path, tree: dict) -> None:
    for path in TREE:
        if path in tree:
            (root / path).write_text(json.dumps(tree[path]))
        else:
            (root / path).unlink()


def _judge(edit: Callable[[dict], None], message: str = "", version: str = "3.0.0") -> tuple[int, list[str], str]:
    """The exit code, the findings and the report for one edit on a scratch repository; `message` commits it."""
    with tempfile.TemporaryDirectory() as scratch:
        root = Path(scratch)
        for path in TREE:
            (root / path).parent.mkdir(exist_ok=True)
        (root / "VERSION").write_text("3.0.0\n")
        _write(root, TREE)
        identity = ("-c", "user.name=plant", "-c", "user.email=plant@example.invalid", "-c", "commit.gpgsign=false")
        surface._git(root, "init", "-q")
        surface._git(root, "add", "-A")
        surface._git(root, *identity, "commit", "-qm", "base")
        base = surface._git(root, "rev-parse", "HEAD").strip()
        tree = json.loads(json.dumps(TREE))
        edit(tree)
        _write(root, tree)
        (root / "VERSION").write_text(version + "\n")
        if message:
            surface._git(root, *identity, "commit", "-qam", message)
        said = io.StringIO()
        with contextlib.redirect_stdout(said):
            code = surface.main(["--root", str(root), "--base", base])
        return code, surface.findings(root, base), said.getvalue()


def test_each_break_is_refused_by_name() -> None:
    for finding, edit in BREAKS.items():
        code, found, said = _judge(edit)
        assert (code, finding in found) == (1, True), f"{finding}: exit {code}, {said}"


def test_a_surface_that_only_grows_passes() -> None:
    for what, edit in GROWS.items():
        code, found, _ = _judge(edit)
        assert (code, found) == (0, []), f"{what}: {found}"


def test_a_deleted_schema_is_refused() -> None:
    code, found, _ = _judge(lambda tree: tree.pop(OUTPUT))
    assert (code, found) == (1, [f"deleted/{OUTPUT}"])


def test_a_break_is_allowed_only_when_declared() -> None:
    edit = BREAKS["command/find.shard"]
    assert _judge(edit, "x\n\nBreaks: command/find.shard - replaced by --layer")[0] == 0
    assert _judge(edit, "x\n\nBreaks: command/find.shard")[0] == 1, "a trailer with no reason declares nothing"
    assert _judge(edit, version="4.0.0")[0] == 0
    assert _judge(edit, version="3.1.0")[0] == 1


def test_an_unknown_base_is_not_run() -> None:
    said = io.StringIO()
    with contextlib.redirect_stdout(said):
        assert surface.main(["--base", "no-such-ref"]) == 2
    assert "NOT RUN" in said.getvalue()


def main() -> int:
    cases = (
        test_each_break_is_refused_by_name,
        test_a_surface_that_only_grows_passes,
        test_a_deleted_schema_is_refused,
        test_a_break_is_allowed_only_when_declared,
        test_an_unknown_base_is_not_run,
    )
    for case in cases:
        case()
    print(f"surface_test: {len(cases)} cases, {len(BREAKS)} planted breaks refused, {len(GROWS)} additions pass")
    return 0


if __name__ == "__main__":
    sys.exit(main())
