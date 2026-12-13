"""Shared first-glance facts for entry pages and structured metadata.

One block, so README.md, llms.txt, CHAT.md and .agent/bootstrap.json cannot disagree. What code knows
comes from code: the Python floor and dependency names from pyproject.toml, setup paths shared with onboard.
"""

from __future__ import annotations

import re
import tomllib

from atlascore import atlas, read

INIT_FILES = {
    "instructions": "AGENTS.md",
    "include": "CLAUDE.md",
    "server": ".mcp.json",
    "server_toml": ".codex/config.toml",
    "workspace_server": ".cursor/mcp.json",
}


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
