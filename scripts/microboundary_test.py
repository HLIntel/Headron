#!/usr/bin/env python3
"""The process boundary around effectful microprogram steps, run by microprogram_test.py.

A program declaring a write, spawn or net effect runs in a worker interpreter of its own session; on
overrun the parent SIGKILLs the whole process group, so worker, children and grandchildren end at the
answer. The planted programs here are MODULE-LEVEL so they pickle by reference into the worker; each
case answers with evidence that survives the boundary (a pid file, a stopped log, a named error).
"""

from __future__ import annotations

import contextlib
import os
import subprocess
import sys
import tempfile
import threading
import time
from collections.abc import Mapping
from pathlib import Path
from types import ModuleType
from typing import Any, NoReturn
from unittest import mock

import effects
import microprogram
import resilience
from slot import _alive


class _OverrunSpawn:
    """Declared sh, spawned on the worker's own thread and on a thread it starts, each shell
    backgrounding a grandchild sleep: the whole session must die with the timeout answer."""

    name, version, timeout_s = "boundary.spawn", "1", 2.0
    declared = effects.Declared({"spawn"}, {"sh"})

    def run(self, context: Mapping[str, Any]) -> microprogram.MicroResult:
        marker = str(context["marker"])
        subprocess.Popen(["sh", "-c", f"sleep 120 & echo $! > {marker}.direct"])
        threading.Thread(target=lambda: subprocess.Popen(["sh", "-c", f"sleep 120 & echo $! > {marker}.side"])).start()
        threading.Event().wait(120)  # overrun long past the longest limit _overrun gives
        return microprogram.MicroResult(self.name, self.version, "ok")


class _OverrunWrite:
    """Declared write that keeps writing past its timeout: the boundary must stop it at the answer."""

    name, version, timeout_s = "boundary.write", "1", 2.0
    declared = effects.Declared({"write"})

    def run(self, context: Mapping[str, Any]) -> microprogram.MicroResult:
        target = Path(str(context["target"]))
        for _ in range(2400):
            with target.open("a", encoding="utf-8") as fh:
                fh.write("x" * 1024)
            threading.Event().wait(0.05)
        return microprogram.MicroResult(self.name, self.version, "ok")


class _WorkerDies:
    """Declared write, then the worker kills itself: the caller must answer error, never die with it."""

    name, version, timeout_s = "boundary.die", "1", 30.0
    declared = effects.Declared({"write"})

    def run(self, context: Mapping[str, Any]) -> microprogram.MicroResult:
        os._exit(7)  # pyright: ignore[reportReturnType] - the planted crash itself


class _UncarriedAnswer:
    """Declared write; answers ok holding a lock the boundary cannot carry: error, never a silent drop."""

    name, version, timeout_s = "boundary.lock", "1", 30.0
    declared = effects.Declared({"write"})

    def run(self, context: Mapping[str, Any]) -> microprogram.MicroResult:
        return microprogram.MicroResult(self.name, self.version, "ok", output=threading.Lock())


class _UndeclaredSpawn:
    """Declared write but spawns sh: the worker's own scope must refuse it across the boundary."""

    name, version, timeout_s = "boundary.undeclared", "1", 30.0
    declared = effects.Declared({"write"})

    def run(self, context: Mapping[str, Any]) -> microprogram.MicroResult:
        subprocess.run(["sh", "-c", "true"], check=True, timeout=20)
        return microprogram.MicroResult(self.name, self.version, "ok")


class _WatchdogOverrun:
    """Declared sh, overruns in a detached worker whose caller is then killed: the worker's own
    watchdog — not a parent that no longer exists — must end it and its spawned child."""

    name, version, timeout_s = "boundary.watchdog", "1", 3.0
    declared = effects.Declared({"spawn", "write"}, {"sh"})

    def run(self, context: Mapping[str, Any]) -> microprogram.MicroResult:
        marker = str(context["marker"])
        Path(marker + ".worker").write_text(str(os.getpid()), encoding="utf-8")
        subprocess.Popen(["sh", "-c", f"sleep 120 & echo $! > {marker}.child"])
        threading.Event().wait(120)  # overrun long past the longest limit
        return microprogram.MicroResult(self.name, self.version, "ok")


