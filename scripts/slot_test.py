#!/usr/bin/env python3
"""Planted case: one heavy suite per machine, across repositories — slot.py refuses the second, never deadlocks the nested."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from types import ModuleType
from unittest import mock

import slot
from resilience import wait_until

SLOT = str(Path(__file__).resolve().parent / "slot.py")


def _run(env: dict[str, str], *args: str, timeout: float = 60):
    return subprocess.run([sys.executable, SLOT, *args], env=env, capture_output=True, text=True, timeout=timeout)


def _status(env: dict[str, str]) -> dict:
    telemetry = subprocess.run(
        [sys.executable, "-c", "import json, slot; print(json.dumps(slot.slot_status()))"],
        cwd=Path(SLOT).parent,
        env=env,
        capture_output=True,
        text=True,
        timeout=5,
        check=False,
    )
    if telemetry.returncode:
        raise SystemExit(f"FAIL slot telemetry crashed: {telemetry.stderr!r}")
    return json.loads(telemetry.stdout)


def _held(env: dict[str, str]) -> int:
    return _status(env)["held"]


def unknown_queue_case() -> None:
    """An unreadable queue directory reported queue_depth 0: a machine it could not see read as idle."""
    with tempfile.TemporaryDirectory() as tmp:
        lock = Path(tmp) / "suite.lock"
        env = {**os.environ, "HEADRON_SLOT_LOCK": str(lock), "HEADRON_SLOTS": "1"}
        env.pop("HEADRON_SLOT_HELD", None)
        clean = _status(env)
        if clean["queue_depth"] != 0 or clean["unknown"]:
            raise SystemExit(f"FAIL a readable, empty queue did not read 0 with nothing unknown: {clean!r}")
        lock.with_name(f"{lock.name}.queue").write_text("not a directory")
        torn = _status(env)
    if torn["queue_depth"] is not None or not any(item.startswith("queue:") for item in torn["unknown"]):
        raise SystemExit(f"FAIL an unreadable queue was reported as a count, not unknown: {torn!r}")
    print("  ok    an unreadable slot queue reads as unknown with its reason, never as depth 0")


def slot_case(module: ModuleType | None) -> None:
    """The suite lock was one per git common dir: another repository's suite took the same cores unrefused."""
    with tempfile.TemporaryDirectory() as tmp:
        env = {**os.environ, "HEADRON_SLOT_LOCK": str(Path(tmp) / "suite.lock"), "HEADRON_SLOTS": "1"}
        env.pop("HEADRON_SLOT_HELD", None)
        env.pop("HEADRON_SLOT_WORKERS", None)  # the default cap is read below, not the one this suite was started with
        env["GOFLAGS"] = "-mod=mod -p=8"  # an outer slot's cap is replaced, other flags kept
        probe = "import os; print(os.environ['GOFLAGS'], os.environ['HEADRON_SLOT_HELD'].isdigit())"
        done = _run(env, "--", sys.executable, "-c", probe)
        if done.returncode != 0 or done.stdout.split() != ["-mod=mod", "-p=2", "True"]:
            raise SystemExit(
                f"FAIL a free slot did not run its command capped and handed down: {done.returncode} {done.stdout!r}"
            )
        if _run(env, "--", sys.executable, "-c", "raise SystemExit(7)").returncode != 7:
            raise SystemExit("FAIL slot swallowed its command's exit code")
        holder = subprocess.Popen(
            [sys.executable, SLOT, "--", sys.executable, "-c", "import time; time.sleep(30)"], env=env
        )
        try:
            if not wait_until(lambda: _run(env, "--status").returncode == 75, timeout=20, interval=0.2):
                raise SystemExit("FAIL the holder never showed as holding the slot")
            if _held(env) != 1:
                raise SystemExit("FAIL held slot telemetry did not count the live holder")
            second = _run(env, "--wait", "0", "--", "true")
            if second.returncode != 75 or f"pid {holder.pid}" not in second.stderr:
                raise SystemExit(
                    f"FAIL a second suite on a held slot was not BUSY naming the holder: {second.returncode} {second.stderr!r}"
                )
            forged = _run({**env, "HEADRON_SLOT_HELD": "999999"}, "--wait", "0", "--", "true")
            if forged.returncode != 75:
                raise SystemExit("FAIL a dead HEADRON_SLOT_HELD pid was trusted as the slot's holder")
        finally:
            holder.kill()
            holder.wait(timeout=30)
        nested = _run(env, "--", sys.executable, SLOT, "--wait", "0", "--", "true")
        if nested.returncode != 0:
            raise SystemExit(
                f"FAIL a suite inside the slot deadlocked on its own holder: {nested.returncode} {nested.stderr!r}"
            )
        if _run(env, "--status").returncode != 0:
            raise SystemExit("FAIL a killed holder's slot was not released")
        if _held(env) != 0:
            raise SystemExit("FAIL telemetry reported a released slot as held from its last holder's note")
    print("  ok    one suite per machine: the second is BUSY naming the holder, the nested runs inside")
    queue_case()


