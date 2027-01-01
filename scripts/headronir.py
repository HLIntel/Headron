"""A `.headron` contract lowered to the checked graph a runner executes: what must run, in what order, by which operation.

headronlang turns a program into a contract; this turns the contract into `headron.graph/1`, the one program format
chiplet.py checks and runs, and names each step's operation by a stable number. It runs nothing; graphrun.py does.

WHAT WILL FAIL IS REFUSED HERE. A contract that requires a gate its own `commands` do not allow is valid and can never
finish: the runner refuses that gate every time. MEASURED when this was written: 3 of the 4 shipped examples had that
shape. So lower() asks the runner's own verdicts about every command first, and reports every refusal at once.

A gate no tool can answer (reading the diff, a gate this pack has no command for) is listed under `open`, never
dropped: while anything is open the graph alone cannot prove the task. Paths are read from the working directory, which is
the repository the contract is about.

proves: a lowered program compiles under chiplet; each required gate is a step, a refusal or an open row; a gate the
  contract does not permit, and more steps than its tool_calls, is refused before anything runs; the same contract on
  the same tree lowers to the same bytes; an operation keeps its number; a plan that lost a command, was altered or is for another
  contract is named by lost()
does_not_prove: that the gates are enough, or right; that a runner obeys the graph; that the tree is unchanged since
closed_by: headronir_test.py, which plants each refusal and lowers every tracked program
"""

from __future__ import annotations

import json
import sys
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any, NamedTuple

import agenteffects
import agentpolicy
import changeproof
import chiplet
import conditions
import extension
import gatesteps
from atlascore import changed_paths, diff_names, ls_files
from receipt import parse_receipt

SCHEMA, PLAN = "headron.program/1", "headron.plan/1"
PLAN_KEYS = ("schema", "contract", "domains", "steps", "open")  # what a plan's digest covers


class Op(NamedTuple):
    name: str
    decided: str  # "compile": lower() settles it and no step is emitted; "run": a step; "close": .head and .ron do it
    by: str


# THE NUMBERS ARE FROZEN. A stored program names its operations by these, so a number is never reused or renumbered;
# a new operation takes the next one. headronir_test.py pins the table.
OPS: dict[int, Op] = {
    0x01: Op("resolve_scope", "run", "agentpolicy.scope_verdict"),
    0x02: Op("load_contract", "compile", "headronlang.load_contract"),
    0x03: Op("check_permission", "compile", "agentpolicy.command_verdict and agenteffects.effect_verdict"),
    0x04: Op("execute_verification", "run", "the gate's own command, from gatesteps.steps"),
    0x05: Op("compare_state", "run", "the chiplet comparisons, check:< to check:>"),
    0x06: Op("validate_evidence", "close", "ronbundle.verify and taskproof.answers"),
    0x07: Op("evaluate_obligation", "close", "obligations.standing"),
    0x08: Op("route_repair", "run", "failurelog.diagnose, on the output of a failed gate"),
    0x09: Op("refuse_progression", "run", "chiplet.run_program, which blocks every step that needs a failed one"),
    0x0A: Op("finalize_receipt", "run", "check:all over every step's answer"),
    0x0B: Op("hold_invariant", "run", "the `change.` microprogram the step names, from the contract's base commit"),
    0x0C: Op("read_number", "run", "a number in a JSON file this run wrote, or a committed one the change left alone"),
    0x0D: Op("compute_value", "run", "a domain's routine, from the typed domains part (role `domains`)"),
}
SCOPE, ACCEPT, READ = "scope", "accept", "read:number"
_OP = {op.name: code for code, op in OPS.items()}


class Refusal(NamedTuple):
    code: str  # contract | target | permission | budget
    at: str
    why: str


# What each code means, printed into docs/HEADRON-SPEC.md.
REFUSALS = {
    "contract": "the contract itself is not valid; nothing after it was read",
    "target": "the program names no target that is a file here, so no gate has a file to answer for",
    "permission": "a required gate runs a command, reaches a path or has an effect the contract does not allow",
    "budget": "more commands must run than `tool_calls` allows",
}


def _denied(contract: dict[str, Any], argv: list[str]) -> list[str]:
    """Why the contract does not allow this command, by the verdicts the runner itself asks."""
    asked = (agentpolicy.command_verdict(contract, argv), agenteffects.effect_verdict(contract, argv))
    return [verdict.reason for verdict in asked if not verdict.allowed]


