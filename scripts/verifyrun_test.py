#!/usr/bin/env python3
"""Planted cases: verify's runner reads a gate's output bounded, and an exit declared undecided is NOT RUN."""

from __future__ import annotations

import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable
from pathlib import Path
from shutil import rmtree
from threading import Event
from types import ModuleType, SimpleNamespace
from unittest.mock import patch

RUNNER_OUTPUT = Path(__file__).parent / "fixtures/runner_output.json"


def javascript_placement_cases(placed: Callable[..., dict]) -> None:
    declared = {"package.json": '{"scripts":{"test":"node --test"}}', "src/a.ts": ""}
    picked = placed(declared, "src/a.ts", "unit_tests", ["vitest", "run"])
    if picked.get("argv") != ["npm", "run", "test"]:
        raise SystemExit(f"FAIL the project's declared test command was not selected: {picked}")
    missing = placed({"package.json": "{}", "a.ts": ""}, "a.ts", "unit_tests", ["vitest", "run"])
    if missing.get("argv") != ["vitest", "run"]:
        raise SystemExit(f"FAIL a missing test script changed the fallback: {missing}")
    for text in ("[]", "null", '"x"', '{"scripts":["test"]}', "[" * 200_000):
        refused = placed({"package.json": text, "a.ts": ""}, "a.ts", "unit_tests", ["vitest", "run"])
        assert "test script is unknown" in refused.get("why", ""), (text[:20], refused)
    invalid = placed({"package.json": '{"scripts":{"test":42}}', "a.ts": ""}, "a.ts", "unit_tests", ["vitest", "run"])
    if "invalid test script" not in invalid.get("why", ""):
        raise SystemExit(f"FAIL an invalid test script was accepted: {invalid}")


def locked_graph_case(placed: Callable[..., dict]) -> None:
    """The dependency graph is read, never written: bare `uv tree` and `cargo tree` made the lock, and verify then
    failed the change for a file its own gate had left behind."""
    from agentpolicy import gate_resolution

    for language, tool, lock, manifest in (
        ("python", "uv", "uv.lock", "pyproject.toml"),
        ("rust", "cargo", "Cargo.lock", "Cargo.toml"),
    ):
        argv = gate_resolution(language, "dependency_graph").get("argv") or []
        picked = placed({lock: "", f"pkgs/a/{manifest}": ""}, f"pkgs/a/{manifest}", "dependency_graph", argv)
        if argv[:2] != [tool, "tree"] or "--locked" not in picked.get("argv", []) or not picked.get("home"):
            raise SystemExit(f"FAIL the dependency graph is not read from the project's lock: {picked}")
        bare = placed({manifest: ""}, manifest, "dependency_graph", argv)
        if lock not in bare.get("why", "") or bare.get("argv"):
            raise SystemExit(f"FAIL a project with no {lock} was run, which writes one: {bare}")


def undecided_case(module: ModuleType | SimpleNamespace) -> None:
    """pytest's exit 5 (no tests collected) was a FAIL here and a SKIP in enforce.py: one rule, two verdicts."""
    import verify

    with tempfile.TemporaryDirectory() as scratch:
        # A STAND-IN, NOT pytest: CI installs only the lock, so the case plants the program and its exit.
        stand_in = Path(scratch) / "pytest"
        stand_in.write_text("#!/bin/sh\necho 'no tests ran in 0.00s'\nexit 5\n", encoding="utf-8")
        stand_in.chmod(0o755)
        gate = {"id": "u", "argv": [str(stand_in), "-q"]}
        row = verify.run_gate(gate, Path(scratch))
        if row["verdict"] != "NOT RUN" or "decided nothing" not in row["why"] or row.get("exit") != 5:
            raise SystemExit(f"FAIL verify read pytest's no-tests exit as {row['verdict']}: {row.get('why')!r}")
        real = verify.undecided_exit
        verify.undecided_exit = lambda tool, code: ""
        try:
            planted = verify.run_gate(gate, Path(scratch))
        finally:
            verify.undecided_exit = real
    if planted["verdict"] != "FAIL":
        raise SystemExit("FAIL the undecided case did not notice a runner that ignores enforcement/undecided_exits")
    if verify.verdict_code([row]) != 2:
        raise SystemExit("FAIL an undecided gate did not hold verify at exit 2 (incomplete is not done)")
    module.CASES.append(
        (
            "a gate exit declared undecided is NOT RUN in verify, as it is in enforce",
            "a consumer with no tests yet reading FAIL, blamed on a change that decided nothing",
        )
    )
    print("  ok    pytest's no-tests exit is NOT RUN in verify, as in enforce")


def long_output_wrong() -> list[str]:
    """What is misread when a summary sits past what verify keeps of a gate's output, or a line spans two reads."""
    import branchstate
    import verify

    flood = "y" * 99 + "\n"
    skipped, ran = "3 skipped in 0.01s\n", "4 passed in 0.02s\n"
    whole = {
        "a skipped summary after 400 KB": (flood * 4000 + skipped, True),
        "a skipped summary before 400 KB": (skipped + flood * 4000, True),
        "a test that ran, in the part not kept": (flood * 1500 + ran + flood * 3000 + skipped, False),
        "a line longer than one read": ("x" * 200_000 + "\n" + skipped, True),
        "no summary in 400 KB": (flood * 4000, False),
    }
    wrong = []
    with tempfile.TemporaryDirectory() as scratch:
        root = Path(scratch)
        for name, (said, nothing_ran) in whole.items():
            (root / "said.txt").write_text(said, encoding="utf-8")
            argv = [sys.executable, "-c", "print(open('said.txt').read(), end='')"]
            verdict = verify.run_gate({"id": "own", "argv": argv, "consumer": True}, root)["verdict"]
            refused = str(branchstate.gate_refusal(argv, root, consumer=True) or "")
            if (verdict == "NOT RUN") != nothing_ran:
                wrong.append(f"{name}: verify says {verdict}")
            if refused.startswith("NOT RUN") != nothing_ran:
                wrong.append(f"{name}: the landing says {refused[:60] or 'PASS'}")
    return wrong


