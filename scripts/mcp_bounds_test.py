#!/usr/bin/env python3
"""Case module for how an MCP call ends, split from mcp_test.py to stay under the code cap.

A forked call is bounded past the end of its output and takes its descendants with it; a crash is answered
without its text. run() takes the RUNNING atlas_test module and registers two cases into its counted CASES.
"""

from __future__ import annotations

import concurrent.futures
import io
import json
import os
import select
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from types import ModuleType
from unittest import mock

SCRIPTS = Path(__file__).resolve().parent
CASES: list[tuple[str, str]] = []  # bound by run() to the running atlas_test module's list


def run(module: ModuleType) -> None:
    global CASES
    CASES = module.CASES
    _fork_probe_waits()
    mcp_fork_stop_case()
    crash_reply_case()


def _busy_steps(probe: str) -> list[str]:
    """The last statement of each step that still works after its answer is printed."""
    ends = [step.strip().splitlines()[-1] for step in probe.split("input()")[:-1]]
    return [end for end in ends if not end.startswith("print(")]


def _fork_probe_waits() -> None:
    """A printed line releases the harness to plant its next edit, so the probe must be waiting by then.

    SECOND OCCURRENCE: the probe read atlas.yaml after printing, met it half-written and died on a broken pipe.
    """
    import mcp_test

    probe = mcp_test._FORK_PROBE
    if busy := _busy_steps(probe):
        raise SystemExit(f"FAIL the fork probe races the next planted edit: {busy} runs after a printed answer")
    if not _busy_steps(probe.replace("input()", "atlascore.atlas()\ninput()", 1)):
        raise SystemExit("FAIL the fork probe check did not notice a read planted after a printed answer")


_STOP_PROBE = """
import os, subprocess, sys, time, types
scripts, home, mode, old, new = sys.argv[1:]
sys.path.insert(0, scripts)
import atlas, gaterunner
path = os.path.join(scripts, "headron_mcp.py")
source = open(path, encoding="utf-8").read()
assert not old or source.count(old) == 1, old
mcp = types.ModuleType("headron_mcp")
mcp.__file__ = path
exec(compile(source.replace(old, new) if old else source, path, "exec"), mcp.__dict__)
mcp.TIMEOUT = 30 if mode == "terminated" else 1

go = os.dup(0)  # the harness closes its end once every process has reported in

def hold(name):  # a process that holds its FIFO open for as long as it lives
    return ["/bin/sh", "-c", 'exec 3>"$0"; echo $$ >&3; exec sleep 180', os.path.join(home, name)]

def up(name):  # this process holds its FIFO the same way
    os.write(os.open(os.path.join(home, name), os.O_WRONLY), b"%d" % os.getpid())

def closed(argv):
    os.close(1)
    os.close(2)
    up("child")
    os.read(go, 1)
    time.sleep(8)

def tree(argv, wait=subprocess.Popen.wait):
    def waiting(process, timeout=None):  # the runner is inside the try that stops its gate
        subprocess.Popen.wait = wait
        up("child")
        return wait(process, timeout)

    subprocess.Popen(hold("group"))
    subprocess.Popen.wait = waiting
    gaterunner.run(hold("session"), timeout=180)

def read_both(reads, deadline, real=mcp._read_both):  # inside the guard: what is left of the deadline waits for the go
    global began
    left = max(1, deadline - time.monotonic())
    up("server")
    os.read(go, 1)
    began = time.monotonic()
    return real(reads, began + left)

atlas.main = closed if mode == "closed" else tree
mcp._read_both = read_both
try:
    mcp._forked([mode])
except subprocess.TimeoutExpired:
    print("expired", "late" if time.monotonic() - began > 5 else "in time", flush=True)
"""