def bound_domains(contract: dict[str, Any]) -> list[dict[str, Any]]:
    """The domains a contract works in, those they require included, each by id, version and digest."""
    if (part := extension.load("domains")) is None:  # a tree without typed domains binds none
        return []
    found = part.for_contract(contract)
    return [{"id": row["id"], "version": row["version"], "sha256": part.digest(row)} for row in found]


def _condition_nodes(contract: dict[str, Any], needs: list[str]) -> Iterator[tuple[dict[str, Any], str, str]]:
    """Each `ensure` line as (node, operation, the line it settles or ""), after everything in `needs`."""
    for number, row in enumerate(conditions.of(contract), 1):

        def read(name: str, value: conditions.Value, of: str = f"c{number}") -> tuple[Any, list[dict[str, Any]]]:
            if not isinstance(value, conditions.Measured):
                return value, []
            node = {"id": f"{of}.{name}", "ref": READ, "in": value._asdict(), "needs": needs}
            return {"$from": node["id"], "port": "value"}, [node]

        given = {name: read(name, value) for name, value in row.given.items()}
        right, more = read("limit", row.right)
        for node in [node for _, nodes in given.values() for node in nodes] + more:
            yield node, "read_number", ""
        left = given.get("value", (None, []))[0]
        if row.routine:
            inputs = {name: value for name, (value, _) in given.items()}
            yield (
                {"id": f"c{number}.is", "ref": f"routine:{row.routine}", "in": inputs, "needs": needs},
                "compute_value",
                "",
            )
            left = {"$from": f"c{number}.is", "port": "value"}
        holds = {"id": f"c{number}", "ref": f"check:{row.op}", "in": {"left": left, "right": right}, "needs": []}
        yield holds, "compare_state", row.text


def _program(nodes: list[dict[str, Any]], answers: list[dict[str, str]]) -> dict[str, Any]:
    last = {"id": ACCEPT, "ref": "check:all", "in": {"of": answers}, "needs": []}
    return {"schema": chiplet.SCHEMA, "nodes": [*nodes, last], "output": {"$from": ACCEPT, "port": "holds"}}


def lower(contract: dict[str, Any]) -> dict[str, Any]:
    """The contract as one record: `graph` when it can run, else `refusals` with every reason and a null graph."""
    record: dict[str, Any] = {"schema": SCHEMA, "task": None, "contract": None, "graph": None, "ops": {}}
    record |= {"covers": {}, "commands": {}, "open": [], "domains": []}
    if problems := agentpolicy.contract_errors(contract):
        return {**record, "refusals": [Refusal("contract", "contract", why)._asdict() for why in problems]}
    record |= {"task": contract["task_id"], "contract": agentpolicy.contract_id(contract)}
    record["domains"] = bound_domains(contract)
    target = str(contract.get("target") or "")
    if not target or not Path(target).is_file():
        why = f"no file at {target!r}" if target else REFUSALS["target"]
        return {**record, "refusals": [Refusal("target", "target", why)._asdict()]}
    built = gatesteps.steps([target], agentpolicy.required_gates(contract))
    nodes = [{**node, "needs": [SCOPE, *node["needs"]]} for node in built["nodes"]]
    refused = [
        Refusal("permission", label, why)
        for node in nodes
        for label in built["covers"][node["id"]]
        for why in _denied(contract, node["in"]["argv"])
    ]
    calls = agentpolicy.effective_budgets(contract)["tool_calls"]
    if len(nodes) > calls:
        refused.append(Refusal("budget", "budget.tool_calls", f"{len(nodes)} commands must run and it allows {calls}"))
    checks = [str(check) for check in contract["acceptance"]["required_checks"]]
    unanswered = [{"id": row["gate"], "why": row["why"]} for row in [*built["not_run"], *built["owed"]]]
    unanswered += [{"id": f"check:{name}", "why": "answered by a `headron verify` receipt"} for name in checks]
    record |= {"covers": built["covers"], "commands": built["commands"]}
    record |= {"open": unanswered, "refusals": [row._asdict() for row in refused]}
    if refused:
        return record
    # The first step names the contract, so the graph's own digest covers it and another contract's graph is refused.
    # Its domains are held there by digest, so a graph also names the definitions its gates came from.
    named = {"task": record["task"], "contract": record["contract"], "domains": record["domains"]}
    reach = {**named, "allow": contract["allowed_paths"], "forbid": contract.get("forbidden_paths") or []}
    since = {"base": contract["base_commit"]} if contract.get("base_commit") else {}
    keeps = [{"id": name, "ref": name, "in": since, "needs": [SCOPE]} for name in contract.get("invariants") or []]
    answers = [{"$from": SCOPE, "port": "holds"}, *({"$from": node["id"], "port": "passed"} for node in nodes)]
    answers += [{"$from": node["id"], "port": "holds"} for node in keeps]
    first = {"id": SCOPE, "ref": "op:resolve_scope", "in": reach, "needs": []}
    ops = {SCOPE: _OP["resolve_scope"]} | {node["id"]: _OP["hold_invariant"] for node in keeps}
    ops |= {node["id"]: _OP["execute_verification"] for node in nodes}
    for node, op, text in list(_condition_nodes(contract, [SCOPE, *(node["id"] for node in nodes)])):
        nodes.append(node)
        ops[node["id"]] = _OP[op]
        if text:
            record["covers"][node["id"]] = [text]
            answers.append({"$from": node["id"], "port": "holds"})
    graph = _program([first, *keeps, *nodes], answers)
    return {**record, "graph": graph, "ops": {**ops, ACCEPT: _OP["finalize_receipt"]}}


