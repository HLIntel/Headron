#!/usr/bin/env python3
"""State-to-action pipeline — finite state machine: INGEST → CLASSIFY → VERIFY → EXIT.

Driven by verdict types from decide.py and reflex.py. Produces a structured pipeline
record: {state, verdicts, artifact, next}. A loop, or a move the table does not declare, halts.

proves: a change moves through the pipeline as a deterministic state machine
does_not_prove: that the gates pass — only that the transitions are valid
closed_by: pipeline_test.py, which plants a loop and an undeclared move and asserts each halts
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from decide import transition as decide_transition

TERMINAL = frozenset({"halt", "sandbox_review", "exit"})


@dataclass
class PipelineRecord:
    """Structured record of a pipeline run."""

    state: str
    verdicts: dict[str, str] = field(default_factory=dict)
    artifact: str = ""
    next_state: str = ""
    history: list[str] = field(default_factory=list)


def run_pipeline(change_class: str, files: list[str], diff_metadata: dict[str, Any] | None = None) -> PipelineRecord:
    """Run the full pipeline: INGEST → CLASSIFY → VERIFY → EXIT.

    Returns a PipelineRecord with the final state and verdicts.
    The transition table is walked until a terminal state; a loop or an undeclared move halts.

    proves: a change moves through the pipeline as a deterministic state machine
    does_not_prove: that the gates pass — only that the transitions are valid
    closed_by: pipeline_test.py, which plants a loop and an undeclared move and asserts each halts
    """
    from reflex import classify_change, classify_diff  # noqa: PLC0415

    if diff_metadata is None:
        diff_metadata = {"files": files}
    record = PipelineRecord(
        state="ingest", verdicts=classify_diff(diff_metadata), artifact=change_class, history=["ingest"]
    )
    verdict = str(classify_change(change_class, files, diff_metadata).value)
    while record.state not in TERMINAL:
        following = decide_transition(record.state, verdict)
        if following is None:
            refusal = "undeclared_transition"
        elif following in record.history:
            refusal = "cycle_detected"
        else:
            record.state = record.next_state = following
            record.history.append(following)
            continue
        record.state, record.next_state = "halt", refusal
        record.history.append(refusal)
    return record
