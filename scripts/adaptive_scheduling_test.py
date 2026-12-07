"""Tests for cost-adaptive gate scheduling (scripts/adaptive.py).

proves: gates with fast execution and higher historical failure rates are scheduled first (fail-fast);
  read-only gates are grouped into parallel execution batches; mutating gates execute sequentially;
  total estimated duration and token consumption are calculated deterministically
does_not_prove: network latency variations during live runs
closed_by: adaptive_scheduling_test.py
"""

from __future__ import annotations

import adaptive


def test_schedule_execution_fail_fast() -> None:
    gates = [
        {"id": "slow_suite", "mutates": False},
        {"id": "fast_linter", "mutates": False},
        {"id": "syntax_check", "mutates": False},
    ]
    costs = {
        "slow_suite": {"latency_s": 30.0, "failure_rate": 0.05, "tokens": 500},
        "fast_linter": {"latency_s": 0.5, "failure_rate": 0.30, "tokens": 50},
        "syntax_check": {"latency_s": 0.1, "failure_rate": 0.10, "tokens": 10},
    }
    sched = adaptive.schedule_execution(gates, costs, max_parallel=2)

    # fast_linter has highest score (-0.30/0.5 = -0.6), then syntax_check (-0.1/0.1 = -1.0)
    # The fail-fast order puts highest failure-per-second first
    assert sched.fail_fast_order[0] in ("syntax_check", "fast_linter")
    assert sched.fail_fast_order[-1] == "slow_suite"
    assert sched.estimated_tokens == 560
    assert sched.estimated_latency_s > 0


def test_schedule_mutating_gates_isolation() -> None:
    gates = [
        {"id": "lint", "mutates": False},
        {"id": "format_write", "mutates": True},
        {"id": "typecheck", "mutates": False},
    ]
    sched = adaptive.schedule_execution(gates, {}, max_parallel=2)
    # format_write must be in its own single-element batch
    assert ("format_write",) in sched.batches
    assert sched.status == "scheduled"
    d = sched.to_dict()
    assert "batches" in d
    assert "estimated_latency_s" in d


def test_schedule_zero_cost_and_depends_on() -> None:
    gates = [
        {"id": "dependent", "mutates": False, "depends_on": ["zero_fail"]},
        {"id": "zero_fail", "mutates": False},
        {"id": "occasional_fail", "mutates": False},
    ]
    costs = {
        "zero_fail": {"latency_s": 0.0, "failure_rate": 0.0, "tokens": 0},
        "occasional_fail": {"latency_s": 1.0, "failure_rate": 0.05, "tokens": 25},
        "dependent": {"latency_s": 2.0, "failure_rate": 0.2, "tokens": 10},
    }
    sched = adaptive.schedule_execution(gates, costs, max_parallel=3)
    # occasional_fail (score -0.05) precedes zero_fail (score 0.0, NOT fallback -0.1)
    assert sched.fail_fast_order.index("occasional_fail") < sched.fail_fast_order.index("zero_fail")
    assert sched.fail_fast_order.index("zero_fail") < sched.fail_fast_order.index("dependent")
    assert sched.batches == (("occasional_fail", "zero_fail"), ("dependent",))
    assert sched.estimated_latency_s == 3.0
    assert sched.estimated_tokens == 35


def test_schedule_refuses_cycles_and_unresolved_deps() -> None:
    try:
        adaptive.schedule_execution([{"id": "a", "depends_on": ["missing"]}])
        raise AssertionError("unresolved dependency must fail")
    except ValueError as exc:
        assert "unresolved" in str(exc)

    try:
        adaptive.schedule_execution([{"id": "a", "depends_on": ["b"]}, {"id": "b", "depends_on": ["a"]}])
        raise AssertionError("cyclic dependency must fail")
    except ValueError as exc:
        assert "cyclic" in str(exc)


def test_schedule_resource_pressure_costs() -> None:
    gates = [{"id": "light"}, {"id": "heavy_mem"}, {"id": "heavy_io"}]
    costs = {
        "light": {"latency_s": 1.0, "failure_rate": 0.2, "memory_mb": 64.0, "cpu_pressure": 0.2, "io_cost": 1.0},
        "heavy_mem": {"latency_s": 1.0, "failure_rate": 0.2, "memory_mb": 2048.0, "cpu_pressure": 1.0, "io_cost": 5.0},
        "heavy_io": {"latency_s": 1.0, "failure_rate": 0.2, "memory_mb": 128.0, "cpu_pressure": 0.5, "io_cost": 200.0},
    }
    sched = adaptive.schedule_execution(gates, costs, max_parallel=3, max_memory_mb=1024.0)
    assert sched.fail_fast_order[0] == "light"
    assert sched.batches == (("light", "heavy_io"), ("heavy_mem",))
    assert sched.estimated_memory_mb == 2048.0
    assert sched.estimated_io_cost == 206.0


if __name__ == "__main__":
    test_schedule_execution_fail_fast()
    test_schedule_mutating_gates_isolation()
    test_schedule_zero_cost_and_depends_on()
    test_schedule_refuses_cycles_and_unresolved_deps()
    test_schedule_resource_pressure_costs()
    print("adaptive_scheduling_test: PASS")
