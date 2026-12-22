"""Host manifests rendered from the one declaration in atlas.yaml/mcp_servers.

A host is not an adapter. It reads a config SHAPE, so this file holds one renderer per shape and
atlas.yaml/mcp_servers/manifests says which file takes which. atlasgen.py maps them into
GENERATED_FILES, so `index --write` writes them and `check` fails when a manifest is edited by hand.
"""

from __future__ import annotations

import functools
import json
from collections.abc import Callable
from typing import Any

from atlascore import atlas


def agent_plugins(servers: dict[str, dict[str, Any]], declared: dict[str, Any]) -> dict[str, Any]:
    """The agent-plugins.org mcp.json: every server names its transport."""
    return {
        "$schema": "https://agent-plugins.org/schemas/1.0.0/mcp.schema.json",
        "mcpServers": {
            name: {"type": "streamable-http" if "url" in spec else "stdio", **spec} for name, spec in servers.items()
        },
    }


def gemini_extension(servers: dict[str, dict[str, Any]], declared: dict[str, Any]) -> dict[str, Any]:
    """gemini-extension.json: no transport field, and a remote server is `httpUrl`."""
    return {
        "name": "headron",
        "version": str(atlas()["version"]),
        "description": str(declared["about"]),
        "mcpServers": {
            name: {"httpUrl": spec["url"]} if "url" in spec else dict(spec) for name, spec in servers.items()
        },
    }


SHAPES: dict[str, Callable[[dict[str, dict[str, Any]], dict[str, Any]], dict[str, Any]]] = {
    "agent_plugins": agent_plugins,
    "gemini_extension": gemini_extension,
}


def render(path: str) -> str:
    declared = atlas()["mcp_servers"]
    built = SHAPES[declared["manifests"][path]](declared["servers"], declared)
    return json.dumps(built, indent=2) + "\n"


MANIFEST_FILES: dict[str, Callable[[], str]] = {
    path: functools.partial(render, path) for path in atlas()["mcp_servers"]["manifests"]
}