def skipped_only_case(module: ModuleType | SimpleNamespace) -> None:
    """A suite whose every test is skipped exits 0, and verify and the landing both read that exit as proof."""
    import branchstate
    import verify
    from agentpolicy import gate_command
    from verifyinputs import SummaryScan, skipped_only

    def go_argv(gate: str) -> list[str]:
        return gate_command("go", gate)[0] or []

    recorded = json.loads(RUNNER_OUTPUT.read_text(encoding="utf-8"))
    idle, ran = (
        {name: "\n".join(said) for name, said in recorded[kind].items()} for kind in ("skipped_only", "ran_some")
    )
    wrong = [f"{name} read as proof" for name, said in idle.items() if not skipped_only(said)]
    wrong += [f"{name} read as nothing run" for name, said in ran.items() if skipped_only(said)]
    # a runner's output reaches the landing in pieces: every split of it must read the same
    for name, said in [*idle.items(), *ran.items()]:
        raw = (said + "\n").encode()
        for size in (1, 7, 64):
            scan = SummaryScan()
            for at in range(0, len(raw), size):
                scan.feed(raw[at : at + size])
            if scan.untested() != skipped_only(said):
                wrong.append(f"{name} read differently in pieces of {size}")
    wrong += long_output_wrong()
    # a Go run says which tests were skipped only when asked to
    wrong += [f"{gate} runs Go without -v" for gate in ("unit_tests", "race_detection") if "-v" not in go_argv(gate)]
    if wrong:
        raise SystemExit(f"FAIL skipped-only output is misread: {', '.join(wrong)}")
    with tempfile.TemporaryDirectory() as scratch:
        root = Path(scratch)
        (root / "a.py").write_text("print('2 skipped in 0.01s')\n", encoding="utf-8")
        subprocess.run(["git", "init", "-q", scratch], check=True, timeout=60)
        argv = ["python3", "a.py"]
        record = {"gate": "unit_tests", "path": "a.py", "state": "runnable", "argv": argv, "cwd": "."}
        with (
            patch("consumergates.consumer_records", return_value=[record]),
            patch.object(verify, "consumer_files", return_value=(["a.py"], "")),
        ):
            row = verify.consumer_rows(root)[0]
        done_set = verify.run_gate({"id": "own", "argv": argv}, root)
        landed = branchstate.gate_refusal(argv, root, consumer=True)
        own = branchstate.gate_refusal(argv, root, consumer=False)
    if row["verdict"] != "NOT RUN" or row.get("reason_code") != "undecided" or verify.verdict_code([row]) != 2:
        raise SystemExit(f"FAIL verify read a suite that ran no test as {row['verdict']}: {row}")
    if done_set["verdict"] != "PASS" or own:
        raise SystemExit("FAIL the atlas's own done set is judged by a test runner's summary, not by its exit")
    if not landed or not landed.startswith("NOT RUN"):
        raise SystemExit(f"FAIL the landing took a suite that ran no test as a pass: {landed!r}")
    module.CASES.append(
        (
            "a suite that skipped every test is NOT RUN, in verify and at the landing",
            "a change that skips the failing test reading VERIFIED because the runner exited 0",
        )
    )
    print("  ok    a suite that skipped every test is NOT RUN in verify and at the landing")


def bounded_case(module: ModuleType | SimpleNamespace) -> None:
    """A gate printing past HEAD_BYTES + TAIL_BYTES is read as head and tail; its byte count is still true."""
    import gaterunner
    import verify

    flood = "import sys; sys.stdout.write('SCOPE head\\n' + 'x' * 999 + '\\n'); [print('y' * 99) for _ in range(9000)]; print('FAIL the tail'); raise SystemExit(1)"
    row = verify.run_gate({"id": "f", "argv": ["python", "-c", flood]})
    if row["verdict"] != "FAIL" or "the tail" not in row["why"] or row["output_bytes"] < 900_000:
        raise SystemExit(
            f"FAIL a flooding gate was misread: {row['verdict']} {row.get('why')!r} {row.get('output_bytes')}"
        )
    _, read, size = verify._bounded_run([sys.executable, "-c", flood], Path.cwd())
    if len(read) > gaterunner.HEAD_BYTES + gaterunner.TAIL_BYTES + 200 or size < 900_000:
        raise SystemExit(f"FAIL verify held {len(read)} of {size} bytes of a flooding gate, not a head and a tail")
    if "SCOPE head" not in row["self_report"]:
        raise SystemExit("FAIL the head of a flooding gate's output, where its self-report is, was dropped")
    module.CASES.append(
        (
            "a gate's output is read as a bounded head and tail, its verdict line and self-report kept",
            "a looping gate's output held whole in memory until the machine kills the run",
        )
    )
    print("  ok    a flooding gate is read bounded: head, tail and true byte count")


def concurrency_case(module: ModuleType | SimpleNamespace) -> None:
    """Readers overlap, while a mutator begins only after the last reader exits."""
    import verify

    readers = [
        {"id": "reader-a", "argv": ["python", "-c", ""], "mutates": False},
        {"id": "reader-b", "argv": ["python", "-c", ""], "mutates": False},
    ]
    mutator = {"id": "plant", "argv": ["python", "-c", ""], "mutates": True}
    events: list[tuple[str, float]] = []
    real = verify.run_gate

    def planted(gate: dict, cwd: Path, env: dict[str, str] | None = None):
        events.append((f"start:{gate['id']}", time.monotonic()))
        Event().wait(0.2)
        events.append((f"end:{gate['id']}", time.monotonic()))
        return {"id": gate["id"], "verdict": "PASS", "argv": gate["argv"]}

    verify.run_gate = planted
    streamed: list[dict] = []
    try:
        rows = verify.run_declared_gates([*readers, mutator], Path.cwd(), jobs=2, on_row=streamed.append)
    finally:
        verify.run_gate = real
    moments = dict(events)
    if moments["start:reader-a"] >= moments["end:reader-b"] or moments["start:reader-b"] >= moments["end:reader-a"]:
        raise SystemExit("FAIL read-only gates did not overlap")
    if moments["start:plant"] < max(moments["end:reader-a"], moments["end:reader-b"]):
        raise SystemExit("FAIL mutating gate began before all read-only gates ended")
    if [row["id"] for row in rows] != ["reader-a", "reader-b", "plant"]:
        raise SystemExit("FAIL concurrent gates lost declared result order")
    if len(streamed) != 3 or {r["id"] for r in streamed} != {"reader-a", "reader-b", "plant"}:
        raise SystemExit(f"FAIL streamed telemetry rows lost verdicts: {streamed!r}")
    from testgroups import micro_shreds

    shredded = micro_shreds(["g1", "g2", "g3", "g4"], 1, 2)
    if shredded != ["g2", "g4"]:
        raise SystemExit(f"FAIL micro_shreds partition incorrect: {shredded!r}")
    module.CASES.append(
        (
            "read-only verification gates overlap, while mutating gates wait and results retain declaration order",
            "a planted suite reads a concurrently-mutated tree or a parallel runner scrambles gate attribution",
        )
    )
    print("  ok    read-only gates overlap; the mutating gate waits and result order is stable")


