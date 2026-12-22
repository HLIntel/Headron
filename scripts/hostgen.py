"""Host manifests rendered from the one declaration in atlas.yaml/mcp_servers.

A host is not an adapter. It reads a config SHAPE, so this file holds one renderer per shape and
atlas.yaml/mcp_servers/manifests says which file takes which. atlasgen.py maps them into
GENERATED_FILES, so `index --write` writes them and `check` fails when a manifest is edited by hand.
"""

from __future__ import annotations

import functools
import json
import tomllib
from collections.abc import Callable
from typing import Any

from atlascore import atlas, read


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


def _description(declared: dict[str, Any]) -> str:
    return str(declared["about"]).removesuffix(".") + str(declared["listing"]["beside"])


def plugin_manifest(servers: dict[str, dict[str, Any]], declared: dict[str, Any]) -> dict[str, Any]:
    """The agent-plugins.org plugin.json; its servers are in mcp.json beside it."""
    listing = declared["listing"]
    return {
        "$schema": "https://agent-plugins.org/schemas/1.0.0/plugin.schema.json",
        "name": "headron",
        "version": str(atlas()["version"]),
        "description": _description(declared),
        "author": {"name": listing["author"], "url": listing["site"]},
        "homepage": listing["repository"],
        "repository": listing["repository"],
        "license": listing["license"],
        "keywords": list(listing["keywords"]),
    }


def cursor_plugin(servers: dict[str, dict[str, Any]], declared: dict[str, Any]) -> dict[str, Any]:
    """.cursor-plugin/plugin.json: names the skills folder and the rendered mcp.json."""
    listing = declared["listing"]
    return {
        "name": "headron",
        "version": str(atlas()["version"]),
        "displayName": "Headron",
        "description": _description(declared),
        "author": {"name": listing["author"]},
        "homepage": listing["repository"],
        "repository": listing["repository"],
        "license": listing["license"],
        "keywords": list(listing["keywords"]),
        "logo": listing["logo"],
        "skills": "./skills/",
        "mcpServers": "./mcp.json",
    }


def mcp_registry(servers: dict[str, dict[str, Any]], declared: dict[str, Any]) -> dict[str, Any]:
    """server.json for the MCP Registry: the published package and every declared remote."""
    listing, version = declared["listing"], str(atlas()["version"])
    return {
        "$schema": "https://static.modelcontextprotocol.io/schemas/2025-12-11/server.schema.json",
        "name": listing["registry_name"],
        "title": listing["registry_title"],
        "description": listing["registry_about"],
        "websiteUrl": listing["site"],
        "icons": [{"src": listing["icon"], "mimeType": "image/png", "sizes": ["180x180"]}],
        "repository": {"url": listing["repository"], "source": "github"},
        "version": version,
        "packages": [
            {
                "registryType": "pypi",
                # a client runs `uvx <identifier>`: only the code package has a command of its own name that serves
                "identifier": tomllib.loads(read("pyproject.toml"))["project"]["name"],
                "version": version,
                "transport": {"type": "stdio"},
            }
        ],
        "remotes": [{"type": "streamable-http", "url": spec["url"]} for spec in servers.values() if "url" in spec],
    }


SHAPES: dict[str, Callable[[dict[str, dict[str, Any]], dict[str, Any]], dict[str, Any]]] = {
    "agent_plugins": agent_plugins,
    "gemini_extension": gemini_extension,
    "plugin_manifest": plugin_manifest,
    "cursor_plugin": cursor_plugin,
    "mcp_registry": mcp_registry,
}


def render(path: str) -> str:
    declared = atlas()["mcp_servers"]
    built = SHAPES[declared["manifests"][path]](declared["servers"], declared)
    return json.dumps(built, indent=2) + "\n"


MANIFEST_FILES: dict[str, Callable[[], str]] = {
    path: functools.partial(render, path) for path in atlas()["mcp_servers"]["manifests"]
}
