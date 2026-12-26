"""Planted cases for chiplet.py: what compiling refuses, what merges, what a failure blocks and what a digest covers."""

from __future__ import annotations

from types import ModuleType
from typing import Any

import chiplet
from testgroups import judged

COUNTED: list[int] = []


def _double(given: dict[str, Any], _seconds: float) -> chiplet.Answer:
    COUNTED.append(given["n"])
    return chiplet.Answer(given["n"] >= 0, {"value": given["n"] * 2}, "doubled")


def _crash(_given: dict[str, Any], _seconds: float) -> chiplet.Answer:
    return chiplet.Answer(True, {"value": 1 // len(COUNTED[:0])}, "divided by zero")


NUMBER = {"value": "number"}
TABLE = {
    "t:double": chiplet.Unit({"n": "number"}, NUMBER, _double),
    "t:crash": chiplet.Unit({}, NUMBER, _crash),
    "t:silent": chiplet.Unit({}, NUMBER, lambda _g, _s: chiplet.Answer(True, {}, "said nothing")),
    "t:spawn": chiplet.Unit(
        {}, NUMBER, lambda _g, _s: chiplet.Answer(True, {"value": 1}, "ran"), effects=frozenset({"spawn"})
    ),
}


def UNITS(ref: str) -> Any:
    return chiplet.checks(ref) or TABLE.get(ref)


def _node(name: str, ref: str = "t:double", needs: tuple[str, ...] = (), **given: Any) -> dict[str, Any]:
    return {"id": name, "ref": ref, "in": given, "needs": list(needs)}


def _from(name: str, port: str = "value") -> dict[str, str]:
    return {"$from": name, "port": port}


def _program(*nodes: dict[str, Any], out: dict[str, str]) -> dict[str, Any]:
    return {"schema": chiplet.SCHEMA, "nodes": list(nodes), "output": out}


def _refused(program: Any, budget: chiplet.Budget = chiplet.Budget()) -> str:
    try:
        chiplet.compile_program(program, UNITS, budget)
    except chiplet.Refused as refused:
        return "; ".join(refused.problems)
    return "compiled"


def _compiling() -> list[tuple[str, object, object]]:
    a = _node("a", n=1)
    planted = {
        "nothing is registered": _program(_node("a", "t:none"), out=_from("a")),
        "takes a number": _program(_node("a", n="one"), out=_from("a")),
        "gives no 'absent'": _program(a, _node("b", n=_from("a", "absent")), out=_from("b")),
        "wait for each other": _program(_node("a", n=_from("b")), _node("b", n=_from("a")), out=_from("a")),
        "spawn": _program(_node("a", "t:spawn"), out=_from("a")),
        "would never count": _program(a, _node("b", n=2), out=_from("a")),
    }
    rows: list[tuple[str, object, object]] = []
    for want, program in planted.items():
        said = _refused(program)
        rows.append((f"refuses with {want!r} (said {said!r})", want in said, True))
    several = _program(
        _node("a", n=1),
        _node("b", n=2),
        _node("c", "check:<", left=_from("a"), right=_from("b")),
        out=_from("c", "holds"),
    )
    rows += [
        ("over budget", "over the budget" in _refused(several, chiplet.Budget(steps=2)), True),
        ("a sound program compiles", _refused(several), "compiled"),
        ("no program at all", _refused("x") != "compiled", True),
    ]
    return rows


def _running() -> list[tuple[str, object, object]]:
    COUNTED.clear()
    pair = _program(
        _node("a", n=3),
        _node("b", n=3),
        _node("c", "check:=", left=_from("a"), right=_from("b")),
        out=_from("c", "holds"),
    )
    first = chiplet.run_program(pair, UNITS)
    once = COUNTED.count(3)
    broken = _program(
        _node("bad", n=-1),
        _node("good", n=5),
        _node("after", n=_from("bad")),
        _node("c", "check:<", left=_from("after"), right=_from("good")),
        out=_from("c", "holds"),
    )
    stopped = chiplet.run_program(broken, UNITS)
    states = {step.node: step.state for step in stopped.steps}

    def alone(ref: str) -> str:
        return chiplet.run_program(_program(_node("a", ref), out=_from("a")), UNITS).steps[0].state

    small = chiplet.Budget(payload_bytes=first.output_bytes - 1)
    ticks = iter(range(0, 10_000, 400))
    late = chiplet.run_program(pair, UNITS, clock=lambda: float(next(ticks)))
    return [
        ("a repeat runs once", (once, first.value), (1, True)),
        (
            "a failure blocks only what needs it",
            states,
            {"bad": "failed", "good": "ok", "after": "blocked", "c": "blocked"},
        ),
        ("a stopped run has no value", (stopped.status, stopped.value), ("stopped", None)),
        ("a crash is a failure, not an exception", alone("t:crash"), "failed"),
        ("an answer without its declared output", alone("t:silent"), "failed"),
        ("an answer past the output budget is none", chiplet.run_program(pair, UNITS, small).status, "stopped"),
        ("a spent time budget stops the run", late.status, "stopped"),
    ]


def _digests() -> list[tuple[str, object, object]]:
    def digest(n: int) -> str:
        return chiplet.run_program(_program(_node("a", n=n), out=_from("a")), UNITS).digest

    return [
        ("the same work has the same digest", digest(4) == digest(4), True),
        ("another input has another", digest(4) == digest(5), False),
        ("a failed run has its own", digest(-1) == digest(4), False),
    ]


RULES = (
    (
        _compiling,
        "a program that cannot work is refused before any step runs",
        "a loop, a wrong type, an undeclared effect or an unread step found halfway through a run",
    ),
    (
        _running,
        "repeats run once, and a failed step blocks only what needs it",
        "work done twice, a crash that ends the run, or a stopped run that still reports a value",
    ),
    (
        _digests,
        "a digest names the program and every answer, and never the clock",
        "two different runs sharing one digest, or one run with two",
    ),
)


def run(module: ModuleType) -> None:
    judged(module, "chiplet", RULES)
