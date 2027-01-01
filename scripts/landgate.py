"""One gate of a land, run in the clean checkout, and why it did not prove the change.

An exit code of zero is not proof by itself: a test run that skipped every test exits clean, so a consumer
repository's gate is also read for that. The atlas's own gates print planted summaries and are judged by exit only.
closed_by: verifyrun_test.skipped_only_case, handoff_test.py
"""

from __future__ import annotations

import os
import subprocess
from collections.abc import Callable
from pathlib import Path

from gaterunner import run
from verifyinputs import SummaryScan

# One gate's wall-clock budget: the 600s every git call uses killed a GREEN 795s suite mid-run (3.49.0).
# Kept above the measured run with headroom; a gate that overruns it is reported, never raised.
GATE_SECONDS = 1800


def run_gate(gate: list[str], cwd: Path, watch: Callable[[bytes], None] | None = None) -> tuple[int, str]:
    """Run one clean gate; return its code and the last 4096 bytes. `watch` is handed all of it as it is written.

    MEASURED at 3.50.0: a looping test printed one line for its hour-long deadline into a captured pipe,
    the landing held ~45 GB of it, and the kernel's memory killer took the landing (rc 137, nothing pushed).
    """
    env = {**os.environ, "HEADRON_ROOT": str(cwd)}
    done = run(gate, cwd=cwd, env=env, timeout=GATE_SECONDS, keep=4096, merge=True, watch=watch)
    return done.returncode, done.stdout


def gate_refusal(gate: list[str], cwd: Path, *, consumer: bool) -> str | None:
    """Run one clean gate; None when it proved the change, else why it did not."""
    said, scan = " ".join(gate), SummaryScan()
    try:
        code, out = run_gate(gate, cwd, scan.feed) if consumer else run_gate(gate, cwd)
    except FileNotFoundError:
        return f"`{gate[0]}` is not installed — install it or declare the gate absent for this route"
    except subprocess.TimeoutExpired:
        return f"NOT RUN `{said}`: still running after {GATE_SECONDS}s, so it has no verdict"
    if code == 75:  # atlas_test.BUSY: another suite holds the machine — NOT RUN, not a failure
        return f"NOT RUN `{said}`: {out.strip()[-300:]}"
    if code != 0:
        tail = out.strip().splitlines()[-3:]
        return f"`{said}` exited {code}: {' | '.join(tail)[:300]}"
    untested = scan.untested()  # says nothing of a gate it never watched
    return f"NOT RUN `{said}`: {untested}" if untested else None
