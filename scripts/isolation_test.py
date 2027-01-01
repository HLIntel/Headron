"""Tests for worker capability isolation (scripts/agentrun.py; the isolation module folded into it).

proves: sensitive ambient keys are removed from the worker environment; safe execution variables
  are preserved; known network clients are refused under default isolation, by bare name or by path;
  commands within capabilities run; an overrun ends the gate's children with it; a run never outlasts its
  contract's time or output budget, both of which every command shares and both of which stop a command while it
  runs; a detached process ends with its check where a namespace is given, and the outcome says so where it is not;
  a gate that is stopped or is not installed is a row, never a crash
does_not_prove: that a proxy-ignoring program is kept off the network; host OS kernel isolation
closed_by: isolation_test.py
"""

from __future__ import annotations

import dataclasses
import hashlib
import json
import subprocess
import sys
import tempfile
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any
from unittest import mock

import agentrun as isolation
import chiplet
import gaterunner
import headronlang
import microprogram
from gaterunner_test import alive
from resilience import wait_until


def test_isolated_environment_stripping() -> None:
    ambient = {
        "PATH": "/usr/bin:/bin",
        "HOME": "/home/user",
        "AWS_SECRET_ACCESS_KEY": "secret-value",
        "GITHUB_TOKEN": "ghp_token",
        "OPENAI_API_KEY": "sk-key",
        "DATABASE_PASSWORD": "db-pw",
        "SAFE_CUSTOM_VAR": "custom-val",
    }
    cleaned = isolation.isolated_environment(ambient, allow_network=False)
    assert "PATH" in cleaned
    assert "HOME" in cleaned
    assert "SAFE_CUSTOM_VAR" in cleaned
    assert "AWS_SECRET_ACCESS_KEY" not in cleaned
    assert "GITHUB_TOKEN" not in cleaned
    assert "OPENAI_API_KEY" not in cleaned
    assert "DATABASE_PASSWORD" not in cleaned
    assert cleaned.get("NO_NETWORK") == "1"
    assert cleaned.get("http_proxy") == "http://127.0.0.1:0"


def test_sensitive_names_in_any_case_and_common_shapes() -> None:
    # Lowercase spellings and the PAT / APIKEY / CREDENTIALS / AUTH shapes used to pass straight through.
    leaked = ["github_token", "openai_api_key", "GITLAB_PAT", "STRIPE_APIKEY", "GCP_CREDENTIALS", "NPM_AUTH"]
    leaked += ["ANTHROPIC_BASE_URL"]
    cleaned = isolation.isolated_environment({**dict.fromkeys(leaked, "v"), "EDITOR": "vi"}, allow_network=True)
    assert [k for k in leaked if k in cleaned] == []
    assert cleaned["EDITOR"] == "vi"


def test_denied_network_overrides_every_proxy_spelling() -> None:
    # An inherited upper-case proxy or a NO_PROXY exemption used to survive allow_network=False.
    ambient = {"HTTPS_PROXY": "http://real:8080", "ALL_PROXY": "socks5://real", "NO_PROXY": "*", "no_proxy": "*"}
    cleaned = isolation.isolated_environment(ambient, allow_network=False)
    assert {k: cleaned.get(k) for k in isolation.PROXY_VARS} == dict.fromkeys(
        isolation.PROXY_VARS, "http://127.0.0.1:0"
    )
    assert "NO_PROXY" not in cleaned and "no_proxy" not in cleaned

    caps = isolation.WorkerCapabilities(allow_network=False)
    env = isolation.worker_environment(["python"], caps, extra_env={"NO_PROXY": "*"})
    assert (env["HTTPS_PROXY"], env.get("NO_PROXY")) == ("http://127.0.0.1:0", None)


def test_verify_command_capabilities() -> None:
    caps_no_net = isolation.WorkerCapabilities(allow_network=False)
    assert isolation.verify_command_capabilities(["curl", "https://example.com"], caps_no_net) is not None
    assert isolation.verify_command_capabilities(["wget", "https://example.com"], caps_no_net) is not None
    assert isolation.verify_command_capabilities(["/usr/bin/curl", "https://example.com"], caps_no_net) is not None
    assert isolation.verify_command_capabilities(["python", "script.py"], caps_no_net) is None

    caps_net = isolation.WorkerCapabilities(allow_network=True)
    assert isolation.verify_command_capabilities(["curl", "https://example.com"], caps_net) is None


