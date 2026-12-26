#!/usr/bin/env python3
"""`headron design`: the design module's tools and checks, through Headron's own command line and MCP route.

The module at integrations/headronist keeps its own tool table, schemas and checks; nothing is copied here. A tool is
called through the module's MCP dispatch, so an argument is validated by the schema the module publishes. Importing
the module stays inside a call: a command that is not about design never loads it.

  headron design                                       the tools, each with its arguments
  headron design inspect --args '{"route":"multiview"}' one tool's answer; exit 1 when it is refused
  headron design --verify                              the module's own static checks; exit 1 on a FAIL

proves: a tool's answer is the module's own, and --verify reports each check the module declares by its own state.
does_not_prove: that a rendered page looks right: the rendered audit needs a browser and is printed as NOT RUN.
closed_by: `python -m headronist.verify --rendered` in integrations/headronist, then a person looking at the page.
"""

from __future__ import annotations

import argparse
import importlib
import json
import sys
from types import ModuleType
from typing import Any

from atlascore import ROOT

MODULE = ROOT / "integrations" / "headronist"
PREFIX = "design_"


def module(name: str) -> ModuleType:
    """One module of the design package, imported from its own root."""
    if str(MODULE) not in sys.path:
        sys.path.append(str(MODULE))
    return importlib.import_module(f"headronist.{name}")


def tools() -> list[dict[str, Any]]:
    """Every tool the module publishes, by its short name."""
    return [
        {
            "tool": tool["name"].removeprefix(PREFIX),
            "about": tool["description"],
            "required": tool["inputSchema"].get("required", []),
            "arguments": sorted(tool["inputSchema"].get("properties", {})),
        }
        for tool in module("mcp").TOOLS
    ]


def call(tool: str, arguments: object) -> dict[str, Any]:
    """One tool's answer. A refusal, the module's or this one's, raises ValueError with its words."""
    if not isinstance(arguments, dict):
        raise ValueError("--args is one JSON object")
    params = {"name": PREFIX + tool.removeprefix(PREFIX), "arguments": arguments}
    answer = module("mcp").dispatch({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": params})
    if "error" in answer:
        raise ValueError(answer["error"]["message"])
    text = answer["result"]["content"][0]["text"]
    if answer["result"]["isError"]:
        raise ValueError(text)
    return {"mode": "call", "tool": tool.removeprefix(PREFIX), "answer": json.loads(text)}


def verify() -> dict[str, Any]:
    """The module's static receipt, as rows. The rendered audit it did not run stays a NOT RUN row."""
    record = module("verify").run_verify()
    rows = [{key: check[key] for key in ("id", "state", "why") if key in check} for check in record["checks"]]
    return {"mode": "verify", "failed": [row["id"] for row in rows if row["state"] == "FAIL"], "checks": rows}


def _run(args: argparse.Namespace) -> tuple[dict[str, Any], int]:
    if args.verify:
        record = verify()
        return record, 1 if record["failed"] else 0
    if args.tool:
        return call(args.tool, json.loads(args.args)), 0
    return {"mode": "list", "tools": tools()}, 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="headron design", description=(__doc__ or "").splitlines()[0])
    parser.add_argument("tool", nargs="?", default=None)
    parser.add_argument("--args", default="{}")
    parser.add_argument("--verify", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    record: dict[str, Any]
    try:
        record, code = _run(args)
    except ValueError as error:
        code = 1
        record = {"mode": "refused", "error": str(error)}
    if args.json:
        print(json.dumps({"command": "design", "schema": 1, **record}, indent=2, ensure_ascii=False))
    elif record["mode"] == "list":
        print("\n".join(f"{row['tool']:<20} {', '.join(row['arguments'])}" for row in record["tools"]))
    elif record["mode"] == "verify":
        print("\n".join(f"{row['state']:<8} {row['id']}  {row.get('why', '')}".rstrip() for row in record["checks"]))
    else:
        print(json.dumps(record.get("answer", record), indent=1, ensure_ascii=False))
    return code


if __name__ == "__main__":
    raise SystemExit(main())
