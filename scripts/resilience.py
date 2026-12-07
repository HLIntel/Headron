#!/usr/bin/env python3
"""Retry what can succeed, refuse what cannot, and never hammer what is down.

WHY (2.27.0). This repository's documents already said it — docs/PATTERNS.md#everything-bounded,
docs/systems/OPERATIONS-UPTIME.md, docs/ENGINEERING-CONCEPTS.md XIV — and its own network code did
none of it. abtest.py abandoned a whole model on ONE timeout, which is how the `deep` arm went
unmeasured. A doctrine the harness does not practise is a declared control with no enforcer.

THE CLASSIFICATION IS THE WHOLE DESIGN, and it has three answers, not two:

  transient   the next attempt can succeed — 408, 425, 429, 5xx except 501, timeouts, resets
  terminal    no retry can change it — 4xx, 501, a malformed answer
  exhausted   402: the WINDOW's budget is gone. Retrying is not slow, it is wasted, and the
              breaker LATCHES rather than cooling down. A 402 is not a 429.
  blocked     a timeout from an INTERACTIVE surface — a page, a window, a dialog (3.47.0). A modal
              waiting for a person answers nothing, so the call hangs; retrying queues a second hang
              behind the first. The caller inspects the surface's state instead of calling again.

Branches on the declared status code, never on an error message — a message is a rendering.

WHAT IT DOES NOT PROVE. That siblings back off. The breaker is per process, and a vendor sees
the SUM of every process on one credential; publishing a throttle where siblings read it is the
caller's job. It also does not make a non-idempotent call safe to retry — only retry calls whose
repetition is harmless, which is why this takes a function and never wraps a mutation silently.
"""

from __future__ import annotations

import email.utils
import math
import random
import socket
import time
from collections.abc import Callable
from typing import TypeVar

T = TypeVar("T")

TRANSIENT_STATUS = frozenset({408, 425, 429, 500, 502, 503, 504})
EXHAUSTED_STATUS = frozenset({402})
TRANSIENT_ERRORS = (TimeoutError, socket.timeout, ConnectionError)


class BreakerOpen(RuntimeError):
    """Refused without touching the network: the dependency failed repeatedly, or its budget is gone."""


def classify(status: int | None = None, error: BaseException | None = None, *, interactive: bool = False) -> str:
    """transient | terminal | exhausted | blocked — from a status code, or from an exception carrying one."""
    if interactive and status is None and isinstance(error, TimeoutError | socket.timeout):
        return "blocked"
    if status is None and error is not None:
        status = getattr(error, "code", None) or getattr(error, "status", None)
        reason = getattr(error, "reason", None)
        if status is None and isinstance(reason, BaseException):
            error = reason  # urllib wraps a socket timeout inside URLError.reason
    if isinstance(status, int):
        if status in EXHAUSTED_STATUS:
            return "exhausted"
        if status in TRANSIENT_STATUS or (500 <= status < 600 and status != 501):
            return "transient"
        return "terminal"
    return "transient" if isinstance(error, TRANSIENT_ERRORS) else "terminal"


def missing(payload: object, paths: tuple[str, ...]) -> list[str]:
    """Every declared path a payload does NOT carry a non-empty value at. Empty list = it answered.

    WHY (3.30.0). A 2xx, and a CLI exit 0, are RENDERINGS of success; the payload is the identity
    (code-quality §3). Measured next door three times: a provider answered HTTP 200 with
    `choices: null` and zero tokens to a key whose balance was gone, while the same account's
    OpenAI-compatible path answered 402 for the same condition; a generation endpoint answered 200
    with an empty data array; a 200 from a single-page app path was the app's HTML.

    THIS FUNCTION EXISTS BECAUSE THE RULE WAS WRITTEN TWICE HERE and the second copy was missing a
    clause. `providers.complete` refused a 200 with no `choices`; `providers._cli_once` checked only
    an error flag and then returned `str(out.get("result") or "")`, so an exit-0 run that produced
    NOTHING became an empty answer with a token count beside it — scored as a WRONG answer, when
    this repository's own rule is that a non-answer is never scored as wrong. Two constants that
    agree only because someone typed the same digit disagree the first time one is edited, and so
    do two copies of a predicate (surface-and-structure §3).

    A path segment that is all digits indexes a list. Absent, None, and an empty string, list or
    dict are all "did not carry"; `0` and `False` are VALUES and are carried, because a numeric
    answer of zero is an answer.
    """
    absent: list[str] = []
    for path in paths:
        node = at(payload, path)
        if node is None or (isinstance(node, (str, list, tuple, dict)) and len(node) == 0):
            absent.append(path)
    return absent