def queue_case() -> None:
    """A waiter queues for the held slot and runs once it frees; a dead ticket ahead of it is swept, not waited on."""
    with tempfile.TemporaryDirectory() as tmp:
        env = {**os.environ, "HEADRON_SLOT_LOCK": str(Path(tmp) / "suite.lock"), "HEADRON_SLOTS": "1"}
        env.pop("HEADRON_SLOT_HELD", None)
        queue = Path(tmp) / "suite.lock.queue"
        queue.mkdir()
        (queue / "00000000000000000001-999999").touch()  # a ticket whose process is gone, first in line
        holder = subprocess.Popen(
            [sys.executable, SLOT, "--", sys.executable, "-c", "import time; time.sleep(3)"], env=env
        )
        try:
            if not wait_until(lambda: _run(env, "--status").returncode == 75, timeout=20, interval=0.2):
                raise SystemExit("FAIL the queue case's holder never took the slot")
            waited = _run(env, "--wait", "60", "--", "true", timeout=120)
            if waited.returncode != 0 or "queued behind" not in waited.stderr:
                raise SystemExit(
                    f"FAIL a queued suite did not run once the slot freed: {waited.returncode} {waited.stderr!r}"
                )
        finally:
            holder.wait(timeout=30)
        if any(queue.iterdir()):
            raise SystemExit("FAIL a queue ticket outlived its waiter")
    print("  ok    queued suites: a waiter runs when the slot frees, a dead ticket ahead is swept, no ticket leaks")


def _hold(env: dict[str, str]):
    return subprocess.Popen([sys.executable, SLOT, "--", sys.executable, "-c", "import time; time.sleep(30)"], env=env)


