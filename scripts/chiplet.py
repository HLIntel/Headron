"""One program, one executor: how a verification step calls a check, a routine, a fact or another step.

A program is data. Each node names a registered unit (`ref`) and its inputs (`in`); an input written
{"$from": "other", "port": "value"} is the call: the other node runs first and its answer is handed over.
`needs` orders two nodes that hand nothing over.

  {"schema": "headron.graph/1",
   "nodes": [{"id": "parse", "ref": "gate:compiler_or_typechecker", "in": {"path": "a.py"}},
             {"id": "test", "ref": "gate:unit_tests", "in": {"path": "a.py"}, "needs": ["parse"]},
             {"id": "done", "ref": "check:all", "in": {"of": [{"$from": "parse", "port": "passed"},
                                                              {"$from": "test", "port": "passed"}]}}],
   "output": {"$from": "done", "port": "holds"}}

WHAT CAN BE KNOWN BEFORE RUNNING IS REFUSED BEFORE RUNNING: an unregistered unit, a missing or mistyped input,
a port no unit gives, a loop, an effect the caller did not allow, more steps than the budget. compile_program
reports every one of them at once, then merges repeated nodes and orders the rest. A node no answer reaches is
refused, not dropped: a check that quietly never runs is the failure this exists to prevent.

This module knows no gate and no file. The caller's `units` maps a ref to a Unit.

proves: a program that compiles runs each distinct node at most once, after its needs, within the budget, and
    a node that did not answer never reads as an answer
does_not_prove: that a unit's answer is right, or that a unit already running stops at its timeout (it is
    handed the seconds left and must keep them); that the program asks for enough checks
closed_by: chiplet_test.py, which plants each refusal, a failed need, a crashed unit and a spent budget
"""

from __future__ import annotations

import operator
import time
from collections.abc import Callable, Iterator, Mapping, Sequence
from collections.abc import Set as AbstractSet
from dataclasses import asdict, dataclass, field
from typing import Any

from receipt import canonical, digest

SCHEMA = "headron.graph/1"
KINDS = ("number", "text", "boolean", "list", "record", "any")
MAX_DEPTH = 16
_NODE_FIELDS = {"id", "ref", "in", "needs"}


@dataclass(frozen=True)
class Budget:
    """What one run may spend. `steps` counts nodes after repeats are merged."""

    steps: int = 64
    wall_s: float = 300.0
    payload_bytes: int = 262_144


@dataclass(frozen=True)
class Answer:
    """`ok` False means no answer, or one nothing may build on: every node that needs it is blocked."""

    ok: bool
    output: dict[str, Any]
    summary: str


@dataclass(frozen=True)
class Unit:
    """What a ref runs: its typed inputs and outputs, its effects, and the most seconds it may take."""

    inputs: Mapping[str, str]
    outputs: Mapping[str, str]
    run: Callable[[dict[str, Any], float], Answer]
    optional: AbstractSet[str] = frozenset()
    effects: AbstractSet[str] = frozenset()
    timeout_s: float = 5.0


Units = Callable[[str], Unit | None]

_COMPARE: dict[str, Callable[[Any, Any], bool]] = {
    "<": operator.lt,
    "<=": operator.le,
    "=": operator.eq,
    ">=": operator.ge,
    ">": operator.gt,
}


def _comparison(name: str) -> Unit:
    def run(given: dict[str, Any], _seconds: float) -> Answer:
        left, right = given["left"], given["right"]
        holds = _COMPARE[name](left, right)
        said = f"{left} {name} {right} {'holds' if holds else 'does not hold'}"
        return Answer(True, {"holds": holds, "left": left, "right": right}, said)

    return Unit({"left": "number", "right": "number"}, {"holds": "boolean", "left": "number", "right": "number"}, run)


def _all(given: dict[str, Any], _seconds: float) -> Answer:
    rows = given["of"]
    if not rows or not all(isinstance(row, bool) for row in rows):
        return Answer(False, {}, "check:all takes one or more true or false answers")
    return Answer(True, {"holds": all(rows)}, f"{sum(rows)} of {len(rows)} hold")