class _RuntimePath:
    """Declares a write so the boundary carries it; imports a module only a runtime sys.path entry can
    find: the worker must inherit the caller's import path, or the error blames the wrong cause."""

    name, version, timeout_s = "boundary.runtimepath", "1", 30.0
    declared = effects.Declared({"write"})

    def run(self, context: Mapping[str, Any]) -> microprogram.MicroResult:
        # __import__, not an import statement: the module exists only on a runtime-extended path, and the
        # tree's import scan reads every import statement as a shipped dependency (effects_test's
        # cold-import plant does the same for its runtime-only module).
        planted = __import__("_planted_boundary_path")
        return microprogram.MicroResult(self.name, self.version, "ok", planted.WORD)


class _ReceiptThroughBoundary:
    """Declared write, answers ok across the boundary: the run must stamp a fresh computation receipt,
    verified clean from its bytes — computation_receipt_test's boundary-receipt case runs this."""

    name, version, timeout_s = "boundary.receipt", "1", 30.0
    declared = effects.Declared({"write"})

    def run(self, context: Mapping[str, Any]) -> microprogram.MicroResult:
        return microprogram.MicroResult(self.name, self.version, "ok", {"through": "the boundary"})


def _fail(what: str) -> NoReturn:
    raise SystemExit(f"FAIL micro boundary: {what}")


def fallback_cases(module: ModuleType, home: str) -> None:
    """THE DOWNGRADE MUST NOT OUTLIVE ITS CHILDREN: a program the boundary cannot pickle falls back to
    the thread worker, which has no group to kill — an unpicklable declared spawn once overran and left
    its spawned child alive past the answer. The audit hook that enforces the declaration also sees the
    spawn; the answer must end that child, its pid in evidence."""
    fallback_marker = Path(home) / "fallback"

    class LocalSpawn:
        # Function-local on purpose: pickling this instance fails, so _bounded downgrades to the
        # thread worker — the one path whose child termination this case holds to the answer.
        name, version, timeout_s = "boundary.fallback.spawn", "1", 0.5
        declared = effects.Declared({"spawn", "write"}, {"sleep"})

        def run(self, context: Mapping[str, Any]) -> microprogram.MicroResult:
            child = subprocess.Popen(["sleep", "45"])
            fallback_marker.write_text(str(child.pid), encoding="utf-8")
            threading.Event().wait(5)  # overrun well past timeout_s, the child still live
            return microprogram.MicroResult(self.name, self.version, "ok")

    with mock.patch.dict(microprogram.REGISTRY, {"boundary.fallback.spawn": LocalSpawn()}):
        fallback = microprogram.run("boundary.fallback.spawn")
    if fallback.status != "unknown" or fallback.evidence_refs[0] != "timeout after 0.5s":
        _fail(f"the unpicklable downgrade answered {fallback.to_dict()}")
    if not fallback_marker.exists():
        _fail(f"the downgraded run never spawned its child: {fallback.to_dict()}")
    spawned_pid = int(fallback_marker.read_text(encoding="utf-8").strip())
    if not resilience.wait_until(lambda: not _alive(spawned_pid), timeout=3.0, interval=0.05):
        os.kill(spawned_pid, 9)  # never leak a planted child into the suite
        _fail(f"the thread fallback left spawned pid {spawned_pid} alive at the answer")
    if str(spawned_pid) not in " ".join(fallback.evidence_refs):
        _fail(f"the timeout answer did not name the child it killed: {fallback.to_dict()}")
    module.CASES.append(
        (
            "an unpicklable declared-spawn program that overruns on the thread fallback answers "
            "unknown/timeout and its spawned child is dead at the answer, the killed pid in evidence",
            "a downgraded effectful run that leaves its declared spawn alive and unowned past the answer",
        )
    )
    print("  ok    micro the thread fallback kills its declared spawns at the timeout answer")


def _orphaned(helper: Path, marker: str, limit: float) -> bool:
    """Kill one parent mid-run and hold its worker to `limit`; False when the parent answered before the worker acted."""
    parent = subprocess.Popen(
        [sys.executable, str(helper), marker, str(limit)],
        stdout=subprocess.DEVNULL,
        env={**os.environ, "PYTHONPATH": str(Path(__file__).resolve().parent)},
    )
    marks = [Path(f"{marker}.worker"), Path(f"{marker}.child")]

    def acted() -> bool:
        return all(mark.exists() and mark.read_text(encoding="utf-8").strip() for mark in marks)

    try:
        resilience.wait_until(lambda: acted() or parent.poll() is not None, timeout=limit + 30.0, interval=0.1)
        if parent.poll() is not None or not acted():
            if parent.poll() not in (None, 0):
                _fail(f"the orphan-parent run crashed with exit {parent.returncode}")
            return False
        with contextlib.suppress(ProcessLookupError):
            os.kill(parent.pid, 9)  # the gate-timeout / CI-cancel stand-in: only the parent dies
        parent.wait()
        pids = [int(mark.read_text(encoding="utf-8")) for mark in marks]
        if not resilience.wait_until(lambda: not any(map(_alive, pids)), timeout=limit + 5.0, interval=0.1):
            for pid in filter(_alive, pids):
                os.kill(pid, 9)  # never leak a planted worker or its child into the suite
            _fail(f"the worker outlived its dead parent: worker and child {pids}")
        return True
    finally:
        if parent.poll() is None:
            parent.kill()
        parent.wait()


