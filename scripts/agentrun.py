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

import functools
import hashlib
import json
import math
import os
import platform
import shlex
import subprocess
import sys
import tempfile
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

import agentaudit
import agenteffects
import agentpolicy
import chiplet
import extension
import gaterunner
import headronlang
import microprogram
from atlascore import ROOT, atlas, changed_paths, diff_names, git_run, resolved_once, route_for

# WORKER ISOLATION (folded in from the isolation module, its only importer). proves: execution subprocesses run
# inside bounded capability profiles; sensitive credentials and ambient tokens are stripped from the
# worker environment; with network denied, every proxy spelling points at a dead port and a known network
# client (curl, wget, ssh, scp, nc), by bare name or by path, is refused before launch; what a check started ends
# with it, a detached process too where the kernel gives a process namespace (`gaterunner.containment`). does_not_prove:
# network isolation (a program that ignores proxy variables, raw sockets, an unlisted binary, a client
# behind `sh -c` or `env` still reaches the network); kernel-level containment. closed_by: isolation_test.py
SENSITIVE_PREFIXES = ("AWS_", "GITHUB_TOKEN", "GH_TOKEN", "NVIDIA_", "GROQ_", "OPENAI_", "ANTHROPIC_")
SENSITIVE_SUFFIXES = ("_KEY", "_TOKEN", "_SECRET", "_PASSWORD", "_PAT", "_APIKEY", "_CREDENTIALS", "_AUTH")
# Every spelling a tool reads for its proxy. With network denied all point at a dead port, and the
# exemption lists are dropped: an inherited NO_PROXY=* would route around the dead proxy.
PROXY_VARS = ("http_proxy", "https_proxy", "all_proxy", "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY")
PROXY_EXEMPT = frozenset({"no_proxy", "NO_PROXY"})
DEAD_PROXY = "http://127.0.0.1:0"
TIMED_OUT, OUTPUT_LIMIT = 124, 125  # what a check the runner stopped is recorded as, whatever it exited with
STEP_SECONDS = 600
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
    timeout_s: float = 600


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


def worker_environment(
    argv: list[str], caps: WorkerCapabilities, extra_env: dict[str, str] | None = None
) -> dict[str, str]:
    """The environment `argv` runs in under these capabilities, or CapabilityViolation if it may not run."""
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
    return env


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="milliseconds")


@dataclass(frozen=True)
class Step:
    """One command asked of a `Budget`: what it did, or why it did not run. Every field is a plain JSON value."""

    argv: list[str]
    ran: bool
    exit_code: int = -1
    why: str = ""  # why it did not run, or why the runner stopped it; "" when it ended by itself
    control: str = ""  # the control that refused it
    stopped: str = ""  # "time" or "output"
    started_at: str = ""
    ended_at: str = ""
    output: str = ""  # the end of stdout and stderr, in the order they were written
    output_bytes: int = 0
    output_sha256: str = ""  # of all the output read, not only the part kept
    containment: str = ""

    @property
    def passed(self) -> bool:
        return self.ran and self.exit_code == 0


