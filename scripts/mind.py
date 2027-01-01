#!/usr/bin/env python3
"""Headron Mind API — unified orchestration layer for agent workflows.

WHY (3.60.0). Eight verbs (classify, plan, route, policy, diagnose, recover, escalate, refuse) carry an agent
session through a deterministic protocol. The capabilities live in decide.py, reflex.py, pipeline.py and
agents.py; this module is the one interface to them.

THE MIND API PATTERN. Each session flows through:
  1. mind.classify(change) → Classification(category, risk, matched_rules, contract_hash, unknown)
  2. mind.plan(classification) → Plan(gates_to_run, isolation_required, recovery_budget)
  3. mind.route(classification) → Route(agent_id, capabilities, permissions)
  4. mind.policy(classification) → Policy(required_checks, forbidden_patterns, timeout_seconds)
  5. mind.diagnose(execution) → Failure(failure_type, retryable, requires_agent, evidence)
  6. mind.recover(failure, budget) → RecoveryAction(action_type, parameters)
  7. mind.escalate(failure) → Escalation(target_agent, context_package)
  8. mind.refuse(failure) → Refusal(reason, suggested_fix)

RECEIPTS. A policy says whether a change owes one (`requires_receipt`); `gather_receipts` reads them back.

  import mind

  classification = mind.classify({"files": ["scripts/atlas.py"]})
  if classification.unknown:
      action = mind.refuse(classification)
  else:
      plan = mind.plan(classification)
      route = mind.route(classification)
      pol = mind.policy(classification)
      # ... execute with receipt tracking
"""

from __future__ import annotations

import json
import subprocess
from dataclasses import dataclass
from enum import Enum
from typing import TYPE_CHECKING, Any

import adaptive as _adaptive
import changeclass
from atlascore import atlas
from dirscope import layer_gates, layer_of, layers_of, shard_of, tier_of
from mind_diagnostics import Escalation as Escalation
from mind_diagnostics import Failure as Failure
from mind_diagnostics import RecoveryAction as RecoveryAction
from mind_diagnostics import Refusal as Refusal
from mind_diagnostics import diagnose as diagnose
from mind_diagnostics import escalate as escalate
from mind_diagnostics import recover as recover
from mind_diagnostics import refuse as refuse
from receipt import digest as policy_digest
from receipt import gather_receipts as gather_receipts
from receipt import read_marker

if TYPE_CHECKING:
    import argparse

    from decide import GateVerdict

AdaptiveDecision = _adaptive.AdaptiveDecision
AdaptiveSchedule = _adaptive.AdaptiveSchedule
ReconciliationResult = _adaptive.ReconciliationResult
adapt_recovery = _adaptive.adapt_recovery
decompose = _adaptive.decompose
reconcile = _adaptive.reconcile
schedule_execution = _adaptive.schedule_execution
select_process = _adaptive.select_process

# =============================================================================
# DOMAIN TYPES — structured inputs/outputs for every Mind API call
# =============================================================================


class RiskLevel(Enum):
    """Change risk levels used throughout classification."""

    LOW = 1
    MEDIUM = 2
    HIGH = 3
    CRITICAL = 4


class UnclassifiedChange(ValueError):
    """A plan needs a declared or inferred change class."""


class ClassificationError(RuntimeError):
    """An internal policy evaluation failed while classifying a change."""


@dataclass(frozen=True)
class Classification:
    """Result of mind.classify() — categorizes a change with risk assessment.

    Attributes:
        category: Change class (source_change, api_change, dependency_change, etc.)
        risk: RiskLevel enum value
        matched_rules: Tuple of rule names that matched
        contract_hash: SHA256 of the policy content used (first 16 hex)
        unknown: True if change could not be classified
        files: Tuple of affected file paths
    """

    category: str
    risk: int
    matched_rules: tuple[str, ...]
    contract_hash: str
    unknown: bool = False
    files: tuple[str, ...] = ()
    classes: tuple[str, ...] = ()  # every class the files carry; `category` names one only when one matched

    def to_dict(self) -> dict:
        d = {
            "category": self.category,
            "risk": self.risk,
            "matched_rules": list(self.matched_rules),
            "contract_hash": self.contract_hash,
            "unknown": self.unknown,
        }
        if self.files:
            d["files"] = list(self.files)
        if self.classes:
            d["classes"] = list(self.classes)
        return d


