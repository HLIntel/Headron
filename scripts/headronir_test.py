"""Tests for headronir.py, and for the reader refusing a program that is not whole.

proves: every tracked program lowers to a graph chiplet compiles; a gate the contract does not allow, more gates than
  its tool_calls, no target and an invalid contract are each refused by code; no required gate or check is dropped; a
  change outside the scope, or a graph from another contract, blocks every gate; a finished run names the contract it
  was given; a failed gate ends False; a domain adds gates and no permission, and is held by
  digest; an unknown one is refused on its line; operation numbers are pinned; a program cut
  at any line, or continued after its end, is refused
does_not_prove: that the gates themselves are right, which is each pack's own evidence
closed_by: scripts/headronir_test.py
"""

from __future__ import annotations

import copy
import json
import os
import subprocess
import tempfile
import time
from dataclasses import replace
from pathlib import Path
from typing import Any
from unittest import mock

import agentpolicy
import agentrun
import changeproof
import chiplet
import conditions
import extension
import gatesteps
import headronir
import headronlang
from atlascore import ROOT, rel, tracked
from microresult import MicroResult

PROGRAMS = sorted(p for p in tracked() if p.suffix == ".headron" and p.is_file())
REFERENCE = ROOT / "tools" / "agent-task.example.headron"


def _contract() -> dict[str, Any]:
    return copy.deepcopy(headronlang.load_contract(REFERENCE))


def _gate_units(passed: bool) -> chiplet.Units:
    unit = chiplet.Unit(
        {"argv": "list", "cwd": "text", "content": "record"},
        {"passed": "boolean"},
        lambda _given, _left: chiplet.Answer(True, {"passed": passed}, "planted"),
    )
    return lambda ref: unit if ref.startswith("gate:") else None


def _run(contract: dict[str, Any], changed: list[str], passed: bool = True) -> chiplet.Run:
    table = gatesteps.first_of(headronir.units(contract), _gate_units(passed), chiplet.checks)
    with mock.patch.object(headronir, "changed_paths", return_value=changed):
        return chiplet.run_program(headronir.lower(contract)["graph"], table)


def _codes(record: dict[str, Any]) -> list[tuple[str, str]]:
    assert record["graph"] is None, "a refused contract must carry no graph to run"
    return [(row["code"], row["at"]) for row in record["refusals"]]


def _refusal(text: str) -> str:
    """Why the reader refuses this text, or "" when it takes it."""
    try:
        headronlang.parse(text)
    except headronlang.HeadronSyntaxError as exc:
        return str(exc)
    return ""


def test_there_are_programs_to_lower() -> None:
    assert len(PROGRAMS) >= 5


def test_every_tracked_program_lowers_to_a_graph_that_compiles() -> None:
    for path in PROGRAMS:
        contract = headronlang.load_contract(path)
        record = headronir.lower(contract)
        assert record["refusals"] == []
        chiplet.compile_program(
            record["graph"], gatesteps.first_of(headronir.units(contract), _gate_units(True), chiplet.checks)
        )
        assert set(record["ops"]) == {node["id"] for node in record["graph"]["nodes"]}
        # Nothing required may vanish: each gate is covered by a step or is an open row, each acceptance check is open.
        named = {label for labels in record["covers"].values() for label in labels} | {r["id"] for r in record["open"]}
        owed = {f"{gate}:{contract['target']}" for gate in agentpolicy.required_gates(contract)}
        assert named == owed | {f"check:{check}" for check in contract["acceptance"]["required_checks"]}
        assert json.dumps(record) == json.dumps(headronir.lower(headronlang.load_contract(path)))


def test_a_gate_the_contract_does_not_allow_is_refused() -> None:
    contract = _contract()
    contract["allowed_commands"].remove("pytest")
    contract["allowed_commands"].remove("ruff")
    assert _codes(headronir.lower(contract)) == [
        ("permission", "formatter:scripts/doctor.py"),
        ("permission", "unit_tests:scripts/doctor.py"),
    ]


def test_more_gates_than_tool_calls_is_refused() -> None:
    contract = _contract()
    contract["budgets"]["tool_calls"] = 2
    assert _codes(headronir.lower(contract)) == [("budget", "budget.tool_calls")]
    contract["budgets"]["tool_calls"] = 3
    assert headronir.lower(contract)["refusals"] == []


