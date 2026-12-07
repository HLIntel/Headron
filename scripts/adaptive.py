"""Deterministic second-stage process selection for Mind."""

from __future__ import annotations

from dataclasses import dataclass
from graphlib import CycleError, TopologicalSorter
from pathlib import PurePosixPath, PureWindowsPath
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from mind import Classification
    from mind_diagnostics import Failure

from atlascore import atlas


@dataclass(frozen=True)
class AdaptiveDecision:
    """Second-stage process selection after initial classification and routing."""

    process: str | None
    context_mode: str | None
    reason: str
    requires_approval: bool = False
    status: str = "selected"

    def to_dict(self) -> dict:
        return {
            "process": self.process,
            "context_mode": self.context_mode,
            "reason": self.reason,
            "requires_approval": self.requires_approval,
            "status": self.status,
        }


@dataclass(frozen=True)
class RecoveryDecision:
    """Bounded adaptation after an execution or verification result."""

    action: str
    reason: str
    replan_count: int
    objective_preserved: bool
    requires_new_evidence: bool
    status: str = "selected"

    def to_dict(self) -> dict:
        return {
            "action": self.action,
            "reason": self.reason,
            "replan_count": self.replan_count,
            "objective_preserved": self.objective_preserved,
            "requires_new_evidence": self.requires_new_evidence,
            "status": self.status,
        }


@dataclass(frozen=True)
class DecompositionPlan:
    """Validated bounded subtasks and their safe execution groups."""

    objective: str
    tasks: tuple[dict, ...]
    parallel_groups: tuple[tuple[str, ...], ...]
    conflicts: tuple[str, ...] = ()
    status: str = "ready"

    def to_dict(self) -> dict:
        return {
            "objective": self.objective,
            "tasks": list(self.tasks),
            "parallel_groups": [list(group) for group in self.parallel_groups],
            "conflicts": list(self.conflicts),
            "status": self.status,
        }


@dataclass(frozen=True)
class AdaptiveSchedule:
    """Optimal execution ordering and parallel grouping derived from measured costs."""

    batches: tuple[tuple[str, ...], ...]
    fail_fast_order: tuple[str, ...]
    estimated_latency_s: float
    estimated_tokens: int
    estimated_memory_mb: float = 0.0
    estimated_io_cost: float = 0.0
    status: str = "scheduled"

    def to_dict(self) -> dict:
        return {
            "batches": [list(b) for b in self.batches],
            "fail_fast_order": list(self.fail_fast_order),
            "estimated_latency_s": self.estimated_latency_s,
            "estimated_tokens": self.estimated_tokens,
            "estimated_memory_mb": self.estimated_memory_mb,
            "estimated_io_cost": self.estimated_io_cost,
            "status": self.status,
        }


def _gate_profile(gate: dict, costs: dict[str, dict]) -> tuple[float, str, bool, float, int, float, float, float]:
    """Score one gate from historical latency, failure probability, RAM, CPU pressure, and I/O."""
    gid = str(gate.get("id") or gate.get("gate") or "unknown")
    cost = costs.get(gid, {})
    raw_lat = cost.get("latency_s")
    raw_tok = cost.get("tokens")
    raw_fail = cost.get("failure_rate")
    raw_mem = cost.get("memory_mb") if "memory_mb" in cost else cost.get("ram_mb")
    raw_cpu = cost.get("cpu_pressure") if "cpu_pressure" in cost else cost.get("cpu_cores")
    raw_io = cost.get("io_cost") if "io_cost" in cost else cost.get("io_mb")
    lat = 1.0 if raw_lat is None else float(raw_lat)
    tok = 0 if raw_tok is None else int(raw_tok)
    fail_prob = 0.1 if raw_fail is None else float(raw_fail)
    mem_mb = 0.0 if raw_mem is None else max(0.0, float(raw_mem))
    cpu_p = 0.0 if raw_cpu is None else max(0.0, float(raw_cpu))
    io_c = 0.0 if raw_io is None else max(0.0, float(raw_io))
    mutates = bool(gate.get("mutates"))
    resource_weight = 1.0 + mem_mb / 1024.0 + 0.5 * cpu_p + io_c / 100.0
    score = -(fail_prob / (max(0.1, lat) * resource_weight))
    return (score, gid, mutates, lat, tok, mem_mb, cpu_p, io_c)