@dataclass(frozen=True)
class Plan:
    """Result of mind.plan() — execution plan for a classified change."""

    gates_to_run: tuple[str, ...]
    isolation_required: bool
    recovery_budget: int  # max retry attempts
    estimated_duration_seconds: int
    parallel_ok: bool

    def to_dict(self) -> dict:
        return {
            "gates_to_run": list(self.gates_to_run),
            "isolation_required": self.isolation_required,
            "recovery_budget": self.recovery_budget,
            "estimated_duration_seconds": self.estimated_duration_seconds,
            "parallel_ok": self.parallel_ok,
        }


@dataclass(frozen=True)
class Route:
    """Result of mind.route() — authorized agent/tool selection with deep routing."""

    agent_id: str
    capabilities: tuple[str, ...]
    permissions: tuple[str, ...]
    fallback_agent_id: str | None = None
    tier: str = "middle"
    shard: str = "core"
    edges: tuple[str, ...] = ()
    system_mode: str = "deliberate"
    blast_radius: int = 1
    invariants: tuple[str, ...] = ()
    layer: str = "base"
    layers: tuple[str, ...] = ()
    checks: tuple[str, ...] = ()

    def to_dict(self) -> dict:
        return {
            "agent_id": self.agent_id,
            "capabilities": list(self.capabilities),
            "permissions": list(self.permissions),
            "fallback_agent_id": self.fallback_agent_id,
            "tier": self.tier,
            "shard": self.shard,
            "edges": list(self.edges),
            "system_mode": self.system_mode,
            "blast_radius": self.blast_radius,
            "invariants": list(self.invariants),
            "layer": self.layer,
            "layers": list(self.layers),
            "checks": list(self.checks),
        }


@dataclass(frozen=True)
class Policy:
    """Result of mind.policy() — constraints and requirements for execution."""

    required_checks: tuple[str, ...]
    forbidden_patterns: tuple[str, ...]
    timeout_seconds: int
    max_context_tokens: int | None = None
    requires_receipt: bool = True

    def to_dict(self) -> dict:
        return {
            "required_checks": list(self.required_checks),
            "forbidden_patterns": list(self.forbidden_patterns),
            "timeout_seconds": self.timeout_seconds,
            "max_context_tokens": self.max_context_tokens,
            "requires_receipt": self.requires_receipt,
        }


@dataclass(frozen=True)
class Directive:
    """Result of mind.direct() — unified orchestration synthesis for agents."""

    classification: Classification
    plan: Plan
    route: Route
    policy: Policy
    search_hits: tuple[dict, ...] = ()
    summary: str = ""
    adaptive: AdaptiveDecision | None = None
    lessons: tuple[dict, ...] = ()

    def to_dict(self) -> dict:
        return {
            "classification": self.classification.to_dict(),
            "plan": self.plan.to_dict(),
            "route": self.route.to_dict(),
            "policy": self.policy.to_dict(),
            "search_hits": list(self.search_hits),
            "summary": self.summary,
            "adaptive": self.adaptive.to_dict() if self.adaptive is not None else None,
            "lessons": list(self.lessons),
        }


# =============================================================================
# MIND API — the unified orchestration interface
# =============================================================================


def classify(change: dict[str, Any]) -> Classification:
    """Classify a change and return its risk assessment.

    Args:
        change: Dict with keys:
            - diff: Unified diff string or list of file changes
            - files: List of affected file paths
            - change_class: Optional explicit class (source_change, api_change, etc.)
            - metadata: Optional dict with ast_delta, dependency_scope, etc.

    Returns:
        Classification with category, risk level, matched rules, and contract hash.

    proves: change is classified against declared categories in one pass
    does_not_prove: that the classification is correct for the task context
    closed_by: mind_test.py, which plants ambiguous changes and asserts refusal
    """
    from reflex import classify_change, classify_diff  # noqa: PLC0415

    files = change.get("files", [])
    change_class = change.get("change_class", "unknown")
    metadata = change.get("metadata", {})

    # THE CONTRACT, NOT ITS VERSION STRING: hashing `version` alone gave two trees on one release with different rules
    # the same hash. The digest is the one a receipt pins its policy by (receipt.digest over the parsed policy).
    contract_hash = policy_digest(atlas())[:16]

    # Classify the diff if metadata provided
    if metadata:
        diff_verdicts = classify_diff(metadata)
        matched_rules = tuple(k for k, v in diff_verdicts.items() if v != "pass")
    else:
        matched_rules = ()

    classes = (change_class,) if change_class != "unknown" else changeclass.infer_classes(files)
    # ONE CLASS NAMES THE CATEGORY; SEVERAL KEEP THE FLOOR AND LIST THEMSELVES (atlas class_signals).
    category = classes[0] if len(classes) == 1 else ("source_change" if classes else "unknown")
    if category != "unknown" and files:
        try:
            risk_level = _verdict_to_risk(classify_change(category, files, metadata))
        except Exception as exc:
            raise ClassificationError("Change classification failed during policy evaluation") from exc
    else:
        risk_level = RiskLevel.MEDIUM

    # UNKNOWN MEANS NO CLASS, NOT NO DIFF METADATA: `or not matched_rules` flagged every file-only call.
    return Classification(
        category=category,
        risk=risk_level.value,
        matched_rules=matched_rules,
        contract_hash=contract_hash,
        unknown=category == "unknown",
        files=tuple(files),
        classes=classes if len(classes) > 1 else (),
    )