def at(payload: object, path: str) -> object:
    """The value a dotted path names in a payload, or None. ONE WALKER: `missing` and the interaction
    bridge's summaries read a path the same way, so a path a doctor probe accepts is one a summary can read."""
    node: object = payload
    for segment in path.split("."):
        if isinstance(node, dict):
            node = node.get(segment)
        elif isinstance(node, (list, tuple)) and segment.isdigit() and int(segment) < len(node):
            node = node[int(segment)]
        else:
            return None
        if node is None:
            return None
    return node


def answer_or_refuse(who: str, payload: object, paths: tuple[str, ...]) -> None:
    """Raise a refusal naming WHAT was missing and what the payload said instead, or return quietly.

    The message carries the payload's own error text when it has one: a refusal with no reason in it
    is how a 200 carrying an error body surfaced here as a bare KeyError.
    """
    absent = missing(payload, paths)
    if not absent:
        return
    said = ""
    if isinstance(payload, dict):
        said = str(payload.get("error") or payload.get("result") or payload)[:160]
    raise ValueError(f"{who} returned a non-answer: carried nothing at {', '.join(absent)} — {said}")


def retry_after(headers: object, cap: float) -> float | None:
    """Seconds the server ASKED for, bounded by `cap`, or None when it asked for nothing usable.

    A server that names its own recovery time knows more than any backoff curve, so it wins.
    Both forms are read — delta-seconds and an HTTP date — and a date in the past means now.
    """
    if not math.isfinite(cap) or cap < 0:
        raise ValueError(f"cap must be finite and nonnegative, got {cap!r}")
    read = getattr(headers, "get", None)
    raw = read("Retry-After") if callable(read) else None
    if not raw:
        return None
    text = str(raw).strip()
    if text.isascii() and text.isdigit():
        return min(cap, float(text))
    try:
        when = email.utils.parsedate_to_datetime(text)
    except (TypeError, ValueError):
        return None
    return min(cap, max(0.0, when.timestamp() - time.time()))


def backoff(previous: float, base: float, cap: float, rng: random.Random) -> float:
    """Decorrelated jitter: uniform(base, previous * 3), capped. Retries spread instead of
    arriving as a synchronised wave, which is what knocks a recovering service down again."""
    return min(cap, rng.uniform(base, max(base, previous * 3)))


class Breaker:
    """closed -> open after `threshold` consecutive failures -> half-open after `cooldown`.

    An `exhausted` failure LATCHES it open for the life of the process: the budget returns with
    the window, not after a cooldown, and a half-open probe would spend nothing but credibility.
    """

    def __init__(self, threshold: int, cooldown: float, clock: Callable[[], float] = time.monotonic):
        self.threshold, self.cooldown, self.clock = threshold, cooldown, clock
        self.failures, self.opened_at, self.latched = 0, None, False

    @property
    def state(self) -> str:
        if self.latched:
            return "latched"
        if self.opened_at is None:
            return "closed"
        return "half-open" if self.clock() - self.opened_at >= self.cooldown else "open"

    def allow(self) -> bool:
        return self.state in ("closed", "half-open")

    def record(self, kind: str) -> None:
        """`ok`, or the classification of the failure."""
        if kind == "ok":
            self.failures, self.opened_at = 0, None
            return
        if kind == "exhausted":
            self.latched = True
            return
        self.failures += 1
        if self.failures >= self.threshold or self.state == "half-open":
            self.opened_at = self.clock()


