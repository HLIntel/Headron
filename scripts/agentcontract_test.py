#!/usr/bin/env python3
"""agentcontract: each refusal planted against the real registry, and a contract that passes it."""

from __future__ import annotations

import contextlib
import io
import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import agentcontract

KNOWN = agentcontract.registry()
GOOD = {
    "schema": "headron.agent/1",
    "name": "route-reader",
    "purpose": "say which checks a file owes",
    "capabilities": ["route.resolve", "gate.resolve"],
    "read_only": True,
}


def _verdict(contract: object) -> tuple[str, list[str]]:
    got = agentcontract.check(contract, KNOWN)
    return got["verdict"], got["findings"]


def test_a_contract_the_registry_backs_passes() -> None:
    got = agentcontract.check(GOOD, KNOWN)
    assert (got["verdict"], got["findings"]) == ("PASS", [])
    assert [(c["id"], c["operations"]) for c in got["capabilities"]] == [(130, ["port", "route"]), (430, ["gate"])]


def test_each_malformed_field_fails() -> None:
    assert _verdict([]) == ("FAIL", ["the contract is not a mapping"])
    for edit, says in [
        ({"schema": "headron.agent/0"}, "schema is not headron.agent/1"),
        ({"name": "Route Reader"}, "name: lowercase"),
        ({"purpose": ["x"]}, "purpose:"),
        ({"name": True}, "name:"),
        ({1: "unexpected", "other": True}, "not a key"),
        ({"purpose": " "}, "purpose:"),
        ({"capabilities": []}, "capabilities: a list"),
        ({"capabilities": ["route.resolve", "route.resolve"]}, "route.resolve is named twice"),
        ({"capabilities": ["route.resolv"]}, "did you mean route.resolve?"),
        ({"read_only": "yes"}, "read_only: true or false"),
        ({"tools": ["shell"]}, "tools: not a key"),
    ]:
        verdict, findings = _verdict(GOOD | edit)
        assert verdict == "FAIL" and any(says in f for f in findings), (edit, findings)


def test_a_claim_the_registry_cannot_back_is_never_a_pass() -> None:
    assert _verdict(GOOD | {"capabilities": ["change.review"]})[0] == "NOT RUN"  # read-only is not declared
    assert _verdict(GOOD | {"capabilities": ["change.review"], "read_only": False}) == ("PASS", [])
    assert _verdict(GOOD | {"capabilities": ["evidence.produce"]})[0] == "NOT RUN"
    unserved = [n for n, c in KNOWN.items() if not c["operations"]][0]
    assert _verdict(GOOD | {"capabilities": [unserved], "read_only": False})[0] == "NOT RUN"


def test_measured_permissions_decide_read_only_where_declared() -> None:
    assert _verdict(GOOD | {"capabilities": ["index.search"]}) == ("PASS", [])  # its state cache and git reads only
    assert KNOWN["environment.check"]["read_only"] is False  # starts gh, though mind.health is on the read-only route
    git = {"effects": ["read", "spawn"], "executables": ["git"]}
    assert agentcontract._read_only(git, [])
    assert not agentcontract._read_only(git | {"effects": ["read", "output"]}, [])  # a named file is still a write
    assert not agentcontract._read_only(git | {"executables": ["git", "sh"]}, [])
    assert not agentcontract._read_only("undeclared", [])  # nothing measured, no read-only route


def test_the_command_reads_yaml_and_exits_with_the_verdict() -> None:
    path = Path(tempfile.mkdtemp()) / "agent.yaml"
    path.write_text(json.dumps(GOOD), encoding="utf-8")
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        assert agentcontract.main([str(path), "--json"]) == 0
    assert json.loads(out.getvalue())["command"] == "agent"
    path.write_text("schema: headron.agent/1\nname: x\n", encoding="utf-8")
    with contextlib.redirect_stdout(io.StringIO()):
        assert agentcontract.main([str(path)]) == 1


if __name__ == "__main__":
    test_a_contract_the_registry_backs_passes()
    test_each_malformed_field_fails()
    test_a_claim_the_registry_cannot_back_is_never_a_pass()
    test_measured_permissions_decide_read_only_where_declared()
    test_the_command_reads_yaml_and_exits_with_the_verdict()
    print("agentcontract_test: PASS")
