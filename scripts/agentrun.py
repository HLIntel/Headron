#!/usr/bin/env python3
"""The reference runner: the one caller in this tree that executes anything under the policy.

WHY IT EXISTS (2.9.0). `plan --json` produced a good-looking record and nothing compared it to
what happened afterwards, so an agent could plan one change and make another with no artifact
that disagreed. This runner closes the loop in one record: the SAME contract carries the plan and
the outcome, every planned gate appears in the result INCLUDING the ones that did not run, and the
changed files are compared against the paths the plan declared.

THE THREE THINGS IT REFUSES TO CLAIM.
  1. A gate that did not run is written `ran: false` with the reason. A missing gate and a passing
     gate are otherwise the same absence, which is the shape this record exists to refuse.
  2. The sandbox rows marked host-observed are printed UNOBSERVED. A task that ran outside a
     sandbox must never read as one that ran inside it.
  3. The environment is fingerprinted, because two runs reporting the same gate as passed under
     different toolchains are two different claims wearing one word.

IT IS NOT A SECURITY BOUNDARY. It refuses what it is asked about. An agent that does not ask is
bounded by the host, per `atlas.yaml/agent_policy/sandbox_requirements`.
"""

from __future__ import annotations

import hashlib
import json
import os
import platform
import shlex
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path

import agentaudit
import agenteffects
import agentpolicy
import headronlang
from atlascore import ROOT, atlas, changed_paths, diff_names, git_run, resolved_once, route_for

# WORKER ISOLATION (folded in from the isolation module, its only importer). proves: execution subprocesses run
# inside bounded capability profiles; sensitive credentials and ambient tokens are stripped from the
# worker environment; with network denied, every proxy spelling points at a dead port and a known network
# client (curl, wget, ssh, scp, nc), by bare name or by path, is refused before launch. does_not_prove:
# network isolation (a program that ignores proxy variables, raw sockets, an unlisted binary, a client
# behind `sh -c` or `env` still reaches the network); kernel-level containment. closed_by: isolation_test.py
SENSITIVE_PREFIXES = ("AWS_", "GITHUB_TOKEN", "GH_TOKEN", "NVIDIA_", "GROQ_", "OPENAI_", "ANTHROPIC_")
SENSITIVE_SUFFIXES = ("_KEY", "_TOKEN", "_SECRET", "_PASSWORD", "_PAT", "_APIKEY", "_CREDENTIALS", "_AUTH")
# Every spelling a tool reads for its proxy. With network denied all point at a dead port, and the
# exemption lists are dropped: an inherited NO_PROXY=* would route around the dead proxy.
PROXY_VARS = ("http_proxy", "https_proxy", "all_proxy", "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY")
PROXY_EXEMPT = frozenset({"no_proxy", "NO_PROXY"})
DEAD_PROXY = "http://127.0.0.1:0"
SAFE_ENV_VARS = frozenset(
    {
        "PATH",
        "HOME",
        "LANG",
        "LC_ALL",
        "TERM",
        "TMPDIR",
        "USER",
        "PYTHONPATH",
        "PYTHONDONTWRITEBYTECODE",
        "HEADRON_BASE",
        "HEADRON_AGENT",
    }
)


@dataclass(frozen=True)
class WorkerCapabilities:
    """Enforced capability envelope for an executed gate or worker."""

    allow_network: bool = False
    read_only: bool = False
    timeout_s: int = 600
    allow_ambient_env: bool = False


class CapabilityViolation(PermissionError):
    """Raised when an operation exceeds declared worker capabilities."""


def is_sensitive_var(k: str) -> bool:
    """Check if an environment variable name matches sensitive token prefixes or suffixes, in any case."""
    name = k.upper()
    return name.startswith(SENSITIVE_PREFIXES) or name.endswith(SENSITIVE_SUFFIXES)


def deny_network(env: dict[str, str]) -> dict[str, str]:
    """Point every proxy spelling at a dead port, drop proxy exemptions, and mark the network off."""
    for k in [k for k in env if k.lower() in PROXY_EXEMPT or k.lower() in {v.lower() for v in PROXY_VARS}]:
        del env[k]
    env.update(dict.fromkeys(PROXY_VARS, DEAD_PROXY))
    env["NO_NETWORK"] = "1"
    return env


