#!/usr/bin/env python3
"""Run the declared checks and return a verdict on their exit codes.

FAIL exits 1; NOT RUN exits 2; PASS exits 0. REUSED is a prior passing result
for matching inputs and environment; --fresh reruns it. Read-only gates run
concurrently with separate state homes; mutating gates run alone afterward.

  python scripts/verify.py [--json] [--changed] [--change CLASS] [--fresh] [--jobs N] [--receipt PATH] [--push]

RECEIPT (receipt v1). --receipt PATH writes this run as a receipt (scripts/receipt.py, tools/receipt.schema.json):
the same rows, one mapping to a verdict, plus the policy pinned to the base commit. The PR head's policy must
equal the base's or the receipt FAILs. A receipt needs the whole done set, so --changed is refused with it.
"""

from __future__ import annotations

import atexit
import fnmatch
import hashlib
import json
import multiprocessing
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import IO, Any

import atomicfile
import impact
import receipt
import refusal
import resilience
from atlascore import ROOT, atlas, changed_paths, diff_names, text_of
from localtools import dependency_digest as _dependency_digest
from localtools import find_tool, program_identity
from mind_verifier import appended_gates, finish_verify_receipt, policy_of
from presentation import colors, heading, print_row
from shardtree import drop_trees, pinned, shard_trees
from verifyinputs import _digest, _input_names, input_digest, is_atlas_checkout, target_tree, undecided_exit

TIMEOUT = 900  # seconds; a gate record's `timeout_ms` overrides it for that gate alone
# A cap leaves capacity for the gates themselves: more Python launchers than this only contend.
DEFAULT_JOBS = min(multiprocessing.cpu_count() or 4, 8)
SELF_REPORT = ("COVERAGE", "SCOPE", "tests:", "caps:", "install footprint", "passed,", "Headron Software contract")
EVIDENCE_SCHEMA = 4  # 4: every row carries its own proof scope; a schema-3 store re-measures once
# A GATE'S OUTPUT IS READ BOUNDED (3.54.x): branchstate's runner learned this at 45 GB and a killed landing;
# this one still held every byte in a pipe. The head carries the self-report, the tail carries the verdict.
HEAD_BYTES, TAIL_BYTES = 64 << 10, 256 << 10


def _tool(argv: list[str]) -> str:
    """The program a gate runs: `python -m pytest` is pytest, `pytest` is pytest."""
    return argv[2] if len(argv) > 2 and argv[0] == "python" and argv[1] == "-m" else argv[0]


def _bounded_read(stream: IO[bytes]) -> tuple[str, int]:
    """One spooled stream as (head and tail, bytes written)."""
    size = stream.seek(0, 2)
    stream.seek(0)
    if size <= HEAD_BYTES + TAIL_BYTES:
        return stream.read().decode(errors="replace"), size
    head = stream.read(HEAD_BYTES).decode(errors="replace")
    stream.seek(size - TAIL_BYTES)
    cut = f"\n[verify: {size - HEAD_BYTES - TAIL_BYTES} bytes of output not read]\n"
    return head + cut + stream.read().decode(errors="replace"), size


def _bounded_run(argv: list[str], cwd: Path, env: dict | None = None, timeout: float = 0) -> tuple[int, str, int]:
    """Run one gate with its output in files: (exit code, stdout then stderr bounded, bytes written).

    TWO FILES, NOT ONE: merged, a buffered stdout flushed at exit AFTER the traceback, and the cause stopped
    being the last line. stdout then stderr keeps the order the verdict reader was proven on."""
    with tempfile.TemporaryFile() as out, tempfile.TemporaryFile() as err:
        fds = {"stdin": subprocess.DEVNULL, "stdout": out, "stderr": err}  # no stdin: a gate reading it would hang
        done = subprocess.run(argv, cwd=cwd, timeout=timeout or TIMEOUT, check=False, env=env or _gate_env(), **fds)  # noqa: S603
        (said, said_bytes), (cried, cried_bytes) = _bounded_read(out), _bounded_read(err)
        return done.returncode, said + cried, said_bytes + cried_bytes


def gate_inputs(gate: dict) -> list[str] | None:
    """The paths a gate's verdict depends on, or None. A bad declaration is None: it falls back to the whole tree.

    A pattern matches with fnmatch, so `*.py` reaches into every directory. A gate that names no inputs keeps
    the whole-tree proof; only a declared list may skip a changed file, and only the one it names.
    """
    raw = gate.get("inputs")
    if isinstance(raw, list) and raw and all(isinstance(p, str) and p for p in raw):
        return raw
    return None


def proof_scope(gate: dict, tree: str, root: Path = ROOT, scoped: bool = True) -> str:
    """What a PASS of this gate is a fact about: its declared inputs, else the whole tree.

    `scoped=False` is the strict whole-tree proof a landing reads, so an input list never weakens it.
    """
    patterns = gate_inputs(gate) if scoped else None
    if patterns is None:
        return f"tree:{tree}"
    names = [
        n
        for n in _input_names(root)
        if any(fnmatch.fnmatchcase(n.decode("utf-8", "surrogateescape"), p) for p in patterns)
    ]
    return f"inputs:{_digest(root, names)}"