def test_no_target_and_an_invalid_contract_are_refused() -> None:
    contract = _contract()
    contract["target"] = "scripts/no_such_file.py"
    assert _codes(headronir.lower(contract)) == [("target", "target")]
    del contract["target"]
    assert _codes(headronir.lower(contract)) == [("target", "target")]
    contract["allowed_commands"] = ["bash"]
    assert {code for code, _ in _codes(headronir.lower(contract))} == {"contract"}


def test_the_graph_answers_for_scope_and_gates() -> None:
    contract = _contract()
    inside = [contract["allowed_paths"][0]]
    assert (_run(contract, inside).status, _run(contract, inside).value) == ("ok", True)
    assert (_run(contract, inside, passed=False).status, _run(contract, inside, passed=False).value) == ("ok", False)
    outside = _run(contract, ["VERSION"])
    assert outside.status == "stopped"
    gates = [step for step in outside.steps if step.ref.startswith("gate:")]
    assert len(gates) == 3 and {step.state for step in gates} == {"blocked"}


def test_a_named_invariant_is_a_step_that_decides() -> None:
    contract = {**_contract(), "invariants": ["change.callers_follow"], "base_commit": "1" * 40}
    inside = [contract["allowed_paths"][0]]
    said = MicroResult("change.callers_follow", "1", "ok", {}, evidence_refs=("planted",))
    for status, answer in (("ok", ("ok", True)), ("refused", ("stopped", None)), ("unknown", ("stopped", None))):
        held = replace(said, status=status, next=None if status == "ok" else "look")
        with mock.patch.object(changeproof.ChangeInvariant, "run", return_value=held) as asked:
            done = _run(contract, inside)
        assert (done.status, done.value) == answer, status
        assert asked.call_args.args[0]["base"] == "1" * 40
    assert headronir.lower(contract)["ops"]["change.callers_follow"] == 0x0B


def test_a_graph_answers_only_for_its_own_contract() -> None:
    contract = _contract()
    graph = headronir.lower(contract)["graph"]
    edited = {**contract, "forbidden_paths": contract["forbidden_paths"][1:]}
    assert headronir.lower(edited)["graph"] != graph
    table = gatesteps.first_of(headronir.units(edited), _gate_units(True), chiplet.checks)
    with mock.patch.object(headronir, "changed_paths", return_value=[contract["allowed_paths"][0]]):
        done = chiplet.run_program(graph, table)
    assert done.status == "stopped" and "another contract" in done.steps[0].summary


def test_running_a_contract_does_not_change_which_contract_it_is() -> None:
    contract = _contract()
    record, _ = agentrun.execute_contract(REFERENCE, False)
    assert record["status"] != "planned"
    assert record["outcome"]["receipt"]["contract"] == agentpolicy.contract_hash(contract)
    opened = {**record, "base_commit": "0" * 40}
    assert headronir.lower(contract)["contract"] == agentpolicy.contract_id(opened)


def test_a_domain_adds_its_gates_and_is_held_by_digest() -> None:
    if (part := extension.load("domains")) is None:  # a tree without typed domains binds none, and says so
        assert headronir.bound_domains({"domains": ["security"]}) == [] and headronir.OPS[0x0D].name == "compute_value"
        return
    domains = part.domains
    text = REFERENCE.read_text(encoding="utf-8")
    text = text[: text.rindex("}")]
    plain, bound = headronlang.parse(text + "}"), headronlang.parse(text + "domain {\nsecurity\n}\n}")
    assert "domains" not in plain and bound["domains"] == ["security"]
    assert headronlang.parse(headronlang.render(bound)) == bound
    before, after = agentpolicy.required_gates(plain), agentpolicy.required_gates(bound)
    assert set(before) < set(after), "a domain brings gates and takes none away"
    permission = ("allowed_paths", "forbidden_paths", "allowed_commands", "effects", "budgets")
    assert [bound[key] for key in permission] == [plain[key] for key in permission]
    assert agentpolicy.contract_id(plain) != agentpolicy.contract_id(bound)
    assert "line " in (why := _refusal(text + "domain {\nsecurty\n}\n}")) and "securty" in why, why
    assert any("securty" in why for why in agentpolicy.contract_errors({**plain, "domains": ["securty"]}))

    bound["allowed_commands"] += ["gitleaks", "ruff", "pytest"]
    record = headronir.lower(bound)
    assert record["refusals"] == [], record["refusals"]
    assert (
        [row["id"] for row in record["domains"]]
        == ["security"]
        == [row["id"] for row in headronir.plan(bound)["domains"]]
    )
    required = headronir.bound_domains({"domains": [n for n, row in domains().items() if row.get("requires")][:1]})
    assert len(required) > 1, "a domain is bound with what it requires"

    # The same graph after the definition moved: no gate may answer for a domain nobody planned.
    changed = {**domains(), "security": {**domains()["security"], "never": ["planted"]}}
    began = headronir.plan(bound)
    with mock.patch.object(part, "domains", return_value=changed):
        table = gatesteps.first_of(headronir.units(bound), _gate_units(True), chiplet.checks)
        with mock.patch.object(headronir, "changed_paths", return_value=[]):
            done = chiplet.run_program(record["graph"], table)
        assert "redefined" in headronir.lost(began, headronir.plan(bound))[0]
    assert done.status == "stopped" and "redefined" in done.steps[0].summary


