#!/usr/bin/env python3
"""Planted defects for `agent_failure_modes/<shape>/signature`: a pattern that does not compile, and one claimed twice."""

from __future__ import annotations

from types import ModuleType

import knowledge
from testgroups import judged

REFUSAL = "inv:failure_modes_name_their_refusal"


def run(module: ModuleType) -> None:
    first = "  a_quote_that_outlived_its_text:\n    signature:\n      - "
    with module.mutated("atlas.yaml", lambda s: s.replace(first, first + "'(unclosed'\n      - ", 1)):
        module.case(
            "a failure signature that does not compile is refused",
            "a `headron failures --match` that raises on the first pattern it cannot read",
            True,
            "signature",
            by=REFUSAL,
        )
    # THE KEY SET IS CLOSED: a second_sighting-style key that no summary reads is refused, not kept silently.
    header = "  a_quote_that_outlived_its_text:\n"
    with module.mutated("atlas.yaml", lambda s: s.replace(header, header + "    still_open: 'a stray key'\n", 1)):
        module.case(
            "a failure row key outside the closed set is refused",
            "an occurrence written to a key that no count sums, so it drops out of every summary",
            True,
            "still_open",
            by=REFUSAL,
        )
    taken = "  a_value_quoted_by_hand:\n    signature:\n      - "
    with module.mutated(
        "atlas.yaml",
        lambda s: s.replace(taken, taken + "'substring not found|String to replace not found'\n      - ", 1),
    ):
        module.case(
            "two shapes claiming one signature are refused",
            "a match that names whichever shape was declared first and hides the other",
            True,
            "signature",
            by=REFUSAL,
        )
    # RESEARCHED, NOT SEEN: a zero count stands only beside the sources it came from.
    seen = "    tell: 'the failing line is an .index( or .replace( on a literal that no longer occurs in the file it reads'\n    sightings: 7\n"
    with module.mutated("atlas.yaml", lambda s: s.replace(seen, seen.replace("sightings: 7", "sightings: 0"), 1)):
        module.case(
            "a zero count with no researched sources is refused",
            "a shape nobody saw and nobody sourced, ranked as if it had been counted",
            True,
            "sightings",
            by=REFUSAL,
        )
    with module.mutated("atlas.yaml", lambda s: s.replace(header, header + "    researched: ''\n", 1)):
        module.case(
            "researched sources that are not a list of names are refused",
            "a researched mark with nothing behind it, which lets a zero count through",
            True,
            "researched",
            by=REFUSAL,
        )
    judged(module, "signature", RESEARCHED_SIGNATURES)


# Error lines as the tools print them, from their documentation or reproduced on a real run, each with the one
# researched shape its signature must name.
REAL_LINES = (
    ("WARNING: DATA RACE", "a_parallel_run_that_races_shared_state"),
    (
        "./source: /lib/x86_64-linux-gnu/libc.so.6: version `GLIBC_2.34' not found (required by ./source)",
        "a_dependency_that_resolves_but_cannot_run",
    ),
    (
        "Error: The module '/app/node_modules/x/build/x.node' was compiled against a different Node.js version using",
        "a_dependency_that_resolves_but_cannot_run",
    ),
    (
        "/bin/bash: line 37: ./armbin: cannot execute binary file: Exec format error",
        "a_dependency_that_resolves_but_cannot_run",
    ),
    ("ActiveRecord::IrreversibleMigration", "a_migration_that_cannot_restore_the_data"),
)


def _matches() -> list[tuple[str, object, object]]:
    return [(line[:40], knowledge.failure_ids(line), [shape]) for line, shape in REAL_LINES]


RESEARCHED_SIGNATURES = (
    (
        _matches,
        "each researched signature names its one shape on the error text the tool really prints",
        "a signature written from memory that matches nothing real, or matches a second shape",
    ),
)
