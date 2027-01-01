#!/usr/bin/env python3
"""Case module for MCP tool naming (3.66.0) and the paths a changed-set tool reads, split from mcp_test.py to stay
under the code cap.

run() takes the RUNNING atlas_test module and registers one case into its counted CASES.
"""

from __future__ import annotations

import re
import subprocess
from pathlib import Path
from types import ModuleType
from typing import Any
from unittest import mock

import extension

TOOL_CALLS: dict[str, dict] = getattr(extension.load("cases"), "TOOL_CALLS", {})
EXPECTED_TOOL_NAMES: list[str] = [
    "headron",
    *TOOL_CALLS,
    *(
        "brief_file route_context get_file_gate plan_file_steps search_failures search_practices "
        "list_file_gates classify_changed_files plan_changed_files recommend_agent get_health list_receipts "
        "search_code search_sources fetch_source read_source"
    ).split(),
]

TOOL_TEST_CALLS = {
    "headron": {"argv": ["route", "scripts/headron_mcp.py", "--json"]},
    **TOOL_CALLS,
    "brief_file": {"target": "scripts/headron_mcp.py"},
    "route_context": {"path": "scripts/headron_mcp.py"},
    "get_file_gate": {"path": "scripts/headron_mcp.py", "gate": "formatter"},
    "plan_file_steps": {"path": "scripts/headron_mcp.py", "runtime": "claude"},
    "search_failures": {"for": "scripts/headron_mcp.py", "limit": 2},
    "search_practices": {"id": "gate_on_the_unpiped_exit_code"},
    "list_file_gates": {"path": "scripts/headron_mcp.py"},
    "classify_changed_files": {"files": ["scripts/headron_mcp.py"]},
    "plan_changed_files": {"files": ["scripts/headron_mcp.py"]},
    "recommend_agent": {"files": ["scripts/headron_mcp.py"]},
    "get_health": {},
    "list_receipts": {"limit": 5},
    "search_code": {"query": "classify_change"},
    "search_sources": {"query": "vulnerability", "category": "vulnerabilities"},
}

# A description points at a tool after `use`/`call`/`by`, or names any typed or renamed tool outright.
_TOOL_REF = re.compile(r"\b(?:use|call|by) ([a-z]+(?:_[a-z]+)+)\b|\b([a-z]+(?:_[a-z]+)+)\b")


def description_name_problems(tools: list[dict], known: set[str]) -> list[str]:
    """Every tool name a description points at must be listed."""
    listed = {t["name"] for t in tools}
    problems = []
    for t in tools:
        for pointed, word in _TOOL_REF.findall(t.get("description", "")):
            name = pointed or word
            if (pointed or name in known) and name not in listed:
                problems.append(f"{t['name']} names {name}")
    return problems


def _alias_parity(headron_mcp: Any, calls: dict[str, dict]) -> None:
    """Every pre-3.66 name still calls: same argv to the engine and the same reply as its new name."""
    for old, new in headron_mcp.RENAMED.items():
        replies, argvs = [], []
        for name in (old, new):
            engine = mock.Mock(side_effect=lambda argv: subprocess.CompletedProcess(argv, 0, '{"schema": 1}', ""))
            with (
                mock.patch.object(headron_mcp, "_hosted_mind_config", return_value=("", "")),
                mock.patch.object(headron_mcp, "_forkable", return_value=True),
                mock.patch.object(headron_mcp, "_forked", engine),
            ):
                replies.append(headron_mcp.call(name, dict(calls.get(new, {}))))
            argvs.append([c.args for c in engine.call_args_list])
        if replies[0] != replies[1] or argvs[0] != argvs[1]:
            raise SystemExit(f"FAIL alias {old} -> {new} differs: {argvs} {replies}")
        if replies[0]["content"][0]["text"].startswith("no tool"):
            raise SystemExit(f"FAIL alias {old} is refused as unknown: {replies[0]}")


def run(module: ModuleType) -> None:
    import headron_mcp

    tools = headron_mcp.tools()
    names = [t["name"] for t in tools]
    if listed_old := sorted(set(headron_mcp.RENAMED) & set(names)):
        raise SystemExit(f"FAIL tools/list lists pre-3.66 names: {listed_old}")
    known = {*headron_mcp.RENAMED, *headron_mcp.TYPED}
    if problems := description_name_problems(tools, known):
        raise SystemExit("FAIL tool descriptions name tools that are not listed: " + "; ".join(problems))
    # A PLANTED STALE NAME IS CAUGHT: a description still pointing at a renamed tool.
    planted = [{**tools[1], "description": tools[1]["description"] + " For the set use mind_plan."}, *tools[2:]]
    if not description_name_problems(planted, known):
        raise SystemExit("FAIL a description naming the renamed mind_plan passed the cross-reference check")

    _alias_parity(headron_mcp, TOOL_TEST_CALLS)
    # A DROPPED ALIAS IS CAUGHT: with RENAMED emptied inside call(), an old name must stop answering.
    with mock.patch.object(headron_mcp, "RENAMED", {}):
        if not headron_mcp.call("port", {"target": "x"})["content"][0]["text"].startswith("no tool"):
            raise SystemExit("FAIL an old name answered with the alias table emptied: the parity check proves nothing")

    module.CASES.append(
        (
            "every pre-3.66 MCP tool name calls its renamed tool, none is listed, and every name a description cites is",
            "a client wired to `route` or `mind_plan` broken by the rename, or a description sending agents to a dead name",
        )
    )
    print(f"  ok    mcp names: {len(headron_mcp.RENAMED)} aliases at parity, descriptions cite listed tools")


def check_deleted_files_ride_along() -> str:
    """A changed set from `git diff --name-only` names the files it deleted; refusing the set for one of them failed
    Mind on every change that removes code. Only a set where nothing exists is the wrong directory."""
    import headron_mcp

    top = Path(__file__).resolve().parent.parent
    here, gone = str(top / "scripts" / "headron_mcp.py"), str(top / "no" / "such" / "deleted_zz.py")
    for tool in ("classify_changed_files", "plan_changed_files"):
        try:
            argv, resolved = headron_mcp._mind_api_argv(tool, {"files": [here, gone]})
        except ValueError as refused:
            raise SystemExit(f"FAIL {tool} refused a changed set for one deleted file: {refused}") from None
        if gone not in argv or resolved.get("files") != [here]:
            raise SystemExit(
                f"FAIL {tool} must pass a deleted file on and resolve only the present one: {argv} {resolved}"
            )
        try:
            headron_mcp._mind_api_argv(tool, {"files": [gone]})
        except ValueError as refused:
            if "no listed path exists" not in str(refused):
                raise SystemExit(f"FAIL {tool} refused an all-missing set for the wrong reason: {refused}") from None
        else:
            raise SystemExit(f"FAIL {tool} accepted a set where no file exists: the wrong client directory")
    return "PASS  a changed set keeps its deleted files; a set where nothing exists is refused"
