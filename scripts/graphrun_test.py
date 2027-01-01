"""Tests for graphrun.py, and for the plan a `.head` keeps.

proves: a clean run is `pass` and carries the plan's digest; a failed command is `fail` and blocks what needs it; a
  stopped, missing or unstarted one, a file that changed under its check and a change out of scope are `incomplete`;
  every command spends one budget; the same graph on the same files gives the same evidence digest; a plan that lost
  a command, was edited or is for another contract is named
does_not_prove: that a command which exits 0 checked anything
closed_by: graphrun_test.py
"""

from __future__ import annotations

import copy
import json
import os
import sys
import tempfile
from pathlib import Path
from typing import Any
from unittest import mock

import agentrun
import graphrun
import headronir
import headronlang
from atlascore import ROOT
from taskproof import file_digest

PYTHON = Path(sys.executable).name
TARGET = "scripts/doctor.py"


def _contract(**budgets: int) -> dict[str, Any]:
    contract = headronlang.load_contract(ROOT / "tools" / "agent-task.example.headron")
    contract["allowed_commands"].append(PYTHON)
    contract["budgets"] |= budgets
    return contract


def _run(
    codes: list[str],
    needs: dict[str, list[str]] | None = None,
    changed: list[str] | None = None,
    argv0: str = PYTHON,
    ensure: tuple[str, ...] = (),
    **budgets: int,
) -> dict[str, Any]:
    """The reference contract run in a scratch tree, its gates replaced by `codes`, one Python program each."""
    home = Path.cwd()
    with tempfile.TemporaryDirectory() as top:
        target = Path(top) / TARGET
        target.parent.mkdir()
        target.write_text("x = 1\n", encoding="utf-8")
        held = {TARGET: file_digest(target)}
        nodes = [
            {
                "id": f"g{n}",
                "ref": "gate:run",
                "in": {"argv": [argv0, "-c", code], "cwd": ".", "content": held},
                "needs": (needs or {}).get(f"g{n}", []),
            }
            for n, code in enumerate(codes, 1)
        ]
        built = {
            "nodes": nodes,
            "covers": {node["id"]: [f"gate-{node['id']}:{TARGET}"] for node in nodes},
            "commands": {node["id"]: " ".join(node["in"]["argv"]) for node in nodes},
            "not_run": [],
            "owed": [],
        }
        os.chdir(top)
        try:
            with (
                mock.patch.object(headronir.gatesteps, "steps", side_effect=lambda *_: copy.deepcopy(built)),
                mock.patch.object(headronir, "changed_paths", return_value=changed or []),
            ):
                contract = _contract(**budgets) | ({"ensure": list(ensure)} if ensure else {})
                done = graphrun.execute(contract)
                assert done["plan"] == headronir.plan(contract)["digest"]
        finally:
            os.chdir(home)
    json.dumps(done)
    return done


def _states(done: dict[str, Any]) -> dict[str, str]:
    return {step["id"]: step["state"] for step in done["steps"]}


def test_a_clean_run_passes_and_repeats() -> None:
    first, again = _run(["print('one')", ""]), _run(["print('one')", ""])
    assert first["verdict"] == "pass" and set(_states(first).values()) == {"ok"}, first
    assert (first["program"], first["evidence"]) == (again["program"], again["evidence"])
    assert first["steps"][1]["command"]["output"] == "one\n" and first["budgets_used"]["tool_calls"] == 2
    assert first["open"], "what no command answers must stay on the record"


def test_a_failed_command_blocks_what_needs_it() -> None:
    done = _run(["raise SystemExit(3)", "", ""], needs={"g2": ["g1"]})
    assert done["verdict"] == "fail"
    assert _states(done) == {"scope": "ok", "g1": "failed", "g2": "blocked", "g3": "ok", "accept": "blocked"}
    commands = {step["id"]: step.get("command") for step in done["steps"]}
    assert commands["g1"]["exit_code"] == 3 and commands["g2"] is None


def test_a_condition_is_read_after_the_gates() -> None:
    bench = "open('out.json', 'w').write('{\"p95\": 240}')"
    held, broken = (_run([bench], ensure=(f"out.json:p95 <= {limit}",)) for limit in (250, 200))
    unread = _run([""], ensure=("out.json:p95 <= 250",))
    assert (held["verdict"], broken["verdict"], unread["verdict"]) == ("pass", "fail", "incomplete")
    assert [step["covers"] for step in held["steps"] if step["id"] == "c1"] == [["out.json:p95 <= 250"]]
    assert held["program"] != broken["program"]


def test_no_answer_is_never_a_pass() -> None:
    # Wide enough for the steps before it on a loaded machine: at 2 s they used the whole budget and the case failed.
    slow = _run(["import time; time.sleep(60)", ""], wall_clock_seconds=8)
    loud = _run(["print('x' * 5000)", ""], output_bytes=1000)
    unscoped = _run([""], changed=["VERSION"])
    moved = _run([f"open({TARGET!r}, 'a').write('y = 2')", ""])
    for done in (slow, loud, unscoped, moved):
        assert done["verdict"] == "incomplete", done
    # Whichever clock runs out first refuses the second command, the graph's or the budget's. It must not have run.
    assert slow["steps"][1]["command"]["stopped"] == "time" and not (slow["steps"][2]["command"] or {}).get("ran")
    assert loud["steps"][1]["command"]["stopped"] == "output" and loud["steps"][2]["command"]["control"] == "budget"
    assert _states(unscoped)["g1"] == "blocked"
    assert "it changed" in moved["steps"][1]["said"] and "after the graph" in moved["steps"][2]["said"]


def test_a_contract_that_does_not_lower_runs_nothing() -> None:
    done = _run([""], argv0="headron-no-such-tool")
    assert (done["verdict"], done["plan"], done["steps"]) == ("incomplete", None, [])
    assert [row["code"] for row in done["refusals"]] == ["permission"]


def test_a_missing_tool_is_incomplete() -> None:
    with mock.patch.object(agentrun.gaterunner, "capture", side_effect=FileNotFoundError(2, "No such file")):
        done = _run([""])
    assert done["verdict"] == "incomplete" and done["steps"][1]["command"]["ran"] is False


def test_a_plan_that_lost_something_is_named() -> None:
    contract = _contract()
    plan = headronir.plan(contract)
    assert plan["digest"] and headronir.lost(plan, copy.deepcopy(plan)) == []
    assert "content" not in json.dumps(plan), "a plan made before the edit must not name what the file said"

    fewer = {key: plan[key] for key in headronir.PLAN_KEYS} | {"steps": plan["steps"][:-1]}
    fewer["digest"] = headronir.chiplet.digest(fewer)
    assert any("has none now" in why for why in headronir.lost(plan, fewer))
    assert headronir.lost(fewer, plan) == [], "a task may gain a command"
    assert "does not match its digest" in headronir.lost(plan, {**plan, "steps": []})[0]
    other = headronir.plan({**contract, "forbidden_paths": contract["forbidden_paths"][1:]})
    assert "ended on" in headronir.lost(plan, other)[0]
    refused = headronir.plan({**contract, "target": "scripts/no_such_file.py"})
    assert refused["digest"] is None and refused["refusals"] and headronir.lost(plan, refused)


if __name__ == "__main__":
    test_a_clean_run_passes_and_repeats()
    test_a_failed_command_blocks_what_needs_it()
    test_a_condition_is_read_after_the_gates()
    test_no_answer_is_never_a_pass()
    test_a_contract_that_does_not_lower_runs_nothing()
    test_a_missing_tool_is_incomplete()
    test_a_plan_that_lost_something_is_named()
    print("graphrun_test: PASS")