def _topological_order(
    scored: list[tuple[float, str, bool, float, int, float, float, float]], deps_of: dict[str, set[str]]
) -> list[tuple[float, str, bool, float, int, float, float, float]]:
    """Order gates respecting fail-fast priority and refusing cyclic or unresolved dependencies."""
    by_id = {item[1]: item for item in scored}
    pending = [item[1] for item in scored]
    known = set(by_id)
    unresolved = {gid: sorted(deps_of[gid] - known) for gid in pending if deps_of[gid] - known}
    if unresolved:
        raise ValueError(f"unresolved gate dependencies: {unresolved}")
    done: set[str] = set()
    ordered: list[tuple[float, str, bool, float, int, float, float, float]] = []
    while pending:
        ready = [gid for gid in pending if deps_of[gid] <= done]
        if not ready:
            raise ValueError(f"cyclic gate dependencies: {sorted(pending)}")
        for gid in ready:
            ordered.append(by_id[gid])
            pending.remove(gid)
        done.update(ready)
    return ordered


def schedule_execution(
    gates: list[dict],
    historical_costs: dict[str, dict] | None = None,
    max_parallel: int = 4,
    max_memory_mb: float | None = None,
    max_cpu_pressure: float | None = None,
) -> AdaptiveSchedule:
    """Schedule gate execution adaptively using failure signal, latency, RAM, CPU pressure, and I/O."""
    costs = historical_costs or {}
    scored = [_gate_profile(gate, costs) for gate in gates]
    scored.sort(key=lambda item: item[0])
    deps_of: dict[str, set[str]] = {
        str(g.get("id") or g.get("gate") or "unknown"): {str(d) for d in (g.get("depends_on") or ())} for g in gates
    }
    ordered = _topological_order(scored, deps_of)

    fail_fast_order = tuple(item[1] for item in ordered)
    metrics = {item[1]: item for item in ordered}
    batches: list[tuple[str, ...]] = []
    current: list[str] = []
    batch_mem = 0.0
    batch_cpu = 0.0

    for _, gid, mutates, _, _, mem_mb, cpu_p, _ in ordered:
        exceeds_mem = max_memory_mb is not None and current and batch_mem + mem_mb > max_memory_mb
        exceeds_cpu = max_cpu_pressure is not None and current and batch_cpu + cpu_p > max_cpu_pressure
        if mutates or (deps_of[gid] & set(current)) or exceeds_mem or exceeds_cpu:
            if current:
                batches.append(tuple(current))
                current, batch_mem, batch_cpu = [], 0.0, 0.0
            if mutates:
                batches.append((gid,))
                continue
        current.append(gid)
        batch_mem += mem_mb
        batch_cpu += cpu_p
        if len(current) >= max_parallel:
            batches.append(tuple(current))
            current, batch_mem, batch_cpu = [], 0.0, 0.0

    if current:
        batches.append(tuple(current))

    total_latency = sum(max(metrics[gate][3] for gate in batch) for batch in batches)
    total_tokens = sum(item[4] for item in ordered)
    peak_mem = max((sum(metrics[gate][5] for gate in batch) for batch in batches), default=0.0)
    total_io = sum(item[7] for item in ordered)

    return AdaptiveSchedule(
        batches=tuple(batches),
        fail_fast_order=fail_fast_order,
        estimated_latency_s=round(total_latency, 2),
        estimated_tokens=total_tokens,
        estimated_memory_mb=round(peak_mem, 2),
        estimated_io_cost=round(total_io, 2),
    )


@dataclass(frozen=True)
class ReconciliationResult:
    """Deterministic validation of delegated subtask results."""

    accepted: bool
    missing: tuple[str, ...] = ()
    invalid: tuple[str, ...] = ()
    conflicts: tuple[str, ...] = ()

    def to_dict(self) -> dict:
        return {
            "accepted": self.accepted,
            "missing": list(self.missing),
            "invalid": list(self.invalid),
            "conflicts": list(self.conflicts),
        }


