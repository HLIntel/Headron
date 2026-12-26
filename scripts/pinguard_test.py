"""A staged new case without its shard pin bump is refused at commit, not at land."""

from __future__ import annotations

from types import ModuleType

import pinguard

NEW_CASE = "+++ b/scripts/x_test.py\n@@ -1 +1 @@\n+def thing_case() -> list[str]:\n"
GROUP_BUMP = '+++ b/scripts/testgroups.py\n@@ -9 +9 @@\n-    "x_test": 4,\n+    "x_test": 5,\n'
PIN_BUMP = "+++ b/scripts/testgroups.py\n@@ -216 +216 @@\n-CORE_CASES = 171\n+CORE_CASES = 172\n"
PROSE = "+++ b/scripts/x_test.py\n@@ -1 +1 @@\n+# a comment naming def thing_case(\n"


def unbumped_case_refused_case() -> list[str]:
    if pinguard.verdict(NEW_CASE) is None:
        raise SystemExit("FAIL a counted case without a pin bump must be refused")
    for diff in (NEW_CASE + PIN_BUMP, NEW_CASE + GROUP_BUMP, PROSE):
        if pinguard.verdict(diff) is not None:
            raise SystemExit(f"FAIL a bumped pin or a comment must pass: {diff!r}")
    print("  ok    a staged new case without its shard pin bump is refused at commit")
    return [
        "a staged new case without its shard pin bump is refused at commit",
        "a new case landed unpinned and the land refused late with CASE COUNT MOVED",
    ]


def run(module: ModuleType | None) -> None:
    cases = [] if module is None else module.CASES
    cases.append(tuple(unbumped_case_refused_case()))


if __name__ == "__main__":
    run(None)
