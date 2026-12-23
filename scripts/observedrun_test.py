"""`headron run` cases: what it reports as changed, whose exit code it returns, what a signal does, what it keeps."""

from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import tempfile
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import ModuleType
from typing import Any, cast

from terminal_test import prove

ROOT = cast(Any, None)  # bound by run() from the running atlas_test module
PY = sys.executable
SECRET = "argument-that-could-be-a-key"
WORK = """
import pathlib, subprocess, sys
p = pathlib.Path
p("edited.txt").write_text("after"); p("dirty.txt").write_text("again"); p("new file.txt").write_text("n")
p("gone.txt").unlink(); p("restored.txt").write_text("base"); p("committed.txt").write_text("c")
subprocess.run(["git", "add", "committed.txt", "kept.txt"], check=True)
subprocess.run(["git", *sys.argv[2:], "commit", "-qm", "x", "committed.txt", "kept.txt"], check=True)
print("child out"); print("child err", file=sys.stderr); print(sys.stdin.read()); raise SystemExit(7)
"""
AUTHOR = ("-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "commit.gpgsign=false")


def _argv(*argv: str) -> list[str]:
    return [PY, str(ROOT / "scripts" / "atlas.py"), "run", *argv]


def _env() -> dict[str, str]:
    return os.environ | {"HEADRON_ROOT": str(ROOT), "CODE_DEVELOPMENT_ROOT": str(ROOT)}


def _run(cwd: Path, *argv: str) -> tuple[int, str, str]:
    out = subprocess.run(
        _argv(*argv), cwd=cwd, env=_env(), input="typed", capture_output=True, text=True, check=False, timeout=90
    )
    return out.returncode, out.stdout, out.stderr


def _repository(home: Path) -> Path:
    repo = home / "consumer"
    repo.mkdir()
    subprocess.run(["git", "init", "-q", "-b", "work"], cwd=repo, check=True, timeout=30)
    for name in ("edited", "dirty", "gone", "restored", "kept", "still"):
        (repo / f"{name}.txt").write_text("base", encoding="utf-8")
    subprocess.run(["git", "add", "."], cwd=repo, check=True, timeout=30)
    subprocess.run(["git", *AUTHOR, "commit", "-qm", "base"], cwd=repo, check=True, timeout=30)
    for name in ("dirty", "restored", "kept", "still"):  # someone's unfinished work, from before the run
        (repo / f"{name}.txt").write_text("before", encoding="utf-8")
    return repo


def _change_problems() -> list[str]:
    problems = []
    with tempfile.TemporaryDirectory(prefix="headron-run-") as scratch:
        repo = _repository(Path(scratch).resolve())
        rc, out, err = _run(repo, "--json", "--", PY, "-c", WORK, SECRET, *AUTHOR)
        if rc != 7 or out != "child out\ntyped\n" or not err.startswith("child err\n"):
            problems.append(f"the command lost its exit code or its streams: rc={rc} {out[:80]!r} {err[:200]!r}")
        record = json.loads(err.splitlines()[-1]) if err.strip() else {}
        row = record.get("run") or {}
        wanted = sorted(f"{n}.txt" for n in ("committed", "dirty", "edited", "gone", "new file", "restored"))
        if row.get("paths") != wanted or row.get("changed") != len(wanted):
            problems.append(f"changed {row.get('paths')}, expected {wanted}")
        if row.get("exit") != 7 or row.get("head_before") == row.get("head_after"):
            problems.append(f"the record is not about this run: {row}")
        import packmanifest  # noqa: PLC0415

        schema = json.loads((ROOT / "tools/atlas-output.schema.json").read_text(encoding="utf-8"))
        problems += packmanifest.validate(record, schema, "run")[:2]
        rc, out, _ = _run(repo, "--json")
        if rc or json.loads(out) != record:
            problems.append(f"the last run was not read back: rc={rc} {out[:120]!r}")
        kept = repo / ".git" / "headron-runs.jsonl"
        if SECRET in kept.read_text(encoding="utf-8") + err:
            problems.append("an argument of the command was recorded")
        kept.write_text(kept.read_text(encoding="utf-8") * 60, encoding="utf-8")
        rc, _, err = _run(repo, PY, "-c", "pass")
        if rc or "no file changed" not in err or len(kept.read_text(encoding="utf-8").splitlines()) != 50:
            problems.append(f"an idle run named a change, or the history grew: rc={rc} {err[:120]!r}")
    return problems


def _refusal_problems() -> list[str]:
    import mcp_tools  # noqa: PLC0415

    with tempfile.TemporaryDirectory(prefix="headron-run-") as scratch:
        plain = Path(scratch).resolve()
        outside, absent = _run(plain, PY, "-c", "print('ran')"), _run(ROOT, "--", "no-such-program-here")
    problems = [] if "run" in mcp_tools.UNOFFERED else ["`run` is offered over the read-only MCP tool"]
    if outside[0] != 2 or outside[1] or "REFUSED: " not in outside[2]:
        problems.append(f"ran outside a repository: {outside}")
    if absent[0] != 127 or "NOT RUN" not in absent[2]:
        problems.append(f"a missing program was not named: {absent}")
    return problems


def _signalled(repo: Path, body: str, send: Callable[[int], None]) -> tuple[int, str]:
    # a background shell starts its children with Ctrl-C ignored, and that would hide a missing handler
    fresh = "import os, signal, sys; signal.signal(signal.SIGINT, signal.SIG_DFL); os.execv(sys.argv[1], sys.argv[1:])"
    child = subprocess.Popen(
        [PY, "-c", fresh, *_argv("--", PY, "-c", body)],
        cwd=repo,
        env=_env(),
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        text=True,
        start_new_session=True,
    )
    try:
        assert child.stdout is not None
        if child.stdout.readline() != "ready\n":
            return -1, "the command never started"
        send(child.pid)
        out, _ = child.communicate(timeout=12)
        return child.returncode, out
    except subprocess.TimeoutExpired:
        return -1, "still running 12s after the signal"
    finally:
        if child.poll() is None:
            os.killpg(child.pid, signal.SIGKILL)
            child.wait(timeout=10)


def _first_process() -> tuple[int, str]:
    """The MCP server posing as a container's process 1, told to stop once it has answered."""
    posed = "import os, sys; os.getpid = lambda: 1; import atlas_cli; sys.argv = ['headron-mcp']; atlas_cli.mcp_main()"
    ask = {"jsonrpc": "2.0", "id": 1, "method": "ping"}
    with subprocess.Popen(
        [PY, "-c", posed],
        cwd=ROOT / "scripts",
        env=_env(),
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        text=True,
    ) as child:
        assert child.stdin is not None
        assert child.stdout is not None
        try:
            child.stdin.write(json.dumps(ask) + "\n")
            child.stdin.flush()
            said = child.stdout.readline()
            child.terminate()
            return child.wait(timeout=12), said
        except subprocess.TimeoutExpired:
            return -1, "still running 12s after the signal"
        finally:
            child.kill()


def _signal_problems() -> list[str]:
    if not hasattr(os, "killpg"):
        return []
    # answers Ctrl-C slowly, as an agent cancelling a turn does; os.write, as the signal can land inside a print
    cancels = (
        "import os, signal, sys, time\n"
        "def answer(*_):\n    time.sleep(1); os.write(1, b'cancelled\\n'); sys.exit(5)\n"
        "signal.signal(signal.SIGINT, answer)\nos.write(1, b'ready\\n')\ntime.sleep(60)"
    )
    waits = "import time\nprint('ready', flush=True)\ntime.sleep(60)"
    with tempfile.TemporaryDirectory(prefix="headron-run-") as scratch:
        repo = _repository(Path(scratch).resolve())
        with ThreadPoolExecutor(3) as pool:
            asked = pool.submit(_signalled, repo, cancels, lambda pid: os.killpg(pid, signal.SIGINT))
            told = pool.submit(_signalled, repo, waits, lambda pid: os.kill(pid, signal.SIGTERM))
            first = pool.submit(_first_process)
        interrupted, stopped, contained = asked.result(), told.result(), first.result()
    problems = []
    if interrupted != (5, "cancelled\n"):
        problems.append(f"Ctrl-C did not leave the command to answer: {interrupted}")
    if stopped[0] != 128 + signal.SIGTERM:
        problems.append(f"a stop was not passed on to the command: {stopped}")
    if contained[0] != 128 + signal.SIGTERM:
        problems.append(f"a container's first process did not answer a stop: {contained}")
    return problems


def _environment_problems() -> list[str]:
    probe = (
        "import sys, types\nsys.path.insert(0, 'scripts')\n"
        "fake = types.ModuleType('atlas_cli'); fake.CALLER_ENV = {'PATH': '/usr/bin:/bin', 'HOME': '/caller'}\n"
        "sys.modules['atlas_cli'] = fake\nimport observedrun\n"
        f"raise SystemExit(observedrun._execute([{PY!r}, '-c', 'import json, os; print(json.dumps(dict(os.environ)))']))"
    )
    out = subprocess.run(
        [PY, "-c", probe], cwd=ROOT, env=_env(), capture_output=True, text=True, check=False, timeout=60
    )
    given = json.loads(out.stdout) if out.returncode == 0 else {}
    if given.get("HOME") != "/caller" or "HEADRON_ROOT" in given:
        return [f"the command got this install's variables: rc={out.returncode} {out.stderr[-200:]}"]
    return []


SCRIPT = "scripts/observedrun.py"
PLANTS = (
    (
        _change_problems,
        "`headron run` returns the command's exit code and names exactly what changed",
        "someone's earlier edit reported as the run's, a change missed, or an argument kept",
        (
            (SCRIPT, "    return code\n", "    return 0\n"),
            (SCRIPT, "if p not in before[1] or before[1][p] != _content(tree / p)", "if p in now"),
            (SCRIPT, "if base != before[0] else []", "if False else []"),
            (SCRIPT, '"program": Path(command[0]).name', '"program": " ".join(command)'),
            (SCRIPT, "*lines[1 - KEEP :]", "*lines"),
        ),
    ),
    (
        _refusal_problems,
        "`headron run` refuses outside a repository, names a missing program, and is not offered over MCP",
        "a command run where nothing can be recorded, or run by a read-only tool",
        (
            (SCRIPT, "if missing := missing_command(command[0]):", "if missing := '':"),
            ("scripts/verifyinputs.py", "if tree == resolved_once(ROOT) and", "if False and"),
        ),
    ),
    (
        _signal_problems,
        "Ctrl-C is left to the command and a stop is passed on",
        "an agent killed by the Ctrl-C that only cancels its turn, or left running after a stop",
        (
            (SCRIPT, "signal.signal(signal.SIGINT, lambda *_: None)", "signal.getsignal(signal.SIGINT)"),
            (SCRIPT, "child.send_signal(got)", "None"),
            ("scripts/atlas_cli.py", "if os.getpid() == 1:", "if False:"),
        ),
    ),
    (
        _environment_problems,
        "the command gets the caller's environment",
        "the variables this install set for itself handed to the command",
        ((SCRIPT, 'getattr(cli, "CALLER_ENV", None)', "None"),),
    ),
)


def run(module: ModuleType) -> None:
    global ROOT
    ROOT = module.ROOT
    prove(PLANTS, module)