def artifact_gate_home_case(module: ModuleType | SimpleNamespace) -> None:
    """A per-artifact gate id is a record key, not a temporary-directory name."""
    import verify

    environment = verify._gate_env("0-compiler_or_typechecker:scripts/atlas.py")
    home = Path(environment["HEADRON_HOME"])
    try:
        if not home.is_dir() or ":" in home.name or "/" in home.name:
            raise SystemExit(f"FAIL a per-artifact gate made an invalid private home: {home}")
    finally:
        rmtree(home, ignore_errors=True)
    module.CASES.append(
        (
            "a per-artifact gate id becomes a portable private verifier home",
            "a changed-file verification aborting before a gate can report its verdict on macOS",
        )
    )
    print("  ok    a per-artifact gate id makes a portable private verifier home")


def dependency_pruning_case(module: ModuleType | SimpleNamespace) -> None:
    """A failed prerequisite prevents only its descendants from starting, never hides them."""
    import verify

    gates = [
        {"id": "contract", "argv": ["python", "-c", ""], "mutates": False},
        {"id": "dependent", "argv": ["python", "-c", ""], "mutates": False, "depends_on": ["contract"]},
        {"id": "independent", "argv": ["python", "-c", ""], "mutates": False},
    ]
    called: list[str] = []
    real = verify.run_gate

    def planted(gate: dict, cwd: Path, env: dict[str, str] | None = None):
        called.append(gate["id"])
        verdict = "FAIL" if gate["id"] == "contract" else "PASS"
        return {"id": gate["id"], "argv": gate["argv"], "verdict": verdict}

    verify.run_gate = planted
    try:
        rows = verify.run_declared_gates(gates, Path.cwd(), jobs=2)
    finally:
        verify.run_gate = real
    if called.count("contract") != 1 or "dependent" in called or "independent" not in called:
        raise SystemExit(f"FAIL verify did not prune only the failed gate's descendant: {called!r}")
    dependent = next(row for row in rows if row["id"] == "dependent")
    if dependent["verdict"] != "NOT RUN" or dependent["why"] != "pruned: prerequisite contract was FAIL":
        raise SystemExit(f"FAIL pruned gate was not an explicit NOT RUN row: {dependent!r}")
    reused = {"contract": {"id": "contract", "argv": gates[0]["argv"], "verdict": "REUSED"}}
    verify.run_gate = planted
    try:
        resumed = verify.run_declared_gates(gates, Path.cwd(), jobs=2, completed=reused)
        stale = {"dependent": {"id": "dependent", "verdict": "REUSED"}}
        if verify.run_declared_gates(gates, Path.cwd(), 2, stale)[1]["verdict"] != "NOT RUN":
            raise SystemExit("FAIL cached descendant bypassed failed prerequisite")
    finally:
        verify.run_gate = real
    if next(row for row in resumed if row["id"] == "dependent")["verdict"] != "PASS":
        raise SystemExit("FAIL a reused prerequisite did not release its dependent gate")
    cyclic = [{"id": "a", "argv": [], "depends_on": ["b"]}, {"id": "b", "argv": [], "depends_on": ["a"]}]
    try:
        verify.gate_dependencies(cyclic)
    except ValueError:
        pass
    else:
        raise SystemExit("FAIL verify accepted a cyclic gate dependency graph")
    module.CASES.append(
        (
            "a gate whose declared prerequisite fails is NOT RUN and never spawned, while unrelated gates still run or reuse",
            "a failed contract starting every expensive downstream gate or silently omitting it from the verdict",
        )
    )
    print("  ok    failed prerequisites prune descendants and preserve explicit NOT RUN rows")