def plan(classification: Classification, process: str | None = None) -> Plan:
    """Generate an execution plan for a classified change.

    Args:
        classification: Result from mind.classify()
        process: Optional process ID from second-stage adaptive selection

    Returns:
        Plan with gates to run, isolation flag, recovery budget, and timing estimates.

    proves: plan is derived from classification and process using declared rules
    does_not_prove: that the plan will succeed — only that it follows policy
    closed_by: mind_test.py, which verifies plan structure and gate selection
    """
    from agentpolicy import required_gates  # noqa: PLC0415

    # GATES ARE THE CLASS'S DECLARED PROFILE, NOT A RISK TABLE (verification_policy.profiles). The table this
    # replaced handed `lint, typecheck` to every change whatever atlas required, so an api_change planned no
    # contract test. Several classes plan the union.
    if classification.unknown or classification.category == "unknown":
        raise UnclassifiedChange("No change class inferred from the supplied files")
    names = classification.classes or (classification.category,)
    gates_list = [g for n in names for g in required_gates({"change_class": n})]
    if not gates_list:
        raise ClassificationError("The inferred change class declares no verification gates")

    profile_context = None
    if process:
        proc_spec = (atlas().get("processes") or {}).get(process) or {}
        profile_name = proc_spec.get("task_profile") or process
        task_prof = (atlas().get("task_profiles") or {}).get(profile_name) or {}
        profile_context = task_prof.get("context")
        for g in task_prof.get("gates") or []:
            if g not in gates_list:
                gates_list.append(str(g))

    gates = tuple(dict.fromkeys(gates_list))
    risk = classification.risk
    # Isolation and retries follow risk and profile context
    isolation_required, recovery_budget, parallel_ok = {
        RiskLevel.CRITICAL.value: (True, 1, False),
        RiskLevel.HIGH.value: (True, 2, True),
        RiskLevel.MEDIUM.value: (False, 3, True),
    }.get(risk, (False, 5, True))

    if profile_context == "isolated":
        isolation_required = True
        parallel_ok = False

    # Estimate duration based on gate count and risk
    base_duration = 30  # seconds per gate
    duration = len(gates) * base_duration * (1 + risk / 4)

    return Plan(
        gates_to_run=tuple(gates),
        isolation_required=isolation_required,
        recovery_budget=recovery_budget,
        estimated_duration_seconds=int(duration),
        parallel_ok=parallel_ok,
    )


def _resolve_tier(file_list: tuple[str, ...]) -> str:
    """The first declared stack tier among the files (dirscope.tier_of over atlas stack_tiers)."""
    return next((t for t in map(tier_of, file_list) if t != "none"), "none")


