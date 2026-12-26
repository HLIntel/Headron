"""`headron mind --micro answer.check '<json>'`: the parts of a model's answer a machine can settle, and no other part.

The context names what the answer said, and what to hold it to:

    tool_calls  [{name, arguments}]      against  tools    [{name, input_schema}]
    equations   ["12 * 3 = 36"]          by exact arithmetic
    quotes      [{text, source}]         against  sources  {id: text}

Each item holds, fails or is undecided. One that fails refuses the answer. One that is undecided leaves it unknown: an
equation nobody could read, a schema keyword nobody implements, a source nobody supplied. Nothing to check is unknown
too. There is no score, because words shared with a source are not support.

proves: every named tool exists and its arguments match its declared schema; every equation is true as rational
  numbers, unrounded; every quote is in its source word for word, spacing aside
does_not_prove: that the right tool was called; that a quote supports the claim beside it, or that its source is true;
  that the caller passed every call, equation and quote the answer made
closed_by: answercheck_test.py, which plants each failure and each thing that must stay undecided
"""

from __future__ import annotations

import ast
import json
import re
from collections.abc import Callable, Iterator, Mapping
from fractions import Fraction
from typing import Any

import packmanifest
from atlasparse import parsed_python
from effects import PURE
from microresult import MicroResult

KINDS = {"tool_calls": "tools", "equations": None, "quotes": "sources"}
MOST = 500  # items of one kind
LONGEST = 400  # characters of one equation
WIDEST = 4096  # bits a power may reach, so a tower of exponents is undecided and not a hang
NUMBER = re.compile(r"\d{1,60}(\.\d{1,60})?")
SIGNS = str.maketrans({"×": "*", "·": "*", "÷": "/", "−": "-", "^": "**"})
ALIKE: dict[type[ast.operator], Callable[[Fraction, Fraction], Fraction]] = {
    ast.Add: Fraction.__add__,
    ast.Sub: Fraction.__sub__,
    ast.Mult: Fraction.__mul__,
    ast.Div: Fraction.__truediv__,
}
Verdict = tuple[str, str]  # holds, fails or undecided, and why


class Undecided(ValueError):
    """The item is outside what this program reads: never a pass, and never a failure."""


def _power(base: Fraction, exponent: Fraction) -> Fraction:
    wide = max(base.numerator.bit_length(), base.denominator.bit_length())
    if exponent.denominator != 1 or wide * abs(exponent.numerator) > WIDEST:
        raise Undecided("an exponent that is not a small whole number")
    return base**exponent.numerator


def _value(node: ast.expr, text: str) -> Fraction:
    if isinstance(node, ast.Constant):
        written = ast.get_source_segment(text, node) or ""
        if NUMBER.fullmatch(written):
            return Fraction(written)  # from the digits written: a float would already be rounded
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd)):
        value = _value(node.operand, text)
        return -value if isinstance(node.op, ast.USub) else value
    if isinstance(node, ast.BinOp):
        left, right = _value(node.left, text), _value(node.right, text)
        if isinstance(node.op, ast.Pow):
            return _power(left, right)
        if type(node.op) in ALIKE:
            return ALIKE[type(node.op)](left, right)
    raise Undecided("something other than numbers and + - * / ^")


def _read(side: str) -> ast.expr:
    tree = parsed_python(side, "<equation>")
    if tree is None or len(tree.body) != 1 or not isinstance(tree.body[0], ast.Expr):
        raise Undecided("it does not read as arithmetic")
    return tree.body[0].value


def equation(item: object, _against: object) -> Verdict:
    if not isinstance(item, str) or len(item) > LONGEST:
        raise Undecided(f"not one line of at most {LONGEST} characters")
    sides = [side.strip() for side in item.translate(SIGNS).split("=")]
    if len(sides) < 2:
        raise Undecided("no `=`")
    try:
        values = [_value(_read(side), side) for side in sides]
    except (ZeroDivisionError, RecursionError, MemoryError) as error:
        raise Undecided(f"it does not read as arithmetic ({type(error).__name__})") from error
    if len(set(values)) == 1:
        return "holds", "both sides are equal"
    return "fails", "the sides differ: " + " and ".join(map(_shown, values))


def _shown(value: Fraction) -> str:
    text = str(value)
    return text if len(text) <= 80 else f"{text[:80]}..."