def proof_scope_case(module: ModuleType | SimpleNamespace) -> None:
    """A proof measures its declared path and gates, never the caller's unrelated dirty diff."""
    import copy

    import agentpolicy
    import atlas
    import declcheck
    import gateplace
    import verify
    import workflow_runner

    path = "scripts/doctor.py"
    planned = agentpolicy.required_gates(
        {"change_class": "security_sensitive", "risk_modifiers": [], "task_profile": "implementation"}
    )
    security = atlas.plan_record(path, "python", "security", "source_change", [])
    security_proof, _ = workflow_runner.proof_record(path, "security", "source_change", [], False)
    required = {"codeql", "authorization_tests", "no_plaintext_at_rest_check"}
    if security["tools"] != ["security"] or not required <= set(security["required_gates"]):
        raise SystemExit(f"FAIL security plan omitted task tools or gates: {security}")
    if security_proof is None or security_proof["required_gates"] != security["required_gates"]:
        raise SystemExit("FAIL proof and plan disagree about the security task floor")
    data = copy.deepcopy(atlas.atlas())
    data["task_profiles"]["security"]["gates"] = 7
    original = declcheck.atlas
    declcheck.atlas = lambda: data
    try:
        if not any("security/gates has an invalid type" in error for error in declcheck.task_profile_errors()):
            raise SystemExit("FAIL malformed task profile gates were not refused")
    finally:
        declcheck.atlas = original
    planned_record, planned_code = workflow_runner.proof_record(path, "implementation", "security_sensitive", [], False)
    if (
        planned_code != 2
        or planned_record is None
        or planned_record["verdict"] != "NOT RUN"
        or planned_record["verification"]["exit"] != 2
    ):
        raise SystemExit(f"FAIL planned proof was success-shaped: code={planned_code}, record={planned_record}")
    planned_rows = planned_record["verification"]["rows"]
    if [row["id"] for row in planned_rows] != planned or any(
        "state" not in row or "argv" not in row for row in planned_rows
    ):
        raise SystemExit(f"FAIL planned proof omitted its code-derived exit plan: {planned_record}")
    seen: list[dict] = []
    real = verify.run_declared_gates

    def planted(gates: list[dict], cwd: Path, jobs: int):
        seen.extend(gates)
        return [{"id": gate["id"], "verdict": "PASS", "why": "", "argv": gate["argv"]} for gate in gates]

    verify.run_declared_gates = planted
    try:
        measured, code = workflow_runner.proof_record(path, "implementation", "security_sensitive", [], True)
    finally:
        verify.run_declared_gates = real
    if measured is None:
        raise SystemExit("FAIL measured proof returned no record")
    runnable = [gate for gate in planned if gateplace.gate_record(path, gate)["state"] == "runnable"]
    if [gate["id"] for gate in seen] != runnable:
        raise SystemExit(f"FAIL proof ran {seen!r}, not declared runnable gates {runnable!r}")
    if measured["required_gates"] != planned or [row["id"] for row in measured["verification"]["rows"]] != planned:
        raise SystemExit(f"FAIL proof record dropped planned gates: {measured}")
    if code != 2 or measured["verdict"] != "NOT RUN":
        raise SystemExit(f"FAIL absent declared gates became a passing proof: code={code}, record={measured}")
    module.CASES.append(
        (
            "a proof instantly exposes its code-derived exit plan, measures only its requested artifact's gates, and planned or absent evidence exits non-successfully",
            "a security-sensitive proof passing after `verify --changed` ran another file's fast loop or skipped a required gate",
        )
    )
    print("  ok    proof: requested gates and artifact measured; planned or absent evidence is non-success")


def resume_binding_case(module: ModuleType | SimpleNamespace) -> None:
    import contextlib
    import io
    from types import SimpleNamespace
    from unittest.mock import patch

    import knowledgecli

    with tempfile.TemporaryDirectory() as scratch:
        root = Path(scratch)
        marker = root / "headron-last-verify.json"
        for digest, code, expected in [
            ("old", 0, "verify"),
            (None, 0, "verify"),
            ("current", 1, "verify"),
            ("current", 0, "commit"),
            ("malformed", "[]", "verify"),
            ("malformed", "{torn", "verify"),
            ("malformed", "[" * 200_000, "verify"),
        ]:
            rows = [{"id": "unit_tests", "verdict": "FAIL" if code else "PASS"}]
            record = json.dumps({"exit": code, "rows": rows, "input_digest": digest})
            marker.write_text(code if isinstance(code, str) else record)

            def git(root: Path, *args: str, errors: str = "strict"):
                said = {"status": " M file\n", "rev-list": "0 0", "rev-parse": args[-1]}
                return SimpleNamespace(stdout=said.get(args[0], "branch"))

            output = io.StringIO()
            with (
                patch("verifyinputs.caller_tree", return_value=root),
                patch.object(knowledgecli, "git_run", git),
                patch("hostshape.read_journal", return_value=([], [])),
                patch("hostshape.unverified_steps", return_value=[]),
                patch("verifyinputs.input_digest", return_value="current"),
                contextlib.redirect_stdout(output),
            ):
                knowledgecli.resume(True)
            if expected not in json.loads(output.getvalue())["next"]:
                raise SystemExit(f"FAIL resume accepted verification: digest={digest}, exit={str(code)[:20]}")
    module.CASES.append(("resume binds verification to the current tree", "stale verification recommends committing"))
    print("  ok    resume requires current passing verification")


def _assert_reuse_isolation(verify: ModuleType, gate: dict, store: Path) -> None:
    key, scope = verify.gate_key(gate), verify.proof_scope(gate, "tree")
    for malformed in ([], {"schema": verify.EVIDENCE_SCHEMA, "rows": {key: None}}):
        store.write_text(json.dumps(malformed))
        if verify.reuse_evidence([gate], "tree"):
            raise SystemExit("FAIL malformed evidence was reused")
    for told in ("FAIL", "NOT RUN", "REUSED"):
        verify.write_evidence({key: gate | {"verdict": told, "scope": scope}})
        if verify.reuse_evidence([gate], "tree"):
            raise SystemExit(f"FAIL a recorded {told} row was reused as proof; only a PASS may be")
    verify.write_evidence({key: gate | {"verdict": "PASS", "scope": scope}})
    if not verify.reuse_evidence([gate], "tree") or verify.reuse_evidence([gate], "moved"):
        raise SystemExit("FAIL a PASS was not reused on its scope, or was reused off it")


def _assert_report_modes(verify: ModuleType, timed: list[dict], scratch: str) -> None:
    expected = verify.record(timed, {"PASS": 1, "FAIL": 1, "NOT RUN": 0, "REUSED": 0}, 1)
    for mode in ("--plain", "--quiet", "--line", "--json"):
        with contextlib.redirect_stdout(io.StringIO()) as out:
            code = verify.report(timed, [mode], Path(scratch) / "mode.json", False)
        shown = out.getvalue()
        if code != 1 or "\033" in shown or (mode == "--json" and json.loads(shown) != expected):
            raise SystemExit(f"FAIL output mode changed verification: {mode}")
        if mode == "--plain" and ("REFUSED" not in shown.splitlines()[0] or "Resolve b" not in shown):
            raise SystemExit("FAIL missing verdict or remediation")
        if mode in ("--line", "--quiet") and len(shown.splitlines()) != 1:
            raise SystemExit("FAIL compact output")