def watchdog_cases(module: ModuleType, home: str) -> None:
    """PARENT DEATH: the worker is a session of its own, so a caller that dies mid-run (a gate timeout
    kills only the gate's group; CI cancel and Ctrl-C kill the caller) cannot kill it and nothing waits
    it out. A fresh parent runs the overrun program, the case SIGKILLs only that parent, and the worker
    and its spawned child must both be dead within the program's timeout_s plus slack — polled on a
    deadline, never slept for."""
    watchdog_marker = str(Path(home) / "watchdog")
    helper = Path(home) / "orphan_parent.py"
    helper.write_text(
        "import sys\n"
        "\n"
        "import microboundary_test\n"
        "import microprogram\n"
        "\n"
        "program = microboundary_test._WatchdogOverrun()\n"
        "program.timeout_s = float(sys.argv[2])\n"
        'microprogram.REGISTRY["boundary.watchdog"] = program\n'
        'answer = microprogram.run("boundary.watchdog", {"marker": sys.argv[1]})\n'
        "print(answer.status)\n",
        encoding="utf-8",
    )
    limits = (_WatchdogOverrun.timeout_s, 10.0, 32.0)
    # A starved worker that never acted under a short limit proves nothing: only that case gets a longer one.
    if not any(_orphaned(helper, f"{watchdog_marker}-{limit:g}", limit) for limit in limits):
        _fail(f"the orphan-parent run never started its boundary worker inside {limits[-1]:g}s")
    module.CASES.append(
        (
            "a boundary worker whose caller is SIGKILLed mid-run ends itself and its spawned child "
            "within its timeout_s, on its own watchdog",
            "a detached worker that keeps a declared effect running forever because only the dead "
            "parent ever held the timeout",
        )
    )
    print("  ok    micro the boundary worker ends itself when its parent dies first")


def runtimepath_cases(module: ModuleType, home: str) -> None:
    """RUNTIME IMPORT PATH: a caller that registers a program after extending sys.path at run time must
    get the same modules in the worker — the spawn inherits the environment, not the caller's path, so
    the import once failed there and the error blamed the program's own wrapped function."""
    with tempfile.TemporaryDirectory() as runtime_path:
        planted = Path(runtime_path) / "_planted_boundary_path.py"
        planted.write_text('WORD = "resolved through the boundary"\n', encoding="utf-8")
        sys.path.insert(0, runtime_path)
        try:
            with mock.patch.dict(microprogram.REGISTRY, {"boundary.runtimepath": _RuntimePath()}):
                imported = microprogram.run("boundary.runtimepath")
        finally:
            sys.path.remove(runtime_path)
        if imported.status != "ok" or imported.output != "resolved through the boundary":
            _fail(f"a runtime import path did not reach the worker: {imported.to_dict()}")
    module.CASES.append(
        (
            "a program whose module only a runtime sys.path entry can find still resolves in the "
            "boundary worker, which inherits the caller's import path",
            "a registered program answering ModuleNotFoundError blamed on its own wrapped function "
            "because the worker never saw the caller's path",
        )
    )
    print("  ok    micro the worker inherits the caller's runtime import path")


def _overrun(program: Any, key: str, target: Path, suffixes: tuple[str, ...]) -> list[Path]:
    """Every file the program left, across tries; each try must answer unknown at its own limit.

    The limit counts the worker's start (MEASURED: 0.3s idle, over 2s with 40 busy processes on 8 cores). A worker
    killed before it acted proves nothing about the kill, so only that case gets a longer limit, and never a pass."""
    left: list[Path] = []
    for limit in (2.0, 8.0, 32.0):
        program.timeout_s = limit
        base = f"{target}-{limit:g}"
        started = time.perf_counter()
        with mock.patch.dict(microprogram.REGISTRY, {program.name: program}):
            answer = microprogram.run(program.name, {key: base})
        waited = time.perf_counter() - started
        if answer.status != "unknown" or answer.evidence_refs != (f"timeout after {limit:g}s",) or waited > limit + 3:
            _fail(f"the overrun answered {answer.to_dict()} after {waited:.2f}s")
        made = [path for suffix in suffixes if (path := Path(base + suffix)).exists()]
        left += made
        if len(made) == len(suffixes) and all(path.stat().st_size for path in made):
            return left
    _fail(f"{program.name} never acted inside its longest limit: {[path.name for path in left]}")