def _resolve_edges(shard: str, category: str, file_list: tuple[str, ...]) -> tuple[str, ...]:
    """The first file's area comes first, as it always has; every other file's area follows it."""
    shards = tuple(dict.fromkeys((shard, *map(shard_of, file_list))))
    edges = [f"depends_on:{category}", *(f"enables:{name}" for name in shards)]
    if any("receipt" in f for f in file_list):
        edges.append("references:receipt")
    if {"verification", "mind"} & set(shards):
        edges.append("fast_tracks:telemetry")
    try:
        from pathlib import Path  # noqa: PLC0415

        import graph  # noqa: PLC0415

        g = graph.get_graph()
        # Files are matched exactly: by stem, every HEADRON.md hit the `headron` route. A stem
        # names a node only when it is the script a gate runs, as scripts/cidrift.py is.
        files = set()
        for f in file_list:
            path = Path(f)
            files |= {f, path.name, path.name.lower()}
            stem = path.stem.lower()
            if stem in g.nodes and g.nodes[stem].type is graph.NodeType.GATE:
                files.add(stem)
        sources = {category.lower(), *shards} | files
        sources |= {f"mind.{k}" for k in (category.lower(), *shards)}
        related = [
            f"{edge_type.value}:{target}" for k in sorted(sources) for target, edge_type in g._adjacency.get(k, [])
        ]
        # What a change here can break is named by the edges pointing at the file.
        related += sorted(
            f"referenced_by:{e.source}" for e in g.edges if e.type is graph.EdgeType.REFERENCES and e.target in files
        )
        edges.extend(rel for rel in dict.fromkeys(related) if rel not in edges)
    except (ImportError, OSError):
        # The graph only enriches: a tree with no graph.py, or none readable, keeps the declared edges.
        # Narrowed from `except Exception` so a renamed `g._adjacency` surfaces instead of returning no edges.
        pass
    return tuple(edges)


def _resolve_invariants(risk: int) -> tuple[str, ...]:
    invs = ["code_blobs_are_bounded", "no_orphaned_symbols"]
    if risk >= RiskLevel.HIGH.value:
        invs.extend(["parsers_refuse_rather_than_guess", "immutable_first", "least_privilege"])
    return tuple(invs)


def route(
    classification: Classification, files: list[str] | tuple[str, ...] | None = None, process: str | None = None
) -> Route:
    """Select an authorized agent or tool for the classified change with deep routing.

    Connects stack tier, architectural shard, repository layer, graph edges, and hard invariants.
    Every layer the files touch is named, lowest first, with the quick gates a change there can break.
    Computes route depth: `reflex` (fast track) or `deliberate`. Both are deterministic; neither
    calls a model, so neither is System 1 or System 2 in docs/EPU-VPU.md's sense.

    proves: agent selection follows the fixed risk and category ladder below, with capabilities
        from the process's task profile
    does_not_prove: that the selected agent will complete the task, or that it is permitted by
        atlas.yaml/agent_policy, which governs shell shapes and is not read here
    closed_by: mind_test.py, which verifies agent selection and deep routing logic
    """
    risk = classification.risk
    category = classification.category
    target_files = tuple(files) if files is not None else classification.files

    shard = shard_of(target_files[0]) if target_files else "core"
    tier = _resolve_tier(target_files)
    edges = _resolve_edges(shard, category, target_files)
    invariants = _resolve_invariants(risk)
    blast_radius = max(1, len(target_files) * 2) if target_files else 1

    proc_id = process
    dec_mode = None
    if not classification.unknown and category != "unknown":
        dec = select_process(classification)
        if not proc_id:
            proc_id = dec.process
        dec_mode = dec.context_mode
    proc_spec = (atlas().get("processes") or {}).get(proc_id) or {} if proc_id else {}
    profile_name = proc_spec.get("task_profile") or "default"
    profile = (atlas().get("task_profiles") or {}).get(profile_name) or {}
    context_mode = dec_mode or profile.get("context") or "focused"

    # Reflex depth: known category, bounded risk, focused context.
    # Deliberate depth: unknown, critical, security or dependency boundaries, or wide/isolated context.
    fast_track = (
        not classification.unknown
        and category != "unknown"
        and category not in ("dependency_change", "security_sensitive")
        and risk <= RiskLevel.MEDIUM.value
        and context_mode == "focused"
    )
    system_mode = "reflex" if fast_track else "deliberate"

    # Agent ladder: fixed by risk and category; capabilities come from the task profile.
    if risk >= RiskLevel.CRITICAL.value:
        agent_id, capabilities, permissions, fallback = (
            "human-review",
            ("review", "approve", "reject"),
            ("read", "comment"),
            "senior-engineer-agent",
        )
    elif risk >= RiskLevel.HIGH.value:
        agent_id, capabilities, permissions, fallback = (
            "claude-code",
            tuple(profile.get("actions") or ("code", "test", "refactor")),
            ("read", "write", "commit"),
            "codex",
        )
    elif category in ("dependency_change", "security_sensitive"):
        agent_id, capabilities, permissions, fallback = (
            "hermes-agent",
            tuple(profile.get("actions") or ("analyze", "verify", "audit")),
            ("read", "report"),
            "opencode",
        )
    else:
        actions = tuple(profile.get("actions") or ("code", "test"))
        agent_id, capabilities, permissions, fallback = "claude-code", actions, ("read", "write"), "cursor"

    return Route(
        agent_id=agent_id,
        capabilities=capabilities,
        permissions=permissions,
        fallback_agent_id=fallback,
        tier=tier,
        shard=shard,
        edges=edges,
        system_mode=system_mode,
        blast_radius=blast_radius,
        invariants=invariants,
        layer=layer_of(target_files[0]) if target_files else "base",
        layers=layers_of(target_files),
        checks=layer_gates(target_files),
    )