def _assert_field_event(fields: list[tuple[str, dict]]) -> None:
    said = fields[0][1]
    if said.get("failed") != ["b"] or said.get("not_run") != ["planted_suite"]:
        raise SystemExit(f"FAIL the field record called a gate that never ran failed: {said}")
    if said["planted_suite"] != "NOT RUN" or said["receipt_id"] != "a" * 64 or not said["full"]:
        raise SystemExit("FAIL missing suite state or receipt binding")
    if sys.platform != "win32" and said["cpu_seconds"] is None:
        raise SystemExit("FAIL missing CPU time")
    if said.get("ran_seconds") != 3.5:
        raise SystemExit(f"FAIL ran_seconds is not the seconds of executed checks (PASS + FAIL): {said}")


def history_never_decides_case(module: ModuleType | SimpleNamespace) -> None:
    """A recorded verdict never stands in for a run: only a PASS on this exact scope is reused, and what
    learn() draws from the past changes neither a verdict nor the exit code."""
    import verify

    gate = {"id": "contract", "argv": ["python", "scripts/atlas.py", "check"], "mutates": False}
    with tempfile.TemporaryDirectory() as scratch:
        store, real_store = Path(scratch) / "evidence.json", verify._evidence_path
        verify._evidence_path = lambda: store
        try:
            _assert_reuse_isolation(verify, gate, store)
        finally:
            verify._evidence_path = real_store
        import safeedit

        lessons, real_git_path = Path(scratch) / "lessons.json", safeedit._git_path
        safeedit._git_path = lambda name: lessons
        rows = [{"id": "a", "verdict": "PASS"}, {"id": "b", "verdict": "FAIL", "why": "seen before"}]
        frozen, before = str(rows), verify.verdict_code(rows)
        try:
            for _ in range(3):  # the third occurrence is a recurring cause: still advice, never a verdict
                verify.learn(rows)
        finally:
            safeedit._git_path = real_git_path
        if str(rows) != frozen or verify.verdict_code(rows) != before or not lessons.is_file():
            raise SystemExit("FAIL learn() changed a verdict or the exit code, or recorded nothing")
        import agents

        fields, real_field = [], agents.field
        # The stub still applies the declared-key refusal: a key verify sends that atlas.yaml never declared
        # makes the real `agents.field` drop the whole event, so no field run would ever be counted.
        agents.field = lambda kind, body: (agents.field_refusal(kind, body), fields.append((kind, body)))
        timed = [{"id": "a", "verdict": "PASS", "seconds": 1.5}, {"id": "b", "verdict": "FAIL", "seconds": 2.0}]
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                verify.report(
                    timed + [{"id": "planted_suite", "verdict": "NOT RUN", "why": "busy", "seconds": 9.0}],
                    [],
                    Path(scratch) / "last.json",
                    True,
                    binding={"receipt_id": "a" * 64},
                    cpu_start=verify._cpu_time(),
                )
            _assert_report_modes(verify, timed, scratch)
        except ValueError as exc:
            raise SystemExit(f"FAIL verify sends a field key atlas.yaml does not declare: {exc}") from exc
        finally:
            agents.field = real_field
        _assert_field_event(fields)
    module.CASES.append(("a recorded verdict never decides a gate", "a past FAIL or a lesson deciding this run"))
    print("  ok    only a PASS on this scope is reused, and lessons never change a verdict")


def landing_scoped_proof_case(module: ModuleType | SimpleNamespace) -> None:
    """A scoped PASS may cover landing only for the entire tree actually measured."""
    import verify

    gate = {"id": "lint", "argv": ["lint"], "inputs": ["*.py"]}
    with tempfile.TemporaryDirectory() as scratch:
        root = Path(scratch)
        source, other, store = root / "a.py", root / "other.txt", root / "evidence.json"
        source.write_text("original", encoding="utf-8")
        other.write_text("original", encoding="utf-8")
        names = [b"a.py", b"other.txt"]
        real_store, real_names = verify._evidence_path, verify._input_names
        verify._evidence_path, verify._input_names = lambda: store, lambda _root: names
        try:
            tree = verify._digest(root, names)
            key = verify.gate_key(gate, root)
            row = gate | {"verdict": "PASS", "scope": verify.proof_scope(gate, tree, root), "measured_tree": tree}
            verify.write_evidence({key: row})
            if key not in verify.reuse_evidence([gate], tree, root, scoped=False):
                raise SystemExit("FAIL landing rejected a PASS on its measured whole tree")
            other.write_text("changed", encoding="utf-8")
            moved = verify._digest(root, names)
            if key not in verify.reuse_evidence([gate], moved, root):
                raise SystemExit("FAIL an unrelated edit invalidated scoped proof")
            if verify.reuse_evidence([gate], moved, root, scoped=False):
                raise SystemExit("FAIL scoped reuse promoted an unmeasured tree to landing proof")
            source.write_text("changed", encoding="utf-8")
            if verify.reuse_evidence([gate], verify._digest(root, names), root):
                raise SystemExit("FAIL scoped proof survived a changed input")
            verify.write_evidence({"other": {"id": "other", "verdict": "PASS"}}, {"other"})
            if key not in verify.reuse_evidence([gate], tree, root, scoped=False):
                raise SystemExit("FAIL independent cache update lost a prior measurement")
            verify.write_evidence({}, {gate["id"]})
            if verify.reuse_evidence([gate], tree, root, scoped=False):
                raise SystemExit("FAIL landing accepted a failed measurement")
        finally:
            verify._evidence_path, verify._input_names = real_store, real_names
    landing_ledger_case()
    module.CASES.append(("landing reuses only a measured whole tree", "scoped reuse promotes a different tree"))
    print("  ok    landing requires the whole measured tree even after scoped reuse")