def test_a_worker_environment_refuses_the_network_and_keeps_secrets_out() -> None:
    caps = isolation.WorkerCapabilities(allow_network=False)
    try:
        isolation.worker_environment(["curl", "http://example.invalid"], caps)
        raise AssertionError("curl should have been refused by worker isolation")
    except isolation.CapabilityViolation:
        pass

    # extra_env cannot inject sensitive variables or disable network isolation
    leak_key = "AWS" + "_KEY"
    net_flag = "NO_" + "NETWORK"
    env = isolation.worker_environment(["python"], caps, {leak_key: "leak", net_flag: "0", "SAFE_VAR": "preserved"})
    assert (env.get(leak_key), env[net_flag], env["SAFE_VAR"]) == (None, "1", "preserved")


def test_an_overrun_ends_the_children_too() -> None:
    token = f"headron-child-{uuid.uuid4().hex[:12]}"
    # The token is split in the gate's own argv, so pgrep matches the child alone.
    code = (
        "import subprocess, sys, time; "
        f"subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)', {token[:9]!r} + {token[9:]!r}]); "
        "time.sleep(60)"
    )
    (row,) = _rows({"slow": [sys.executable, "-c", code]}, seconds=2)
    assert row["exit_code"] == isolation.TIMED_OUT, row
    gone = wait_until(lambda: not alive(token), timeout=5, interval=0.1)
    subprocess.run(["pkill", "-f", token], check=False, timeout=10)
    assert gone, "the gate's child outlived the gate"


def _detached(token: str, quiet: bool, then: str) -> list[str]:
    """A gate that starts a process in a session of its own, holding the gate's output or not, then does `then`."""
    out = "subprocess.DEVNULL" if quiet else "None"
    code = (
        "import subprocess, sys, time; "
        f"subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)', {token[:9]!r} + {token[9:]!r}], "
        f"start_new_session=True, stdout={out}, stderr={out}); {then}"
    )
    return [sys.executable, "-c", code]


def test_a_detached_process_ends_with_its_check() -> None:
    if gaterunner.containment() != gaterunner.NAMESPACE:
        print("  skip  a detached process is not contained on this machine, and the outcome says so")
        return
    for then, seconds, stopped in (("pass", 30.0, ""), ("time.sleep(60)", 2.0, "time")):
        for quiet in (True, False):
            token = f"headron-child-{uuid.uuid4().hex[:12]}"
            gate = _detached(token, quiet, then)
            done = gaterunner.capture(gate, timeout=seconds, contain=True)
            assert done.stopped == stopped, done
            assert wait_until(lambda: not alive(token), timeout=5, interval=0.1), (
                "a detached process outlived its check"
            )


def test_without_a_namespace_the_run_still_ends_and_says_so() -> None:
    # The group cannot reach a detached process; it must not hold the runner past the deadline either.
    token = f"headron-child-{uuid.uuid4().hex[:12]}"
    with mock.patch.object(gaterunner, "_namespace", return_value=()):
        assert gaterunner.containment() == gaterunner.GROUP
        started = time.monotonic()
        done = gaterunner.capture(_detached(token, False, "pass"), timeout=2, contain=True)
        assert done.stopped == "time" and time.monotonic() - started < 20
        record, _ = isolation.execute_contract(isolation.ROOT / "tools" / "agent-task.example.headron", False)
    subprocess.run(["pkill", "-f", token], check=False, timeout=10)
    assert record["outcome"]["containment"] == gaterunner.GROUP
    assert "processes" in record["outcome"]["sandbox_unobserved"]


def test_exit_codes_and_missing_programs_pass_through_containment() -> None:
    def ask(*argv: str) -> gaterunner.Result:
        return gaterunner.capture(argv, timeout=30, contain=True)

    assert ask(sys.executable, "-c", "raise SystemExit(7)").returncode == 7
    assert ask(sys.executable, "-c", "import os; os.kill(os.getpid(), 15)").returncode != 0
    assert ask(sys.executable, "-c", "import sys; print(sys.argv[1])", "a b; $HOME").stdout == "a b; $HOME\n"
    try:
        ask("headron-no-such-tool")
        raise AssertionError("a missing program must raise, not exit 127 as if it had run")
    except FileNotFoundError:
        pass


