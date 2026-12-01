#!/usr/bin/env python3
"""MCP resources served on demand: atlas sections and the installed Core inventory.

Split out of headron_mcp.py so that server stays under MAX_CODE_LINES, and so the resource contract
has one testable home. The read-only route is injected: the inventory is read by calling the same
`headron commands --inventory --json` the CLI answers, through the server's bounded child-process
path, never by building a record that bypasses the verb grant.
"""

from __future__ import annotations

from collections.abc import Callable

from atlascore import atlas

INVENTORY = {
    "uri": "headron://core/inventory",
    "name": "Core inventory",
    "mimeType": "application/json",
    "description": "Installed CLI commands, microprograms, capability definitions, routes and schemas.",
}


def resources(granted: Callable[[], list[str]]) -> dict:
    listed = [
        {
            "uri": f"headron://atlas/{key}",
            "name": key,
            "mimeType": "application/yaml",
            "description": f"atlas.yaml/{key}",
        }
        for key in atlas()
    ]
    if "commands" in granted():
        listed.append(INVENTORY)
    return {"resources": listed}


def read(params: dict, granted: Callable[[], list[str]], call: Callable[[str, dict], dict], tool: str) -> dict:
    import yaml  # noqa: PLC0415

    uri = str(params.get("uri"))
    if uri == INVENTORY["uri"] and "commands" in granted():
        result = call(tool, {"argv": ["commands", "--inventory", "--json"]})
        if result.get("isError"):
            raise ValueError(result["content"][0]["text"])
        import json  # noqa: PLC0415

        text = json.dumps(result["structuredContent"]["record"])
        return {"contents": [{"uri": uri, "mimeType": INVENTORY["mimeType"], "text": text}]}
    key = uri.removeprefix("headron://atlas/")
    if not uri.startswith("headron://atlas/") or key not in atlas():
        raise KeyError(uri)
    text = yaml.safe_dump({key: atlas()[key]}, sort_keys=False, allow_unicode=True)
    return {"contents": [{"uri": uri, "mimeType": "application/yaml", "text": text}]}