def checks(ref: str) -> Unit | None:
    """The units every program may use: `check:<`, `check:<=`, `check:=`, `check:>=`, `check:>` and `check:all`."""
    name = ref.removeprefix("check:")
    if ref == "check:all":
        return Unit({"of": "list"}, {"holds": "boolean"}, _all)
    return _comparison(name) if ref.startswith("check:") and name in _COMPARE else None


def kind_of(value: object) -> str:
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, (int, float)):
        return "number" if value == value and abs(value) != float("inf") else "any"
    named = ((str, "text"), (Mapping, "record"), ((list, tuple), "list"))
    return next((kind for shape, kind in named if isinstance(value, shape)), "any")


def _is_ref(value: object) -> bool:
    return isinstance(value, Mapping) and "$from" in value


def _map_refs(value: Any, swap: Callable[[Mapping[str, Any]], Any]) -> Any:
    """Every reference inside a value replaced, at any depth."""
    if _is_ref(value):
        return swap(value)
    if isinstance(value, Mapping):
        return {key: _map_refs(item, swap) for key, item in value.items()}
    return [_map_refs(item, swap) for item in value] if isinstance(value, (list, tuple)) else value


def _refs(value: Any) -> Iterator[Mapping[str, Any]]:
    if _is_ref(value):
        yield value
    elif isinstance(value, (Mapping, list, tuple)):
        for item in value.values() if isinstance(value, Mapping) else value:
            yield from _refs(item)


def _too_deep(value: Any, left: int = MAX_DEPTH) -> bool:
    if not isinstance(value, (Mapping, list, tuple)):
        return False
    return left == 0 or any(
        _too_deep(item, left - 1) for item in (value.values() if isinstance(value, Mapping) else value)
    )


@dataclass(frozen=True)
class Compiled:
    """The program in running order, repeats merged, with the digest that names exactly this program."""

    nodes: tuple[dict[str, Any], ...]
    output: dict[str, Any]
    digest: str
    merged: dict[str, str]
    units: dict[str, Unit] = field(repr=False, compare=False)


class Refused(ValueError):
    """The program cannot run; `problems` lists every reason found, not only the first."""

    def __init__(self, problems: Sequence[str]) -> None:
        super().__init__("; ".join(problems))
        self.problems = list(problems)


def _shape_problems(program: Any) -> list[str]:
    if not isinstance(program, Mapping) or program.get("schema") != SCHEMA:
        return [f"a program is a record whose schema is {SCHEMA!r}"]
    nodes = program.get("nodes")
    if set(program) - {"schema", "nodes", "output"} or not isinstance(nodes, list) or not nodes:
        return ["a program holds a list of nodes, an output and nothing else"]
    if _too_deep(program):
        return [f"the program is nested deeper than {MAX_DEPTH} levels"]
    found, seen = [], set()
    for place, node in enumerate(nodes, 1):
        named = isinstance(node, Mapping) and all(isinstance(node.get(k), str) and node[k] for k in ("id", "ref"))
        if not named or not isinstance(node.get("in"), Mapping):
            found.append(f"node {place} needs an id, a ref and an input record")
            continue
        found += [f"{node['id']}: no field {extra!r}" for extra in sorted(set(node) - _NODE_FIELDS)]
        found += [f"{node['id']}: declared twice"] if node["id"] in seen else []
        needs = node.get("needs", [])
        if not isinstance(needs, list) or not all(isinstance(need, str) for need in needs):
            found.append(f"{node['id']}: needs is a list of node ids")
        seen.add(node["id"])
    return found if _is_ref(program.get("output")) else [*found, "the program names no output"]


def _ref_problem(ref: Mapping[str, Any], units: Mapping[str, Unit]) -> str | None:
    source, port = ref["$from"], ref.get("port")
    unit = units.get(source) if isinstance(source, str) else None
    if unit is None:
        return f"refers to unknown node {source!r}"
    if not isinstance(port, str) or set(ref) != {"$from", "port"}:
        return f"a reference to {source!r} names its port and nothing else"
    return None if port in unit.outputs else f"{source!r} gives no {port!r}, only {sorted(unit.outputs)}"


