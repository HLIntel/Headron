"""Named gates over named files, built into the steps that answer them. It plans and runs nothing.

The atlas picks every command; nothing here names a tool. A gate that parses or compiles a file comes before the
tests that need it, so a syntax error is one failure and never a wall of them. One command that answers two gates is
one step.

proves: every gate asked for is a step, or is listed as not run or owed with its reason
does_not_prove: that any gate passes; that is the run
closed_by: gatesteps_test.py, which builds the steps of a file, of its callers' tests and of an edit
"""

from __future__ import annotations

import hashlib
import os
from pathlib import Path
from typing import Any

import repomap
from atlascore import git_run
from chiplet import Units
from gateplace import gate_record, pasteable

GATE = "gate:run"
# A file that does not parse fails its tests for that reason alone, so these answer first.
FIRST = ("compiler_or_typechecker",)
AFTER = ("unit_tests", "focused_tests", "tests")
MAX_TESTS = 8  # past this many callers a file is shared by everything, and the whole suite is the honest run


def _content(files: list[str]) -> dict[str, str]:
    return {name: hashlib.sha256(Path(name).read_bytes()).hexdigest() for name in files}


def _calling(files: list[str]) -> dict[str, list[str]]:
    """The tests that call each file, as paths from here, or none outside a repository."""
    done = git_run(Path.cwd(), "rev-parse", "--show-toplevel", timeout=30)
    if done.returncode:
        return {}
    root = Path(done.stdout.strip())
    names = {name: os.path.relpath(Path(name).resolve(), root.resolve()) for name in files}
    found = repomap.tests_calling(root, names.values())
    return {name: [os.path.relpath(root / test) for test in found[at]] for name, at in names.items()}


def _nearest(record: dict[str, Any], tests: list[str]) -> dict[str, Any]:
    """A test gate that would run everything, narrowed to the tests Atlas finds calling the file. The whole suite is the
    full verify's, as it is for a file with a test of its own name."""
    if record["argv"] != ["pytest"] or not 0 < len(tests) <= MAX_TESTS:
        return record
    return record | {"argv": ["pytest", "-v", "-p", "no:cacheprovider", *tests]}


def steps(files: list[str], wanted: list[str]) -> dict[str, Any]:
    """Each wanted gate over each file as `nodes`, with what each node `covers`, or why no run answers it.

    The one builder: every program of gates comes here."""
    nodes: dict[tuple[tuple[str, ...], str], dict[str, Any]] = {}
    covers: dict[str, list[str]] = {}
    not_run, owed = [], []
    parsed: dict[str, str] = {}
    calling = _calling(files) if set(AFTER) & set(wanted) else {}
    for gate in sorted(dict.fromkeys(wanted), key=lambda name: (name not in FIRST, name in AFTER)):
        for path in files:
            record = gate_record(path, gate)
            label = f"{gate}:{path}"
            if record["state"] == "absent":
                owed.append({"gate": label, "why": record["why"]})
                continue
            if record["state"] != "runnable" or not record["argv"]:
                not_run.append({"gate": label, "why": record["why"]})
                continue
            record = _nearest(record, calling.get(path, [])) if gate in AFTER else record
            key = (tuple(record["argv"]), record["cwd"])
            node = nodes.setdefault(
                key,
                {
                    "id": f"g{len(nodes) + 1}",
                    "ref": GATE,
                    "in": {"argv": record["argv"], "cwd": record["cwd"], "content": {}},
                    "needs": [],
                },
            )
            covers.setdefault(node["id"], []).append(label)
            node["in"]["content"].update(_content([path]))
            if gate in FIRST:
                parsed.setdefault(path, node["id"])
            elif gate in AFTER and path in parsed and parsed[path] not in node["needs"]:
                node["needs"].append(parsed[path])
    commands = {
        node["id"]: pasteable({"argv": node["in"]["argv"], "cwd": node["in"]["cwd"]}) for node in nodes.values()
    }
    return {"nodes": list(nodes.values()), "covers": covers, "commands": commands, "not_run": not_run, "owed": owed}


def first_of(*tables: Units) -> Units:
    """One lookup over several tables, the first that knows a ref answering for it."""
    return lambda ref: next((unit for table in tables if (unit := table(ref)) is not None), None)
