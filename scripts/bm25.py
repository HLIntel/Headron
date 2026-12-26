#!/usr/bin/env python3
"""BM25, the one ranking formula: what a term adds to one entry's score. The search index and the ledger both ask it.

A rare term counts for more than a common one, a repeated term for less each time, and a long entry for less than a
short one. Every figure is counted by the caller from what is there now, so nothing here can go stale.

proves: one formula and one pair of constants rank everything ranked by words here
does_not_prove: that shared words are shared meaning
closed_by: sweep_test.py and atlas_rules_test.py, which hold what each caller ranks
"""

from __future__ import annotations

import math

# Chosen on half of the recall questions and reported on the other half (docs/COMPUTATION.md).
K1, B = 1.2, 0.4


def rarity(entries: int, holding: int) -> float:
    """How much a term held by `holding` of `entries` says about an entry. Never negative."""
    return math.log(1 + (entries - holding + 0.5) / (holding + 0.5))


def weight(rare: float, times: int, length: int, average: float) -> float:
    """What a term found `times` in an entry of this length adds to that entry's score."""
    return rare * times * (K1 + 1) / (times + K1 * (1 - B + B * length / average))