def landing_ledger_case() -> None:
    """Exercise main's mixed reused/new results and persist the original measured tree."""
    import json
    from unittest.mock import patch

    import verify

    gates = [{"id": "lint", "argv": ["lint"], "inputs": ["*.py"]}, {"id": "other", "argv": ["other"]}]
    with tempfile.TemporaryDirectory() as scratch:
        root = Path(scratch)
        (root / "a.py").write_text("source", encoding="utf-8")
        other, store = root / "other.txt", root / "evidence.json"
        other.write_text("before", encoding="utf-8")
        names = [b"a.py", b"other.txt"]
        real_scope = verify.proof_scope
        with (
            patch.object(verify, "target_tree", return_value=root),
            patch.object(verify, "is_atlas_checkout", return_value=True),
            patch.object(verify, "_evidence_path", return_value=store),
            patch.object(verify, "_input_names", return_value=names),
            patch.object(verify, "proof_scope", side_effect=lambda g, t, *_a: real_scope(g, t, root, *_a[1:])),
            patch.object(verify, "input_digest", side_effect=lambda *_: verify._digest(root, names)),
            patch.object(verify, "atlas", return_value={"verification_policy": {"done_set": gates}}),
            patch.object(verify, "unpushed_row", return_value={"id": "unpushed", "verdict": "PASS"}),
            patch.object(verify, "upstream_row", return_value={"id": "upstream", "verdict": "PASS"}),
            patch.object(verify, "hooks_row", return_value={"id": "hooks", "verdict": "PASS"}),
            patch.object(verify, "changed_paths", return_value=[]),  # the scratch root is no git checkout
            patch.object(verify, "learn", return_value=[]),
            patch.object(verify, "report", return_value=0),
            patch("safeedit._git_path", return_value=root / "last.json"),
        ):
            original = verify.input_digest()
            key = verify.gate_key(gates[0])
            row = gates[0] | {
                "verdict": "PASS",
                "scope": verify.proof_scope(gates[0], original),
                "measured_tree": original,
            }
            verify.write_evidence({key: row})
            other.write_text("after", encoding="utf-8")
            current = verify.input_digest()

            def run(_gates: list[dict], _root: Path, _jobs: int, reused: dict, **_kwargs: object) -> list[dict]:
                if "lint" not in reused:
                    raise SystemExit("FAIL main did not reuse the scoped PASS")
                return [reused["lint"], gates[1] | {"verdict": "PASS"}]

            with patch.object(verify, "run_declared_gates", side_effect=run):
                if verify.main(["--json"]) != 0:
                    raise SystemExit("FAIL main did not complete mixed verification")
            saved = json.loads(store.read_text(encoding="utf-8"))["rows"]
            if saved[key].get("measured_tree") != original or len(saved) != 2:
                raise SystemExit("FAIL main rewrote old provenance or omitted the fresh PASS")
            if verify.reuse_evidence([gates[0]], current, root, scoped=False):
                raise SystemExit("FAIL main promoted a scoped reuse to a whole-tree PASS")


def key_sees_declared_env_case(module: ModuleType | SimpleNamespace) -> None:
    """A declared variable re-measures; the session id and suite pid differ every run, so reading them
    would end reuse. ATLAS_SHARD runs half the suite, and half's PASS must not stand for the whole."""
    import os

    import verify

    gate = {"id": "suite", "argv": ["python", "suite.py"], "mutates": True, "env": ["ATLAS_SHARD"]}
    names = ("ATLAS_SHARD", "CLAUDE_CODE_SESSION_ID", "HEADRON_SUITE_PID", "HEADRON_HOME")
    saved = {name: os.environ.get(name) for name in names}
    try:
        os.environ.pop("ATLAS_SHARD", None)
        whole = verify.gate_key(gate)
        os.environ["ATLAS_SHARD"] = "core"
        half = verify.gate_key(gate)
        os.environ.update(CLAUDE_CODE_SESSION_ID="one", HEADRON_SUITE_PID="1", HEADRON_HOME="/run/one")
        first = verify.gate_key(gate)
        os.environ.update(CLAUDE_CODE_SESSION_ID="two", HEADRON_SUITE_PID="2", HEADRON_HOME="/run/two")
        second = verify.gate_key(gate)
    finally:
        for name, value in saved.items():
            os.environ.pop(name, None) if value is None else os.environ.update({name: value})
    if whole == half or first != second:
        raise SystemExit(f"FAIL gate_key: declared var moved it={whole != half}, per-run var held it={first == second}")
    module.CASES.append(
        ("a declared variable moves the key and a per-run one does not", "half a suite reused as whole")
    )
    print("  ok    the evidence key reads declared variables and no others")