def run_cases(module: ModuleType) -> None:
    """An effectful overrun ends with its whole group, the stdlib is never patched in place, a worker
    that dies mid-run answers error, an uncrossable answer is error, the declaration is enforced inside
    the worker, a program the boundary cannot pickle still runs on the thread worker — which kills its
    declared spawns at the answer — a worker whose caller dies mid-run ends itself on its own watchdog,
    and a program whose module only a runtime sys.path entry can find resolves in the worker."""
    if subprocess.Popen.__init__.__module__ != "subprocess":
        _fail("importing microprogram patched subprocess.Popen in place")

    with tempfile.TemporaryDirectory() as home:
        spawns = _overrun(_OverrunSpawn(), "marker", Path(home) / "grand", (".direct", ".side"))
        grandchildren = [int(text) for path in spawns if (text := path.read_text(encoding="utf-8").strip())]
        if not resilience.wait_until(lambda: all(not _alive(pid) for pid in grandchildren), timeout=3.0, interval=0.1):
            for pid in grandchildren:
                if _alive(pid):
                    os.kill(pid, 9)  # never leak a planted grandchild into the suite
            _fail(f"the overrun left grandchildren alive: {grandchildren}")

        log = _overrun(_OverrunWrite(), "target", Path(home) / "writer.log", ("",))[-1]
        size_at_answer = log.stat().st_size
        deadline = time.monotonic() + 1.5

        def writer_stays_dead() -> bool:
            return time.monotonic() > deadline and log.stat().st_size == size_at_answer

        if not resilience.wait_until(writer_stays_dead, timeout=2.5, interval=0.25):
            _fail(f"a killed worker kept writing: {size_at_answer} -> {log.stat().st_size}")

        with mock.patch.dict(microprogram.REGISTRY, {"boundary.die": _WorkerDies()}):
            died = microprogram.run("boundary.die")
        if died.status != "error" or not died.evidence_refs[0].startswith("worker exited 7 before answering"):
            _fail(f"a worker that killed itself answered {died.to_dict()}")

        with mock.patch.dict(microprogram.REGISTRY, {"boundary.lock": _UncarriedAnswer()}):
            locked = microprogram.run("boundary.lock")
        if locked.status != "error" or "cannot pickle" not in locked.evidence_refs[0]:
            _fail(f"an uncrossable answer was not a named error: {locked.to_dict()}")

        with mock.patch.dict(microprogram.REGISTRY, {"boundary.undeclared": _UndeclaredSpawn()}):
            undeclared = microprogram.run("boundary.undeclared")
        if undeclared.status != "error" or "refused undeclared spawn" not in " ".join(undeclared.evidence_refs):
            _fail(f"the worker's scope did not refuse: {undeclared.to_dict()}")

        downgrade = Path(home) / "downgrade.txt"

        class LocalWrite:
            name, version, timeout_s = "boundary.downgrade", "1", 30.0
            declared = effects.Declared({"write"})

            def run(self, context: Mapping[str, Any]) -> microprogram.MicroResult:
                downgrade.write_text("planted\n", encoding="utf-8")
                return microprogram.MicroResult(self.name, self.version, "ok")

        with mock.patch.dict(microprogram.REGISTRY, {"boundary.downgrade": LocalWrite()}):
            local = microprogram.run("boundary.downgrade")
        if local.status != "ok" or not downgrade.exists():
            _fail(f"the thread downgrade lost a run: {local.to_dict()}")

        fallback_cases(module, home)
        watchdog_cases(module, home)
        runtimepath_cases(module, home)
    module.CASES.append(
        (
            "an effectful step that overruns is killed with its whole process group, a worker that dies "
            "answers error, and the stdlib is never patched in place",
            "an abandoned worker still writing or spawning after its timeout, grandchildren left running, "
            "or a monkeypatched subprocess living past the import",
        )
    )
    print("  ok    micro effectful steps die with their whole group at the timeout")
