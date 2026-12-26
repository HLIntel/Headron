"""Generate tools/operations.json: every CLI verb and MCP tool once, readable without importing Python.

    operations_file.py            exit 1 when the file and its sources disagree
    operations_file.py --write    regenerate it

Separate from headron_mcp.py, which would cross MAX_CODE_LINES with it, and imported by nothing that
headron_mcp imports, so it closes no import cycle.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

import headron_mcp
import mcp_bridge
from atlascore import ROOT, text_of
from capability_catalog import capability_of, registry_errors, registry_record
from commands import RUN_BY_NAME, argument_bindings, command_table
from mcp_tools import FEATURED, MIND_API, TOOL, UNOFFERED


def _operation(ident: str, cli: dict | None, mcp: dict | None, inputs: dict | str, output: str, **more: str) -> dict:
    """One operation. `version` fingerprints its contract, so it moves exactly when the contract does."""
    body = {
        "capability": capability_of(ident),
        "effect": more.pop("effect", "undeclared"),
        "input_schema": inputs,
        "output_schema": output,
        "cli": cli,
        "mcp": mcp,
        **more,
    }
    digest = hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()[:12]
    return {"id": ident, "version": digest, **body}


def _record_refs() -> dict[str, str]:
    """verb -> the declared schema of its `--json` record, by the two rules agreement.output_schema_errors reads."""
    refs = {}
    for path in sorted((ROOT / "tools").glob("*.schema.json")):
        schema = json.loads(text_of(path))
        if path.name == "atlas-output.schema.json":
            refs |= {name: f"tools/{path.name}#/$defs/{name}" for name in schema.get("$defs") or {}}
        const = str(((schema.get("properties") or {}).get("schema") or {}).get("const"))
        if const.startswith("headron-") and const.endswith("/1"):
            refs[const.removeprefix("headron-").removesuffix("/1")] = f"tools/{path.name}"
    return refs


def operations() -> dict:
    """Every CLI verb and MCP tool, once, from the parser and the MCP tool tables.

    An effect is stated only where one is declared: the MCP route annotates its tools read-only. No CLI
    verb declares one, so each stays "undeclared", which a client must not read as "read".
    """
    refs, table = _record_refs(), command_table()
    effect = "read" if headron_mcp.ANNOTATIONS["readOnlyHint"] else "undeclared"

    def tool(name: str, schema: dict) -> dict:
        return {"tool": name, "effect": effect, "input_schema": schema}

    def output(verb: str) -> str:
        takes_json = any("--json" in a.option_strings for a in table[verb]["arguments"])
        return refs.get(verb, "undeclared") if takes_json else "undeclared"

    featured = {spec["verb"]: name for name, spec in FEATURED.items()}
    if len(featured) != len(FEATURED):
        raise ValueError("two FEATURED tools name one verb; an operation holds one MCP binding")
    rows = []
    for verb, row in table.items():
        passthrough = verb in RUN_BY_NAME  # its instrument owns the flags, so no parser declares them
        inputs = "undeclared" if passthrough else argument_bindings(row["arguments"])
        name = featured.get(verb)
        rows.append(
            _operation(
                verb,
                {"argv": [verb], "inputs": inputs},
                tool(name, headron_mcp._featured_schema(name)) if name else None,
                "undeclared" if passthrough else headron_mcp.arguments_schema(row["arguments"]),
                output(verb),
                **({"mcp_withheld": UNOFFERED[verb]} if verb in UNOFFERED else {}),
            )
        )
    for name, spec in MIND_API.items():
        styles = {"files": (None, "positional_list"), "limit": ("--limit", "value")}
        styles[spec.get("value", "")] = (None, "positional")
        schema = headron_mcp._mind_api_schema(name)
        inputs = [dict(zip(("name", "flag", "style"), (key, *styles[key]), strict=True)) for key in spec["args"]]
        cli = {"argv": [spec["verb"], spec["flag"]], "inputs": inputs}
        ident = f"{spec['verb']}.{spec['flag'].removeprefix('--')}"
        rows.append(_operation(ident, cli, tool(name, schema), schema, output(spec["verb"])))
    for name, spec in mcp_bridge.BRIDGE_API.items():
        schema = mcp_bridge.bridge_schema(name)
        inputs = [
            {
                "name": key,
                "flag": flag,
                "style": "positional"
                if flag is None
                else {"boolean": "switch", "object": "json"}.get(prop["type"], "value"),
            }
            for key, (flag, prop) in spec["props"].items()
        ]
        cli = {"argv": ["bridge", spec["mode"]], "inputs": inputs}
        ident = f"bridge.{spec['mode'].removeprefix('--')}"
        rows.append(_operation(ident, cli, tool(name, schema), schema, output("bridge")))
    generic = headron_mcp._generic_schema()
    # The generic tool has no CLI verb and exists only on the read-only route, so that route's effect is its own.
    fallback = _operation(TOOL, None, tool(TOOL, generic), generic, "undeclared", effect=effect)
    return {"schema": "headron-operations/1", "operations": [*rows, fallback], **registry_record()}


def operations_text() -> str:
    """The bytes of tools/operations.json."""
    return json.dumps(operations(), indent=2) + "\n"


def operations_errors(path: Path | None = None) -> list[str]:
    path = path or ROOT / "tools" / "operations.json"
    held = operations()
    found = registry_errors([op["id"] for op in held["operations"]])
    if path.is_file() and text_of(path) == json.dumps(held, indent=2) + "\n":
        return found
    return [*found, "tools/operations.json drift: run operations_file.py --write"]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--write", action="store_true", help="regenerate the file instead of only checking it")
    if parser.parse_args(argv).write:
        (ROOT / "tools" / "operations.json").write_text(operations_text(), encoding="utf-8")
    errors = operations_errors()
    print("\n".join(errors) or "tools/operations.json matches its sources")
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
