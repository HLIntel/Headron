"""Shared first-glance facts for entry pages and structured metadata.

One block, so README.md, llms.txt, CHAT.md and .agent/bootstrap.json cannot disagree. What code knows
comes from code: the Python floor and dependency names from pyproject.toml, setup paths shared with onboard.
"""

from __future__ import annotations

import json
import re
import tomllib

from atlascore import atlas, read

INIT_FILES = {
    "instructions": "AGENTS.md",
    "include": "CLAUDE.md",
    "server": ".mcp.json",
    "server_toml": ".codex/config.toml",
    "workspace_server": ".cursor/mcp.json",
    "workflow": ".github/workflows/headron.yml",
    "badge": "README.md",
}


def distribution_errors() -> list[str]:
    """A registry install must resolve the same package, release and server as a local install."""
    try:
        project = tomllib.loads(read("pyproject.toml"))["project"]
        registry = json.loads(read("server.json"))
        packages = [p for p in registry["packages"] if p["registryType"] == "pypi"]
        (package,) = packages
        entry = project["scripts"]["headron-mcp"]
        if (
            package["identifier"] == project["name"]
            and package["version"] == registry["version"] == read("VERSION").strip()
            and package["transport"]["type"] == "stdio"
            and project["scripts"][project["name"]] == entry == "atlas_cli:mcp_main"
            and registry["repository"]["url"] == project["urls"]["Source"]
            and registry["websiteUrl"] == project["urls"]["Homepage"]
        ):
            return []
    except (KeyError, TypeError, ValueError):
        pass
    return ["server.json must match the package name, release, links and MCP launcher in pyproject.toml and VERSION"]


def glance_facts() -> dict:
    """The first-glance answers, with what code knows rendered from code: a typed list would age."""
    project = tomllib.loads(read("pyproject.toml"))["project"]
    deps = ", ".join(re.split(r"[\s<>=!~\[;]", d, maxsplit=1)[0] for d in project["dependencies"])
    g = atlas()["glance"]
    return {
        "is": g["is"],
        "is_not": g["is_not"],
        "needs": f"Python {project['requires-python']}, {deps}. {g['needs']}",
        "init_writes": [*INIT_FILES.values(), ".git/hooks/pre-commit"],
        "init_note": g["init"],
        "mind": g["mind"],
    }


def glance_lines() -> list[str]:
    """One block for every entry a person or agent opens first, so no two entries can disagree."""
    g = glance_facts()
    return [f"- {g['is']}", f"- {g['is_not']}", f"- {g['init_note']}", f"- {g['mind']}"]
