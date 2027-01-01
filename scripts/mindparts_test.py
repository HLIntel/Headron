"""Tests for mindparts.py, and the cases the engine's tests add through it (role `cases`).

proves: each part's commands, tool, option, block and microprogram reach the engine by role
does_not_prove: that a part does its work; the part's own tests do
closed_by: atlas_test.py, which runs this file
"""

from __future__ import annotations

import base64
import json
from pathlib import Path
from types import ModuleType
from typing import Any

import atlasgen
import commands
import knowledgecli
import mcp_tools
import microprogram
import mindparts
import receipt
from testgroups import judged

# (tool, arguments, the exact argv it must build). Its answer is text: a record costs several times the tokens allowed.
TOOL_CASES = (
    ("map_code", {"files": [__file__], "tokens": 200}, ["map", __file__, "--tokens", "200"]),
    ("map_code", {"goal": "a goal"}, ["map", "--goal", "a goal"]),
)
TOOL_REFUSALS = (
    ("map_code", {"files": ["scripts", "no/such/file_zz.py"]}, "no such path"),
    ("map_code", {"files": ["--json"]}, "starting with"),
)
TOOL_CALLS = {"map_code": {"files": ["scripts/headron_mcp.py"], "tokens": 200}}


def json_cases(tmp: Path) -> dict[str, list[list[str]]]:
    """Each command's calls whose record cli_test.py holds to the schema; taskentry_test.py holds a closed task's."""
    return {
        "map": [["map", "--tokens", "200", "--json"], ["map", "scripts/doctor.py", "--goal", "a tool", "--json"]],
        "head": [["head", "tools/agent-task.example.headron", "--out", str(tmp / "a.head"), "--json"]],
        "ron": [["ron", str(tmp / "none.ron"), "--json"]],
    }


def heads() -> list[dict[str, str]]:
    """One `.head` and each way to spoil it, digested again unless the digest is the fault."""
    row = {"role": "target", "path": "a.py", "sha256": "0" * 64}
    asked = {"tool": "prepare_task", "arguments": {"change_class": "source_change"}}
    mind = {"risk": 1, "agent": "any", "tier": "none", "isolated": False, "attempts": 3, "hosted": asked}
    good = {"schema": "headron-head/1", "task": "example", "tree": "t1", "context": [row], "lessons": [], "mind": mind}
    good |= {"contract": {"task_id": "example", "objective": "Caf\u00e9", "base_commit": "1" * 40}}
    good |= {"owes": {"gates": ["unit_tests"], "checks": ["contract"]}}
    plan = {"schema": "headron.plan/1", "contract": "b" * 64, "steps": [], "open": [], "digest": None, "refusals": []}
    faults: dict[str, dict[str, object]] = {
        "good": {},
        "a policy": {"policy": "a" * 64},
        "a policy that is no digest": {"policy": "a"},
        "a graph": {"graph": plan},
        "a graph with domains": {"graph": {**plan, "domains": [{"id": "security", "version": 1, "sha256": "c" * 64}]}},
        "a graph that is no plan": {"graph": {**plan, "schema": "headron.graph/1"}},
        "a graph with no contract": {"graph": {**plan, "contract": None}},
        "another schema": {"schema": "headron-head/2"},
        "a key more": {"extra": 1},
        "a task that is no name": {"task": 1},
        "a gate that is no name": {"owes": {"gates": [1], "checks": []}},
        "no checks": {"owes": {"gates": []}},
        "invariants to keep": {"owes": {"gates": [], "checks": [], "invariants": ["change.callers_follow"]}},
        "an invariant that is no name": {"owes": {"gates": [], "checks": [], "invariants": [1]}},
        "a contract that is a list": {"contract": []},
        "a context row with no path": {"context": [{"role": "target", "sha256": "0" * 64}]},
    }
    texts = {name: {**good, **fault} for name, fault in faults.items()}
    texts["a key fewer"] = {key: value for key, value in good.items() if key != "mind"}
    sealed = {name: json.dumps({**body, "head_id": receipt.digest(body)}) for name, body in texts.items()}
    sealed["edited"] = sealed["good"].replace("a.py", "b.py")
    sealed["a repeated key"] = sealed["good"][:-1] + ', "task": "example"}'
    sealed["not JSON"] = "{"
    return [
        {
            "name": name,
            "expect": "refused" if mindparts.head_record(text.encode())[1] else "intact",
            "data": base64.b64encode(text.encode()).decode(),
        }
        for name, text in sealed.items()
    ]


def plugin_vectors() -> dict[str, list[dict[str, str]]]:
    """The stored vectors obsidian_conformance_test.py holds the plugin's reader of an opened task to."""
    return {"heads.json": heads()}


def _joined() -> list[tuple[str, Any, Any]]:
    names = [row[0] for row in mindparts.ROWS]
    parser = commands._built_parser()[0]
    return [
        ("each command is listed", [row[0] for row in commands.rows() if row[0] in names], names),
        ("each command has its capability here, so the open registry names none", [*mindparts.CAPABILITIES], names),
        ("each command runs", {*names} <= {*knowledgecli.COMMANDS}, True),
        ("each tool is typed", {*mindparts.TOOLS} <= {*mcp_tools.FEATURED}, True),
        ("the option is read", parser.parse_args(["compile", "x.headron", "--graph"]).graph, True),
        ("each block is written", {*mindparts.BLOCKS} <= {*atlasgen.BLOCKS}, True),
        ("each microprogram is registered", {p.name for p in mindparts.PROGRAMS} <= {*microprogram.REGISTRY}, True),
    ]


RULES = ((_joined, "every lifecycle part joins the engine by role", "a part nobody can reach"),)


def run(module: ModuleType) -> None:
    judged(module, "mindparts", RULES)