class Budget:
    """One contract's limits over every command run for it: the single way a contract's checks are started.

    Each command is asked of the contract's controls first, then gets only what the commands before it left: of
    wall-clock time, counted from when this object was made, and of output, counted while it is written.
    Calls sharing a budget take turns so two cannot spend the same output. A call that reaches either
    limit is stopped there and does not pass. `used` is what was spent, by budget name.
    """

    def __init__(self, contract: dict) -> None:
        self._lock = threading.RLock()
        self.contract = contract
        self.ceilings = agentpolicy.effective_budgets(contract)
        self.used = dict.fromkeys(self.ceilings, 0)
        self._began = time.monotonic()

    def left(self) -> tuple[float, int]:
        """Seconds and output bytes not yet spent, the clock brought up to date in `used`."""
        elapsed = time.monotonic() - self._began
        self.used["wall_clock_seconds"] = math.ceil(elapsed)
        return self.ceilings["wall_clock_seconds"] - elapsed, self.ceilings["output_bytes"] - self.used["output_bytes"]

    def admit(self, argv: list[str]) -> agentpolicy.Verdict:
        """May this command start? THREE VERDICTS, NOT ONE: whether the program is allowed, whether what running it
        DOES is (`git` is an ordinary allowance, `git push` reaches a reader outside), and whether the budgets hold."""
        self.used["tool_calls"] += 1
        self.left()
        for verdict in (
            agentpolicy.command_verdict(self.contract, argv),
            agenteffects.effect_verdict(self.contract, argv),
        ):
            if not verdict.allowed:
                return verdict
        return agentpolicy.budget_verdict(self.contract, self.used)

    def _reserve(self, resources: dict[str, int]) -> agentpolicy.Verdict:
        """Atomically reserve positive consumption on any declared resource axes."""
        if any(type(value) is not int or value < 0 for value in resources.values()):
            return agentpolicy.Verdict(False, "budget", "resource consumption requires nonnegative integers")
        with self._lock:
            projected = dict(self.used)
            for name, value in resources.items():
                projected[name] = int(projected.get(name, 0)) + value
            verdict = agentpolicy.budget_verdict(self.contract, projected)
            if verdict.allowed:
                self.used.update({name: projected[name] for name in resources})
            return verdict

    def observe_context(self, bytes_selected: int) -> agentpolicy.Verdict:
        """Reserve selected context bytes under the shared monotonic task budget."""
        return self._reserve({"context_bytes": bytes_selected})

    def observe_read(self, bytes_read: int, files: int = 1) -> agentpolicy.Verdict:
        """Observe or reserve repository reads under the shared task budget."""
        return self._reserve({"files_read": files, "read_bytes": bytes_read})

    def reserve_compute(self, steps: int) -> agentpolicy.Verdict:
        """Atomically reserve merged chiplet nodes against the parent task."""
        return self._reserve({"compute_steps": steps})

    def compute(self, program: object, units: chiplet.Units) -> chiplet.Run:
        """A chiplet program under what the commands left, and charged to them: computing here is one more call.

        It starts no process, so units with effects are refused; a bad program raises chiplet.Refused, still charged."""
        with self._lock:
            self.used["tool_calls"] += 1
            seconds, output = self.left()
            verdict = agentpolicy.budget_verdict(self.contract, self.used)
            if not verdict.allowed:
                raise chiplet.Refused([verdict.reason])
            limits = chiplet.Budget(
                wall_s=seconds,
                payload_bytes=max(output, 0),
                steps=max(self.ceilings["compute_steps"] - self.used["compute_steps"], 0),
            )

            def reserve(steps: int) -> None:
                result = self.reserve_compute(steps)
                if not result.allowed:
                    raise chiplet.Refused([result.reason])

            done = chiplet.run_program(program, units, limits, reserve=reserve)
            self.used["output_bytes"] += done.output_bytes
            self.left()
            return done

    def run(
        self,
        argv: list[str],
        cwd: Path,
        *,
        execute: bool = True,
        extra_env: dict[str, str] | None = None,
        starting: Callable[[], object] = lambda: None,
    ) -> Step:
        """The command under every limit; with `execute` off, only the verdict on it. It writes nothing itself."""
        with self._lock:
            verdict = self.admit(argv)
            if not verdict.allowed:
                return Step(argv, False, why=verdict.reason, control=verdict.control)
            if not execute:
                return Step(argv, False)
            seconds, output = self.left()
            seconds = min(STEP_SECONDS, max(seconds, 0.001))
            started = _now()
            starting()
            try:
                env = worker_environment(argv, WorkerCapabilities(), extra_env)
                done = gaterunner.capture(
                    argv, cwd=cwd, timeout=seconds, env=env, merge=True, contain=True, max_output=max(output, 0)
                )
            except CapabilityViolation as err:
                return Step(argv, False, why=str(err), control="worker_isolation")
            except OSError as err:  # not installed, or not executable: it did not run, and the step says why
                return Step(argv, False, why=f"{argv[0]}: {err.strerror or type(err).__name__}")
            self.used["output_bytes"] += done.output_bytes
            self.left()
            code, why = {
                "time": (TIMED_OUT, f"stopped after {seconds:.0f} seconds, the time it had left"),
                "output": (OUTPUT_LIMIT, f"stopped past {output} bytes of output, what it had left"),
            }.get(done.stopped, (done.returncode, ""))
            return Step(
                argv,
                True,
                code,
                why,
                stopped=done.stopped,
                started_at=started,
                ended_at=_now(),
                output=done.stdout,
                output_bytes=done.output_bytes,
                output_sha256=done.output_sha256[0],
                containment=gaterunner.containment(),
            )