def _rows(gates: dict[str, list[str]], seconds: int, output: int = 1_000_000) -> list[dict]:
    """run_gates over planted gate commands, under a contract that allows them and these two budgets."""
    contract = headronlang.load_contract(isolation.ROOT / "tools" / "agent-task.example.headron")
    contract["budgets"] |= {"wall_clock_seconds": seconds, "output_bytes": output}
    allowed = mock.Mock(allowed=True)
    with (
        tempfile.TemporaryDirectory() as top,
        mock.patch.object(isolation.agentpolicy, "required_gates", return_value=list(gates)),
        mock.patch.object(isolation.agentpolicy, "gate_command", lambda _route, gate: (gates[gate], "")),
        mock.patch.object(isolation.agentpolicy, "command_verdict", return_value=allowed),
        mock.patch.object(isolation.agenteffects, "effect_verdict", return_value=allowed),
    ):
        return isolation.run_gates(contract, Path(top) / "audit.jsonl", True, isolation.Budget(contract))


def test_the_time_budget_bounds_the_run() -> None:
    sleeper = [sys.executable, "-c", "import time; time.sleep(60)"]
    started = time.monotonic()
    slow, after = _rows({"slow": sleeper, "after": [sys.executable, "-c", ""]}, seconds=2)
    assert time.monotonic() - started < 20, "the run outlasted its time budget"
    assert (slow["ran"], slow["exit_code"]) == (True, isolation.TIMED_OUT), slow
    assert (after["ran"], after.get("control")) == (False, "budget"), after
    assert isolation.run_status([slow], []) == "failed"


def test_output_is_stopped_while_it_is_written() -> None:
    # Never ends by itself and writes little at a time: only a limit read as it writes can stop it before the clock.
    drip = "import sys, time\nwhile True: sys.stdout.write('x' * 100); sys.stdout.flush(); time.sleep(0.01)"
    started = time.monotonic()
    loud, after = _rows({"loud": [sys.executable, "-c", drip], "after": [sys.executable, "-c", ""]}, 60, output=2000)
    assert time.monotonic() - started < 30, "the output limit did not stop the gate while it ran"
    assert (loud["ran"], loud["exit_code"], loud["stopped"]) == (True, isolation.OUTPUT_LIMIT, "output"), loud
    assert (after["ran"], after.get("control")) == (False, "budget"), after
    assert isolation.run_status([loud], []) == "failed"
    # One that has already exited 0 by the time its output is counted is still past the limit.
    (burst,) = _rows({"burst": [sys.executable, "-c", "print('x' * 5000)"]}, 60, output=2000)
    assert burst["stopped"] == "output" and burst["exit_code"] == isolation.OUTPUT_LIMIT, burst


def test_concurrent_commands_share_remaining_output() -> None:
    contract = headronlang.load_contract(isolation.ROOT / "tools" / "agent-task.example.headron")
    contract["budgets"] |= {"tool_calls": 2, "output_bytes": 1000}
    contract["allowed_commands"] = [Path(sys.executable).name]
    budget = isolation.Budget(contract)
    invalid_values: tuple[Any, ...] = (-1, True, 1.5, "3", None, 10**5000)
    for invalid in invalid_values:
        assert not isolation.agentpolicy.budget_verdict(contract, {"tool_calls": invalid}).allowed
        assert not budget.observe_context(invalid).allowed
        assert not budget.observe_read(1, invalid).allowed
    assert budget.used["context_bytes"] == budget.used["files_read"] == budget.used["read_bytes"] == 0
    assert budget.observe_read(budget.ceilings["read_bytes"]).allowed
    assert not budget.observe_read(1).allowed and budget.used["files_read"] == 1
    argv = [sys.executable, "-c", "import time; time.sleep(0.1); print('x' * 700)"]
    with mock.patch.object(isolation.agenteffects, "effect_verdict", return_value=mock.Mock(allowed=True)):
        with ThreadPoolExecutor(max_workers=2) as pool:
            rows = list(pool.map(lambda _: budget.run(argv, Path(".")), range(2)))
    assert sum(row.passed for row in rows) == 1 and any(row.stopped == "output" for row in rows), rows
    assert budget.used["tool_calls"] == 2


