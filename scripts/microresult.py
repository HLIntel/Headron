"""The answer every microprogram step gives: MicroResult, its declared statuses, and the one that may be acted on.

A leaf: it imports nothing of Headron's, so a module that only builds or reads a result (a calculation, the
graph, local CI) does not import the program registry, and the registry's engines do not import it back.
microprogram re-exports all three names, so `from microprogram import MicroResult` keeps working.

proves: a result with an undeclared status, a confidence outside [0, 1], or a non-ok status naming no next step is refused at construction
does_not_prove: that a result's answer is right; that is the producing program's own instrument
closed_by: microprogram_test.py, which plants each refusal
"""

from __future__ import annotations

import copy
import math
from dataclasses import dataclass, field
from typing import Any

# THE STATUSES, AND WHAT A CALLER MAY DO WITH EACH. Only "ok" may be acted on; the other three
# fail closed. "unknown" (could not decide) is kept apart from "refused" (decided no): reading
# one as the other is the trap enforce.py already records for pytest's exit 5.
STATUSES: dict[str, str] = {
    "ok": "answered; the output may be acted on",
    "unknown": "ran but could not decide; act as if refused and ask a stronger step",
    "refused": "decided no: the input or the checked state breaks the contract; evidence says why",
    "error": "the program raised; evidence names the exception, output is None",
}
ACTIONABLE = "ok"


@dataclass(frozen=True)
class MicroResult:
    """One program's answer. Construction refuses an undeclared status, a confidence outside [0, 1], or a
    result that may not be acted on but names no next step."""

    program: str
    version: str
    status: str
    output: Any = None
    # None means the program measures no probability; a wrapper never invents one.
    confidence: float | None = None
    evidence_refs: tuple[str, ...] = field(default_factory=tuple)
    # What to try next. REQUIRED when status is not ok: a refusal that does not say what to do is a dead end.
    next: str | None = None
    # Wall-clock latency in milliseconds. Stamped by run(), never by the program: a value set here is replaced.
    elapsed_ms: float | None = None
    # Computation receipt binding inputs, version, outputs, and verification results.
    receipt: dict[str, Any] | None = None

    def __post_init__(self) -> None:
        if self.status not in STATUSES:
            raise ValueError(f"undeclared status {self.status!r}; declared: {sorted(STATUSES)}")
        if self.confidence is not None and (
            isinstance(self.confidence, bool) or not math.isfinite(self.confidence) or not 0.0 <= self.confidence <= 1.0
        ):
            raise ValueError(f"confidence {self.confidence!r} is outside [0, 1]")
        if self.status != ACTIONABLE and not (self.next or "").strip():
            raise ValueError(f"status {self.status!r} names no next step; every non-ok result says what to try next")
        # frozen does not deep-freeze: a list passed as evidence or mutable dicts would stay mutable.
        object.__setattr__(self, "evidence_refs", tuple(str(ref) for ref in self.evidence_refs))
        if self.output is not None:
            object.__setattr__(self, "output", copy.deepcopy(self.output))
        if self.receipt is not None:
            object.__setattr__(self, "receipt", copy.deepcopy(self.receipt))

    @property
    def actionable(self) -> bool:
        return self.status == ACTIONABLE

    def to_dict(self) -> dict[str, Any]:
        result = {
            "program": self.program,
            "version": self.version,
            "status": self.status,
            "output": copy.deepcopy(self.output),
            "confidence": self.confidence,
            "evidence_refs": list(self.evidence_refs),
            "next": self.next,
            "elapsed_ms": self.elapsed_ms,
        }
        if self.receipt is not None:
            result["receipt"] = copy.deepcopy(self.receipt)
        return result