def key_names_running_interpreter_case(module: ModuleType | SimpleNamespace) -> None:
    """run_gate runs "python" as sys.executable, so that is the program whose identity counts, and two venvs
    on one base interpreter are told apart by sys.prefix. The verifier that graded it counts too."""
    from unittest import mock

    import verify
    import verifyinputs

    gate = {"id": "g", "argv": ["python", "g.py"], "mutates": False}
    asked: list[str] = []
    real_identity, real_prefix = verify._program_identity, verify.sys.prefix
    try:
        verify._program_identity = lambda name: asked.append(name) or "seen"
        here = verify.gate_key(gate)
        verify.sys.prefix = "/another/venv"
        there = verify.gate_key(gate)
    finally:
        verify._program_identity, verify.sys.prefix = real_identity, real_prefix
    if set(asked) != {verify.sys.executable} or here == there:
        raise SystemExit(f"FAIL gate_key asked about {asked}, venv told apart={here != there}")
    try:
        verify._program_identity = lambda name: None  # a shim: what runs is chosen at run time
        shimmed = verify.gate_key(gate)
    finally:
        verify._program_identity = real_identity
    if shimmed is not None:
        raise SystemExit(f"FAIL gate_key keyed a shim, so its PASS could be REUSED: {shimmed}")
    with tempfile.TemporaryDirectory() as scratch:
        root = Path(scratch)
        k0 = verify._dependency_digest(root)
        for lock in ("pnpm-lock.yaml", "Cargo.lock", "go.sum", "package-lock.json"):
            (root / lock).write_bytes(b"locked-1")
            k1 = verify._dependency_digest(root)
            (root / lock).write_bytes(b"locked-2")
            k2 = verify._dependency_digest(root)
            if k1 in (k0, k2) or k2 == k0:
                raise SystemExit(f"FAIL lock {lock} was not included in dependency digest: {k0}, {k1}, {k2}")
            (root / lock).unlink()
    with (
        tempfile.TemporaryDirectory() as scratch,
        mock.patch.object(verifyinputs, "__file__", str(Path(scratch, "scripts", "verifyinputs.py"))),
    ):
        Path(scratch, "scripts").mkdir()
        code = ("verify.py", "verifyinputs.py", "gaterunner.py", "contentcache.py")
        graders = [Path(scratch, name) for name in ("VERSION", *(f"scripts/{name}" for name in code))]
        for grader in graders:
            grader.write_text("one")
        seen = [verifyinputs.verifier_identity.__wrapped__()]
        for grader in graders:
            grader.write_text("two")
            seen.append(verifyinputs.verifier_identity.__wrapped__())
        with mock.patch.object(verifyinputs, "verifier_identity", lambda: "another release"):
            upgraded = verify.gate_key(gate)
        if len(set(seen)) != len(graders) + 1 or upgraded == verify.gate_key(gate):
            raise SystemExit("FAIL gate_key: another Headron's verifier reuses a PASS this one never gave")
    module.CASES.append(
        ("the key names the interpreter and the verifier", "a PASS from another venv or an older Headron reused here")
    )
    print("  ok    the evidence key names the running interpreter and its venv")


def input_stability_case(module: ModuleType | SimpleNamespace) -> None:
    """A passing consumer gate cannot attest to inputs changed while it runs."""
    from unittest.mock import patch

    import verify

    def trial(after: str) -> tuple[int, list[dict]]:
        rows = [{"id": "gate", "verdict": "PASS"}]
        with (
            patch.object(verify, "target_tree", return_value=Path.cwd()),
            patch.object(verify, "is_atlas_checkout", return_value=False),
            patch.object(verify, "input_digest", side_effect=["before", after]),
            patch.object(verify, "consumer_rows", return_value=rows),
            patch.object(verify, "_store", return_value=Path("/unused")),
            patch.object(verify, "report", side_effect=lambda records, *a, **k: verify.verdict_code(records)),
        ):
            code = verify.main(["--json"])
        return code, rows

    good, _ = trial("before")
    bad, rows = trial("after")
    if good != 0 or bad == 0 or not any(r["id"] == "input_stability" and r["verdict"] == "FAIL" for r in rows):
        raise SystemExit(f"FAIL input stability: unchanged={good}, changed={bad}, rows={rows!r}")
    with tempfile.TemporaryDirectory() as scratch:
        root, said = Path(scratch), []
        subprocess.run(["git", "init", "-q", scratch], check=True, timeout=60)
        for name, text in (("a.rs", "1"), ("Cargo.lock", ""), ("a.rs", "2")):
            before = verify.input_digest(root)
            (root / name).write_text(text, encoding="utf-8")
            said.append((verify.unstable_row(before, verify.input_digest(root)) or {}).get("why", ""))
    if "verification: Cargo.lock; created" not in said[1] or not said[2].endswith("verification: a.rs"):
        raise SystemExit(f"FAIL input stability does not name what changed: {said}")
    import receipt

    received = receipt.build(rows, base_commit="a" * 40, policy_digest="b" * 64, input_digest="c" * 64)
    if received["verdict"] != "FAIL":
        raise SystemExit("FAIL a changed input produced a passing receipt")
    module.CASES.append(("changed inputs refuse a verification verdict", "a gate proves a different tree"))
    print("  ok    changing consumer inputs refuses verification")


def input_identity_case(module: ModuleType | SimpleNamespace) -> None:
    """Ambiguous byte boundaries, modes and symlink targets must not reuse evidence."""
    import contentcache
    import verify

    with tempfile.TemporaryDirectory() as scratch:
        root = Path(scratch)
        a, b = root / "a", root / "b"
        a.write_bytes(b"x\0b\0y")
        joined = verify._digest(root, [b"a"])
        a.write_bytes(b"x")
        b.write_bytes(b"y")
        split = verify._digest(root, [b"a", b"b"])
        a.chmod(0o644)
        ordinary = verify._digest(root, [b"a"])
        a.chmod(0o755)
        executable = verify._digest(root, [b"a"])
        a.unlink()
        a.symlink_to("b")
        link = verify._digest(root, [b"a"])
        a.unlink()
        a.write_bytes(b"y")
        regular = verify._digest(root, [b"a"])
        large = root / "large"
        large.write_bytes(b"0123456789abcdef" * 10000)
        whole_large = verify._digest(root, [b"large"])
        saved_chunk = contentcache.CHUNK_BYTES
        contentcache.CHUNK_BYTES = 1024
        try:
            chunked_large = verify._digest(root, [b"large"])
        finally:
            contentcache.CHUNK_BYTES = saved_chunk
    if joined == split or ordinary == executable or link == regular or whole_large != chunked_large:
        raise SystemExit("FAIL distinct repository states shared a verification input identity")
    module.CASES.append(("input identity binds boundaries, modes and symlinks", "different trees share cached proof"))
    print("  ok    input identity distinguishes boundaries, modes and symlinks")