def _unread(schema: object) -> Iterator[str]:
    """Each part of a tool's schema the validator would misjudge, wherever it sits: one it never reached looks clean."""
    if not isinstance(schema, dict):
        yield "a schema that is not an object"
        return
    yield from sorted(({*schema} - packmanifest.IMPLEMENTED) | ({*schema} & {"$ref"}))
    kinds = schema.get("type", [])
    if any(kind not in packmanifest.JSON_TYPES for kind in (kinds if isinstance(kinds, list) else [kinds])):
        yield f"type {kinds}"
    inner = [*schema.get("properties", {}).values(), *schema.get("oneOf", [])]
    inner += [schema[key] for key in ("items", "propertyNames") if key in schema]
    if not isinstance(schema.get("additionalProperties", True), bool):
        inner.append(schema["additionalProperties"])
    for part in inner:
        yield from _unread(part)


def tool_call(item: object, tools: object) -> Verdict:
    if not isinstance(item, Mapping) or not isinstance(item.get("name"), str):
        return "fails", "a tool call names no tool"
    known = (
        {tool["name"]: tool for tool in tools if isinstance(tool, Mapping) and "name" in tool}
        if isinstance(tools, list)
        else {}
    )
    if not known:
        raise Undecided("no tools were supplied to hold it to")
    if item["name"] not in known:
        return "fails", f"no tool is named {item['name']}"
    given = item.get("arguments", {})
    if isinstance(given, str):  # some providers send the arguments as JSON text
        try:
            given = json.loads(given)
        except ValueError:
            return "fails", "its arguments are not JSON"
    schema = known[item["name"]].get("input_schema")
    unread = list(_unread(schema))
    if unread or not isinstance(schema, dict):
        raise Undecided(f"its schema uses {', '.join(dict.fromkeys(unread))}, which nothing here checks")
    wrong = packmanifest.validate(given, schema, "arguments")
    return ("fails", "; ".join(wrong)) if wrong else ("holds", "its arguments match the schema")


def quote(item: object, sources: object) -> Verdict:
    if not isinstance(item, Mapping) or not isinstance(item.get("text"), str) or not item["text"].strip():
        raise Undecided("a quote needs its text and its source")
    source = sources.get(item.get("source")) if isinstance(sources, Mapping) else None
    if not isinstance(source, str):
        raise Undecided(f"source {item.get('source')!r} was not supplied")
    said, held = (" ".join(text.split()) for text in (item["text"], source))
    return ("holds", "it is in the source") if said in held else ("fails", f"it is not in source {item['source']!r}")


JUDGES: dict[str, Callable[[Any, Any], Verdict]] = {"tool_calls": tool_call, "equations": equation, "quotes": quote}


def judged(context: Mapping[str, Any]) -> list[dict[str, str]]:
    if unknown := sorted({*context} - {*KINDS, *filter(None, KINDS.values())}):
        raise ValueError(f"unknown field: {', '.join(unknown)}")
    rows = []
    for kind, against in KINDS.items():
        items = context.get(kind, [])
        if not isinstance(items, list) or len(items) > MOST:
            raise ValueError(f"{kind} must be a list of at most {MOST}")
        for at, item in enumerate(items):
            try:
                verdict, why = JUDGES[kind](item, context.get(against) if against else None)
            except Undecided as error:
                verdict, why = "undecided", str(error)
            rows.append({"item": f"{kind}[{at}]", "verdict": verdict, "why": why})
    return rows


def _status(rows: list[dict[str, str]]) -> tuple[str, str | None]:
    verdicts = {row["verdict"] for row in rows}
    if "fails" in verdicts:
        return "refused", "correct each item that fails, then check again"
    if verdicts == {"holds"}:
        return "ok", None
    return "unknown", "supply what is missing, or have a person read those items"


class AnswerCheck:
    name = "answer.check"
    version = "1"
    timeout_s = 10.0
    declared = PURE  # it reads only its context

    def run(self, context: Mapping[str, Any]) -> MicroResult:
        try:
            rows = judged(context)
        except ValueError as error:
            return MicroResult(
                self.name, self.version, "refused", None, evidence_refs=(str(error),), next="correct that field"
            )
        status, after = _status(rows)
        said = [
            f"{row['item']} {row['verdict']}: {row['why']}"
            for row in rows
            if status == "ok" or row["verdict"] != "holds"
        ]
        refs = tuple(said) or ("no tool call, equation or quote was given",)
        return MicroResult(self.name, self.version, status, {"items": rows}, evidence_refs=refs, next=after)