def test_operation_numbers_are_frozen() -> None:
    assert {code: op.name for code, op in headronir.OPS.items()} == {
        1: "resolve_scope",
        2: "load_contract",
        3: "check_permission",
        4: "execute_verification",
        5: "compare_state",
        6: "validate_evidence",
        7: "evaluate_obligation",
        8: "route_repair",
        9: "refuse_progression",
        10: "finalize_receipt",
        11: "hold_invariant",
        12: "read_number",
        13: "compute_value",
    }


def test_a_program_cut_at_any_line_is_refused() -> None:
    for path in PROGRAMS:
        lines = path.read_text(encoding="utf-8").splitlines()
        last = max(place for place, line in enumerate(lines) if line.strip() == "}")
        for cut in range(last + 1):
            assert _refusal("\n".join(lines[:cut])), f"{rel(path)} cut before line {cut + 1} was read as whole"


def test_the_reader_refuses_with_the_line() -> None:
    for body, why in (
        ("}\nroute python", "line 3: 'route python' comes after"),
        ("}\n}", "line 3: '}' comes after"),
        ("budget {\nretries 1_0\n}\n}", "line 3: 'retries' takes a whole number"),
        ("budget {\nretries \u0663\n}\n}", "line 3: 'retries' takes a whole number"),
        ('objective "a\\q"\n}', "line 2: 'objective' takes one quoted string"),
    ):
        assert why in _refusal(f"task abc {{\n{body}")


SPEED = "performance.change before=base.json:p95 after=out.json:p95 <= 0.05"
TYPED = extension.load("domains") is not None  # a domain's routine needs the typed domains part