def plan(contract: dict[str, Any]) -> dict[str, Any]:
    """The lowered contract as a `.head` keeps it: each command, what it answers, what no command answers, one digest.

    A `.head` is written before the edit, so nothing here depends on what the target file says; `lower` does that when
    the graph runs. A contract that does not lower has no steps, a null digest and its refusals.
    """
    record = lower(contract)
    if record["refusals"]:
        empty = {"steps": [], "open": [], "digest": None, "refusals": record["refusals"]}
        return {"schema": PLAN, "contract": record["contract"], "domains": record["domains"], **empty}
    steps = [
        {
            "id": node["id"],
            "op": record["ops"][node["id"]],
            "argv": node["in"]["argv"],
            "cwd": node["in"]["cwd"],
            "needs": node["needs"],
            "covers": record["covers"][node["id"]],
        }
        for node in record["graph"]["nodes"]
        if node["ref"] == gatesteps.GATE
    ]
    body = {
        "schema": PLAN,
        "contract": record["contract"],
        "domains": record["domains"],
        "steps": steps,
        "open": [row["id"] for row in record["open"]],
    }
    return {**body, "digest": chiplet.digest(body), "refusals": []}


def lost(before: dict[str, Any], after: dict[str, Any]) -> list[str]:
    """Why the plan at the end of a task does not carry the one it began with: [] when it does.

    A change may turn an open row into a step (its first test file) or change a command. It may never leave without a
    command something that had one, or answer for another contract.
    """
    for name, held in (("first", before), ("last", after)):
        body = {key: held.get(key) for key in PLAN_KEYS}
        if held.get("digest") != chiplet.digest(body):
            return [f"the {name} plan does not match its digest"]
    if before["contract"] != after["contract"]:
        return [f"planned for contract {before['contract'][:12]}, ended on {after['contract'][:12]}"]
    if before["domains"] != after["domains"]:
        return ["a domain it works in was redefined after the task began: open the task again"]
    answered = {label for step in after["steps"] for label in step["covers"]}
    gone = [label for step in before["steps"] for label in step["covers"] if label not in answered]
    return [f"{label} had a command when the task began and has none now" for label in gone]


def _read_unit(contract: dict[str, Any], root: Path, began_ns: int) -> chiplet.Unit:
    """`read:number`. WHICH FILES MAY BE BELIEVED: one written since `began_ns`, or a committed one the change left
    alone, such as a baseline. Anything else is a number from some other run, or one the change wrote for itself."""

    def read(given: dict[str, Any], _seconds: float) -> chiplet.Answer:
        name, path = given["file"], root / given["file"]
        if not path.is_file() or not path.resolve().is_relative_to(root.resolve()):
            return chiplet.Answer(False, {}, f"no file {name} in this repository")
        if path.stat().st_mtime_ns < began_ns:
            base = contract.get("base_commit")
            changed = {*changed_paths(root, expand_untracked=True), *(diff_names(root, base) if base else [])}
            if name in changed or not ls_files(root, f":(literal){name}"):
                return chiplet.Answer(
                    False, {}, f"{name} was not written by this run and is no untouched committed file"
                )
        value: Any = parse_receipt(path.read_bytes())
        if isinstance(value, str):
            return chiplet.Answer(False, {}, f"{name}: {value}")
        for key in given["at"].split("."):
            value = value.get(key) if isinstance(value, dict) else None
        if isinstance(value, bool) or not isinstance(value, int | float):
            return chiplet.Answer(False, {}, f"{name} has no number at {given['at']}")
        return chiplet.Answer(True, {"value": value}, f"{name}:{given['at']} = {value:g}")

    return chiplet.Unit({"file": "text", "at": "text"}, {"value": "number"}, read, timeout_s=60.0)


