"""Aggregate the local field ledger into public verification and enforcement counts."""

from __future__ import annotations

import heapq
import math
import re
from collections import Counter
from pathlib import Path

import agentaudit
from atlascore import atlas

FIELD_GATE_TOP = 12  # the summary names the most-frequent failing / not-run gates, never the whole log
FIELD_GATE_CHRONIC = 3  # a gate not run in at least this many runs is a chronic coverage gap, not a host skip


# WHY A LANDING NEEDS A HAND, declared (field ledger 2026-11: 47 of 182 landings exited 65, cause unrecorded,
# so no fix could be ranked). Every 65 in branchstate._land_once names one; one that names none is "unattributed".
LAND_REFUSALS = ("uninspectable", "diverged", "rebase", "merge", "push", "gate", "replay", "post_ci")
LAND_UNATTRIBUTED = "unattributed"  # a 65 whose cause no `refuse` named: the role known, its value not


def land_reasons() -> set[object]:
    return {*LAND_REFUSALS, LAND_UNATTRIBUTED}


def _exit_code(body: dict) -> int | None:
    value = body.get("exit")
    return value if type(value) is int and value in (0, 1, 2) else None


def _gate_runs(runs: list[dict], key: str, names: set[str]) -> Counter[str]:
    counts: Counter[str] = Counter()
    for run in runs:
        ids = run.get(key)
        if isinstance(ids, list):
            gates = {value.partition(":")[0] for value in ids if isinstance(value, str)}
            counts.update(sorted({gate if gate in names else "other" for gate in gates}))
    return counts


def _measurement(runs: list[dict], key: str) -> dict:
    """A missing observation is unknown. Report the contributing runs beside each total."""
    values = []
    for run in runs:
        value = run.get(key)
        numeric = type(value) is int or (
            key != "duplicate_checks_avoided" and type(value) is float and math.isfinite(value)
        )
        if numeric and isinstance(value, int | float) and 0 <= value < 2**53:
            values.append(value)
    return {"runs": len(values), "total": round(sum(values), 2) if values else None}


def _timed(run: dict) -> bool:
    ts = run.get("ts")
    return isinstance(ts, int | float) and not isinstance(ts, bool) and 0 < ts < 1e12


def _recent(runs: list[dict]) -> dict:
    """Last explicit suite observations across streams. Silence is never a PASS."""
    states = ("PASS", "FAIL", "NOT RUN", "SKIP", "REUSED")
    observed = [b for b in runs if _timed(b) and b.get("planted_suite") in states]
    window = heapq.nlargest(30, observed, key=lambda b: b["ts"])
    counts = Counter(b["planted_suite"] for b in window)
    executed = counts["PASS"] + counts["FAIL"]
    return {
        "observations": len(observed),
        "window": len(window),
        "last_ts": window[0]["ts"] if window else None,
        "counts": {state: counts[state] for state in states},
        "executed": executed,
        "failure_rate": counts["FAIL"] / executed if executed else None,
    }


def _task_costs(runs: list[dict]) -> dict:
    """Full verifications per opaque task through its latest attempt. Include retry costs."""
    groups: dict[str, list[dict]] = {}
    for run in runs:
        task = run.get("task")
        if run.get("full") is True and isinstance(task, str) and re.fullmatch("[0-9a-f]{64}", task):
            groups.setdefault(task, []).append(run)
    clean = []
    for attempts in groups.values():
        if not all(_timed(b) for b in attempts):
            continue
        last = max(b["ts"] for b in attempts)
        if all(
            _exit_code(b) == 0
            and b.get("failed") == []
            and b.get("not_run") == []
            and b.get("planted_suite") in (None, "PASS", "REUSED")
            for b in attempts
            if b["ts"] == last
        ):
            clean.append(attempts)
    result: dict = {"tasks": len(groups), "verified": len(clean), "attempts": sum(map(len, clean))}
    for key in ("wall_seconds", "cpu_seconds", "ran_seconds", "spared_seconds"):
        totals = [_measurement(group, key) for group in clean]
        values = [v["total"] for v, group in zip(totals, clean, strict=True) if v["runs"] == len(group)]
        result[key] = {"tasks": len(values), "mean": round(sum(values) / len(values), 2) if values else None}
    return result


