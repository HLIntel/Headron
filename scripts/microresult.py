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
from decimal import Decimal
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


class _FrozenContainer:
    """Shared read-only guard and pickle reconstruction for evidence-bearing containers."""

    _thaw_type: type[Any]

    def _readonly(self, *_args: object, **_kwargs: object) -> Any:
        raise TypeError("evidence structure is immutable")

    def __reduce__(self) -> tuple[Any, tuple[Any]]:
        return (self.__class__, (self._thaw_type(self),))


class _FrozenDict(_FrozenContainer, dict):
    """JSON-serializable read-only dict wrapper for evidence-bearing receipt structures."""

    _thaw_type = dict
    __setitem__ = __delitem__ = pop = popitem = clear = update = setdefault = _FrozenContainer._readonly  # type: ignore[assignment]


class _FrozenList(_FrozenContainer, list):
    """JSON-serializable read-only list wrapper preserving list equality semantics."""

    _thaw_type = list
    __setitem__ = __delitem__ = append = extend = insert = pop = remove = clear = sort = reverse = (
        _FrozenContainer._readonly
    )  # type: ignore[assignment]


_ATOMIC = (str, int, float, bool, bytes, Decimal, type(None), tuple, frozenset, _FrozenDict, _FrozenList)


def _freeze_evidence(value: Any) -> Any:
    """Recursively freeze evidence dicts/lists without deepcopy overhead on immutable scalars."""
    if isinstance(value, _ATOMIC):
        return value
    if isinstance(value, dict):
        frozen = _FrozenDict()
        setitem = dict.__setitem__
        for k, v in value.items():
            setitem(frozen, k, _freeze_evidence(v))
        return frozen
    if isinstance(value, list):
        return _FrozenList(_freeze_evidence(v) for v in value)
    if isinstance(value, set):
        return frozenset(_freeze_evidence(v) for v in value)
    try:
        return copy.deepcopy(value)
    except TypeError:
        return value


def _clone_output(value: Any) -> Any:
    """Selectively copy mutable output containers while skipping immutable primitives and non-copyables."""
    if isinstance(value, (str, int, float, bool, bytes, Decimal, type(None), frozenset, _FrozenDict, _FrozenList)):
        return value
    if isinstance(value, dict):
        return {k: _clone_output(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_clone_output(v) for v in value]
    if isinstance(value, tuple):
        return tuple(_clone_output(v) for v in value)
    if isinstance(value, set):
        return {_clone_output(v) for v in value}
    try:
        return copy.deepcopy(value)
    except TypeError:
        return value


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
        object.__setattr__(self, "evidence_refs", tuple(str(ref) for ref in self.evidence_refs))
        if self.output is not None:
            object.__setattr__(self, "output", _clone_output(self.output))
        if self.receipt is not None:
            object.__setattr__(self, "receipt", _freeze_evidence(self.receipt))

    @property
    def actionable(self) -> bool:
        return self.status == ACTIONABLE

    def to_dict(self) -> dict[str, Any]:
        result = {
            "program": self.program,
            "version": self.version,
            "status": self.status,
            "output": _clone_output(self.output),
            "confidence": self.confidence,
            "evidence_refs": list(self.evidence_refs),
            "next": self.next,
            "elapsed_ms": self.elapsed_ms,
        }
        if self.receipt is not None:
            result["receipt"] = self.receipt
        return result