def space(interval: float = 0.008, jitter_ratio: float = 0.25, rng: random.Random | None = None) -> None:
    """A divergent micro-spacing: sleep with decorrelated phase to stagger concurrent operations.

    Prevents stampedes / contention spikes when launching multiple worker tasks simultaneously.
    """
    r = rng or random.Random()  # noqa: S311 — jitter, not cryptography
    delta = interval * (1.0 + r.uniform(-jitter_ratio, jitter_ratio))
    time.sleep(max(0.001, delta))


def divergent_interval(attempt: int, elapsed: float, base: float = 0.1, cap: float = 2.0) -> float:
    """Divergent spacing: quick early checks, expanding to capped interval with decorrelated jitter."""
    spread = min(cap, base * (1.5 ** min(attempt, 6)))
    jitter = (attempt % 5) * 0.02
    return spread + jitter


def wait_until(
    predicate: Callable[[], bool],
    *,
    timeout: float,
    interval: float | Callable[[int, float], float],
    sleep: Callable[[float], None] = time.sleep,
    clock: Callable[[], float] = time.monotonic,
) -> bool:
    """Wait on a CONDITION, never a fixed duration: True the moment it holds, False at the timeout.

    A fixed sleep is too long on a fast day and too short on a slow one, and it hides which. The
    last sleep is clipped to the time remaining, so the timeout is a ceiling and not a suggestion.
    An interval callable takes (attempt, elapsed) and returns divergent spacing for the next check.
    """
    started = clock()
    attempt = 0
    while True:
        if predicate():
            return True
        elapsed = clock() - started
        left = timeout - elapsed
        if left <= 0:
            return False
        step = interval(attempt, elapsed) if callable(interval) else interval
        attempt += 1
        sleep(min(step, left))


class Pacer:
    """At most `rpm` starts per minute, spaced evenly. The declared pace is the defence; a retry is not.

    Waiting lives HERE because resilience owns every sleep in this tree (forbidden_calls/bare_sleep).
    """

    def __init__(
        self, rpm: float, clock: Callable[[], float] = time.monotonic, sleep: Callable[[float], None] = time.sleep
    ):
        self.gap, self.clock, self.sleep, self.last = 60.0 / max(rpm, 0.001), clock, sleep, None

    def wait(self) -> None:
        now = self.clock()
        if self.last is not None and now - self.last < self.gap:
            self.sleep(self.gap - (now - self.last))
            now = self.clock()
        self.last = now


def call(
    fn: Callable[[], T],
    *,
    attempts: int,
    base: float,
    cap: float,
    deadline: float,
    breaker: Breaker | None = None,
    sleep: Callable[[float], None] = time.sleep,
    rng: random.Random | None = None,
    clock: Callable[[], float] = time.monotonic,
    interactive: bool = False,
) -> T:
    """Run `fn`, retrying ONLY transient failures, within `attempts` AND a wall `deadline`.

    Two bounds, because either alone is unbounded in the other unit: many fast attempts, or a few
    that each sleep for a server's generous Retry-After. A terminal or exhausted failure is
    raised on first sight — retrying it spends the budget the NEXT caller needed.
    """
    rng = rng or random.Random()  # noqa: S311 — jitter, not cryptography
    started, delay, last = clock(), base, None
    for attempt in range(1, attempts + 1):
        if breaker is not None and not breaker.allow():
            raise BreakerOpen(f"breaker {breaker.state}: refused without calling") from last
        try:
            result = fn()
        except Exception as exc:  # classified below; nothing is swallowed
            kind = classify(error=exc, interactive=interactive)
            if breaker is not None:
                breaker.record(kind)
            if kind != "transient" or attempt == attempts:
                raise
            asked = retry_after(getattr(exc, "headers", None), cap)
            delay = asked if asked is not None else backoff(delay, base, cap, rng)
            if clock() - started + delay > deadline:
                raise
            last = exc
            sleep(delay)
            continue
        if breaker is not None:
            breaker.record("ok")
        return result
    raise RuntimeError("unreachable: the loop returns or raises on its last attempt")