def _not_run_reasons(verifies: list[dict]) -> dict[str, int]:
    allowed = {"missing_tool", "timeout", "slot_wait_timeout", "busy", "read_only", "undecided", "spawn_error", "other"}
    totals: Counter[str] = Counter()
    for body in verifies:
        raw = body.get("not_run_reasons")
        if isinstance(raw, dict):
            for key, count in raw.items():
                if type(count) is int and count > 0:
                    totals[key if key in allowed else "other"] += count
    return dict(totals.most_common())


# What `verifyrun_test.py`, run alone, wrote into real ledgers in December 2026: its planted runs, by the
# first 16 characters of their input digest.
# The rows stay in the chain and the chain is still checked whole; only the counts leave them out.
FIXTURE_DIGESTS = frozenset(
    {
        "006965397fe27464",
        "23531b1c5341ad94",
        "6fe54327634057b3",
        "916aad0531eec491",
        "96168fc45f79c7f4",
        "9623ec0dc98e059b",
        "ded06203efb8088a",
    }
)


def _without_fixtures(chunk: list[dict]) -> list[dict]:
    """The events a person or agent caused: every row but a planted verify named in FIXTURE_DIGESTS."""
    return [
        e
        for e in chunk
        if e.get("event") != "field_verify" or str(e["body"].get("input_digest"))[:16] not in FIXTURE_DIGESTS
    ]


def record_rows(figures: dict, by_tool: int) -> list[str]:
    """The landing page's table: each figure with its meaning and its source.

    Every outcome is its own number. A bare total was read as that many passes, and a bare gate count as that
    many tools, when some gates name a review only a person can do."""
    states = figures.get("field_verify_check_verdicts") or {}
    rows = ["| On record | Count | What it means |", "| :--- | ---: | :--- |"]
    if states:
        rows.append(
            f"| [Checks](docs/RESULTS.md#field-history) | **{sum(states.values()):,}** | {states['PASS']:,} passed, "
            f"{states['REUSED']:,} reused an earlier pass on the same inputs, {states['FAIL']:,} failed, "
            f"{states['NOT RUN']:,} never ran. From our own use, failures included |"
        )
    if figures.get("enf_planted"):
        rows.append(
            f"| [Planted breaks refused](docs/RESULTS.md) | **{figures['enf_refused']}/{figures['enf_planted']}** | "
            f"broken code added on purpose, in the {figures['enf_langs']} toolchains tested |"
        )
    return [
        *rows,
        f"| [Kinds of check](atlas.yaml) | **{figures['gates']}** | {by_tool} answered by a tool or test, "
        f"{figures['gates'] - by_tool} by a person or an outside service. A change owes only the ones that apply |",
        f"| [Languages and formats](languages/ATLAS.md) | **{figures['languages']}** | each with its own checks and tools |",
    ]