def workspace_report() -> dict:
    """The one sandbox row this process can answer for: where it writes, and whether that is isolated.

    Named by `agent_policy/sandbox_requirements/workspace_lifetime/observed_by`, so the contract
    refuses if this function is renamed or deleted — a row observed by nothing is the blind spot
    the list exists to make unrepresentable.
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
    head = git_run(ROOT, "rev-parse", "HEAD")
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
    budget: Budget,
    *,
    incremental: bool = False,
    cached_nodes: dict | None = None,
) -> list[dict]:
    """One row per PLANNED gate, including every one that did not run and why.

    `execute` is off by default. A runner that shells out on every pull request would make this
    gate depend on 35 toolchains being present; with it off the rows still say what WOULD run,
    which is the part that rots. An absent tool is reported, never skipped.

    `budget` bounds the run: a gate it stops ran and did not pass, and its row says which limit stopped it.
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
            begun = {"gate": gate, "argv": agentaudit.digest(argv)}
            step = budget.run(
                argv,
                ROOT,
                execute=execute,
                starting=functools.partial(agentaudit.append, stream, "command_started", begun),
            )
            row.update({"ran": step.ran, "exit_code": step.exit_code})
            if step.control:
                # THE CONTROL TRAVELS WITH THE ROW. It used to be re-attached downstream by matching
                # the word "refused:" and labelling every one `narrow_tools` — a denial attributed
                # by RENDERING, which was right while there was one refusing control and wrong the
                # moment there were two (code-quality §3).
                row.update({"command": f"refused: {step.why}", "control": step.control})
                agentaudit.append(stream, "policy_denied", {"gate": gate, "reason": step.why})
            elif step.ran:
                output = {"sha256": step.output_sha256, "bytes": step.output_bytes}
                finished = {"gate": gate, "exit_code": step.exit_code, "output": output}
                if step.stopped:
                    row["stopped"] = finished["stopped"] = step.stopped
                agentaudit.append(stream, "command_finished", finished)
                if step.passed:
                    crosscache.put_cached_node(
                        agentpolicy.contract_hash(contract), gate, obligations.tree(ROOT), row, command=argv
                    )
            elif step.why:
                row["command"] = f"unrunnable: {step.why}"
        agentaudit.append(stream, "gate_result", {k: row[k] for k in ("gate", "ran", "exit_code")})
        rows.append(row)
    for name in contract.get("invariants") or []:  # each reads the repository and runs nothing, so none is a tool call
        row = {"gate": name, "ran": False, "exit_code": -1}
        row["command"] = obligations.invariant_check(name, contract)
        if execute:
            held = microprogram.run(name, {"root": str(ROOT), "base": contract.get("base_commit")})
            row |= {"ran": True, "exit_code": 0 if held.status == "ok" else 1}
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
    runner = extension.load("parts")
    if execute and contract.get("ensure") and not runner:
        return {"refusals": ["contract.ensure: this build reads a condition and cannot hold one, so nothing ran"]}, 2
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
    budget, began_ns = Budget(contract), time.time_ns()
    rows = run_gates(contract, stream, execute, budget, incremental=incremental, cached_nodes=cached_nodes)
    if execute:
        for text, holds, seen in runner.hold(contract, ROOT, began_ns) if runner else ():
            code = -1 if holds is None else int(not holds)
            row = {"gate": f"ensure {text}", "ran": holds is not None, "exit_code": code}
            rows.append({**row, "command": f"condition: {seen}"})
    else:
        rows += [
            {"gate": f"ensure {text}", "ran": False, "exit_code": -1, "command": "condition: read after the gates run"}
            for text in contract.get("ensure") or []
        ]
    touched = changed_files()
    exercised = sorted(
        {
            e
            for row in rows
            if not str(row["command"]).startswith(("unrunnable:", "refused:", "condition:"))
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
    held = gaterunner.containment()
    if held != gaterunner.NAMESPACE:
        unobserved = sorted([*unobserved, "processes"])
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
        "budgets_used": budget.used,
        "containment": held,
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
        print(
            f"  gate {row['gate']:<28} ran={str(row['ran']):<5} exit={row['exit_code']:<4} {row['command']}"
            + (f"  stopped: its {row['stopped']} budget was spent" if "stopped" in row else "")
        )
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
    print(f"  workspace isolated: {workspace['isolated']} | a check's processes held by: {outcome['containment']}")
    print(
        f"  UNOBSERVED by this runner ({len(outcome['sandbox_unobserved'])} host rows): "
        + ", ".join(outcome["sandbox_unobserved"])
    )
    return code


if __name__ == "__main__":
    sys.exit(main())
