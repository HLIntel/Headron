"""The conditions a `.headron` program ends on: `ensure { … }`, one measured number held to one limit per line.

    bench/out.json:p95_ms <= 250
    testing.coverage covered=cov.json:totals.covered total=cov.json:totals.lines >= 0.9
    performance.change before=bench/base.json:p95_ms after=bench/out.json:p95_ms <= 0.05

A side is a number, a `file.json:key.key` measurement, or a routine of a domain the program names, with its inputs.
Any tool in any language joins by writing JSON; nothing here knows a tool. This module reads and checks the words.
The run that measures them decides which files may be believed.

LIMITS COMBINE, AND A CONTRADICTION IS REFUSED: every line on one measurement must hold, so `>= 5` beside `<= 3` can
never pass and is an error before anything runs, whoever wrote the second one.

proves: a line that does not read, names no such routine or input, measures nothing, or contradicts another is refused
does_not_prove: that a file measures what its key says
closed_by: conditions_test.py
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from typing import Any, NamedTuple

from atlascore import atlas

OPS = ("<", "<=", "=", ">=", ">")
_NUMBER = re.compile(r"-?[0-9]+(\.[0-9]+)?")
_MEASURED = re.compile(r"((?:[\w-][\w.-]*/)*[\w-][\w.-]*\.json):([\w-]+(?:\.[\w-]+)*)", re.ASCII)
_ROUTINE = re.compile(r"[a-z_]+\.(?!json$)[a-z_]+")


class Measured(NamedTuple):
    file: str
    at: str


Value = int | float | Measured


class Condition(NamedTuple):
    text: str  # one space between words: the one spelling a contract holds
    routine: str  # "<domain>.<name>", or "" when `given` is the one left-hand value
    given: dict[str, Value]
    op: str
    right: Value

    @property
    def left(self) -> str:
        return self.text.rsplit(" ", 2)[0]


def _value(word: str) -> Value:
    if _NUMBER.fullmatch(word):
        return float(word) if "." in word else int(word)
    if found := _MEASURED.fullmatch(word):
        return Measured(found[1], found[2])
    raise ValueError(f"'{word}' is neither a number nor a measurement such as bench/out.json:p95_ms")


def _inputs(routine: str, words: list[str]) -> dict[str, Value]:
    domain, _, name = routine.partition(".")
    row = (((atlas().get("domains") or {}).get(domain) or {}).get("routines") or {}).get(name)
    if row is None:
        raise ValueError(f"no domain has a routine '{routine}'")
    given: dict[str, Value] = {}
    for word in words:
        key, equals, value = word.partition("=")
        if not equals or key not in row["in"] or key in given:
            raise ValueError(f"'{routine}' takes {', '.join(f'{k}=' for k in row['in'])} once each, not '{word}'")
        given[key] = _value(value)
    if missing := [key for key in row["in"] if key not in given]:
        raise ValueError(f"'{routine}' also needs {missing[0]}=")
    return given


def parse(line: str) -> Condition:
    """One line, or a ValueError saying what is wrong with it."""
    words = line.split()
    if len(words) < 3 or words[-2] not in OPS:
        raise ValueError(f"a condition is `<measured> <op> <limit>`, op one of {' '.join(OPS)}")
    *left, op, last = words
    routine = left[0] if _ROUTINE.fullmatch(left[0]) else ""
    if not routine and len(left) > 1:
        raise ValueError(f"'{left[0]}' is not a routine such as testing.coverage, so nothing may follow it")
    given = _inputs(routine, left[1:]) if routine else {"value": _value(left[0])}
    right = _value(last)
    if not any(isinstance(value, Measured) for value in [*given.values(), right]):
        raise ValueError("it measures nothing: every number in it was typed by hand")
    return Condition(" ".join(words), routine, given, op, right)


def _conflicts(rows: Iterable[Condition]) -> list[str]:
    """Lines on one left-hand side that no number satisfies together."""
    found: list[str] = []
    bounds: dict[str, tuple[tuple[float, int, str] | None, tuple[float, int, str] | None]] = {}
    for row in rows:
        if isinstance(row.right, Measured):
            continue
        low, high = bounds.get(row.left, (None, None))
        # The second field orders a strict limit as the tighter one at the same number.
        if row.op in (">", ">=", "="):
            mine = (row.right, int(row.op == ">"), row.text)
            low = mine if low is None or mine[:2] > low[:2] else low
        if row.op in ("<", "<=", "="):
            mine = (row.right, -int(row.op == "<"), row.text)
            high = mine if high is None or mine[:2] < high[:2] else high
        bounds[row.left] = (low, high)
        if low and high and (low[0] > high[0] or (low[0] == high[0] and (low[1] or high[1]))):
            found.append(f"'{low[2]}' and '{high[2]}' can never both hold")
    return found


def of(contract: Mapping[str, Any]) -> list[Condition]:
    return [parse(line) for line in contract.get("ensure") or []]


def errors(contract: Mapping[str, Any]) -> list[str]:
    """Why these conditions can never be held, for `agentpolicy.contract_errors`."""
    rows, found = [], []
    for line in contract.get("ensure") or []:
        try:
            rows.append(parse(str(line)))
        except ValueError as exc:
            found.append(f"contract.ensure '{line}': {exc}")
    for row in rows:
        # The domain is what holds the routine's definition by digest, so using one means naming the other.
        if row.routine and (domain := row.routine.partition(".")[0]) not in (contract.get("domains") or []):
            found.append(f"contract.ensure '{row.text}': add `domain {{ {domain} }}`, which '{row.routine}' belongs to")
    return found + [f"contract.ensure: {why}" for why in _conflicts(rows)]