def _stop_answers(mode: str, old: str = "", new: str = "") -> dict[str, str]:
    """One probe of how a forked call ends: what it answered, and which of its processes outlived it.

    Its one second starts only once every process is up. Counted from the fork, a loaded runner spent it on
    starting them, and the case failed on a server that was right.
    """
    names = ("server", "child") if mode == "closed" else ("server", "child", "group", "session")
    with tempfile.TemporaryDirectory() as home:
        held = {}
        for name in names:
            os.mkfifo(Path(home) / name)
            held[name] = os.open(Path(home) / name, os.O_RDONLY | os.O_NONBLOCK)
        probe = subprocess.Popen(  # noqa: S603
            [sys.executable, "-c", _STOP_PROBE, str(SCRIPTS), home, mode, old, new],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            text=True,
        )
        try:
            # The reader of a FIFO sees data while a holder lives, then EOF once the last one is gone. A zombie holds nothing.
            limit = time.monotonic() + 120  # a ceiling under the holders' own life, never a wait
            pids = {}
            for name, fd in held.items():
                ready = select.select([fd], [], [], max(0, limit - time.monotonic()))[0]
                pids[name] = int(os.read(fd, 16) or 0) if ready else 0
            if mode == "terminated":
                probe.terminate()
            try:
                said = probe.communicate(timeout=60)[0].strip()
            except subprocess.TimeoutExpired:
                probe.kill()
                said = "hung"
            answers = {"said": said, "started": str(all(pids.values()))}
            for name, fd in held.items():
                ended = select.select([fd], [], [], 3)[0] and os.read(fd, 16) == b""
                answers[name] = "ended" if ended else "survived"
                if pids[name] and not ended:  # its FIFO is still open, so the pid is still its own
                    os.kill(pids[name], signal.SIGKILL)
        finally:
            probe.kill()
            probe.wait()
            for fd in held.values():
                os.close(fd)
    return answers


def mcp_fork_stop_case() -> None:
    """A forked call ends by its deadline and takes its descendants with it, whichever way it ends."""
    gone = {"started": "True", "server": "ended", "child": "ended", "group": "ended", "session": "ended"}
    want = {
        "closed": {"said": "expired in time", "started": "True", "server": "ended", "child": "ended"},
        "tree": {"said": "expired in time"} | gone,
        "terminated": {"said": ""} | gone,
    }
    planted = (
        ("closed", "os.waitpid(pid, os.WNOHANG)", "os.waitpid(pid, 0)"),
        ("tree", "os.killpg(pid, signal.SIGKILL)", "os.kill(pid, signal.SIGKILL)"),
        ("tree", "os.kill(pid, signal.SIGTERM)", "pass"),
        ("terminated", "with gaterunner.stop_children_on_sigterm():", "with contextlib.nullcontext():"),
    )
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:  # each probe is its own process, mostly asleep
        got = dict(zip(want, pool.map(_stop_answers, want), strict=True))
        if got != want:
            raise SystemExit(f"FAIL headron-mcp fork stop: got {got}, wanted {want}")
        for (mode, old, new), answers in zip(planted, pool.map(lambda p: _stop_answers(*p), planted), strict=True):
            if answers == want[mode]:
                raise SystemExit(f"FAIL the fork stop probe did not notice '{new}' planted for '{old}'")
    CASES.append(
        (
            "a forked MCP call that closed its output still times out, and its descendants end with it",
            "a server blocked forever on a silent child, or gates left running after the call was answered",
        )
    )
    print("  ok    headron-mcp fork stop: deadline holds past EOF, group and gate end; four mutants caught")


def crash_reply_case() -> None:
    """A handler's exception is answered by its type alone; its text stays on the server's stderr."""
    import headron_mcp

    said = io.StringIO()
    crash = mock.Mock(side_effect=RuntimeError("/private/place"))
    with mock.patch.object(sys, "stderr", said):
        reply = headron_mcp._guarded(crash, {"jsonrpc": "2.0", "id": 3, "method": "ping"}) or {}
    if reply["error"]["code"] != -32603 or "/private/place" in json.dumps(reply):
        raise SystemExit(f"FAIL a crash reply carries the exception's text: {reply}")
    if "RuntimeError: /private/place" not in said.getvalue():
        raise SystemExit("FAIL a crash left no detail on the server's stderr")
    CASES.append(
        (
            "an MCP handler that crashes answers with its type, and the detail stays on the server's stderr",
            "a local path or setting quoted by an exception reaching the client's transcript",
        )
    )
    print("  ok    headron-mcp crash: answered by type, detail on stderr")