def hold(contract: dict[str, Any], root: Path, began_ns: int) -> list[tuple[str, bool | None, str]]:
    """Each condition as (line, whether it holds, what was seen), for a runner that ran the gates itself since
    `began_ns`. None is no answer: the number could not be read."""
    rows = list(_condition_nodes(contract, []))
    if not rows:
        return []
    answers = [{"$from": node["id"], "port": "holds"} for node, _, text in rows if text]
    done = chiplet.run_program(
        _program([node for node, _, _ in rows], answers),
        gatesteps.first_of(units(contract, root, began_ns), chiplet.checks),
        chiplet.Budget(steps=len(rows) + 1),
    )
    steps = {step.node: step for step in done.steps}
    said = []
    for node, _, text in rows:
        own = str(node["id"])
        step = steps.get(done.merged.get(own, own))
        if text and step:
            blame = next(
                (s for name, s in steps.items() if s.state == "failed" and name.startswith(f"{node['id']}.")), step
            )
            said.append((text, step.output.get("holds") if step.state == "ok" else None, blame.summary))
    return said


def units(contract: dict[str, Any], root: Path | None = None, began_ns: int | None = None) -> chiplet.Units:
    """Every step but the gates and the comparisons: gatesteps.first_of(units(contract), gates, chiplet.checks).

    A change outside the scope is no answer rather than False, so every gate that needs the scope is blocked: a gate
    that passed on the wrong files proves nothing about the task. So is a graph lowered from another contract.
    """
    held, domains = agentpolicy.contract_id(contract), bound_domains(contract)

    def scope(given: dict[str, Any], _seconds: float) -> chiplet.Answer:
        if (given["task"], given["contract"]) != (contract["task_id"], held):
            return chiplet.Answer(
                False, {}, f"this graph is for another contract, not {contract['task_id']} {held[:12]}"
            )
        if given["domains"] != domains:
            return chiplet.Answer(False, {}, "a domain was redefined after this graph was compiled")
        verdict = agentpolicy.scope_verdict(contract, changed_paths(root or Path.cwd(), expand_untracked=True))
        return chiplet.Answer(verdict.allowed, {"holds": verdict.allowed}, verdict.reason)

    unit = chiplet.Unit(
        {"task": "text", "contract": "text", "domains": "list", "allow": "list", "forbid": "list"},
        {"holds": "boolean"},
        scope,
        timeout_s=60.0,
    )
    number = _read_unit(contract, root or Path.cwd(), time.time_ns() if began_ns is None else began_ns)
    own: dict[str, chiplet.Unit] = {"op:resolve_scope": unit, READ: number}

    def mine(ref: str) -> chiplet.Unit | None:
        return own.get(ref) or changeproof.units(ref, root)

    return gatesteps.first_of(mine, getattr(extension.load("domains"), "units", lambda ref: None))


def graph_command(contract: dict[str, Any]) -> int:
    """`headron compile <program> --graph`: the lowered record on stdout, each refusal on stderr, exit 1 for any."""
    record = lower(contract)
    print(json.dumps(record, indent=2))
    for row in record["refusals"]:
        print(f"- refused [{row['code']}] {row['at']}: {row['why']}", file=sys.stderr)
    return 1 if record["refusals"] else 0


def reference() -> str:
    """The operation and refusal tables of docs/HEADRON-SPEC.md, read from the tables above."""
    ops = [f"| `0x{code:02X}` | `{op.name}` | {op.decided} | {op.by} |" for code, op in OPS.items()]
    refusals = [f"| `{code}` | {why} |" for code, why in REFUSALS.items()]
    head = ["| code | operation | settled at | by |", "|---|---|---|---|"]
    return "\n".join([*head, *ops, "", "| refusal | means |", "|---|---|", *refusals])