def isolated_environment(
    base_env: dict[str, str] | None = None, allowed_vars: tuple[str, ...] = (), allow_network: bool = False
) -> dict[str, str]:
    """Filter environment variables to remove sensitive tokens and apply network restrictions."""
    source = base_env if base_env is not None else dict(os.environ)
    cleaned: dict[str, str] = {}
    allowed_set = set(allowed_vars) | SAFE_ENV_VARS

    for k, v in source.items():
        if k in allowed_set:
            cleaned[k] = v
        elif not is_sensitive_var(k):
            cleaned[k] = v

    return cleaned if allow_network else deny_network(cleaned)


def verify_command_capabilities(argv: list[str], capabilities: WorkerCapabilities) -> str | None:
    """Check whether the command respects capability boundaries."""
    if not argv:
        return "empty command"
    program = Path(argv[0]).name.lower()  # /usr/bin/curl is curl
    if not capabilities.allow_network and program in ("curl", "wget", "ssh", "scp", "nc"):
        return f"network access disabled: command {program!r} refused by capability policy"
    return None


def run_isolated(
    argv: list[str], cwd: Path, capabilities: WorkerCapabilities | None = None, extra_env: dict[str, str] | None = None
) -> subprocess.CompletedProcess:
    """Run a subprocess within the declared capability envelope."""
    caps = capabilities or WorkerCapabilities()
    violation = verify_command_capabilities(argv, caps)
    if violation:
        raise CapabilityViolation(violation)

    env = isolated_environment(allow_network=caps.allow_network)
    if extra_env:
        for k, v in extra_env.items():
            if not is_sensitive_var(k):
                env[k] = v
        if not caps.allow_network:
            deny_network(env)

    return subprocess.run(argv, cwd=str(cwd), capture_output=True, check=False, timeout=caps.timeout_s, env=env)


def workspace_report() -> dict:
    """The one sandbox row this process can answer for: where it writes, and whether that is isolated.

    Named by `agent_policy/sandbox_requirements/workspace_lifetime/observed_by`, so the contract
    refuses if this function is renamed or deleted — a row observed by nothing is the blind spot
    the roster exists to make unrepresentable.
    """
    scratch = Path(tempfile.gettempdir()).resolve()
    return {
        "repository": str(resolved_once(ROOT)),
        "scratch": str(scratch),
        "isolated": not str(resolved_once(ROOT)).startswith(str(scratch) + "/"),
    }


def environment_fingerprint() -> dict:
    """The machine, as an identity rather than a description.

    `doctor` answers which capabilities exist; this answers WHICH MACHINE, so two outcome records
    that both say a gate passed can be told apart when their toolchains differ. Everything in the
    digest is something that changes the meaning of an exit code.
    """
    head = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True, check=False, timeout=600
    )
    facts = {
        "os": platform.system(),
        "release": platform.release().split("-", 1)[0],
        "architecture": platform.machine(),
        "python": platform.python_version(),
        "atlas_version": str(atlas().get("version")),
        "repository_commit": head.stdout.strip() if head.returncode == 0 else "unknown",
    }
    canonical = json.dumps(facts, sort_keys=True, separators=(",", ":"))
    facts["fingerprint"] = hashlib.sha256(canonical.encode()).hexdigest()
    return facts


def _git(*args: str) -> subprocess.CompletedProcess:
    return git_run(ROOT, *args)


def changed_files() -> list[str]:
    """What changed, from git rather than from the agent's account of it: the working tree, or with
    HEADRON_BASE set the committed diff base..HEAD — which is what a pull request's contract answers for.

    A BASE THAT DOES NOT RESOLVE REFUSES (3.48.0). An empty file list passes every scope, so a typo in
    the base would otherwise certify any diff at all."""
    base = os.environ.get("HEADRON_BASE")
    if base:
        try:
            return diff_names(ROOT, base, "HEAD")
        except ValueError as err:
            raise SystemExit(f"HEADRON_BASE={base!r} does not resolve: {err}") from None
    return changed_paths(ROOT)


