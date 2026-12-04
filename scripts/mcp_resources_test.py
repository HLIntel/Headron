#!/usr/bin/env python3
"""Case module for the MCP Core inventory resource, split from mcp_test.py to stay under the code cap.

run() takes the RUNNING atlas_test module and registers one case into its counted CASES.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from types import ModuleType
from typing import Any, cast

ROOT = CASES = mutated = atlas = cast(Any, None)  # bound by run() from the running atlas_test module


def run(module: ModuleType) -> None:
    global ROOT, CASES
    ROOT, CASES = module.ROOT, module.CASES
    import headron_mcp

    uri = "headron://core/inventory"
    listed = cast(Any, headron_mcp.handle({"id": 21, "method": "resources/list"}))["result"]["resources"]
    if uri not in {row["uri"] for row in listed}:
        raise SystemExit("FAIL resources/list omits the Core inventory")
    templates = cast(Any, headron_mcp.handle({"id": 24, "method": "resources/templates/list"}))
    if templates.get("result") != {"resourceTemplates": []}:
        raise SystemExit("FAIL resources/templates/list is not answered with an empty list")
    read = cast(Any, headron_mcp.handle({"id": 22, "method": "resources/read", "params": {"uri": uri}}))["result"]
    record = json.loads(read["contents"][0]["text"])
    cli = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "atlas.py"), "commands", "--inventory", "--json"],
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    if cli.returncode or record != json.loads(cli.stdout):
        raise SystemExit("FAIL MCP and CLI disagree on the installed Core inventory")
    prior = os.environ.get("HEADRON_MCP_VERBS")
    try:
        os.environ["HEADRON_MCP_VERBS"] = "port"
        narrowed = cast(Any, headron_mcp.handle({"id": 23, "method": "resources/list"}))["result"]["resources"]
    finally:
        if prior is None:
            os.environ.pop("HEADRON_MCP_VERBS", None)
        else:
            os.environ["HEADRON_MCP_VERBS"] = prior
    if uri in {row["uri"] for row in narrowed}:
        raise SystemExit("FAIL an inventory resource is offered to a client without the commands verb")
    CASES.append(
        (
            "an MCP inventory resource is read-only, matches the CLI, and follows the verb grant",
            "a client reading a contract it was not granted, or two interfaces disagreeing on the Core record",
        )
    )
    print("  ok    headron-mcp inventory: CLI parity and the commands verb grant both hold")