def policy(classification: Classification) -> Policy:
    """Get execution policy constraints for the classified change.

    Args:
        classification: Result from mind.classify()

    Returns:
        Policy with required checks, forbidden patterns, and timeouts.

    proves: policy constraints are read from atlas.yaml declaration
    does_not_prove: that following policy guarantees correctness
    closed_by: mind_test.py, which verifies policy structure
    """
    _ = atlas().get("context_policy") or {}

    risk = classification.risk
    checks_by_risk = {
        RiskLevel.CRITICAL.value: (
            (
                "contract",
                "planted_suite",
                "agent_controls",
                "code_shape",
                "examples",
                "context_cost",
                "lint",
                "typecheck",
                "own_enforcement",
            ),
            600,
            32000,
        ),
        RiskLevel.HIGH.value: (("contract", "planted_suite", "code_shape", "lint", "typecheck"), 300, 64000),
        RiskLevel.MEDIUM.value: (("contract", "lint", "typecheck"), 180, 128000),
    }
    required, timeout, max_tokens = checks_by_risk.get(risk, (("lint",), 60, None))

    # Forbidden patterns from atlas
    forbidden_calls = atlas().get("forbidden_calls") or {}
    forbidden_patterns = tuple(forbidden_calls.keys())

    return Policy(
        required_checks=tuple(required),
        forbidden_patterns=forbidden_patterns,
        timeout_seconds=timeout,
        max_context_tokens=max_tokens,
        requires_receipt=True,
    )


def search(
    query: str,
    limit: int = 5,
    path_filter: str | None = None,
    tier: str | None = None,
    shard: str | None = None,
    exclude: str | None = None,
    exact_only: bool = False,
    with_snippet: bool = False,
    layer: str | None = None,
) -> list[dict]:
    """Fast hybrid search across Headron using local index with query cache.

    proves: fast sub-second local discovery with zero network or cloud egress
    does_not_prove: semantic intent beyond vocabulary and symbol graph overlap
    closed_by: mind_test.py, which verifies search hits and structure
    """
    global _cache_hits, _cache_lookups, _stale_entries
    import atlasindex  # noqa: PLC0415

    _cache_lookups += 1
    # The answers hang on the index they came from, so an edited file takes them with it.
    answers = atlasindex.current().answers
    cache_key = (query, limit, path_filter, tier, shard, layer, exclude, exact_only, with_snippet)
    if cache_key in answers:
        _cache_hits += 1
        return list(answers[cache_key])

    hits = atlasindex.search(
        query=query,
        limit=limit,
        path_filter=path_filter,
        tier=tier,
        shard=shard,
        layer=layer,
        exclude=exclude,
        exact_only=exact_only,
        with_snippet=with_snippet,
    )
    if len(answers) >= 500:
        answers.clear()
        _stale_entries += 1
    answers[cache_key] = hits
    return hits


def search_knowledge(query: str, limit: int = 3) -> list[dict[str, Any]]:
    """Retrieve failure patterns, tells, and replacing moves relevant to query.

    proves: relevant experience retrieval without private data egress
    does_not_prove: complete failure taxonomy coverage
    closed_by: mind_test.py, which verifies knowledge retrieval results
    """
    import knowledge  # noqa: PLC0415

    return knowledge.lessons_for(query, limit=limit)


