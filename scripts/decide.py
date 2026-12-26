"""Compiled decision table engine — the System One core.

Compiles atlas.yaml/decision_tables once into a `DecisionTable`: its rows, its transitions, every reason it cannot
answer, and a version that is the content of the rules. The compiled form is keyed on the rules' value
(contentcache.by_value), so an edited rule is a new table and a verdict can say which rules gave it.

A parser that picks a winner on ambiguous input is worse than one that errs (rule 4).
`none` is a real verdict: the engine refuses rather than guessing when the table is incomplete.

proves: the decision_tables section is self-consistent and the compiled engine returns typed verdicts
does_not_prove: that a verdict is correct for the task — only that the declaration is valid
closed_by: decide_test.py, which plants malformed tables and asserts refusal
"""

from __future__ import annotations

import json
import re
from enum import Enum
from typing import Any, NamedTuple

from atlascore import atlas
from contentcache import by_value, identity

_GATE_TRANSITIONS: dict[str, str] = {
    "pass": "next_gate",
    "fail": "halt",
    "isolate": "sandbox_review",
    "fast_track": "skip_remaining",
}
_GATE_LABELS: dict[str, str] = {"pass": "Clear", "fail": "Blocked", "isolate": "Quarantined", "fast_track": "Exempted"}


class GateVerdict(Enum):
    """Typed categorical verdict for a gate, replacing text-heavy dicts.

    Each value carries structured metadata so pipeline transitions are type-safe.
    """

    PASS = "pass"
    FAIL = "fail"
    ISOLATE = "isolate"
    FAST_TRACK = "fast_track"

    @property
    def transition(self) -> str:
        """The pipeline transition this verdict triggers."""
        return _GATE_TRANSITIONS[self.value]

    @property
    def label(self) -> str:
        """Human-readable label for logging."""
        return _GATE_LABELS.get(self.value, self.value)


def decision_table_errors() -> list[str]:
    """The decision_tables section is self-consistent: verdict types, gate categories, command patterns, and transitions.

    Each verdict type must be one of the four declared names. A category's gates resolving into the done_set is a
    row in atlas.yaml/pointers. Every command pattern must be a valid regex. Every transition source and destination must
    reference valid states. An empty section is accepted — the engine falls back to per-request evaluation.
    """
    errors: list[str] = []
    tables = atlas().get("decision_tables")
    if not tables:
        return errors
    valid_verdicts = {"pass", "fail", "isolate", "fast_track"}
    verdict_types = tables.get("verdict_types") or {}
    for vtype in verdict_types:
        if str(vtype) not in valid_verdicts:
            errors.append(
                f"decision_tables/verdict_types/{vtype} is not a valid verdict type "
                f"(expected one of {sorted(valid_verdicts)})"
            )
    errors += command_categories(tables)[1]
    valid_states = valid_verdicts | {"ingest", "classify", "verify", "halt", "sandbox_review", "exit"}
    for state, transitions in (tables.get("transitions") or {}).items():
        if str(state) not in valid_states:
            errors.append(f"decision_tables/transitions/{state} is not a valid state")
        for verdict, next_state in (transitions or {}).items():
            if str(verdict) not in valid_verdicts:
                errors.append(f"decision_tables/transitions/{state}/{verdict} is not a valid verdict type")
            if str(next_state) not in valid_states:
                errors.append(f"decision_tables/transitions/{state}/{verdict} -> '{next_state}' is not a valid state")
    return errors


def _load_tables() -> dict[str, Any]:
    """Read and validate the decision_tables section from atlas.yaml."""
    return atlas().get("decision_tables") or {}


class TableRefused(ValueError):
    """A command table the engine cannot answer from. Raised, never skipped: a dropped row is unknown, not absent."""


def command_categories(tables: dict[str, Any]) -> tuple[list[tuple[str, re.Pattern, int]], list[str]]:
    """The ONE reader of command_categories: the usable rows, and every reason a row cannot be used.

    `decision_table_errors` reports the reasons at check time and `command_verdict` refuses on them at run
    time, so the two cannot disagree. The run-time copy once skipped a broken regex and read a missing
    risk as 0, so a command the broken row should catch could fall through to a lower-risk row.
    Asked through `compiled`, which holds the answer only while the rules' value is the same.
    """
    rows: list[tuple[str, re.Pattern, int]] = []
    errors: list[str] = []
    for cat_name, cat_spec in (tables.get("command_categories") or {}).items():
        where = f"decision_tables/command_categories/{cat_name}"
        pattern, risk = str((cat_spec or {}).get("pattern", "")), (cat_spec or {}).get("risk")
        compiled = None
        if pattern:
            try:
                compiled = re.compile(pattern)
            except re.error as exc:
                errors.append(f"{where} pattern is not a valid regex: {exc}")
        if risk is None:
            errors.append(f"{where} declares no risk level")
        elif compiled is not None:
            rows.append((str(cat_name), compiled, int(risk)))
    return rows, errors


class DecisionTable(NamedTuple):
    """The rules, compiled. `errors` travels with the rows, so no reader can use the rows and miss that one was refused."""

    version: str
    rows: tuple[tuple[str, re.Pattern, int], ...]
    errors: tuple[str, ...]
    transitions: dict[str, dict[str, str]]


@by_value
def _compile(tables: dict[str, Any]) -> DecisionTable:
    rows, errors = command_categories(tables)
    moves = {
        str(state): {str(verdict): str(after) for verdict, after in (row or {}).items() if after is not None}
        for state, row in (tables.get("transitions") or {}).items()
    }
    # Row order is part of the rules (the first match answers), so the keys are not sorted before they are named.
    version = identity("decision-table/1", json.dumps(tables, separators=(",", ":"), default=str))
    return DecisionTable(version, tuple(rows), tuple(errors), moves)


def compiled() -> DecisionTable:
    """The table of the rules in force now."""
    return _compile(_load_tables())


def command_verdict(command: str, context: dict | None = None) -> tuple[str, int]:
    """Classify a command string against pre-compiled command categories.

    Returns (category, risk_level) for the first matching pattern, or ("unknown", -1) if no match.
    Raises TableRefused when any row cannot be used: an answer from the rows that survived is a guess.

    proves: a command is classified against declared patterns in one pass, or refused whole
    does_not_prove: that the classification is correct for the task context
    closed_by: decide_test.py, which plants a broken row beside a matching one and asserts refusal
    """
    table = compiled()
    if table.errors:
        raise TableRefused("; ".join(table.errors))
    for cat_name, pattern, risk in table.rows:
        if pattern.search(command):
            return cat_name, risk
    return "unknown", -1


def transition(current_state: str, verdict: str) -> str | None:
    """Look up the next state from the transition table.

    Returns the next state name, or None if the transition is not declared.

    proves: a (state, verdict) pair maps to exactly one next state
    does_not_prove: that the transition is correct — only that it is declared
    closed_by: pipeline_test.py, which plants a loop and an undeclared move and asserts each halts
    """
    return compiled().transitions.get(current_state, {}).get(verdict)