def adapt_recovery(
    failure: Failure, *, replan_count: int = 0, new_evidence: bool = False, objective_preserved: bool = True
) -> RecoveryDecision:
    """Choose one bounded recovery move without changing acceptance criteria."""
    policy = atlas().get("adaptive_recovery") or {}
    max_replans = int(policy.get("max_replans") or 0)
    if type(replan_count) is not int or replan_count < 0:
        return RecoveryDecision("stop", "invalid_replan_count", replan_count, objective_preserved, True, "refused")
    if not objective_preserved:
        return RecoveryDecision("escalate", "original_objective_changed", replan_count, False, True)
    if not new_evidence and replan_count:
        return RecoveryDecision("stop", "replan_requires_new_evidence", replan_count, True, True, "refused")
    if failure.failure_type == "none":
        return RecoveryDecision("continue", "evidence_supports_current_plan", replan_count, True, False)
    if new_evidence and replan_count < max_replans:
        return RecoveryDecision("replan", "material_assumption_changed", replan_count + 1, True, True)
    if replan_count >= max_replans:
        return RecoveryDecision("stop", "replan_budget_exhausted", replan_count, True, True)
    if failure.failure_type in ("timeout", "assertion_failure") and failure.retryable:
        return RecoveryDecision("retry", failure.failure_type, replan_count, True, False)
    if failure.requires_agent:
        return RecoveryDecision("escalate", "approval_or_authority_required", replan_count, True, True)
    return RecoveryDecision("escalate", "insufficient_recovery_evidence", replan_count, True, True)


def decompose(
    objective: str, subtasks: list[dict[str, Any]] | tuple[dict[str, Any], ...], *, depth: int = 1
) -> DecompositionPlan:
    """Validate bounded subtasks and identify only independent parallel work."""
    policy = atlas().get("decomposition_policy") or {}
    max_depth = int(policy.get("max_depth") or 0)
    required = tuple(str(name) for name in policy.get("required") or ())
    objective = str(objective).strip()
    rows = tuple(dict(task) for task in subtasks)
    errors: list[str] = []
    if not objective:
        errors.append("missing_objective")
    if type(depth) is not int or depth < 1 or depth > max_depth:
        errors.append("depth_out_of_bounds")
    by_id: dict[str, dict] = {}
    for task in rows:
        task_id = task.get("id")
        if not isinstance(task_id, str) or not task_id or task_id != task_id.strip() or task_id in by_id:
            errors.append("duplicate_or_missing_task_id")
            continue
        by_id[task_id] = task
        for field in required:
            value = task.get(field)
            if value is None or value == "" or value in ([], ()):
                errors.append(f"{task_id}_missing_{field}")
        for field in ("scope", "reads", "inputs", "writes", "depends_on"):
            if field in task and not _valid_task_list(task[field], paths=field != "depends_on"):
                errors.append(f"{task_id}_invalid_{field}")
    if errors:
        return DecompositionPlan(objective, rows, (), tuple(dict.fromkeys(errors)), "refused")

    dependencies = {task_id: tuple(task.get("depends_on", ())) for task_id, task in by_id.items()}
    unknown = tuple(
        f"{task_id}_unknown_dependency" for task_id, deps in dependencies.items() if set(deps) - by_id.keys()
    )
    if unknown:
        return DecompositionPlan(objective, rows, (), unknown, "refused")
    try:
        ordered = tuple(by_id[task_id] for task_id in TopologicalSorter(dependencies).static_order())
    except CycleError:
        return DecompositionPlan(objective, rows, (), ("dependency_cycle",), "refused")
    return DecompositionPlan(objective, ordered, _independent_group(ordered))


def _valid_task_list(values: object, *, paths: bool) -> bool:
    return isinstance(values, (list, tuple)) and all(
        isinstance(value, str)
        and bool(value.strip())
        and (not paths or ".." not in PurePosixPath(value.replace("\\", "/")).parts)
        for value in values
    )