def direct(change_or_query: dict[str, Any] | list[str] | tuple[str, ...] | str, search_limit: int = 3) -> Directive:
    """Synthesize full orchestration directive in one pass: classify + plan + route + policy + search.

    proves: one-shot agent decisioning reducing 4 round-trips to 1
    does_not_prove: gate execution correctness — only the generated plan and policy bounds
    closed_by: mind_test.py, which tests direct on source changes and string queries
    """
    from pathlib import Path  # noqa: PLC0415

    task_intent = ""
    affected_components: tuple[str, ...] = ()
    dependency_depth = 0
    uncertainty = 0.0
    production_risk = False

    query = ""
    if isinstance(change_or_query, str):
        query = change_or_query
        hits = search(change_or_query, limit=search_limit)
        files = tuple(h["path"] for h in hits if "path" in h)
        cls = classify({"files": list(files), "change_class": "unknown", "metadata": {"query": change_or_query}})
        if change_or_query.strip().lower() in ("investigate", "research", "unclear", "ambiguous"):
            task_intent = change_or_query.strip().lower()
    elif isinstance(change_or_query, (list, tuple)):
        files = tuple(change_or_query)
        cls = classify({"files": list(files), "change_class": "unknown", "metadata": {}})
        query = " ".join(Path(f).name for f in files)
        hits = search(query, limit=search_limit) if files else []
    elif isinstance(change_or_query, dict):
        cls = classify(change_or_query)
        files = cls.files
        query = " ".join(Path(f).name for f in files) if files else str(change_or_query.get("query") or "")
        hits = search(query, limit=search_limit) if files else []
        task_intent = str(change_or_query.get("intent") or change_or_query.get("task_intent") or "")
        affected_components = tuple(
            change_or_query.get("affected_components") or change_or_query.get("components") or ()
        )
        dependency_depth = int(change_or_query.get("dependency_depth", 0))
        uncertainty = float(change_or_query.get("uncertainty", 0.0))
        production_risk = bool(change_or_query.get("production_risk", False))
    else:
        cls = classify({"files": [], "change_class": "unknown", "metadata": {}})
        hits = []

    # Select adaptive process using real signals
    adaptive = select_process(
        cls,
        task_intent=task_intent,
        affected_components=affected_components,
        dependency_depth=dependency_depth,
        uncertainty=uncertainty,
        production_risk=production_risk,
    )
    proc_id = adaptive.process or cls.category

    # Build plan and route informed by selected adaptive process
    pl = plan(cls, process=proc_id)
    rt = route(cls, files=cls.files, process=proc_id)
    pol = policy(cls)

    # Experience consolidation: harvest matching failure modes and moves
    search_term = query if query else cls.category
    lessons = tuple(search_knowledge(search_term, limit=2))

    proc_part = f" via process '{proc_id}'" if proc_id else ""
    summary = (
        f"Directive for {cls.category} (risk {cls.risk}){proc_part}: "
        f"{len(pl.gates_to_run)} gate(s) via agent '{rt.agent_id}' on tier '{rt.tier}', shard '{rt.shard}'"
    )
    return Directive(
        classification=cls,
        plan=pl,
        route=rt,
        policy=pol,
        search_hits=tuple(hits),
        summary=summary,
        adaptive=adaptive,
        lessons=lessons,
    )


# =============================================================================
# HELPER FUNCTIONS
# =============================================================================


def _verdict_to_risk(verdict: GateVerdict) -> RiskLevel:
    """Convert a GateVerdict to RiskLevel."""

    verdict_value = verdict.value

    if verdict_value == "fail":
        return RiskLevel.CRITICAL
    if verdict_value == "isolate":
        return RiskLevel.HIGH
    if verdict_value == "pass":
        return RiskLevel.LOW
    return RiskLevel.MEDIUM


# =============================================================================
# HEALTH TELEMETRY
# =============================================================================

# Simple in-process counters for health reporting
_cache_hits: int = 0
_cache_lookups: int = 0
_stale_entries: int = 0
_receipts_recorded: int = 0


def _proven_passes(records: list[dict]) -> int:
    """Passing receipts that verify: a verdict nobody can check counts as gathered, never as a pass."""
    return sum(1 for r in records if r.get("valid") and r.get("verdict") == "PASS")