def field_summary(streams: list[Path]) -> dict:
    """The field ledger as aggregates only: counts and rates, never a path, a command or a session id.

    THE JOINS ARE PER SESSION. A refusal whose shape already fired in the same session is a RE-FIRE (the
    reason did not land); a session whose verify failed and later passed RECOVERED. An event with no session
    id is counted but joins nothing, and the uncounted share is printed, never folded in.
    """
    events, broken, intact, intact_events, compromised_events, planted = [], [], [], [], [], []
    for path in streams:
        chunk, fingerprint = agentaudit.read_stream(path)
        problems = agentaudit.verify_events(chunk)
        sealed, chunk = chunk, _without_fixtures(chunk)
        kept = {id(e) for e in chunk}
        planted += [e["body"] for e in sealed if id(e) not in kept]
        if problems:
            broken.append({"stream": path.name, "first_problem": problems[0], "sha256": fingerprint})
            compromised_events.extend(chunk)
        else:
            intact.extend(e["body"] for e in chunk if e.get("event") == "field_verify")
            intact_events.extend(chunk)
        events.extend(chunk)
    by = {
        k: [e["body"] for e in events if e.get("event") == k]
        for k in (
            "field_refused",
            "field_gate_refused",
            "field_verify",
            "field_lesson",
            "field_landed",
            "session_ended",
        )
    }
    declared = atlas()
    controls = set(declared["agent_policy"]["controls"]) | {"unattributed"}

    def control_of(body: dict) -> str:
        name = str(body.get("control") or "unattributed")
        return name if name in controls else "other"

    seen, refires, refires_by_control = set(), 0, {}
    for body in by["field_refused"]:
        key = (body.get("session"), body.get("shape"))
        refired = bool(body.get("session")) and key in seen
        refires += refired
        if refired:
            control = control_of(body)
            refires_by_control[control] = refires_by_control.get(control, 0) + 1
        seen.add(key)
    runs: dict[str, list[int | None]] = {}
    for body in by["field_verify"]:
        if body.get("session"):
            runs.setdefault(body["session"], []).append(_exit_code(body))
    # `verify.py` uses 1 for a decided failure and 2 for an incomplete run.  Both are
    # non-successful outcomes; treating only 1 as a failure made incomplete evidence look current.
    failed = [codes for codes in runs.values() if any(code != 0 for code in codes)]
    recovered = sum(0 in codes[next(i for i, code in enumerate(codes) if code != 0) :] for codes in failed)
    verify_codes = Counter(
        str(code) if (code := _exit_code(body)) is not None else "other" for body in by["field_verify"]
    )
    reasons = land_reasons()

    def land_reason(body: dict) -> str:
        reason = body.get("reason")
        if reason is None:
            return "unrecorded"
        return reason if isinstance(reason, str) and reason in reasons else "other"

    def attempts(body: dict) -> int:
        """A corrupt ledger value must remain visible, not crash the aggregate report."""
        try:
            return max(1, int(body.get("attempts") or 1))
        except (TypeError, ValueError):
            return 1

    def checks(body: dict, verdict: str) -> int:
        """One run's count for one verdict; a corrupt count is left out, not allowed to crash the report."""
        tally = body.get("tally")
        count = tally.get(verdict) if isinstance(tally, dict) else None
        return count if type(count) is int and count >= 0 else 0

    def ran_nothing(body: dict) -> bool:
        """A run whose every tallied check was NOT RUN. An absent or corrupt tally is unknown, never empty."""
        tally = body.get("tally")
        if not isinstance(tally, dict) or not all(type(n) is int and n >= 0 for n in tally.values()):
            return False
        return 0 < tally.get("NOT RUN", 0) == sum(tally.values())

    verifies = by["field_verify"]
    names = set(declared["gate_tools"]) | {g["id"] for g in declared["verification_policy"]["done_set"]}
    names.update(
        ("changed_files", "unpushed_bound", "upstream_bound", "hooks_active", "policy_pinned", "input_stability")
    )
    # Earlier records included unrun rows in failed. Only split lists identify failed gate names.
    split = [b for b in verifies if isinstance(b.get("not_run"), list) and isinstance(b.get("failed"), list)]
    failed_gates = _gate_runs(split, "failed", names)
    not_run_gates = _gate_runs(verifies, "not_run", names)
    return {
        "events": len(events),
        "excluded_fixture_runs": len(planted),
        "excluded_fixture_passes": sum(b.get("exit") == 0 for b in planted),
        "broken_chains": len(broken),
        "broken_chain_details": broken,
        "refusals": len(by["field_refused"]),
        "gate_refusals": len(by["field_gate_refused"]),
        "refusal_shapes": len({b.get("shape") for b in by["field_refused"]}),
        "refires": refires,
        "refusals_by_control": dict(Counter(map(control_of, by["field_refused"]))),
        "refires_by_control": refires_by_control,
        "refusals_without_session": sum(not b.get("session") for b in by["field_refused"]),
        "verify_runs": len(by["field_verify"]),
        "verify_pass": sum(_exit_code(b) == 0 for b in by["field_verify"]),
        "verify_fail": sum(_exit_code(b) != 0 for b in by["field_verify"]),
        "verify_exit_codes": verify_codes,
        "verify_other_nonzero": sum(_exit_code(b) not in (0, 1) for b in by["field_verify"]),
        "verify_check_verdicts": {
            v: sum(checks(b, v) for b in verifies) for v in ("PASS", "REUSED", "FAIL", "NOT RUN")
        },
        # The gates a run named, by frequency: the failing shapes to write a rule for, and the ones that
        # never run (a coverage gap a clean exit hides). Capped so the summary stays an index, not a log.
        "verify_measurements": {
            k: _measurement(verifies, k)
            for k in ("wall_seconds", "spared_seconds", "ran_seconds", "duplicate_checks_avoided")
        },
        "verify_intact_stream_runs": len(intact),
        "intact_events": len(intact_events),
        "compromised_events": len(compromised_events),
        "compromised_verify_runs": sum(1 for e in compromised_events if e.get("event") == "field_verify"),
        "intact_verify_check_verdicts": {
            v: sum(checks(b, v) for b in intact) for v in ("PASS", "REUSED", "FAIL", "NOT RUN")
        },
        "verify_not_run_by_reason": _not_run_reasons(verifies),
        "verify_cpu_seconds": _measurement(intact, "cpu_seconds"),
        "verify_recent_planted_suite": _recent(intact),
        "verify_task_costs": _task_costs(intact),
        "verify_runs_with_split_gate_lists": len(split),
        "verify_failed_gates": dict(failed_gates.most_common(FIELD_GATE_TOP)),
        "verify_not_run_gates": dict(not_run_gates.most_common(FIELD_GATE_TOP)),
        "verify_chronic_not_run": [g for g, n in not_run_gates.most_common() if n >= FIELD_GATE_CHRONIC],
        # The two sides of "NOT RUN is not a pass": a run with no failure and a check that never ran, held
        # non-clean; and a clean exit carrying a failed or unrun check, which must stay zero.
        "verify_gaps_held": sum(
            _exit_code(b) != 0 and not checks(b, "FAIL") and checks(b, "NOT RUN") > 0 for b in verifies
        ),
        "verify_clean_with_gap": sum(
            _exit_code(b) == 0 and (checks(b, "FAIL") > 0 or checks(b, "NOT RUN") > 0) for b in verifies
        ),
        # Runs that verified nothing. They stay in verify_runs, so the share of it they make up is published too.
        "verify_ran_nothing": sum(map(ran_nothing, verifies)),
        "sessions_failed": len(failed),
        "sessions_recovered": recovered,
        "lessons_served": len(by["field_lesson"]),
        "lessons_shown": sum(len(b.get("failures") or []) for b in by["field_lesson"]),
        "lesson_shapes": len({f for b in by["field_lesson"] for f in b.get("failures") or []}),
        "lands": len(by["field_landed"]),
        "lands_armed": sum(bool(b.get("armed")) for b in by["field_landed"]),
        "lands_not_armed": sum(not bool(b.get("armed")) for b in by["field_landed"]),
        "landing_retries": sum(attempts(b) - 1 for b in by["field_landed"]),
        # the 65s by declared cause (branchstate.LAND_REFUSALS); "unrecorded" is an event from before the field
        "lands_refused_by_reason": dict(
            Counter(land_reason(b) for b in by["field_landed"] if b.get("result_code") == 65)
        ),
        "sessions_ended": len(by["session_ended"]),
        "events_without_session": sum(not e.get("body", {}).get("session") for e in events),
        "events_with_task": sum(bool(e.get("body", {}).get("task")) for e in events),
        "events_without_task": sum(not e.get("body", {}).get("task") for e in events),
        # a branch id is derived from the branch, so it groups more coarsely than an id the caller declared
        "events_by_task_source": dict(
            Counter(b.get("task_source") or "declared" for e in events if (b := e.get("body", {})).get("task"))
        ),
        "task_correlation_rate": (
            round(sum(bool(e.get("body", {}).get("task")) for e in intact_events) / len(intact_events), 4)
            if intact_events
            else None
        ),
    }