def plan_drift(contract: dict) -> list[str]:
    """Does the contract still agree with what the router and the policy resolve TODAY?

    A plan is resolved once and acted on later. If the route moved, the change class gained a gate,
    or the atlas version advanced, the plan is stale — and a stale plan that still validates is the
    most convincing kind of wrong.
    """
    problems: list[str] = []
    target = contract.get("target")
    resolved = route_for(str(target)) if target else contract.get("route")
    if target and resolved != contract.get("route"):
        problems.append(f"the contract routes {target} to {contract.get('route')!r}; the router resolves {resolved!r}")
    if str(contract.get("atlas_version")) != str(atlas().get("version")):
        problems.append(
            f"planned against atlas {contract.get('atlas_version')}, "
            f"this tree is {atlas().get('version')} — re-plan rather than re-use"
        )
    expected = agentpolicy.required_gates(contract)
    if contract.get("required_gates") is not None and list(contract["required_gates"]) != expected:
        problems.append(
            f"required_gates says {contract['required_gates']}, the change class and "
            f"its modifiers resolve to {expected}"
        )
    return problems


def run_gates(
    contract: dict,
    stream: Path,
    execute: bool,
    budget: dict,
    *,
    incremental: bool = False,
    cached_nodes: dict | None = None,
) -> list[dict]:
    """One row per PLANNED gate, including every one that did not run and why.

    `execute` is off by default. A runner that shells out on every pull request would make this
    gate depend on 35 toolchains being present; with it off the rows still say what WOULD run,
    which is the part that rots. An absent tool is reported, never skipped.

    """
    import crosscache  # noqa: PLC0415
    import obligations  # noqa: PLC0415

    rows: list[dict] = []
    for gate in agentpolicy.required_gates(contract):
        argv, why = agentpolicy.gate_command(str(contract.get("route")), gate)
        if execute and (cached_nodes or incremental):
            c_hash = agentpolicy.contract_hash(contract)
            prev = (cached_nodes or {}).get(gate) or (
                crosscache.get_cached_node(c_hash, gate, obligations.tree(ROOT), command=argv) if incremental else None
            )
            if prev and (prev.get("state") == "PASS" or prev.get("exit_code") == 0):
                row = {"gate": gate, "ran": True, "exit_code": 0, "reused": True, "command": str(gate)}
                agentaudit.append(stream, "gate_reused", {"gate": gate, "reason": "incremental_dag_cache"})
                agentaudit.append(stream, "gate_result", {k: row[k] for k in ("gate", "ran", "exit_code")})
                rows.append(row)
                continue
        row: dict[str, object] = {"gate": gate, "ran": False, "exit_code": -1}
        if argv is None:
            row["command"] = f"unrunnable: {why}"
        else:
            row["command"] = shlex.join(argv)
            # THREE VERDICTS, NOT ONE. `command_verdict` answers whether the PROGRAM is allowed;
            # `effect_verdict` answers what running it DOES, which is a different question — `git`
            # is an ordinary allowance and `git push` reaches a reader outside this repository.
            verdict = agentpolicy.command_verdict(contract, argv)
            if verdict.allowed:
                verdict = agenteffects.effect_verdict(contract, argv)
            budget["tool_calls"] = int(budget.get("tool_calls", 0)) + 1
            allowed = verdict.allowed and agentpolicy.budget_verdict(contract, budget).allowed
            if not allowed:
                reason = verdict.reason if not verdict.allowed else "budget exhausted"
                # THE CONTROL TRAVELS WITH THE ROW. It used to be re-attached downstream by matching
                # the word "refused:" and labelling every one `narrow_tools` — a denial attributed
                # by RENDERING, which was right while there was one refusing control and wrong the
                # moment there were two (code-quality §3).
                row["command"] = f"refused: {reason}"
                row["control"] = verdict.control if not verdict.allowed else "budget"
                agentaudit.append(stream, "policy_denied", {"gate": gate, "reason": reason})
            elif execute:
                agentaudit.append(stream, "command_started", {"gate": gate, "argv": agentaudit.digest(argv)})
                try:
                    done = run_isolated(argv, cwd=ROOT)
                    row.update({"ran": True, "exit_code": done.returncode})
                    agentaudit.append(
                        stream,
                        "command_finished",
                        {
                            "gate": gate,
                            "exit_code": done.returncode,
                            "stdout": agentaudit.digest(done.stdout),
                            "stderr": agentaudit.digest(done.stderr),
                        },
                    )
                    if done.returncode == 0:
                        crosscache.put_cached_node(
                            agentpolicy.contract_hash(contract), gate, obligations.tree(ROOT), row, command=argv
                        )
                except CapabilityViolation as err:
                    row["command"] = f"refused: {err}"
                    row["control"] = "worker_isolation"
                    agentaudit.append(stream, "policy_denied", {"gate": gate, "reason": str(err)})
        agentaudit.append(stream, "gate_result", {k: row[k] for k in ("gate", "ran", "exit_code")})
        rows.append(row)
    return rows