def _node_problems(node: Mapping[str, Any], units: Mapping[str, Unit], allowed: AbstractSet[str]) -> Iterator[str]:
    unit, given = units[node["id"]], node["in"]
    yield from (f"{node['ref']} takes no input {name!r}" for name in given if name not in unit.inputs)
    wanted = [name for name in unit.inputs if name not in unit.optional]
    yield from (f"missing input {name!r}" for name in wanted if name not in given)
    yield from (f"needs unknown node {need!r}" for need in node.get("needs", []) if need not in units)
    if beyond := unit.effects - allowed:
        yield f"{node['ref']} may {', '.join(sorted(beyond))}, which this run does not allow"
    broken = [problem for ref in _refs(given) if (problem := _ref_problem(ref, units))]
    yield from broken
    for name, value in given.items():
        kind = unit.inputs.get(name, "any")
        # A type is only read off a reference that resolves; a broken one is reported once, above.
        port = "any" if broken or not _is_ref(value) else units[value["$from"]].outputs[value["port"]]
        got = port if _is_ref(value) else kind_of(value)
        if kind != "any" and got != kind and not (got == "any" and _is_ref(value)):
            yield f"input {name!r} takes a {kind}, not a {got}"


def _calls(node: Mapping[str, Any]) -> list[str]:
    return [*(ref["$from"] for ref in _refs(node["in"])), *node.get("needs", [])]


def _order(nodes: Mapping[str, Mapping[str, Any]]) -> list[str]:
    """Every node after what it calls, declared order otherwise; refuses a node that waits for itself."""
    done: list[str] = []
    left = list(nodes)
    while left:
        ready = next((name for name in left if all(call in done for call in _calls(nodes[name]))), None)
        if ready is None:
            raise Refused([f"these wait for each other: {', '.join(left)}"])
        done.append(ready)
        left.remove(ready)
    return done


def _merge(nodes: Mapping[str, Mapping[str, Any]], order: list[str]) -> tuple[list[dict[str, Any]], dict[str, str]]:
    """The same ref over the same inputs and needs is one node: it runs once and answers for all."""
    alias: dict[str, str] = {}
    kept: dict[bytes, dict[str, Any]] = {}
    for name in order:
        given = _map_refs(nodes[name]["in"], lambda ref: {**ref, "$from": alias[ref["$from"]]})
        needs = sorted({alias[need] for need in nodes[name].get("needs", [])})
        node = {"id": name, "ref": nodes[name]["ref"], "in": given, "needs": needs}
        first = kept.setdefault(canonical([node["ref"], given, needs]), node)
        alias[name] = first["id"]
    return list(kept.values()), alias


def _reached(nodes: Mapping[str, Mapping[str, Any]], start: str) -> set[str]:
    seen: set[str] = set()
    todo = [start]
    while todo:
        name = todo.pop()
        if name not in seen:
            seen.add(name)
            todo += _calls(nodes[name])
    return seen


def compile_program(
    program: Any, units: Units, budget: Budget = Budget(), allowed: AbstractSet[str] = frozenset()
) -> Compiled:
    """Check a program against every unit it uses, merge repeats and order it, or raise Refused with every reason."""
    if problems := _shape_problems(program):
        raise Refused(problems)
    nodes = {node["id"]: node for node in program["nodes"]}
    found = {name: units(node["ref"]) for name, node in nodes.items()}
    if missing := [f"{name}: nothing is registered as {nodes[name]['ref']!r}" for name in nodes if found[name] is None]:
        raise Refused(missing)
    known = {name: unit for name, unit in found.items() if unit is not None}
    problems = [f"{name}: {why}" for name, node in nodes.items() for why in _node_problems(node, known, allowed)]
    if why := _ref_problem(program["output"], known):
        problems.append(f"output: {why}")
    if problems:
        raise Refused(problems)
    order = _order(nodes)
    if idle := [name for name in nodes if name not in _reached(nodes, program["output"]["$from"])]:
        raise Refused([f"{name}: the output does not depend on it, so it would never count" for name in idle])
    kept, alias = _merge(nodes, order)
    if len(kept) > budget.steps:
        raise Refused([f"{len(kept)} steps is over the budget of {budget.steps}"])
    output = {"$from": alias[program["output"]["$from"]], "port": program["output"]["port"]}
    name = digest({"schema": SCHEMA, "nodes": kept, "output": output})
    merged = {node: to for node, to in alias.items() if node != to}
    return Compiled(tuple(kept), output, name, merged, {node["id"]: known[node["id"]] for node in kept})