def _hold(lines: list[str], change: Any = lambda _top: None, base: bool = False) -> list[tuple[str, bool | None, str]]:
    """The conditions read in a scratch repository with a committed base.json, after `change` was made to it."""
    with tempfile.TemporaryDirectory() as name:
        top = Path(name) / "repo"
        top.mkdir()

        def git(*args: str) -> str:
            who = ("-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "commit.gpgsign=false")
            done = subprocess.run(["git", *who, *args], cwd=top, capture_output=True, text=True, check=True, timeout=30)
            return done.stdout.strip()

        git("init", "-q")
        (top / ".gitignore").write_text("out.json\n", encoding="utf-8")
        (top / "base.json").write_text('{"p95": 100, "deep": {"n": 2}, "word": "x", "flag": true}', encoding="utf-8")
        git("add", ".")
        git("commit", "-qm", "base")
        contract: dict[str, Any] = {"task_id": "t", "ensure": lines, "allowed_paths": ["."]}
        contract |= {"domains": ["performance"]} if TYPED else {}
        if base:
            contract["base_commit"] = git("rev-parse", "HEAD")
        change(top)
        if base:
            git("commit", "-qam", "moved the baseline")
        for path in top.glob("*.json"):  # everything so far is older than the run
            os.utime(path, (1_000_000_000, 1_000_000_000), follow_symlinks=False)
        began = time.time_ns() - 50_000_000  # a file system may stamp a write with the last clock tick
        if "out.json" not in str(change.__doc__):
            (top / "out.json").write_text('{"p95": 104}', encoding="utf-8")
        return headronir.hold(contract, top, began)


def test_three_answers() -> None:
    held, broken, deep, absent, word, flag = _hold(
        [
            SPEED if TYPED else "out.json:p95 <= 105",
            "out.json:p95 < base.json:p95",
            "base.json:deep.n = 2",
            "base.json:none <= 1",
            "base.json:word <= 1",
            "base.json:flag <= 1",
        ]
    )
    assert held[1] is True and broken[1] is False and deep[1] is True
    assert (absent[1], word[1], flag[1]) == (None, None, None) and "no number at none" in absent[2]


def test_only_a_number_from_this_run_or_an_untouched_file_counts() -> None:
    def stale(top: Path) -> None:
        """Leaves an out.json from an earlier run."""
        (top / "out.json").write_text('{"p95": 1}', encoding="utf-8")

    def moved(top: Path) -> None:
        (top / "base.json").write_text('{"p95": 100000}', encoding="utf-8")

    def linked(top: Path) -> None:
        """Points out.json outside the repository."""
        outside = top.parent / f"{top.name}.json"
        outside.write_text('{"p95": 1}', encoding="utf-8")
        os.utime(outside, (time.time() + 60, time.time() + 60))
        (top / "out.json").symlink_to(outside)

    for change, said in ((stale, "not written by this run"), (moved, "not written by this run"), (linked, "no file")):
        ((_, answer, why),) = _hold(["out.json:p95 <= base.json:p95"], change)
        assert answer is None and said in why, why
    ((_, answer, why),) = _hold(["out.json:p95 <= base.json:p95"], moved, base=True)
    assert answer is None and "base.json was not written" in why, "a baseline the change committed is still its own"


def test_a_condition_becomes_a_step() -> None:
    if not TYPED:  # without the typed domains a routine is refused by name, never read as a plain number
        try:
            conditions.parse(SPEED)
            raise AssertionError("a routine read with no domain to hold it")
        except ValueError as exc:
            assert "no domain has a routine" in str(exc), str(exc)
        return
    reference = (ROOT / "tools" / "agent-task.example.headron").read_text(encoding="utf-8")
    body = f"domain {{\nperformance\n}}\nensure {{\nout.json:p95 <= 250\n{SPEED}\n}}\n}}"
    contract = headronlang.parse(reference[: reference.rindex("}")] + body)
    row = conditions.parse(f"  {SPEED.replace(' ', '   ')} ")
    assert row.text == SPEED and row.given["after"] == conditions.Measured("out.json", "p95") and row.right == 0.05
    for line, why in {
        "testing.coverage covered=9 total=10 >= 0.8": "measures nothing",
        "testing.coverage covered=out.json:a >= 1": "also needs total=",
        "testing.coverage covered=out.json:a covered=1 total=1 >= 1": "once each",
    }.items():
        try:
            conditions.parse(line)
            raise AssertionError(f"read {line}")
        except ValueError as exc:
            assert why in str(exc), (line, str(exc))
    assert any(
        "add `domain { performance }`" in why for why in agentpolicy.contract_errors({**contract, "domains": []})
    )
    contract["allowed_commands"].append("py-spy")  # the performance domain owes a profile
    record = headronir.lower(contract)
    assert record["refusals"] == [], record["refusals"]
    assert {"c1", "c2"} <= {ref["$from"] for ref in record["graph"]["nodes"][-1]["in"]["of"]}
    assert record["covers"]["c2"] == [SPEED]
    gate = chiplet.Unit(
        {"argv": "list", "cwd": "text", "content": "record"},
        {"passed": "boolean"},
        lambda _given, _left: chiplet.Answer(True, {"passed": True}, "planted"),
    )
    table = gatesteps.first_of(
        headronir.units(contract), chiplet.checks, lambda ref: gate if ref == "gate:run" else None
    )
    chiplet.compile_program(record["graph"], table)


if __name__ == "__main__":
    test_there_are_programs_to_lower()
    test_every_tracked_program_lowers_to_a_graph_that_compiles()
    test_a_gate_the_contract_does_not_allow_is_refused()
    test_more_gates_than_tool_calls_is_refused()
    test_no_target_and_an_invalid_contract_are_refused()
    test_the_graph_answers_for_scope_and_gates()
    test_a_named_invariant_is_a_step_that_decides()
    test_a_graph_answers_only_for_its_own_contract()
    test_running_a_contract_does_not_change_which_contract_it_is()
    test_a_domain_adds_its_gates_and_is_held_by_digest()
    test_operation_numbers_are_frozen()
    test_a_program_cut_at_any_line_is_refused()
    test_the_reader_refuses_with_the_line()
    test_three_answers()
    test_only_a_number_from_this_run_or_an_untouched_file_counts()
    test_a_condition_becomes_a_step()
    print("headronir_test: PASS")