def run_status(rows: list[dict], denials: list[dict]) -> str:
    """THE ONLY STATUS A DRY RUN MAY CLAIM is controls_verified. `verified` means every gate passed on this
    tree: it RAN and passed. A run that
    exercised every control and no gate says exactly that and not one word more, because the word it would
    otherwise borrow is the one a reader acts on."""
    if denials:
        return "refused"
    if any(r["ran"] and r["exit_code"] != 0 for r in rows):
        return "failed"
    return "controls_verified" if not rows or any(not r["ran"] for r in rows) else "verified"


def execute_contract(
    path: Path, execute: bool, *, incremental: bool = False, cached_nodes: dict | None = None
) -> tuple[dict, int]:
    """Validate, resolve, run under the controls, and write the outcome into the same record."""
    contract = headronlang.load_contract(path)
    problems = agentpolicy.contract_errors(contract)
    if problems:
        return {"refusals": problems}, 2
    stream = agentaudit.stream_path(str(contract["task_id"]))
    agentaudit.append(
        stream,
        "task_created",
        {
            "contract": agentpolicy.contract_hash(contract),
            "objective": contract.get("objective"),
            "watch": list(contract.get("watch") or []),
        },
    )
    drift = plan_drift(contract)
    agentaudit.append(stream, "plan_resolved", {"drift": drift, "gates": agentpolicy.required_gates(contract)})
    environment = environment_fingerprint()
    budget: dict[str, int] = {"tool_calls": 0}
    started = time.monotonic()
    rows = run_gates(contract, stream, execute, budget, incremental=incremental, cached_nodes=cached_nodes)
    touched = changed_files()
    exercised = sorted(
        {
            e
            for row in rows
            if not str(row["command"]).startswith(("unrunnable:", "refused:"))
            for e in agenteffects.argv_effects(shlex.split(str(row["command"])))
        }
    )
    scope = agentpolicy.scope_verdict(contract, touched)
    if not scope.allowed:
        agentaudit.append(stream, "scope_expanded", {"reason": scope.reason, "files": len(touched)})
    unobserved = sorted(
        name
        for name, row in ((agentpolicy.policy().get("sandbox_requirements") or {}).items())
        if str((row or {}).get("observed_by")) == "host"
    )
    denials = [] if scope.allowed else [{"control": scope.control, "reason": scope.reason}]
    denials += [{"control": "plan", "reason": d} for d in drift]
    denials += [
        {"control": str(r.get("control") or "narrow_tools"), "reason": str(r["command"])}
        for r in rows
        if "control" in r
    ]
    status = run_status(rows, denials)
    from runtime import resolve  # noqa: PLC0415

    agent = resolve(contract.get("agent") if isinstance(contract.get("agent"), str) else None)
    contract["status"] = status
    contract["outcome"] = {
        "status": status,
        "mode": "full" if execute else "controls_only",
        "changed_files": touched,
        "scope_expanded": not scope.allowed,
        "gates": rows,
        "budgets_used": {**budget, "wall_clock_seconds": max(1, int(time.monotonic() - started))},
        "denials": denials,
        "effects_exercised": exercised,
        "audit_stream": agentaudit.stream_path(str(contract["task_id"])).relative_to(ROOT).as_posix(),
        "audit_head": agentaudit.head(stream),
        "environment": environment,
        "sandbox_unobserved": unobserved,
        # AGENT ATTRIBUTION (3.56.0): every verification names which runtime produced the change.
        "agent": agent,
        # THE RECEIPT (3.48.0): which contract, over which commits. CI attests this record, so a
        # "verified" status is bound to the exact contract and diff it was measured against.
        "receipt": agentpolicy.receipt(
            contract, os.environ.get("HEADRON_BASE"), _git("rev-parse", "HEAD").stdout.strip()
        ),
    }
    agentaudit.append(stream, "task_finished", {"status": status, "gates": len(rows)})
    return contract, 0 if status in ("verified", "controls_verified") else 1