def test_a_budget_is_shared_by_every_command() -> None:
    contract = headronlang.load_contract(isolation.ROOT / "tools" / "agent-task.example.headron")
    contract["budgets"] |= {"tool_calls": 2, "output_bytes": 1000}
    contract["allowed_commands"] = [Path(sys.executable).name]
    budget = isolation.Budget(contract)
    with mock.patch.object(isolation.agenteffects, "effect_verdict", return_value=mock.Mock(allowed=True)):
        argv = [sys.executable, "-c", "import sys; print('out', flush=True); print('err', file=sys.stderr)"]
        first, second, third = (budget.run(argv, Path(".")) for _ in range(3))
    assert first.passed and first.output == "out\nerr\n" and first.output_bytes == 8, first
    assert first.output_sha256 == hashlib.sha256(b"out\nerr\n").hexdigest()
    assert first.started_at <= first.ended_at and first.containment == gaterunner.containment()
    assert second.passed and budget.used["output_bytes"] == 16
    assert not third.ran and third.control == "budget", third
    assert json.loads(json.dumps(dataclasses.asdict(first)))["argv"] == argv
    refused = isolation.Budget({**contract, "allowed_commands": ["git"]}).run(argv, Path("."))
    assert not refused.ran and refused.control == "narrow_tools", refused


def test_domain_computation_spends_the_same_budget() -> None:
    contract = headronlang.load_contract(isolation.ROOT / "tools" / "agent-task.example.headron")
    contract["budgets"] |= {"tool_calls": 2, "output_bytes": 100_000}
    row = {"key": "a", "value": "1.10", "unit": "USD", "period": "Q1", "source": "ledger"}
    request = {"left": [row], "right": [row]}

    def program(ref: str) -> dict:
        node = {"id": "sum", "ref": ref, "in": {"request": request}, "needs": []}
        return {"schema": chiplet.SCHEMA, "nodes": [node], "output": {"$from": "sum", "port": "answer"}}

    budget = isolation.Budget(contract)
    resolve = mock.Mock(wraps=microprogram.computation)
    done = budget.compute(program("program:data.reconcile"), resolve)
    resolve.assert_called_once_with("program:data.reconcile")
    assert budget.used["compute_steps"] == len(done.steps) == 1
    limited = isolation.Budget({**contract, "budgets": {"compute_steps": 1}})
    assert limited.reserve_compute(1).allowed
    try:
        limited.compute(program("program:data.reconcile"), microprogram.computation)
    except chiplet.Refused as refused:
        assert "budget of 0" in str(refused)
    else:
        raise AssertionError("computed after the final step was spent")
    assert done.status == "ok" and done.value == microprogram.run("data.reconcile", request).to_dict()["output"], done
    assert budget.used["tool_calls"] == 1 and budget.used["output_bytes"] == done.output_bytes > 0, budget.used
    budget.used["output_bytes"] = 100_000 - done.output_bytes + 1  # one byte short of the same answer again
    assert budget.compute(program("program:data.reconcile"), microprogram.computation).status == "stopped"
    for ref, why in (("program:data.reconcile", "output_bytes"), ("program:search", "registered")):
        spent = budget if why == "output_bytes" else isolation.Budget(contract)
        try:
            spent.compute(program(ref), microprogram.computation)
        except chiplet.Refused as refused:
            assert why in str(refused), refused  # over budget, or a program with effects
        else:
            raise AssertionError(f"{ref} ran past {why}")


def test_a_missing_tool_is_a_row() -> None:
    (row,) = _rows({"lint": ["headron-no-such-tool"]}, seconds=30)
    assert row["ran"] is False and row["command"].startswith("unrunnable: headron-no-such-tool"), row
    assert isolation.run_status([row], []) == "controls_verified", "a gate that did not run is never verified"


if __name__ == "__main__":
    test_isolated_environment_stripping()
    test_sensitive_names_in_any_case_and_common_shapes()
    test_denied_network_overrides_every_proxy_spelling()
    test_verify_command_capabilities()
    test_a_worker_environment_refuses_the_network_and_keeps_secrets_out()
    test_an_overrun_ends_the_children_too()
    test_a_detached_process_ends_with_its_check()
    test_domain_computation_spends_the_same_budget()
    test_without_a_namespace_the_run_still_ends_and_says_so()
    test_exit_codes_and_missing_programs_pass_through_containment()
    test_the_time_budget_bounds_the_run()
    test_output_is_stopped_while_it_is_written()
    test_concurrent_commands_share_remaining_output()
    test_a_budget_is_shared_by_every_command()
    test_a_missing_tool_is_a_row()
    print("isolation_test: PASS")