def unwritable_store_case(module: ModuleType | SimpleNamespace) -> None:
    """A repository mounted read-only keeps its verdict and exit code; only the records are lost, and that is said."""
    import errno  # noqa: PLC0415
    from unittest import mock  # noqa: PLC0415

    import atomicfile  # noqa: PLC0415
    import verify  # noqa: PLC0415

    def denied(*_: object, **__: object) -> None:
        raise OSError(errno.EROFS, "Read-only file system")

    rows = [{"id": "a", "verdict": "PASS", "seconds": 1.0}, {"id": "b", "verdict": "FAIL", "seconds": 1.0, "why": "w"}]
    told = io.StringIO()
    with (
        tempfile.TemporaryDirectory(prefix="verify-readonly-") as scratch,
        mock.patch.object(atomicfile, "locked", denied),
        mock.patch.object(atomicfile, "write_text", denied),
        mock.patch.object(atomicfile, "UNKEPT", set()),
        mock.patch.dict("os.environ"),
        contextlib.redirect_stderr(told),
        contextlib.redirect_stdout(io.StringIO()),
    ):
        os.environ.pop("HEADRON_READ_ONLY", None)
        try:
            verify.learn(rows)
            verify.write_evidence({"k": rows[0]})
            code = verify.report(rows, ["--plain"], Path(scratch) / "last.json", False)
        except OSError as exc:
            raise SystemExit(f"FAIL a store that cannot be written ended the run: {exc}") from exc
    if code != 1 or "not recorded: " not in told.getvalue():
        raise SystemExit(f"FAIL a read-only repository changed the verdict or went unsaid: {code} {told.getvalue()!r}")
    module.CASES.append(("a read-only repository keeps its verdict", "a store that cannot be written ends verify"))
    print("  ok    a repository that cannot be written keeps its verdict and says nothing was recorded")


def owed_checks_case(module: ModuleType | SimpleNamespace) -> None:
    """A check the change owes and this run did not make is named beside the verdict, and never changes it."""
    import verify

    def trial(root: Path, rows: list[dict] | None, records: list[dict], *flags: str) -> tuple[int, str]:
        with (
            patch.object(verify, "target_tree", return_value=root),
            patch.object(verify, "is_atlas_checkout", return_value=False),
            patch.object(verify, "_store", return_value=root / ".git" / "last.json"),
            patch.object(verify.layershape, "row", return_value=None),
            patch("consumergates.consumer_records", return_value=records),
            patch.object(verify, "run_gate", side_effect=lambda gate, cwd: gate | {"verdict": "PASS", "why": ""}),
            contextlib.redirect_stdout(io.StringIO()) as said,
        ):
            if rows is None:
                return verify.main(["--base", "HEAD", "--plain", *flags]), said.getvalue()
            with patch.object(verify, "consumer_rows", return_value=rows):
                return verify.main(["--base", "HEAD", "--plain", *flags]), said.getvalue()

    git = ["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid"]
    passed = [{"id": "formatter:a", "verdict": "PASS", "argv": ["true"]}]
    wrong: list[str] = []
    for name, files, rows, owed in (
        ("a manifest", {"pyproject.toml": "[project]\n"}, passed, {"dependency_review", "vulnerability_scan"}),
        ("a credential import", {"src/a.py": "import hmac\n"}, passed, {"codeql", "secret_scan"}),
        ("plain source", {"src/a.py": "import json\n"}, passed, set()),
        ("prose", {"README.md": "words\n"}, passed, set()),
        ("a declared class", {"src/b.py": "import json\n"}, passed, {"codeql", "secret_scan"}),
        (
            "a scan that ran",
            {"package.json": "{}\n"},
            [*passed, {"id": "vulnerability_scan:package.json", "verdict": "PASS", "argv": ["npm", "audit"]}],
            {"dependency_review"},
        ),
        ("one scan for two files", {"package.json": "{}\n", "package-lock.json": "{}\n"}, None, {"dependency_review"}),
    ):
        with tempfile.TemporaryDirectory() as scratch:
            root = Path(scratch).resolve()
            subprocess.run([*git, "init", "-q"], cwd=root, check=True, timeout=60)
            subprocess.run([*git, "commit", "-q", "--allow-empty", "-m", "base"], cwd=root, check=True, timeout=60)
            for rel, text in files.items():
                (root / rel).parent.mkdir(exist_ok=True)
                (root / rel).write_text(text, encoding="utf-8")
            scan = {"gate": "vulnerability_scan", "state": "runnable", "argv": ["npm", "audit"]}
            records = [scan | {"path": rel} for rel in files]
            declared = ["--change", "security_sensitive"] if name == "a declared class" else []
            code, text = trial(root, rows, records, *declared)
            _, line = trial(root, rows, records, "--line", *declared)
            _, raw = trial(root, rows, records, "--json", *declared)
        record = json.loads(raw)
        named = {entry["check"] for entry in record.get("not_run_here", [])}
        properties = json.loads((verify.ROOT / "tools/atlas-output.schema.json").read_text(encoding="utf-8"))
        unknown = set(record) - set(properties["$defs"]["verify"]["properties"])
        shown = [text.count("Not run here"), line.count("Not run here"), len(line.splitlines())]
        if named != owed or unknown or (code, record["exit"]) != (0, 0) or shown != [bool(owed), bool(owed), 1]:
            wrong.append(f"{name}: named {sorted(named)}, exit {code}, shown {shown}, unknown {sorted(unknown)}")
        elif not all(gate in text and gate in line for gate in owed):
            wrong.append(f"{name}: the text does not name {sorted(owed)}")
    if wrong:
        raise SystemExit("FAIL a verdict is silent on a check nobody ran: " + "; ".join(wrong))
    module.CASES.append(
        ("a dependency or credential change names the checks this run did not make", "VERIFIED read as scanned")
    )
    print("  ok    the verdict names an owed security check that did not run here, and keeps its exit code")


def run(module: ModuleType | SimpleNamespace) -> None:
    for case in [
        input_identity_case,
        input_stability_case,
        undecided_case,
        skipped_only_case,
        owed_checks_case,
        bounded_case,
        concurrency_case,
        artifact_gate_home_case,
        dependency_pruning_case,
        proof_scope_case,
        resume_binding_case,
        history_never_decides_case,
        unwritable_store_case,
        landing_scoped_proof_case,
        key_sees_declared_env_case,
        key_names_running_interpreter_case,
    ]:
        case(module)


run_verify_tests = run


if __name__ == "__main__":
    import types

    __import__("agents_test").pin_suite_home()  # run alone, its planted verifies reached the owner's ledger
    run_verify_tests(types.SimpleNamespace(CASES=[]))
    print("verifyrun tests: pass")