def main(argv: list[str] | None = None) -> int:
    import argparse

    parser = argparse.ArgumentParser(prog="agentrun.py")
    parser.add_argument(
        "contract", nargs="?", default=str((atlas().get("agent_policy") or {}).get("reference_contract"))
    )
    parser.add_argument(
        "--execute",
        action="store_true",
        help="actually run each resolvable gate; off by default, and a gate that "
        "does not run is recorded as not having run",
    )
    parser.add_argument("--json", action="store_true", help="emit the completed contract")
    args = parser.parse_args(argv)
    record, code = execute_contract(Path(args.contract), args.execute)
    if args.json:
        print(json.dumps(record, indent=2, sort_keys=False))
        return code
    for refusal in record.get("refusals", []):
        print(f"- refused: {refusal}")
    outcome = record.get("outcome")
    if not outcome:
        return code
    workspace = workspace_report()
    print(f"task {record['task_id']}: {record['status']}")
    ledger = atlas().get("agent_failure_modes") or {}
    import knowledge

    for key in record.get("watch") or []:
        print(f"  watch {key}: {' '.join(str((ledger.get(key) or {}).get('tell') or '').split())}")
        for _, move in knowledge.moves_for(key):
            print(f"     do {' '.join(str(move.get('move') or '').split())}")
    for row in outcome["gates"]:
        print(f"  gate {row['gate']:<28} ran={str(row['ran']):<5} exit={row['exit_code']:<4} {row['command']}")
    for denial in outcome["denials"]:
        print(f"  DENIED [{denial['control']}] {denial['reason']}")
    print(
        f"  gates: {sum(1 for r in outcome['gates'] if r['ran'])} of {len(outcome['gates'])} ran "
        f"(mode {outcome['mode']}) — a gate that did not run is not a gate that passed"
    )
    print(
        f"  changed files: {len(outcome['changed_files'])} | budgets used: "
        + ", ".join(f"{k}={v}" for k, v in sorted(outcome["budgets_used"].items()))
    )
    print(
        f"  environment {outcome['environment']['fingerprint'][:12]} | "
        f"audit {outcome['audit_stream']} head {outcome['audit_head'][:12]} "
        f"({len(agentaudit.verify(agentaudit.stream_path(record['task_id']))) or 'chain intact'})"
    )
    # COVERAGE BESIDE THE REFUSAL COUNT: declaring six effects and exercising one, and declaring
    # one and exercising one, print the same nothing without this line.
    print(
        f"  effects declared {', '.join(record.get('effects') or []) or 'none'} | exercised "
        f"{', '.join(outcome['effects_exercised']) or 'none'} "
        f"({len(outcome['effects_exercised'])} of {len(record.get('effects') or [])} declared)"
    )
    print(f"  workspace isolated: {workspace['isolated']}")
    print(
        f"  UNOBSERVED by this runner ({len(outcome['sandbox_unobserved'])} host rows): "
        + ", ".join(outcome["sandbox_unobserved"])
    )
    return code


if __name__ == "__main__":
    sys.exit(main())
