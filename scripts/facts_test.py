"""Planted public-facts cases (3.54.0): docs/RESULTS.md and docs/INDEX.md render from the dict `.agent/facts.json` carries.

A site or dashboard reads `.agent/facts.json`; if a page block computed its own figure, the two could disagree.
"""

from __future__ import annotations

import json
from types import ModuleType
from unittest import mock

PLANTED = 987654


def _rows() -> list[tuple[str, str, bool]]:
    import abtest
    import atlasgen
    import knowledgecli

    real_m, real_g = abtest.measured_figures(), knowledgecli.glance_figures()
    with mock.patch.object(abtest, "measured_figures", lambda: {**real_m, "planted": PLANTED}):
        measured = abtest.own_tests_block()
    with mock.patch.object(knowledgecli, "glance_figures", lambda: {**real_g, "failures": PLANTED}):
        glance = knowledgecli.glance_block()
    lost = {**abtest._record("external-latest.json")}
    lost["retrieval"] = {**lost["retrieval"], "headron_pct": 41, "keyword_search_pct": 87}
    with mock.patch.object(abtest, "_record", lambda name: lost):
        external = "\n".join(abtest.external_lines())
    with mock.patch.object(abtest, "_record", lambda name: {}):
        unrecorded = abtest.external_lines()
    facts = json.loads(atlasgen.public_facts())
    wrote: list[bool] = []
    with (
        mock.patch.object(atlasgen.atlascore, "root_coherence_error", lambda: "root incoherence: planted"),
        mock.patch.object(atlasgen, "_write_generated_files", lambda write: wrote.append(write)),
    ):
        refused = atlasgen.index(write=True)
    return [
        (
            "index --write refuses a misdirected root before writing a file",
            "a HEADRON_ROOT naming another checkout lets a regen overwrite that branch's tree",
            refused == 2 and not wrote,
        ),
        (
            "the own-tests block prints the planted figure from measured_figures",
            "a results block that computes its own figure beside the facts record",
            f"**{PLANTED}** declared planted cases" in measured
            and "Guaranteed Impact" not in measured
            and "100% Caught" not in measured
            and "eliminated before code landing" not in measured
            and "whole-tree" in measured
            and "unassisted" in measured,
        ),
        (
            "the outside-test rows print the record's figures, the lost search row included",
            "a results table that drops the test Headron lost, or states a figure with no record",
            "| 41% | **keyword search 87%**" in external
            and "nobody has repeated them" in external
            and unrecorded == ["Outside tests: not recorded."],
        ),
        (
            "the glance line prints the planted figure from glance_figures",
            "a glance line that counts failure shapes itself",
            f"**{PLANTED}** failure shapes" in glance,
        ),
        (
            "the facts record carries the version and every glance and measured key; check owns its drift",
            "a facts file that drops a figure the site reads",
            facts["schema"] == 1 and {"version", *real_g, *real_m} <= set(facts["facts"]),
        ),
    ]


def run(module: ModuleType) -> None:
    for name, kills, ok in _rows():
        if not ok:
            raise SystemExit(f"FAIL {name}\n  kills: {kills}")
        module.CASES.append((name, kills))
        print(f"  ok    {name}")