def _health_snapshot() -> dict:
    """Return a health telemetry snapshot with gathered receipts."""
    hit_rate = _cache_hits / _cache_lookups if _cache_lookups else 0.0
    snap = {
        "cache_hits": _cache_hits,
        "cache_lookups": _cache_lookups,
        "cache_hit_rate": round(hit_rate, 3),
        "stale_entries": _stale_entries,
    }
    receipts = gather_receipts(limit=50)
    valid_count = sum(1 for r in receipts if r.get("valid"))
    pass_count = _proven_passes(receipts)
    snap.update(
        {
            "receipts_gathered": len(receipts),
            "receipts_valid": valid_count,
            "receipt_pass_rate": round(pass_count / len(receipts), 3) if receipts else 0.0,
        }
    )
    try:
        from safeedit import _git_path  # noqa: PLC0415
        from verifyinputs import input_digest  # noqa: PLC0415

        data = read_marker(_git_path("headron-last-verify.json"))
        if data and data.get("input_digest") == input_digest():
            snap["last_verify_exit"] = data.get("exit")
            if "telemetry" in data:
                snap["verification_telemetry"] = data["telemetry"]
    except (ImportError, OSError, ValueError, subprocess.SubprocessError):
        # No git to ask: the snapshot omits the verify fields, as it does for an absent or malformed record.
        pass
    try:
        import slot  # noqa: PLC0415

        snap["slot_telemetry"] = slot.slot_status()
    except (ImportError, OSError, ValueError):
        # No slot module, or an unreadable or torn slot file: the snapshot omits slot telemetry.
        pass
    import microprogram  # noqa: PLC0415 - microprogram imports mind

    # Per-program status counts and latency for the microprograms run() in THIS process; a fresh CLI shows none.
    snap["micro"] = microprogram.stats()
    return snap


# =============================================================================
# CLI INTERFACE
# =============================================================================


def _cli_search(query: str, as_json: bool) -> int:
    hits = search(query, limit=10)
    result = {"command": "mind", "action": "search", "query": query, "total": len(hits), "hits": hits}
    if as_json:
        print(json.dumps(result, indent=2))
    else:
        print(f"Mind search — {len(hits)} hit(s) for '{query}':")
        for h in hits:
            print(f"  {h.get('path')} (score {h.get('score', 0):.2f}, via {h.get('found_by')})")
    return 0


def _cli_direct(files: list[str], as_json: bool) -> int:
    directive = direct(files)
    result = {"command": "mind", "action": "direct", **directive.to_dict()}
    if as_json:
        print(json.dumps(result, indent=2))
    else:
        print(f"Mind Directive: {directive.summary}")
        print(f"  Category: {directive.classification.category} (Risk {directive.classification.risk})")
        print(
            f"  Agent: {directive.route.agent_id} (Tier {directive.route.tier}, Shard {directive.route.shard}, Layer {directive.route.layer})"
        )
        print(f"  Gates: {', '.join(directive.plan.gates_to_run)}")
        print(f"  Required Checks: {', '.join(directive.policy.required_checks)}")
        if directive.search_hits:
            print(f"  Related Files ({len(directive.search_hits)}):")
            for h in directive.search_hits:
                print(f"    - {h.get('path')} ({h.get('score', 0):.2f})")
        if directive.lessons:
            print(f"  Applicable Lessons ({len(directive.lessons)}):")
            for les in directive.lessons:
                print(f"    - [{les.get('failure')}]: {les.get('tell')}")
                if les.get("do"):
                    print(f"      do: {les.get('do')}")
    return 0


def _cli_receipts(as_json: bool, limit: int = 20) -> int:
    records = gather_receipts(limit=limit)
    valid_cnt = sum(1 for r in records if r.get("valid"))
    pass_cnt = _proven_passes(records)
    result = {
        "command": "mind",
        "action": "receipts",
        "total": len(records),
        "valid": valid_cnt,
        "pass_count": pass_cnt,
        "receipts": records,
    }
    if as_json:
        print(json.dumps(result, indent=2))
    else:
        print(f"Mind receipts — {len(records)} gathered, {valid_cnt} valid, {pass_cnt} passing")
        for r in records[:5]:
            print(f"  {r['receipt_id'][:12]}.. {r['verdict']} ({r['pass_count']}/{r['checks_count']} passed)")
    return 0


def _cli_health(as_json: bool) -> int:
    health = _health_snapshot()
    result = {"command": "mind", **health}
    if as_json:
        print(json.dumps(result, indent=2))
    else:
        v_telemetry = health.get("verification_telemetry") or {}
        v_speedup = f", verify speedup: {v_telemetry.get('speedup')}x" if "speedup" in v_telemetry else ""
        print(
            f"Mind health — cache hits: {health['cache_hits']}, "
            f"lookups: {health['cache_lookups']}, "
            f"stale entries: {health['stale_entries']}, "
            f"receipts gathered: {health.get('receipts_gathered', 0)}"
            f"{v_speedup}"
        )
        for program, row in health["micro"].items():
            counts = " ".join(f"{status}={n}" for status, n in row["counts"].items())
            print(f"  micro {program}: {counts}, total {row['total_ms']} ms, max {row['max_ms']} ms")
    return 0


