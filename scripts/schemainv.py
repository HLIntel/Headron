#!/usr/bin/env python3
"""Schema invariants: the frozen JSON shapes in tools/ agree on the words they share.

proves: every `verdict` or `state` enum across tools/*.schema.json stays inside receipt.STATES, so a
reader of one schema's verdict reads every other's the same way.
does_not_prove: that a producer emits only those words; each producer's own schema test owns that.
closed_by: edge_cases_test's invariant cases and `headron check`.
"""

from __future__ import annotations

import json

from atlascore import ROOT, rel, text_of
from receipt import STATES


def _inv_schemas_share_one_verdict() -> str | None:
    """A verdict means one thing in every schema: a `verdict` or `state` enum admits only receipt.STATES,
    plus a row's REUSED and a task node's REFUSED. A new word in one schema is a reader that misreads it."""

    def enums(node: object):
        items = node.items() if isinstance(node, dict) else enumerate(node) if isinstance(node, list) else ()
        for key, value in items:
            if key in {"verdict", "state"} and isinstance(value, dict) and "PASS" in (value.get("enum") or []):
                yield key, value["enum"]
            yield from enums(value)

    for path in sorted((ROOT / "tools").glob("*.schema.json")):
        for key, enum in enums(json.loads(text_of(path))):
            if stray := sorted(set(enum) - {*STATES, "REUSED", "REFUSED"}):
                return f"{rel(path)} {key} admits {stray}, outside receipt.STATES"
    return None