def gate_key(gate: dict, root: Path = ROOT) -> str | None:
    """A gate's identity for reuse: id, argv, mutates, and the environment its program resolves in.
    None when the program is a shim (localtools.program_identity): nothing is REUSED or written under it.

    WHY (3.47.0). Byte-identical inputs on another interpreter or with an upgraded tool are a new
    measurement, so evidence from one environment is never REUSED in another; it is re-run instead.

    WHY (3.60.0). The lock file digest: a gate that passes on one dependency set may fail on another.

    WHY `env` IS DECLARED, NEVER os.environ. A gate's `env` names the variables that change what it
    measures: ATLAS_SHARD runs half the suite, and that half's PASS must not stand for the whole. The whole
    environment would hold the session id, suite pid and per-run home, so no gate would ever be REUSED.

    WHY THE RUNNING INTERPRETER. run_gate runs "python" as sys.executable, so that program is the identity,
    not whatever `which python` finds, and sys.prefix tells two venvs on one base interpreter apart."""
    program = str((gate.get("argv") or [""])[0])
    identity = _program_identity(sys.executable if program == "python" else find_tool(program, root) or program)
    if identity is None:
        return None
    seen = {
        "id": gate.get("id"),
        "argv": gate.get("argv"),
        "mutates": bool(gate.get("mutates")),
        "python": sys.version,
        "platform": sys.platform,
        "machine": os.uname().machine if hasattr(os, "uname") else "",
        "program": identity,
        "prefix": sys.prefix,
        "env": {name: os.environ.get(name) for name in gate.get("env") or []},
        "deps": _dependency_digest(root),
        # ONLY WHEN DECLARED: a key every gate carried would re-run every gate once for no change in what it measures.
        **({"shards": gate["shards"]} if gate.get("shards") else {}),
    }
    return hashlib.sha256(json.dumps(seen, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def _program_identity(name: str) -> str | None:
    """What runs as name (localtools.program_identity): "missing" when nothing resolves, None for a shim."""
    found = shutil.which(name)
    return program_identity(found) if found else "missing"


def _evidence_path():
    from safeedit import _git_path  # noqa: PLC0415

    return _git_path("headron-fast-evidence.json")


def reuse_evidence(gates: list[dict], tree: str, root: Path = ROOT, scoped: bool = True) -> dict[str, dict]:
    """Return PASS rows matching scoped inputs, or the whole measured tree for a landing."""
    try:
        saved = json.loads(text_of(_evidence_path()))
    except (OSError, json.JSONDecodeError):
        return {}
    rows = saved.get("rows") if isinstance(saved, dict) and saved.get("schema") == EVIDENCE_SCHEMA else None
    keys = {key: g for g in gates if (key := gate_key(g, root))}
    if not isinstance(rows, dict):
        return {}
    return {
        k: r
        for k, r in rows.items()
        if k in keys
        and isinstance(r, dict)
        and r.get("verdict") == "PASS"
        and r.get("argv") == keys[k].get("argv")
        and (
            r.get("scope") == proof_scope(keys[k], tree, root, scoped)
            or (not scoped and r.get("measured_tree") == tree)
        )
    }


def write_evidence(passed: Mapping[str, dict] | Mapping[str | None, dict]) -> None:
    """The PASS rows, each carrying its proof scope; bounded by the done set, never by runs.

    A FAIL never becomes proof, nor does an unkeyed gate (a shim's program has no stable identity).
    """
    rows = {k: r for k, r in passed.items() if k is not None}
    target = _evidence_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    atomicfile.write_text(target, json.dumps({"schema": EVIDENCE_SCHEMA, "rows": rows}, indent=1) + "\n")


SLOT_WAIT_RAN_OUT = "queue wait ran out for the machine slot"


def _machine_slot(gate: dict, env: dict | None):
    """The slot a planted-suite gate holds, None when not needed or inherited; SystemExit past the queue wait."""
    if not any("atlas_test" in str(part) for part in gate["argv"]):
        return None
    held = __import__("slot").take(f"verify {gate['id']}", wait=float(os.environ.get("HEADRON_SLOT_WAIT", "3600")))
    if env is not None and "HEADRON_SLOT_HELD" in os.environ:
        env["HEADRON_SLOT_HELD"] = os.environ["HEADRON_SLOT_HELD"]
    return held


def run_sharded(gate: dict, cwd: Path = ROOT, env: dict | None = None) -> dict:
    """Run a gate once per declared shard, ALL AT ONCE (shardtree.py), each under the gate's budget, under ONE slot.

    MEASURED at 3.66.1: planted_suite ran 878.6 s of the 900 s budget as one process; the cap stays. Every shard
    runs; PASS only when every one passed, and each that did not is named. Impact and onboard call run_gate."""
    if not gate.get("shards"):
        return run_gate(gate, cwd, env)
    ((name, values),) = gate["shards"].items()
    one = {key: value for key, value in gate.items() if key != "shards"}
    try:  # ONE slot for the whole fan-out: no other suite takes the machine while the shards run
        _held = None if one.get("mutates") and os.environ.get("HEADRON_READ_ONLY") else _machine_slot(one, env)  # noqa: F841
    except SystemExit:
        return _gate_row(gate) | {"verdict": "NOT RUN", "why": SLOT_WAIT_RAN_OUT, "reason_code": "slot_wait_timeout"}
    base = dict(os.environ if env is None else env) | {k: v for k, v in os.environ.items() if k == "HEADRON_SLOT_HELD"}
    isolate = bool(one.get("mutates")) and not os.environ.get("HEADRON_READ_ONLY")
    trees, began = shard_trees(cwd, len(values)) if isolate else [cwd] * len(values), time.monotonic()

    def shard(tree: Path, value: str) -> dict:
        return run_gate(one, tree, base | {name: value} | (pinned(tree, base) if isolate else {}))

    try:
        with ThreadPoolExecutor(max_workers=len(values)) as pool:
            rows = list(pool.map(shard, trees, values))
    finally:
        if isolate:
            drop_trees(cwd, trees)
    pairs = list(zip(values, rows, strict=True))
    said = [f"{name}={v} {r.get('seconds', 0)}s: {x}" for v, r in pairs for x in r.get("self_report") or []]
    bad = sorted((r["verdict"] != "FAIL", k) for k, (_, r) in enumerate(pairs) if r["verdict"] != "PASS")
    last = rows[bad[0][1]] if bad else rows[-1]
    why = "; ".join(f"{name}={values[k]}: {rows[k].get('why')}" for _, k in bad)[:240]
    total = {key: sum(r.get(key, 0) for r in rows) for key in ("calls", "output_bytes")}
    each = "at once: " + ", ".join(f"{name}={v} {r.get('seconds', 0)}s" for v, r in pairs)
    seconds = round(time.monotonic() - began, 1)
    return last | total | {"seconds": seconds, "self_report": [each, *said], "why": why}


def _gate_row(gate: dict) -> dict:
    return {
        "id": gate["id"],
        "argv": gate["argv"],
        "mutates": bool(gate.get("mutates")),
        # CARRIED ONTO THE ROW so --json records it too: a machine-dependent PASS is a LOCAL pass, and
        # a consumer reading the record must be able to tell those apart without re-reading atlas.yaml.
        "machine_dependent": bool(gate.get("machine_dependent")),
    }


def run_gate(gate: dict, cwd: Path = ROOT, env: dict | None = None) -> dict:
    argv = [sys.executable if gate["argv"][0] == "python" else gate["argv"][0], *gate["argv"][1:]]
    row = _gate_row(gate)
    if row["mutates"] and os.environ.get("HEADRON_READ_ONLY"):
        return row | {"verdict": "NOT RUN", "why": "mutating gate under HEADRON_READ_ONLY", "reason_code": "read_only"}
    if not (tool := find_tool(argv[0], cwd)):
        return row | {"verdict": "NOT RUN", "why": f"{argv[0]} is not installed here", "reason_code": "missing_tool"}
    # THE QUEUE WAIT IS NOT THE GATE'S TIME: taken before the timed run; the suite inherits HEADRON_SLOT_HELD.
    try:
        _held = _machine_slot(gate, env)  # noqa: F841 — held to return, past the timed run
    except SystemExit:
        return row | {"verdict": "NOT RUN", "why": SLOT_WAIT_RAN_OUT, "reason_code": "slot_wait_timeout"}
    raw = gate.get("timeout_ms")  # the record's own budget, else TIMEOUT; declcheck refuses any bad value
    budget = raw / 1000 if isinstance(raw, int) and not isinstance(raw, bool) and raw > 0 else TIMEOUT
    start = time.monotonic()
    try:
        returncode, text, size = _bounded_run([tool, *argv[1:]], cwd, env, budget)
    except subprocess.TimeoutExpired:
        # NO VERDICT, NOT A FAIL: an overrun under load says nothing about the change. branchstate already
        # read it NOT RUN; FAIL here blamed the change and fed learn() a cause that was the machine's.
        return row | {
            "verdict": "NOT RUN",
            "why": f"timed out after {budget:g}s",
            "seconds": budget,
            "timeout_ms": round(budget * 1000),
            "reason_code": "timeout",
        }
    except OSError as exc:
        return row | {"verdict": "NOT RUN", "why": f"could not start {tool}: {exc}", "reason_code": "spawn_error"}
    lines = [ln for ln in text.splitlines() if ln.strip()]
    if returncode == 75:  # atlas_test.BUSY: the machine holds another suite — not run, holder named
        return row | {"verdict": "NOT RUN", "why": (lines[-1] if lines else "busy")[:200], "reason_code": "busy"}
    # COULD NOT DECIDE IS NOT DECIDED NO: enforce.py read pytest's exit 5 ("no tests collected") as
    # undecided, and this runner called the same exit a FAIL, so a consumer with no tests could never pass.
    undecided = undecided_exit(_tool(gate["argv"]), returncode)
    if undecided:
        return row | {
            "verdict": "NOT RUN",
            "exit": returncode,
            "why": f"{_tool(gate['argv'])} exited {returncode} and decided nothing: {undecided}"[:200],
            "reason_code": "undecided",
        }
    said = [ln.strip() for ln in lines if any(k in ln for k in SELF_REPORT)]
    return row | {
        "verdict": "PASS" if returncode == 0 else "FAIL",
        "exit": returncode,
        "seconds": round(time.monotonic() - start, 1),
        "self_report": said[:3],
        "output_bytes": size,
        "calls": 1,
        "why": "" if returncode == 0 else (refusal.cause(lines)[:160] or f"exited {returncode}"),
        **({} if returncode == 0 else refusal.record(gate["argv"], lines, cwd)),
    }


def _jobs(argv: list[str]) -> int:
    """Read --jobs N; a zero or malformed worker count refuses before any gate runs."""
    values = [arg.split("=", 1)[1] for arg in argv if arg.startswith("--jobs=")]
    if "--jobs" in argv:
        pos = argv.index("--jobs") + 1
        if pos == len(argv) or argv[pos].startswith("--"):
            raise SystemExit("verify: --jobs requires a positive integer")
        values.append(argv[pos])
    if len(values) > 1:
        raise SystemExit("verify: --jobs may be supplied once")
    try:
        jobs = int(values[0]) if values else DEFAULT_JOBS
    except ValueError as error:
        raise SystemExit("verify: --jobs requires a positive integer") from error
    if jobs < 1:
        raise SystemExit("verify: --jobs requires a positive integer")
    return jobs


def gate_dependencies(gates: list[dict]) -> dict[str, tuple[str, ...]]:
    """Validate the declared gate DAG and return each gate's prerequisite IDs."""
    ids = [str(gate.get("id") or "") for gate in gates]
    if not all(ids) or len(ids) != len(set(ids)):
        raise ValueError("done_set gate ids must be non-empty and unique")
    known = set(ids)
    dependencies: dict[str, tuple[str, ...]] = {}
    for gate in gates:
        gate_id = str(gate["id"])
        raw = gate.get("depends_on") or []
        if not isinstance(raw, list) or not all(isinstance(dep, str) and dep for dep in raw):
            raise ValueError(f"gate {gate_id!r} depends_on must be a list of non-empty gate ids")
        if len(raw) != len(set(raw)):
            raise ValueError(f"gate {gate_id!r} names a prerequisite more than once")
        absent = set(raw) - known
        if absent:
            raise ValueError(f"gate {gate_id!r} depends on undeclared gate {sorted(absent)[0]!r}")
        if gate_id in raw:
            raise ValueError(f"gate {gate_id!r} depends on itself")
        dependencies[gate_id] = tuple(raw)
    pending = {gate_id: set(deps) for gate_id, deps in dependencies.items()}
    while pending:
        ready = {gate_id for gate_id, deps in pending.items() if not deps}
        if not ready:
            raise ValueError(f"done_set gate dependency cycle: {', '.join(sorted(pending))}")
        for gate_id in ready:
            pending.pop(gate_id)
        for deps in pending.values():
            deps.difference_update(ready)
    return dependencies


def run_declared_gates(
    gates: list[dict],
    cwd: Path,
    jobs: int,
    completed: dict[str, dict] | None = None,
    on_row: Callable[[dict], None] | None = None,
) -> list[dict]:
    """Run dependency-ready readers concurrently and retain pruned descendants as NOT RUN rows.

    Mutators remain exclusive: every ready reader drains before one starts, and each ready mutator
    runs alone. A blocked descendant is visible rather than silently omitted from the verdict.
    """
    dependencies = gate_dependencies(gates)
    rows: dict[int, dict] = {
        index: completed[str(gate["id"])]
        for index, gate in enumerate(gates)
        if completed and str(gate["id"]) in completed
    }
    if on_row and completed:
        for index in sorted(rows):
            on_row(rows[index])
    pending = set(range(len(gates))) - set(rows)
    ids = {str(gate["id"]): index for index, gate in enumerate(gates)}
    while pending:
        blocked = [
            index
            for index in pending
            if any(
                rows[ids[dep]]["verdict"] not in ("PASS", "REUSED")
                for dep in dependencies[str(gates[index]["id"])]
                if ids[dep] in rows
            )
        ]
        for index in blocked:
            gate = gates[index]
            dependency = next(
                dep
                for dep in dependencies[str(gate["id"])]
                if ids[dep] in rows and rows[ids[dep]]["verdict"] not in ("PASS", "REUSED")
            )
            rows[index] = {
                "id": gate["id"],
                "argv": gate["argv"],
                "mutates": bool(gate.get("mutates")),
                "machine_dependent": bool(gate.get("machine_dependent")),
                "verdict": "NOT RUN",
                "why": f"pruned: prerequisite {dependency} was {rows[ids[dependency]]['verdict']}",
            }
            pending.remove(index)
            if on_row:
                on_row(rows[index])
        if blocked:
            # A newly pruned row can itself be a prerequisite. Propagate the explicit NOT RUN
            # result before looking for runnable descendants in the remaining DAG.
            continue
        ready = [
            index
            for index in pending
            if all(
                ids[dep] in rows and rows[ids[dep]]["verdict"] in ("PASS", "REUSED")
                for dep in dependencies[str(gates[index]["id"])]
            )
        ]
        readers = [index for index in ready if not gates[index].get("mutates")]
        if readers:
            with ThreadPoolExecutor(max_workers=min(jobs, len(readers))) as pool:
                futures = {}
                for r_idx, index in enumerate(readers):
                    if r_idx > 0 and jobs > 1:
                        resilience.space(0.008)
                    fut = pool.submit(run_sharded, gates[index], cwd, _gate_env(f"{index}-{gates[index]['id']}"))
                    futures[fut] = index
                for future in as_completed(futures):
                    index = futures[future]
                    row = future.result()
                    rows[index] = row
                    pending.remove(index)
                    if on_row:
                        on_row(row)
            continue
        if ready:
            index = ready[0]
            rows[index] = run_sharded(gates[index], cwd, _gate_env(f"{index}-{gates[index]['id']}"))
            pending.remove(index)
            if on_row:
                on_row(rows[index])
            continue
        raise AssertionError("validated gate dependency DAG had no runnable gate")
    return [rows[index] for index in range(len(gates))]


def verdict_code(rows: list[dict]) -> int:
    """1 on any FAIL; 2 when nothing failed but something did not run; 0 only when every gate PASSED."""
    return {"PASS": 0, "FAIL": 1, "NOT RUN": 2}[
        receipt.verdict_of([receipt.check_state(r.get("verdict")) for r in rows])
    ]


def changed_gates(change_class: str = "source_change") -> list[dict]:
    """The fast loop (3.20.0): each CHANGED file's own gates, plus the contract — seconds, not minutes, so it
    runs after every edit instead of once at the end, when a wrong turn is already several edits deep."""
    from agentpolicy import required_gates  # noqa: PLC0415
    from gateplace import gate_record  # noqa: PLC0415

    files = [f for f in changed_paths(ROOT) if (ROOT / f).is_file()]
    policy = atlas().get("verification_policy") or {}
    rows = [{"id": "contract", "argv": ["python", "scripts/atlas.py", "check"], "mutates": False}]
    lint = next((g["argv"] for g in policy.get("done_set") or [] if g["id"] == "lint"), None)
    py = [f for f in files if f.endswith(".py")]
    if lint and py:  # the done set's own linter, narrowed from the tree to the changed files
        # --force-exclude: named files would otherwise bypass the configured excludes the tree-wide run honours
        rows.append({"id": "lint:changed", "argv": [*lint[:-1], "--force-exclude", *py], "mutates": False})
    for path in files:
        for gate in (g for g in required_gates({"change_class": change_class}) if g in (policy.get("fast_loop") or [])):
            argv = gate_record(path, gate).get("argv") or []
            if argv and argv[-1] == path:  # per-file only: a whole-suite runner belongs to the full verify
                rows.append({"id": f"{gate}:{path}", "argv": argv, "mutates": False})
    return rows


def record(rows: list[dict], tally: dict, code: int) -> dict:
    """The `--json` record, ONE PRODUCER: frozen as tools/atlas-output.schema.json $defs/verify, and atlas_test
    asserts real rows against it without running verify inside the suite verify itself runs."""
    from runtime import resolve  # noqa: PLC0415

    properties = json.loads(text_of(ROOT / "tools/atlas-output.schema.json"))["$defs"]["verify"]["properties"]
    fields = properties["rows"]["items"]["properties"]
    published = []
    for row in rows:
        public = {key: row[key] for key in fields if key in row}
        public["argv"] = row.get("argv") or []
        public.setdefault("mutates", False)
        public.setdefault("machine_dependent", False)
        public.setdefault("why", "")
        published.append(public)
    return {
        "schema": 1,
        "command": "verify",
        "atlas_version": str(atlas().get("version")),
        "rows": published,
        "tally": tally,
        "exit": code,
        "agent": resolve(),
    }


def unpushed_row() -> dict:
    """THE SESSION-END GATE HOLDS THE LANE BOUND (3.47.0). branchstate printed every breach and exited 1,
    and nothing that ends a session read that exit: fifteen lanes held unpushed work, several past forty
    hours against a two-hour bound. `verify` IS the done hook, so a breach is a FAIL row here, never a print.
    Machine dependent by nature: it reads this clone's refs, which no other machine has."""
    from branchstate import unpushed_errors  # noqa: PLC0415

    problems = unpushed_errors()
    return {
        "id": "unpushed_bound",
        "argv": ["python", "scripts/branchstate.py"],
        "mutates": False,
        "machine_dependent": True,
        "verdict": "FAIL" if problems else "PASS",
        "calls": 1,
        "why": f"{len(problems)} breach(es), first: {problems[0]}"[:160] if problems else "",
    }


def hooks_row(root: Path | None = None) -> dict:
    """THE HOOKS ARE ACTIVE OR THIS ROW SAYS SO. `.githooks/pre-push` refuses a bare lane push and
    the tracked pre-commit runs the fast rungs, but git reads them only when core.hooksPath names that
    directory. Unset, a bare push passes silently in this clone. A missing hook or a non-executable one is
    the same silence, so both are FAIL. Machine dependent: the setting is per clone, shared by its worktrees."""
    root = root or Path.cwd()
    configured = subprocess.run(
        ["git", "-C", str(root), "config", "--get", "core.hooksPath"],
        capture_output=True,
        text=True,
        check=False,
        timeout=60,
    ).stdout.strip()
    problems = [] if configured == ".githooks" else [f"core.hooksPath is {configured or 'unset'}, not .githooks"]
    problems += [
        f"{name} is missing or not executable"
        for name in ("pre-push", "pre-commit")
        if not (root / ".githooks" / name).is_file() or not os.access(root / ".githooks" / name, os.X_OK)
    ]
    return {
        "id": "hooks_active",
        "argv": ["git", "config", "--get", "core.hooksPath"],
        "mutates": False,
        "machine_dependent": True,
        "verdict": "FAIL" if problems else "PASS",
        "calls": 1,
        "why": (
            (" ; ".join(problems) + " — activate with: git config core.hooksPath .githooks")
            if problems
            else "core.hooksPath is .githooks; pre-push and pre-commit are executable"
        )[:160],
    }


def upstream_row() -> dict:
    """THE UPSTREAM COUNT (3.53.0): the lane bound's other direction, commits on the default branch this
    lane lacks. No origin ref is NOT RUN; the count read is printed on every verdict, a pass included."""
    from atlascore import atlas as _atlas  # noqa: PLC0415
    from upstream import upstream_errors  # noqa: PLC0415

    problems, count = upstream_errors(Path.cwd(), _atlas().get("branch_policy") or {})
    return {
        "id": "upstream_bound",
        "argv": ["python", "scripts/upstream.py"],
        "mutates": False,
        "machine_dependent": True,
        "verdict": "FAIL" if problems else "NOT RUN" if count is None else "PASS",
        "calls": 1,
        "why": (problems[0] if problems else f"upstream count {count}, from the last fetch")[:160],
    }


def consumer_files(tree: Path, base: str | None = None) -> tuple[list[str], str]:
    """The consumer's change: commits past a base (or the remote default), plus everything uncommitted.
    ("", reason) on a diff git could not answer, which the caller turns into a NOT RUN row."""
    bases = (
        (base,)
        if base
        else ("origin/HEAD", f"origin/{(atlas().get('branch_policy') or {}).get('default_base') or 'main'}")
    )
    for ref in bases:
        try:
            committed = diff_names(tree, f"{ref}...HEAD")
        except ValueError:
            continue
        return sorted({*committed, *changed_paths(tree, expand_untracked=True)}), ""
    return sorted(changed_paths(tree, expand_untracked=True)), (
        f"cannot diff base {base!r}; choose an existing commit with --base <ref>"
        if base
        else "no origin/HEAD or default base to diff against; fetch origin or use --base <ref> "
        "(for local uncommitted changes against the current commit: --base HEAD)"
    )


def consumer_rows(tree: Path, base: str | None = None, change_class: str = "source_change") -> list[dict]:
    """Run each gate the atlas routes for the consumer's changed files, IN the consumer's tree.
    A declared `none` (absent) is no row; an undeclared, unplaced or unroutable gate is NOT RUN, never skipped."""
    from consumergates import consumer_records  # noqa: PLC0415
    from dirscope import consumer_pin  # noqa: PLC0415

    files, unknown = consumer_files(tree, base)
    if not files:  # ONE ROW: the missing base and the empty change were two rows for one gate, counted twice
        why = "; ".join(w for w in (unknown, f"no changed file in {tree}") if w)
        return [{"id": "changed_files", "argv": [], "verdict": "NOT RUN", "why": why}]
    rows: list[dict] = [{"id": "changed_files", "argv": [], "verdict": "NOT RUN", "why": unknown}] if unknown else []
    ran: dict[tuple[tuple[str, ...], str], dict] = {}
    for rec in consumer_records(tree, files, consumer_pin() or change_class, base):
        argv, name, home = rec.get("argv"), f"{rec.get('gate')}:{rec['path']}", str(rec.get("cwd") or ".")
        if rec.get("state") == "runnable" and argv:
            key = (tuple(argv), home)
            if key in ran:
                row = ran[key]
                row["duplicate_checks_avoided"] = row.get("duplicate_checks_avoided", 0) + 1
                continue
            ran[key] = run_gate({"id": name, "argv": argv}, cwd=tree / home)
            rows.append(ran[key])
        elif rec.get("state") not in ("runnable", "absent"):
            rows.append(
                {"id": name, "argv": argv, "verdict": "NOT RUN", "why": str(rec.get("why") or rec.get("state"))}
            )
    return rows


def _store(tree: Path, name: str) -> Path:
    """A runtime record inside `tree`'s own git dir, never tracked."""
    done = subprocess.run(
        ["git", "rev-parse", "--path-format=absolute", "--git-path", name],
        cwd=tree,
        capture_output=True,
        text=True,
        check=False,
        timeout=600,
    )
    return Path(done.stdout.strip())


LESSONS_CAP = 200  # distinct causes kept; the store grows by cause, never by run — bounded, per unbounded-growth


def learn(rows: list[dict]) -> list[str]:
    """Count each failing cause across runs; return the causes seen twice or more — the second time is a rule."""
    from safeedit import _git_path  # noqa: PLC0415

    store = _git_path("headron-lessons.json")
    # ONE COUNT PER CAUSE PER RUN: twelve files failing one gate for one reason is one lesson; a new number is no new cause.
    failed = [r for r in rows if r["verdict"] == "FAIL"]
    seen = {f"{r['id'].split(':')[0]} :: {re.sub(r'[0-9]+', 'N', r.get('why', ''))[:90]}" for r in failed}

    def _update_lessons() -> dict[str, int]:
        try:
            raw_lessons = json.loads(text_of(store)) if store.is_file() else {}
            data = raw_lessons if isinstance(raw_lessons, dict) else {}
        except (OSError, json.JSONDecodeError):
            # A killed run's truncated write resets the count, never the run: a crash here loses the verdict (3.56.0).
            data = {}
        for key in seen:
            data[key] = data.get(key, 0) + 1
        return dict(sorted(data.items(), key=lambda kv: -kv[1])[:LESSONS_CAP])

    if not os.environ.get("HEADRON_READ_ONLY"):  # the MCP route reads; a NOT RUN suite must not count as a lesson
        with atomicfile.locked(store.with_name(store.name + ".lock")):
            lessons = _update_lessons()
            atomicfile.write_text(store, json.dumps(lessons, indent=1))
    else:
        lessons = _update_lessons()
    return [k for k in seen if lessons[k] >= 2]


def _flag_value(argv: list[str], flag: str, err: str) -> str | None:
    val = next((arg.split("=", 1)[1] for arg in argv if arg.startswith(f"{flag}=")), None)
    if flag in argv:
        pos = argv.index(flag) + 1
        if pos == len(argv) or argv[pos].startswith("--"):
            raise SystemExit(err)
        val = argv[pos]
    return val


def _parse_base(argv: list[str]) -> str | None:
    """Optional `--base <ref>` / `--base=<ref>` for consumer trees without origin (folded from product-readiness)."""
    return _flag_value(argv, "--base", "verify: --base requires an existing commit or ref")


def _parse_change(argv: list[str]) -> str | None:
    """Optional `--change <class>` / `--change=<class>` for targeted change verification."""
    change = _flag_value(argv, "--change", "verify: --change requires a change class name")
    if change:
        declared = (atlas().get("verification_policy") or {}).get("profiles") or {}
        if change not in declared:
            raise SystemExit(f"verify: unknown change class {change!r}; choose from {sorted(declared.keys())}")
    return change


def _receipt_path(argv: list[str]) -> Path | None:
    """Optional `--receipt <path>` / `--receipt=<path>`: where this run's receipt is written."""
    path = _flag_value(argv, "--receipt", "verify: --receipt requires a file path")
    return Path(path) if path else None


def _git_text(tree: Path, *args: str) -> str | None:
    done = subprocess.run(["git", *args], cwd=tree, capture_output=True, text=True, check=False, timeout=600)
    return done.stdout if done.returncode == 0 else None


def _commit_of(tree: Path, ref: str) -> str | None:
    found = _git_text(tree, "rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}")
    return found.strip() if found and found.strip() else None


def _pin(ok: bool, why: str, commit: str | None, digest: str | None, policy: object = None) -> dict:
    """The policy_pinned row, and the pin the receipt carries: base commit, policy digest and the BASE policy itself
    (sent beside the receipt so the server can check completeness), None where unread."""
    row = {"id": "policy_pinned", "argv": [], "verdict": "PASS" if ok else "FAIL", "why": why}
    return {"row": row, "base_commit": commit, "digest": digest, "policy": policy}


def policy_pin(tree: Path, argv: list[str]) -> dict:
    """THE POLICY IS READ FROM BASE (receipt v1). The PR head's verification_policy must equal the base commit's, or
    only append gates to its done_set; anything else FAILs: a PR cannot grade itself with the gates it removed. A
    missing base or policy is a FAIL finding, never a skip, so the pin carries None wherever nothing could be read."""
    base = _parse_base(argv)
    refs = (
        (base,)
        if base
        else ("origin/HEAD", f"origin/{(atlas().get('branch_policy') or {}).get('default_base') or 'main'}")
    )
    commit = next((c for c in (_commit_of(tree, ref) for ref in refs) if c), None)
    if commit is None:
        return _pin(False, "no base commit to read the policy from; pass --base <ref>", None, None)
    base_text = _git_text(tree, "show", f"{commit}:atlas.yaml")
    if base_text is None:
        return _pin(False, f"atlas.yaml missing at base {commit[:12]}: no policy to read", commit, None)
    try:
        policy = receipt.json_values(policy_of(base_text))
        digest = receipt.digest(policy)
    except Exception as error:  # a finding: the base's policy is unreadable, so nothing can be pinned to it
        return _pin(False, f"atlas.yaml at base {commit[:12]} is not a policy: {error}", commit, None)
    if not (tree / "atlas.yaml").is_file():
        return _pin(
            False,
            f"atlas.yaml removed in the PR head: refused, the policy is read from base {commit[:12]}",
            commit,
            digest,
            policy,
        )
    try:
        head = receipt.json_values(policy_of(text_of(tree / "atlas.yaml")))
        same = receipt.digest(head) == digest
        added = [] if same else appended_gates(policy, head)
    except Exception as error:
        return _pin(False, f"atlas.yaml in the PR head is not a policy: {error}", commit, digest, policy)
    if added:
        why = f"verification_policy from base {commit[:12]} kept whole; the PR head adds gates: {', '.join(added)}"
        return _pin(True, why, commit, digest, policy)
    if not same:
        return _pin(
            False,
            f"verification_policy edited in the PR head: refused, the policy is read from base {commit[:12]}",
            commit,
            digest,
            policy,
        )
    return _pin(True, f"verification_policy unchanged from base {commit[:12]}", commit, digest, policy)


def main(argv: list[str]) -> int:
    overall_start = time.monotonic()
    cpu_start = _cpu_time()
    tree_root = target_tree()
    receipt_to = _receipt_path(argv)
    push = "--push" in argv
    need_receipt = bool(receipt_to or push)
    show = not {"--json", "--line", "--quiet"}.intersection(argv)
    live_stream = show and "--verbose" in argv
    first_seen: dict[str, str] = {}
    on_row = (lambda r: print_row(r, first_seen, "--plain" in argv)) if live_stream else None
    change_class = _parse_change(argv) or "source_change"
    if not is_atlas_checkout(tree_root):
        tree = input_digest(tree_root)
        rows = consumer_rows(tree_root, _parse_base(argv), change_class)
        pin = policy_pin(tree_root, argv) if need_receipt else None
        if pin:
            rows.append(pin["row"])
        if input_digest(tree_root) != tree:
            rows.append(
                {"id": "input_stability", "verdict": "FAIL", "why": "repository inputs changed during verification"}
            )
        binding = finish_verify_receipt(receipt_to, push, show, rows, pin, tree, tree_root, changed_paths(tree_root))
        return report(
            rows,
            argv,
            _store(tree_root, "headron-last-verify.json"),
            measured=True,
            overall_start=overall_start,
            cpu_start=cpu_start,
            binding=binding,
        )
    changed = "--changed" in argv
    if changed and need_receipt:
        raise SystemExit("verify: --receipt/--push needs the whole done set; drop --changed")
    gates = changed_gates(change_class) if changed else (atlas().get("verification_policy") or {}).get("done_set") or []
    if not gates:
        print("verify: verification_policy/done_set declares no gate — an empty done set passes nothing")
        return 1
    try:
        gate_dependencies(gates)
    except ValueError as error:
        print(f"verify: invalid done_set dependency graph: {error}")
        return 1
    tree = input_digest()
    saved = {} if "--fresh" in argv else reuse_evidence(gates, tree)
    keys = [gate_key(g) for g in gates]
    reused = {
        str(gate["id"]): saved[key]
        | {"verdict": "REUSED", "why": "this tree, argv and environment PASSED before; --fresh re-measures"}
        for key, gate in zip(keys, gates, strict=True)
        if key is not None and key in saved
    }
    jobs = _jobs(argv)
    rows: list[dict[str, Any]] = run_declared_gates(gates, tree_root, jobs, reused, on_row=on_row)
    proven = {
        k: g | r | {"scope": proof_scope(g, tree), "measured_tree": tree}
        for k, g, r in zip(keys, gates, rows, strict=True)
        if r["verdict"] == "PASS"
    }
    passed = saved | proven
    measured = any(r["verdict"] != "REUSED" for r in rows)
    spared = round(sum(r.get("seconds") or 0 for r in rows if r["verdict"] == "REUSED"), 1)
    if changed:  # a fact read from the last suite's ledger, never run: the fast loop stays seconds
        import edges  # noqa: PLC0415

        files = [f for f in changed_paths(ROOT) if (ROOT / f).is_file()]
        extra_fast = [edges.changed_row(files), impact.changed_row(run_gate)]
        if on_row:
            for extra in extra_fast:
                on_row(extra)
        rows += extra_fast
    extra_lane = [] if changed else [unpushed_row(), upstream_row(), hooks_row()]
    if on_row:
        for extra in extra_lane:
            on_row(extra)
    rows += extra_lane
    from safeedit import _git_path  # noqa: PLC0415

    pin = policy_pin(tree_root, argv) if need_receipt else None
    if pin:
        if on_row:
            on_row(pin["row"])
        rows.append(pin["row"])
    stable = input_digest(tree_root) == tree
    if not stable:
        row = {"id": "input_stability", "verdict": "FAIL", "why": "repository inputs changed during verification"}
        rows.append(row)
        if on_row:
            on_row(row)
    elif passed != saved:
        write_evidence(passed)
    binding = finish_verify_receipt(receipt_to, push, show, rows, pin, tree, tree_root, changed_paths(tree_root))
    return report(
        rows,
        argv,
        _git_path("headron-last-verify.json"),
        measured,
        spared,
        learn(rows),
        streamed=live_stream,
        overall_start=overall_start,
        cpu_start=cpu_start,
        jobs=jobs,
        binding=binding,
    )


GATE_HOME: list[str] = []  # one private directory per run, made on first use


def _gate_env(tag: str = "") -> dict:
    """A gate's environment: HEADRON_HOME moved aside, so a suite's planted refusals never reach the field ledger.

    ONE HOME PER CONCURRENT GATE (3.59.x): the ledger under HEADRON_HOME is a hash-chained append, and two
    suites appending one stream would interleave their links — so a gate run beside others gets a home
    of its own (`tag`), removed at exit like the shared one."""
    if not tag:
        if not GATE_HOME:
            GATE_HOME.append(tempfile.mkdtemp(prefix="headron-gate-home-"))
            # REMOVED AT EXIT (3.54.0): one directory per run and none removed left 34 in $TMPDIR on one machine.
            atexit.register(shutil.rmtree, GATE_HOME[0], ignore_errors=True)
        home = GATE_HOME[0]
    else:
        # Gate ids include artifact paths (and therefore ``:`` and ``/``).  Those are valid record
        # identifiers but not portable filename components, notably on macOS where ``:`` is rejected.
        # Keep a short readable stem and a digest so independent long ids remain distinguishable.
        safe_tag = re.sub(r"[^A-Za-z0-9_.-]+", "-", tag).strip("-") or "gate"
        marker = hashlib.sha256(tag.encode("utf-8")).hexdigest()[:12]
        home = tempfile.mkdtemp(prefix=f"headron-gate-{safe_tag[:48]}-{marker}-")
        atexit.register(shutil.rmtree, home, ignore_errors=True)
    return {**os.environ, "HEADRON_HOME": home, "PYTHONDONTWRITEBYTECODE": "1"}


def _cpu_time() -> float:
    """Process and waited children on POSIX. Windows omits child usage."""
    return sum(os.times()[:4])


def report(
    rows: list[dict],
    argv: list[str],
    marker: Path,
    measured: bool,
    spared: float = 0,
    recurring: Sequence[str] = (),
    streamed: bool = False,
    overall_start: float | None = None,
    jobs: int = 1,
    binding: dict | None = None,
    cpu_start: float | None = None,
) -> int:
    """Write the last verdict to `marker` and print it; the verdict is the returned code.

    `binding` (base, policy_digest, input_digest) is what the verdict was measured over; receipt.py reads it back."""
    tally = {v: sum(r.get("verdict") == v for r in rows) for v in ("PASS", "REUSED", "FAIL", "NOT RUN")}
    failed = [r["id"] for r in rows if receipt.check_state(r.get("verdict")) == "FAIL"]
    tally["FAIL"] = len(failed)
    tally["NOT RUN"] += sum(r.get("verdict") == "SKIP" for r in rows)
    local_only = sum(1 for r in rows if r.get("machine_dependent") and r["verdict"] == "PASS")
    code = verdict_code(rows)
    wall_seconds = round(time.monotonic() - overall_start, 2) if overall_start is not None else None
    cpu_seconds = round(_cpu_time() - cpu_start, 3) if cpu_start is not None and os.name == "posix" else None
    # THE DENOMINATOR FOR spared_seconds: gate-seconds this run actually spent (PASS and FAIL), so the field
    # report can say what share of verification time reuse spared, not only how many seconds.
    ran_seconds = round(
        sum(
            r.get("seconds") or 0
            for r in rows
            if r.get("verdict") == "PASS" or receipt.check_state(r.get("verdict")) == "FAIL"
        ),
        2,
    )
    telemetry = {
        "wall_seconds": wall_seconds,
        "cpu_seconds": cpu_seconds,
        "ran_seconds": ran_seconds,
        "spared_seconds": spared,
        "duplicate_checks_avoided": sum(row.get("duplicate_checks_avoided", 0) for row in rows),
        "speedup": round(ran_seconds / wall_seconds, 2) if wall_seconds else None,
        "jobs": jobs,
    }
    # THE LAST VERDICT OUTLIVES THE PROCESS (3.19.0): `headron resume` reads it, so an agent picking up a lane
    # knows which gate failed without re-running everything. A runtime store inside .git, never tracked.
    if not os.environ.get("HEADRON_READ_ONLY"):  # an MCP verify's exit 2 overwrote the lane's real PASS
        marker.parent.mkdir(parents=True, exist_ok=True)
        atomicfile.write_text(
            marker,
            json.dumps({"exit": code, "rows": rows, "measured": measured, "telemetry": telemetry} | (binding or {})),
        )
        import agents  # noqa: PLC0415

        agents.record_verify(rows, code, tally, binding or {}, telemetry, failed, "--changed" not in argv)
    if "--json" in argv:
        print(json.dumps(record(rows, tally, code), indent=2))
        return code
    outcome = ("VERIFIED", "VERIFICATION REFUSED", "VERIFICATION INCOMPLETE")[code]
    if "--quiet" in argv:
        print(outcome)
        return code
    summary = (
        f"{tally['PASS']} PASS, {tally['REUSED']} REUSED, {tally['FAIL']} FAIL, {tally['NOT RUN']} NOT RUN of {len(rows)} declared gates"
        f"{f'; {local_only} of those passes are this machine only' if local_only else ''}"
        f"{f'; reuse spared {spared}s' if spared else ''}"
        + ("" if code == 0 else " — NOT done" + (" (incomplete: a NOT RUN is never a pass)" if code == 2 else ""))
    )
    if "--line" in argv:
        print(f"{outcome}  {summary}")
        return code
    print(heading("VERIFY", colors("--plain" in argv)), outcome)
    print(summary)
    if not streamed:
        first_seen: dict[str, str] = {}
        for r in rows:
            print_row(r, first_seen, "--plain" in argv)
    for lesson in recurring[:3]:
        print(f"RECURRING  {lesson} — seen before: write the rule and its guard (`headron failures` shows the shape)")
    if code:
        blocker = next((r["id"] for r in rows if r["verdict"] == ("FAIL" if code == 1 else "NOT RUN")), None)
        if blocker:
            print(f"Resolve {blocker} and verify again.")
    if (binding or {}).get("receipt_id") and "--receipt" in argv:
        print(f"Evidence: {_receipt_path(argv)}")
    return code


if __name__ == "__main__":
    if {"-h", "--help"} & set(sys.argv[1:]):  # a script with no parser would RUN on --help
        print((__doc__ or sys.argv[0]).strip())
        sys.exit(0)
    sys.exit(main(sys.argv[1:]))