def _independent_group(tasks: tuple[dict, ...]) -> tuple[tuple[str, ...], ...]:
    parallel_group: list[str] = []
    seen_paths: set[PurePosixPath] = set()
    for task in tasks:
        if task.get("depends_on") or task.get("writes"):
            continue
        paths = {
            PurePosixPath(path.replace("\\", "/"))
            for field in ("scope", "reads", "inputs")
            for path in task.get(field, ())
        }
        if any(path.is_absolute() or PureWindowsPath(str(path)).drive for path in paths):
            continue
        if any(path.is_relative_to(seen) or seen.is_relative_to(path) for path in paths for seen in seen_paths):
            continue
        seen_paths.update(paths)
        parallel_group.append(task["id"])
    return (tuple(parallel_group),) if len(parallel_group) > 1 else ()


def reconcile(plan: DecompositionPlan, results: dict[str, Any]) -> ReconciliationResult:
    """Require complete, valid, non-conflicting results before accepting a plan."""
    expected = {str(task["id"]) for task in plan.tasks}
    provided = {str(key) for key in results}
    missing = tuple(sorted(expected - provided))
    invalid: list[str] = []
    conflicts: list[str] = []
    for task_id in sorted(expected & provided):
        result = results[task_id]
        if not isinstance(result, dict) or result.get("valid") is not True or not result.get("artifact"):
            invalid.append(task_id)
            continue
        if result.get("conflict"):
            conflicts.append(task_id)
    if provided - expected:
        invalid.extend(f"unknown:{task_id}" for task_id in sorted(provided - expected))
    return ReconciliationResult(
        not missing and not invalid and not conflicts, missing, tuple(invalid), tuple(conflicts)
    )


def _process_mode(process: str) -> str:
    profile = (atlas().get("processes") or {})[process]["task_profile"]
    return (atlas().get("task_profiles") or {})[profile]["context"]


def _class_owner(category: str, selectable: dict[str, Any]) -> str | None:
    """The first process declared for a class. source_change is shared, so it names no owner."""
    if category == "source_change":
        return None
    return next((k for k, v in selectable.items() if v.get("change_class") == category), None)


def select_process(
    classification: Classification,
    *,
    task_intent: str = "",
    affected_components: list[str] | tuple[str, ...] = (),
    dependency_depth: int = 0,
    uncertainty: float = 0.0,
    production_risk: bool = False,
) -> AdaptiveDecision:
    """Select the smallest declared process using deterministic task signals."""
    if type(dependency_depth) is not int or dependency_depth < 0:
        return AdaptiveDecision(None, None, "invalid_dependency_depth", status="refused")
    if type(uncertainty) not in (int, float) or not 0 <= uncertainty <= 1:
        return AdaptiveDecision(None, None, "invalid_uncertainty", status="refused")
    components = tuple(dict.fromkeys(str(c).strip() for c in affected_components if str(c).strip()))
    intent = task_intent.strip().lower()
    selectable = {k: v for k, v in (atlas().get("processes") or {}).items() if not v.get("host_calls")}

    # Determine process based on classification, risk profile, and declared intent
    if classification.category == "security_sensitive":
        proc, mode, reason, app = "security", "focused", "security_boundary", True
    elif classification.unknown or uncertainty >= 0.5:
        proc, mode, reason, app = "investigation", "isolated", "insufficient_evidence", False
    elif dependency_depth >= 2 or len(components) >= 2:
        proc, mode, reason, app = "architecture_assessment", "semantic", "cross_component_or_deep_dependency", False
    elif intent in ("investigate", "research", "unclear", "ambiguous"):
        proc, mode, reason, app = "investigation", "isolated", "investigative_intent", False
    elif intent in selectable:
        proc, mode, reason, app = intent, _process_mode(intent), "declared_intent", False
    elif owner := _class_owner(classification.category, selectable):
        proc, mode, reason, app = owner, _process_mode(owner), "change_class", False
    else:
        proc, mode, reason, app = "implementation", "focused", "low_risk_and_local", False

    # Production risk requires approval without overriding ordinary change processes to security
    if production_risk:
        app = True
        if proc == "security":
            reason = "production_risk"

    return AdaptiveDecision(proc, mode, reason, requires_approval=app)