def second_slot_case() -> None:
    """One slot queued a land's CI an hour behind another repository's: HEADRON_SLOTS=2 runs the second, refuses the third."""
    with tempfile.TemporaryDirectory() as tmp:
        env = {**os.environ, "HEADRON_SLOT_LOCK": str(Path(tmp) / "suite.lock"), "HEADRON_SLOTS": "2"}
        env.pop("HEADRON_SLOT_HELD", None)
        env["HEADRON_SLOT_IDLE"] = "0"  # the machine's real load never withholds slot 2 here
        lock = Path(tmp) / "suite.lock"
        first = _hold(env)
        try:
            if not wait_until(lambda: lock.exists() and lock.read_text().startswith("pid"), timeout=20, interval=0.2):
                raise SystemExit("FAIL the first holder never took slot 1")
            # PLANTED: slot 2 is free, but a 100% idle floor leaves zero headroom to grant another slot
            loaded = _run({**env, "HEADRON_SLOT_IDLE": "1"}, "--wait", "0", "--", "true")
            if loaded.returncode != 75 or "withheld" not in loaded.stderr:
                raise SystemExit(
                    f"FAIL a loaded machine handed out a second slot: {loaded.returncode} {loaded.stderr!r}"
                )
            if _run(env, "--wait", "0", "--", "true").returncode != 0:
                raise SystemExit("FAIL a second suite was refused while slot 2 was free")
            second = _hold(env)
            try:
                if not wait_until(lambda: _run(env, "--status").returncode == 75, timeout=20, interval=0.2):
                    raise SystemExit("FAIL two holders did not fill both slots")
                third = _run(env, "--wait", "0", "--", "true")
                if (
                    third.returncode != 75
                    or f"pid {first.pid}" not in third.stderr
                    or f"pid {second.pid}" not in third.stderr
                ):
                    raise SystemExit(
                        f"FAIL a third suite was not BUSY naming both holders: {third.returncode} {third.stderr!r}"
                    )
            finally:
                second.kill()
                second.wait(timeout=30)
        finally:
            first.kill()
            first.wait(timeout=30)
        if _run({**env, "HEADRON_SLOTS": "0"}, "--status").returncode == 0:
            raise SystemExit("FAIL HEADRON_SLOTS=0 was accepted instead of refused")
        if _run({**env, "HEADRON_SLOTS": "999"}, "--status").returncode == 0:
            raise SystemExit("FAIL HEADRON_SLOTS=999 was accepted instead of refused")
        no_slots = {k: v for k, v in env.items() if k != "HEADRON_SLOTS"}
        if _run({**no_slots, "HEADRON_SLOT_WORKERS": "0"}, "--status").returncode == 0:
            raise SystemExit("FAIL HEADRON_SLOT_WORKERS=0 was accepted instead of refused")
        sized = min(slot.MAX_SLOTS, max(1, (os.cpu_count() or 1) // 2))  # capped at MAX_SLOTS even on huge hosts
        with (
            mock.patch.object(slot.os, "cpu_count", return_value=512),
            mock.patch.dict(os.environ, {"HEADRON_SLOT_WORKERS": "1"}, clear=False),
        ):
            os.environ.pop("HEADRON_SLOTS", None)
            if slot.slot_count() != slot.MAX_SLOTS:
                raise SystemExit(f"FAIL slot_count exceeded MAX_SLOTS ({slot.slot_count()} > {slot.MAX_SLOTS})")
        unset = {**no_slots, "HEADRON_SLOT_WORKERS": "1"}
        if f"free ({sized} slots)" not in _run(unset, "--status").stdout:
            raise SystemExit(f"FAIL an unset HEADRON_SLOTS was not sized by the cores ({sized})")
    print(
        "  ok    two slots: the second runs, the third is BUSY naming both, an unmet idle floor withholds the second, unset sizes by cores"
    )


def root_env_case() -> None:
    """`headron slot` exported its install's HEADRON_ROOT to the command: a worktree suite checked the main checkout."""
    scripts = Path(__file__).resolve().parent
    probe = (
        "import os; print(os.environ.get('HEADRON_ROOT', 'unset'), os.environ.get('CODE_DEVELOPMENT_ROOT', 'unset'))"
    )
    cli = f"import sys; sys.path.insert(0, {str(scripts)!r}); import atlas_cli; sys.exit(atlas_cli.main(sys.argv[1:]))"
    with tempfile.TemporaryDirectory() as tmp:
        env = {
            k: v
            for k, v in os.environ.items()
            if k not in ("HEADRON_ROOT", "CODE_DEVELOPMENT_ROOT", "HEADRON_SLOT_HELD")
        }
        env["HEADRON_SLOT_LOCK"] = str(Path(tmp) / "suite.lock")
        args = [sys.executable, "-c", cli, "--atlas-root", str(scripts.parent), "slot", "--wait", "0", "--"]
        done = subprocess.run([*args, sys.executable, "-c", probe], env=env, capture_output=True, text=True, timeout=60)
        if done.returncode != 0 or done.stdout.split() != ["unset", "unset"]:
            raise SystemExit(f"FAIL headron slot handed its own root to the command: {done.returncode} {done.stdout!r}")
    print("  ok    headron slot hands the command the caller's root variables, not its install's")


def atlas_busy_case() -> None:
    """Pinned to slot 1 alone, the planted suite passed or failed on whichever slot its parent happened to hold."""
    root = Path(__file__).resolve().parent.parent
    with tempfile.TemporaryDirectory() as tmp:
        lock = Path(tmp) / "suite.lock"
        env = {
            **os.environ,
            "HEADRON_SLOT_LOCK": str(lock),
            "HEADRON_SLOTS": "1",
            "ATLAS_LOCK_WAIT": "0",
            "HEADRON_SLOT_WAIT": "0",
        }
        env.pop("HEADRON_SLOT_HELD", None)
        holder = _hold(env)
        try:
            if not wait_until(lambda: lock.exists() and lock.read_text().startswith("pid"), timeout=20, interval=0.2):
                raise SystemExit("FAIL the holder never took the slot")
            suite = subprocess.run(
                [sys.executable, "scripts/atlas_test.py"], cwd=root, env=env, capture_output=True, timeout=120
            )
        finally:
            holder.kill()
            holder.wait(timeout=30)
    if suite.returncode != 75:
        raise SystemExit(
            f"FAIL a planted suite on a held slot was not refused BUSY: {suite.returncode} {suite.stderr[-300:]!r}"
        )
    print("  ok    a planted suite on a held machine slot is refused BUSY at once")


def idle_gate_case() -> None:
    """The gate reads idle CPU ticks, not the load average: load 14-22 hid 2.5 free cores and serialized every land."""
    import slot

    def reader(*samples: tuple[int, int] | None):
        left = list(samples)
        return lambda: left.pop(0)

    no_wait = lambda _s: None  # noqa: E731
    saved = os.environ.pop("HEADRON_SLOT_IDLE", None)
    try:
        # 300 of 800 ticks idle (37.5%) clears the 25% floor; 100 of 800 (12.5%) does not
        if not slot.spare_cores(reader((0, 0), (300, 800)), no_wait):
            raise SystemExit("FAIL 37.5% idle cores were refused a second suite")
        if slot.spare_cores(reader((0, 0), (100, 800)), no_wait):
            raise SystemExit("FAIL 12.5% idle cores were granted a second suite")
        # PLANTED: no tick reader on this host — never a guess, never a grant
        if slot.spare_cores(reader(None), no_wait) or slot.spare_cores(reader((0, 0), None), no_wait):
            raise SystemExit("FAIL a host that cannot measure its cores was granted a second suite")
        # PLANTED: Mach's 32-bit counters wrapped inside the window; the modulo delta is still 300 of 800
        wrapped = slot.idle_share(reader((2**32 - 100, 2**32 - 400), (200, 400)), no_wait)
        if wrapped != 300 / 800:
            raise SystemExit(f"FAIL a wrapped tick counter read as {wrapped}, not 0.375 idle")
        # PLANTED: a grant, then an immediate second ask: the first suite's load cannot show yet
        now = [0.0]
        admit = slot.admitter(settle_s=10, clock=lambda: now[0], room=lambda: True)
        if not admit() or admit():
            raise SystemExit("FAIL the admitter granted twice inside one settle window")
        now[0] = 10.5
        if not admit():
            raise SystemExit("FAIL the admitter never granted again after the settle window")
        if slot.admitter(room=lambda: False)():
            raise SystemExit("FAIL the admitter granted a suite the cores had no room for")
        if slot.cpu_ticks() is None and sys.platform in ("darwin", "linux"):
            raise SystemExit(f"FAIL this {sys.platform} host has a tick reader and it returned nothing")
        for bad_idle in ("nan", "-0.1", "2"):
            os.environ["HEADRON_SLOT_IDLE"] = bad_idle
            try:
                slot.idle_floor()
            except SystemExit:
                pass
            else:
                raise SystemExit(f"FAIL HEADRON_SLOT_IDLE={bad_idle!r} was accepted instead of refused")
    finally:
        if saved is not None:
            os.environ["HEADRON_SLOT_IDLE"] = saved
        else:
            os.environ.pop("HEADRON_SLOT_IDLE", None)
    print("  ok    idle gate: ticks not load, no reader no grant, wrapped counters, one grant per settle")


def missing_command_case() -> None:
    """A missing worktree interpreter surfaced as taskpolicy's opaque `posix_spawn` error, blamed on the suite."""
    with tempfile.TemporaryDirectory() as tmp:
        env = {**os.environ, "HEADRON_SLOT_LOCK": str(Path(tmp) / "suite.lock"), "HEADRON_SLOTS": "1"}
        env.pop("HEADRON_SLOT_HELD", None)
        done = _run(env, "--wait", "0", "--", f"{tmp}/.venv/bin/python", "-c", "pass")
    if done.returncode != 127 or "NOT RUN" not in done.stderr or "has no" not in done.stderr:
        raise SystemExit(f"FAIL a missing .venv interpreter was not named: rc={done.returncode} {done.stderr!r}")
    print("  ok    a missing interpreter is named NOT RUN (127) before the slot, never an opaque spawn error")


def run(module: ModuleType | None) -> None:
    missing_command_case()
    slot_case(module)
    unknown_queue_case()
    second_slot_case()
    idle_gate_case()
    root_env_case()
    atlas_busy_case()


if __name__ == "__main__":
    run(None)