def _cli_pipeline(args: argparse.Namespace, files: list[str], as_json: bool) -> int:
    change = {"files": files, "change_class": "unknown", "metadata": {}}
    classification = classify(change)
    result = {"command": "mind", **classification.to_dict()}
    p = plan(classification) if args.plan else None
    if p is not None:
        result.update(p.to_dict())
    r = route(classification, files=files) if args.route else None
    if r is not None:
        result.update(r.to_dict())
    if as_json:
        print(json.dumps(result, indent=2))
    else:
        print(f"Category: {classification.category}")
        print(f"Risk: {classification.risk}")
        print(f"Unknown: {classification.unknown}")
        print(f"Rules: {', '.join(classification.matched_rules) or '(none)'}")
        if p is not None:
            print(f"Gates: {', '.join(p.gates_to_run)}")
            print(f"Isolation: {p.isolation_required}")
            print(f"Recovery budget: {p.recovery_budget}")
        if r is not None:
            print(f"Agent: {r.agent_id}")
            print(f"Capabilities: {', '.join(r.capabilities)}")
            print(f"Mode: {r.system_mode}")
            print(f"Tier: {r.tier} | Shard: {r.shard} | Layer: {r.layer}")
            print(f"Blast radius: {r.blast_radius} | Edges: {', '.join(r.edges)}")
    return 0


def _cli_classification_error(error: ValueError | RuntimeError, as_json: bool) -> int:
    unknown = isinstance(error, UnclassifiedChange)
    code = "unclassified_change" if unknown else "classification_error"
    if as_json:
        print(json.dumps({"command": "mind", "error": code, "message": str(error), "unknown": unknown}))
    else:
        print(f"Mind: {error}")
    return 2 if unknown else 1


def main(argv: list[str] | None = None) -> int:
    """CLI entry point for `headron mind` — classify, plan, route, receipts, health.

    proves: mind API is reachable from the headron CLI
    does_not_prove: that classification matches the task context
    closed_by: mind_test.py, which plants ambiguous changes and asserts refusal
    """
    import argparse

    parser = argparse.ArgumentParser(
        prog="headron mind", description="Headron Mind API — classify, plan, route, health"
    )
    parser.add_argument("--classify", action="store_true", help="classify the given files")
    parser.add_argument("--plan", action="store_true", help="generate a plan for the classification")
    parser.add_argument("--route", action="store_true", help="select an agent for the classification")
    parser.add_argument(
        "--direct", action="store_true", help="one-shot directive combining classify, plan, route, and search"
    )
    parser.add_argument("--search", type=str, default=None, help="search codebase via fast index")
    parser.add_argument("--micro", type=str, default=None, help="run one registered microprogram (`list` names them)")
    parser.add_argument("--health", action="store_true", help="show health telemetry")
    parser.add_argument("--receipts", action="store_true", help="summarize the latest local verification record")
    parser.add_argument("--limit", type=int, default=None, help="maximum receipts to return (1 to 100)")
    parser.add_argument("--json", action="store_true", help="emit JSON output")
    parser.add_argument("files", nargs="*", help="files to classify")

    args = parser.parse_args(argv)
    if args.limit is not None and (not args.receipts or not 1 <= args.limit <= 100):
        parser.error("--limit requires --receipts and must be between 1 and 100")
    as_json = args.json

    if args.micro:
        import microprogram  # noqa: PLC0415 - microprogram imports mind

        return microprogram.cli(args.micro, args.files or [], as_json)
    if args.search:
        return _cli_search(args.search, as_json)
    if args.receipts and not args.direct:
        return _cli_receipts(as_json, args.limit if args.limit is not None else 20)
    if args.health and not args.direct:
        return _cli_health(as_json)
    if not (args.classify or args.plan or args.route or args.direct):
        if as_json or args.files:
            parser.error(
                "name what to do: --classify, --plan, --route, --direct, --search, --micro, --health or --receipts"
            )
        parser.print_help()
        return 0
    try:
        if args.direct:
            return _cli_direct(args.files or [], as_json)
        return _cli_pipeline(args, args.files or [], as_json)
    except (UnclassifiedChange, ClassificationError) as error:
        return _cli_classification_error(error, as_json)


if __name__ == "__main__":
    raise SystemExit(main())
