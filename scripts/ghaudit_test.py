#!/usr/bin/env python3
"""Planted webhook cases: the live-control audit matches a webhook by where it sends, never by how many there are."""

from __future__ import annotations

from types import ModuleType

from ghaudit import hook_failures, hook_pins

WANT = {"allowed": [{"host": "archive.example", "events": ["release"]}]}


def hook(host: str, code: int | None = 202, events: tuple[str, ...] = ("release",)) -> dict:
    """One webhook as the API returns it; the planted token must never reach the audit's output."""
    url = f"https://{host}/in?access_token=planted"
    return {"config": {"url": url}, "events": list(events), "last_response": {"code": code}}


def defects() -> list[str]:
    good, other = hook("archive.example"), hook("elsewhere.example")
    found = []
    declared, live = hook_pins(WANT, [good])
    if declared != live:
        found.append(f"the declared webhook read as drift: {declared} {live}")
    for changed in ([other], [hook("archive.example", events=("push", "release"))], [good, other], []):
        declared, live = hook_pins(WANT, changed)
        if declared == live:
            found.append(f"a webhook change passed: {live}")
    refused = hook_failures([good, hook("archive.example", 409), hook("archive.example", None)])
    if refused != ["archive.example 409"]:
        found.append(f"refused deliveries: {refused}")
    if "planted" in str([hook_pins(WANT, [good, other]), refused]):
        found.append("a delivery URL reached the output")
    return found


def run(module: ModuleType) -> None:
    if found := defects():
        raise SystemExit(f"FAIL webhook audit: {found}")
    module.CASES.append(
        (
            "a webhook is matched by destination and events, and a refused delivery is named without its URL",
            "one webhook swapped for another at the same count, or a delivery token printed by the audit",
        )
    )
    print("  ok    webhooks are matched by destination, never by count")