@dataclass(frozen=True)
class Step:
    """One node's receipt. `state` is ok, failed (it ran and answered no) or blocked (it never ran)."""

    node: str
    ref: str
    state: str
    summary: str
    input_digest: str | None = None
    output_digest: str | None = None
    # The answers this node was handed, each by the digest of the step it came from.
    calls: dict[str, str] = field(default_factory=dict)
    output: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class Run:
    """`status` is ok only when the output node answered. `digest` covers the program and every step, never the time."""

    status: str
    value: Any
    steps: tuple[Step, ...]
    program_digest: str
    digest: str
    merged: dict[str, str]
    wall_s: float
    output_bytes: int = 0

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _wrong_input(unit: Unit, given: Mapping[str, Any]) -> str | None:
    """A nested or `any` answer is typed only once it exists."""
    wrong = [n for n, kind in unit.inputs.items() if kind != "any" and n in given and kind_of(given[n]) != kind]
    return f"input {wrong[0]!r} takes a {unit.inputs[wrong[0]]}, not a {kind_of(given[wrong[0]])}" if wrong else None


def _run_unit(unit: Unit, given: dict[str, Any], left: float) -> Answer:
    if why := _wrong_input(unit, given):
        return Answer(False, {}, why)
    try:
        answer = unit.run(given, min(unit.timeout_s, left))
        canonical(answer.output)  # an answer that cannot be written down has no digest, so it is no evidence
    except Exception as exc:  # noqa: BLE001 - a unit that crashed did not answer, and the others still run
        return Answer(False, {}, f"crashed: {type(exc).__name__}: {exc}")
    if answer.ok and (absent := [port for port in unit.outputs if port not in answer.output]):
        return Answer(False, answer.output, f"answered without {absent[0]!r}, which it declares")
    return answer


def run_program(
    program: Any,
    units: Units,
    budget: Budget = Budget(),
    allowed: AbstractSet[str] = frozenset(),
    clock: Callable[[], float] = time.monotonic,
    *,
    reserve: Callable[[int], None] | None = None,
) -> Run:
    """Compile once. A parent can reserve the validated steps or raise before any unit runs."""
    compiled = compile_program(program, units, budget, allowed)
    if reserve is not None:
        reserve(len(compiled.nodes))
    began, spent = clock(), 0
    done: dict[str, Step] = {}
    for node in compiled.nodes:
        name, calls = node["id"], _calls(node)
        stuck = next((call for call in calls if done[call].state != "ok"), None)
        left = budget.wall_s - (clock() - began)
        why = f"needs {stuck}, which {done[stuck].state}" if stuck else ""
        why = why or ("the time budget was spent" if left <= 0 else "")
        why = why or ("the output budget was spent" if spent > budget.payload_bytes else "")
        if why:
            done[name] = Step(name, node["ref"], "blocked", why)
            continue
        given = _map_refs(node["in"], lambda ref: done[ref["$from"]].output[ref["port"]])
        answer = _run_unit(compiled.units[name], given, left)
        size = len(canonical(answer.output)) if answer.output else 0
        spent += size
        if spent > budget.payload_bytes:  # past the limit it is no answer, and nothing downstream may build on it
            answer = Answer(False, {}, f"{size} bytes of output is more than was left of {budget.payload_bytes}")
        done[name] = Step(
            name,
            node["ref"],
            "ok" if answer.ok else "failed",
            answer.summary,
            digest(given),
            digest({"ref": node["ref"], "ok": answer.ok, "output": answer.output}) if answer.output else None,
            {call: str(done[call].output_digest) for call in calls},
            answer.output,
        )
    last = done[compiled.output["$from"]]
    status = "ok" if last.state == "ok" else "stopped"
    evidence = [{k: v for k, v in asdict(step).items() if k not in ("summary", "output")} for step in done.values()]
    return Run(
        status,
        last.output.get(compiled.output["port"]) if status == "ok" else None,
        tuple(done.values()),
        compiled.digest,
        digest({"program": compiled.digest, "status": status, "steps": evidence}),
        compiled.merged,
        round(clock() - began, 3),
        spent,
    )
