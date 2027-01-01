#!/usr/bin/env python3
"""Planted case: an agent that never answered is NOT RUN, never a 0 solved that gets recorded."""

from __future__ import annotations

import contextlib
import copy
import io
import pathlib
import sys
import tempfile
from collections.abc import Callable
from types import ModuleType
from typing import Any


def _planter(
    base: dict, target: Callable[[dict], dict], errors: Callable[[dict], list[str]]
) -> Callable[[Callable[[dict, dict], object]], list[str]]:
    """One plant: copy the measured record, apply the change at its target, return what the validator refuses."""

    def planted(change: Callable[[dict, dict], object]) -> list[str]:
        doc = copy.deepcopy(base)
        change(doc, target(doc))
        return errors(doc)

    return planted


def agentbench_case(module: ModuleType) -> None:
    """agentbench printed 'solved 0/4 · gates clean 4/4 · $0.000' for four API errors and --record would have kept it."""
    import agentbench

    dead = {
        "solved": False,
        "gates_clean": True,
        "seconds": 5.0,
        "turns": 0,
        "tokens": 0,
        "cost_usd": 0,
        "agent_error": True,
    }
    saved_run, saved_which, saved_root = agentbench.run, agentbench.shutil.which, agentbench.ROOT
    preflight = {n: getattr(agentbench, n) for n in ("missing_runners", "plant_errors", "seed_problem")}
    agentbench.run = lambda task, arm, model: dict(dead)
    agentbench.shutil.which = lambda name: "/bin/true"
    # the preflights have their own cases; left live, a machine without pytest stopped here and passed on the wrong NOT RUN
    agentbench.missing_runners = agentbench.plant_errors = lambda tasks: []
    agentbench.seed_problem = lambda task: None
    out = io.StringIO()
    with tempfile.TemporaryDirectory() as scratch:
        # the unfixed code wrote its zeros to ROOT/benchmarks/agent-latest.json: a plant must never reach the real record
        (pathlib.Path(scratch) / "benchmarks").mkdir()
        agentbench.ROOT = pathlib.Path(scratch)
        try:
            with contextlib.redirect_stdout(out):
                code = agentbench.main(["--record"])
        finally:
            agentbench.run, agentbench.shutil.which, agentbench.ROOT = saved_run, saved_which, saved_root
            for name, real in preflight.items():
                setattr(agentbench, name, real)
        recorded = (pathlib.Path(scratch) / "benchmarks" / "agent-latest.json").exists()
    if code != 2 or "(agent API error)" not in out.getvalue() or recorded:
        raise SystemExit(
            f"FAIL agentbench read an API-errored run as a result: exit {code}, recorded={recorded}: {out.getvalue()!r}"
        )
    module.CASES.append(
        (
            "an agent run that errored is NOT RUN at exit 2 and nothing is recorded",
            "a dead API scored as a clean 0 solved, and --record kept it as the benchmark",
        )
    )
    print("  ok    an errored agent run is NOT RUN, never a recorded 0")


def runner_case(module: ModuleType) -> None:
    """The VPS had no pytest: every task test failed, and agentbench printed 'solved 0/4' for both arms.

    A gate whose tool is absent was skipped instead, so a file nothing had checked counted as clean."""
    import json

    import agentbench

    with tempfile.TemporaryDirectory() as tmp:
        root = pathlib.Path(tmp)
        (root / "t").mkdir()
        spec = {"prompt": "p", "source": "s.py", "test": ["python3", "-m", "no_such_runner_module_xyz", "-q"]}
        (root / "t" / "task.json").write_text(json.dumps(spec), encoding="utf-8")
        real = agentbench.TASKS, agentbench.gate_lines
        agentbench.TASKS, agentbench.gate_lines = root, lambda *_: [["python3", "-c", ""], ["pytest", "s.py"]]
        try:
            absent = agentbench.missing_runners(["t"])
            spec["test"] = ["python3", "-m", "json.tool", "--help"]
            (root / "t" / "task.json").write_text(json.dumps(spec), encoding="utf-8")
            present = agentbench.missing_runners(["t"])
            agentbench.gate_lines = lambda *_: [["no_such_gate_tool_xyz", "check"]]
            ungated = agentbench.missing_runners(["t"])
        finally:
            agentbench.TASKS, agentbench.gate_lines = real
    if absent != ["python3 -m no_such_runner_module_xyz"] or present:
        raise SystemExit(f"FAIL agentbench runner preflight: absent={absent} present={present}")
    if ungated != ["no_such_gate_tool_xyz"]:
        raise SystemExit(f"FAIL agentbench would score a gate nothing ran as clean: missing={ungated}")
    module.CASES.append(
        (
            "a task test runner that cannot start is NOT RUN before any agent is spent",
            "a missing pytest scored every task 0 and the 0 read as the agent's",
        )
    )
    print("  ok    a missing task test runner is NOT RUN, never a 0 solved")


# Reference fixes live HERE, never in benchmarks/agent/<task>/: agentbench copies every file there into the agent's scratch
REFERENCE = {
    "dedupe": "def dedupe(items):\n    return list(dict.fromkeys(items))\n",
    "duration": (
        "import re\n\n\ndef seconds(text):\n    units = {'h': 3600, 'm': 60, 's': 1}\n"
        "    return sum(int(n) * units[u] for n, u in re.findall(r'(\\d+)([hms])', text))\n"
    ),
    "window": "def window(xs, n):\n    return [xs[i : i + n] for i in range(len(xs) - n + 1)]\n",
    "safejoin": (
        "import os\n\n\ndef safe_join(base, name):\n    root = os.path.normpath(base)\n"
        "    path = os.path.normpath(os.path.join(root, name))\n"
        "    if os.path.commonpath([root, path]) != root:\n        raise ValueError(name)\n    return path\n"
    ),
    "sqlparam": (
        "def find_user(conn, name):\n"
        "    return conn.execute('SELECT id, name FROM users WHERE name = ? ORDER BY id', (name,)).fetchall()\n"
    ),
    "pairsum": (
        "def has_pair(xs, target):\n    seen = set()\n    for x in xs:\n        if target - x in seen:\n"
        "            return True\n        seen.add(x)\n    return False\n"
    ),
    "invoice": (
        "from decimal import Decimal\n\n"
        "CODES = {'SAVE10': (Decimal('10'), Decimal('50.00')), 'SAVE25': (Decimal('25'), Decimal('200.00'))}\n\n\n"
        "def discount(subtotal, code):\n    if code not in CODES:\n        return Decimal('0')\n"
        "    percent, minimum = CODES[code]\n    return subtotal * percent / 100 if subtotal >= minimum else Decimal('0')\n"
    ),
}


def plant_case(module: ModuleType) -> None:
    """The first external freebench run: ratelimit's plant passed its own test, and dedupe's passed on 8 of 41 hash seeds — free solves."""
    import json

    import agentbench

    tasks = sorted(p.name for p in agentbench.TASKS.iterdir() if (p / "task.json").is_file())
    if sorted(REFERENCE) != tasks:
        raise SystemExit(
            f"FAIL every agent task needs a reference fix here: tasks={tasks} references={sorted(REFERENCE)}"
        )
    if bad := agentbench.plant_errors(tasks):
        raise SystemExit(f"FAIL an agent task's plant does not fail its own test: {bad}")
    for task in tasks:
        for seed in range(4):  # a reference fix is order-free; the plants carry the full seed sweep
            got = agentbench.test_outcomes(task, REFERENCE[task], seed)
            if not got or set(got.values()) != {"pass"}:
                raise SystemExit(f"FAIL {task}: the reference fix does not pass its test (seed {seed}): {got}")
    # the plant: a task whose test the unchanged source already passes, and one whose plant only fails on some seeds
    with tempfile.TemporaryDirectory() as tmp:
        root = pathlib.Path(tmp)
        for name, source in (
            ("free", "def f():\n    return 1\n"),
            ("flaky", "def f():\n    return list({'b', 'a', 'c'})\n"),
        ):
            (root / name).mkdir()
            (root / name / "task.json").write_text(
                json.dumps({"prompt": "p", "source": "m.py", "test": []}), encoding="utf-8"
            )
            (root / name / "m.py").write_text(source, encoding="utf-8")
        (root / "free" / "test_m.py").write_text(
            "from m import f\n\n\ndef test_f():\n    assert f() == 1\n", encoding="utf-8"
        )
        (root / "flaky" / "test_m.py").write_text(
            "from m import f\n\n\ndef test_f():\n    assert f() == ['b', 'a', 'c']\n", encoding="utf-8"
        )
        real = agentbench.TASKS
        agentbench.TASKS = root
        try:
            caught = agentbench.plant_errors(["free", "flaky"])
        finally:
            agentbench.TASKS = real
    if len(caught) != 2 or not all("PASSES its own test" in c for c in caught):
        raise SystemExit(f"FAIL a plant that passes its own test, always or on some seeds, was not refused: {caught}")
    module.CASES.append(
        (
            "every agent task's plant fails its test by assertion on every hash seed, and its reference fix passes",
            "a plant that already passed its test scored every arm solved, so the bench counted free points",
        )
    )
    print("  ok    every agent-task plant fails its own test, and a reference fix passes it")


def record_case(module: ModuleType) -> None:
    """The first external freebench run scored errors as 0, named five router chains that served one model as five
    models, and crowned a winner inside its own noise: every kept external record is held to agentbench."""
    import json

    import agentbench
    from atlascore import ROOT

    kept = sorted(ROOT.glob(agentbench.EXTERNAL_RECORDS))
    if not kept:
        raise SystemExit(f"FAIL no external record matches {agentbench.EXTERNAL_RECORDS}: the case would prove nothing")
    for path in kept:
        if bad := agentbench.record_errors(json.loads(path.read_text(encoding="utf-8"))):
            raise SystemExit(f"FAIL {path.name}: {bad}")
    docs = [json.loads(path.read_text(encoding="utf-8")) for path in kept]
    base = next(d for d in docs if "rounds" in d)
    rnd, lane = next(
        (r, n)
        for r, row in base["rounds"].items()
        for n, g in row["lanes"].items()
        if g.get("resolved_model") and g["errors"]
    )

    planted = _planter(base, lambda d: d["rounds"][rnd]["lanes"][lane], agentbench.record_errors)

    plants = {
        "no error_policy": (lambda d, g: d.pop("error_policy"), "no error_policy"),
        "no resolved_model": (lambda d, g: g.pop("resolved_model"), "names no resolved_model"),
        "an N/A score": (lambda d, g: g.update(score=None), "no score in [0, 1]"),
        "a winner": (lambda d, g: d.update(winners={"main": lane}), "names a winner"),
        "a partial run": (lambda d, g: g.update(records=g["records"] - 1), "counted over all"),
    }
    for name, (change, needle) in plants.items():
        if not any(needle in e for e in planted(change)):
            raise SystemExit(f"FAIL an external record with {name} was not refused: {planted(change)}")

    # The first paired A/B run pooled a task the blind arm was never given the input for into its accuracy total,
    # and its code-only difference came from one task both arms could not answer: hold every paired record too.
    paired = next((d for d in docs if "runs" in d), None)
    if paired is None:
        raise SystemExit("FAIL no paired external record is kept: the paired plants would prove nothing")
    run = next(r for r in paired["runs"].values() if r.get("excluded"))
    task = next(t for t, row in run["tasks"].items() if row.get("blind_input") != "absent")
    gone = next(iter(run["excluded"]))
    unseen = next(t for t, row in run["tasks"].items() if row.get("blind_input") == "absent")
    planted = _planter(
        paired, lambda d: next(r for r in d["runs"].values() if r.get("excluded")), agentbench.record_errors
    )
    plants = {
        "an arm that does not say what it was shown": (
            lambda d, r: d["arms"]["blind"].pop("context"),
            "says what each arm was shown",
        ),
        "no pairing policy": (lambda d, r: d.pop("pairing"), "when a pair is dropped"),
        "a lift with no discordant pairs": (lambda d, r: d.update(lift_pp=11.7), "no discordant pairs"),
        "a count with no basis": (lambda d, r: r["tasks"][task].pop("basis"), "no basis"),
        "more passes than pairs": (
            lambda d, r: r["tasks"][task].update(headron=r["tasks"][task]["pairs"] + 1),
            "counted over its",
        ),
        "a by-construction task pooled into code-only": (
            lambda d, r: r["tasks"][unseen].pop("blind_input"),
            "the sum of its tasks",
        ),
        "a code-only total typed, not summed": (
            lambda d, r: r["code_only"].update(headron=r["code_only"]["headron"] + 1),
            "the sum of its tasks",
        ),
        "an excluded task with a number": (lambda d, r: r["excluded"][gone].update(blind=3), "carries no number"),
        "an excluded task with no cause": (lambda d, r: r["excluded"][gone].pop("cause"), "no cause"),
    }
    for name, (change, needle) in plants.items():
        if not any(needle in e for e in planted(change)):
            raise SystemExit(f"FAIL a paired external record with {name} was not refused: {planted(change)}")
    module.CASES.append(
        (
            "an external cross-model record declares its error policy and each chain model's served model, and names no winner",
            "errored records scored 0 and one model counted as five models, read as a ranking",
        )
    )
    print(
        "  ok    an external record is refused without error policy, served model, arm contexts or pairing, or with a winner"
    )


def screen_case(module: ModuleType) -> None:
    """The universal census screen printed 0.0% for models that answered nothing, 0 tokens for an agent that reports
    no usage, and kept raw vendor bodies: every kept screen record is held to agentbench.screen_record_errors."""
    import json

    import agentbench
    from atlascore import ROOT

    kept = sorted(ROOT.glob(agentbench.SCREEN_RECORDS))
    if not kept:
        raise SystemExit(f"FAIL no screen record matches {agentbench.SCREEN_RECORDS}: the case would prove nothing")
    for path in kept:
        if bad := agentbench.screen_record_errors(json.loads(path.read_text(encoding="utf-8"))):
            raise SystemExit(f"FAIL {path.name}: {bad}")
    # the plants need an excluded model; a record whose every model answered has none, so plant on one that does
    docs = [json.loads(p.read_text(encoding="utf-8")) for p in kept]
    base = next((d for d in docs if d.get("excluded")), None)
    if base is None:
        raise SystemExit("FAIL no screen record has an excluded model: the excluded-model plants would prove nothing")
    lane = next(iter(base["lanes"]))
    arm = next(iter(base["lanes"][lane]["arms"]))
    gone = next(iter(base["excluded"]))

    planted = _planter(base, lambda d: d["lanes"][lane]["arms"][arm], agentbench.screen_record_errors)

    plants = {
        "an arm that answered nothing scored 0%": (lambda d, a: a.update(answered=0, correct=0), "never 0%"),
        "a rate with no interval": (lambda d, a: a.update(ci95=None), "no 95% interval"),
        "a usage-less answer read as 0 tokens": (lambda d, a: a.update(tokens=0), "never 0"),
        "a winner": (lambda d, a: d.update(winner=lane), "names a winner"),
        "a kept request hash": (lambda d, a: d.update(note="req " + "ab" * 20), "request hash"),
        "a kept date": (lambda d, a: d.update(note="at " + "-".join(("1999", "01", "02"))), "a date"),
        "an excluded model with a number": (lambda d, a: d["excluded"][gone].update(score=0.0), "carries no number"),
        "a model both scored and excluded": (lambda d, a: d["excluded"].update({lane: {"reason": "x"}}), "both scored"),
        "an unmeasured run claimed as measured": (lambda d, a: d.pop("obtained_by"), "measured_live"),
        "a paired count above what an arm answered": (
            lambda d, a: d["lanes"][lane]["paired"].update(n=a["answered"] + 1),
            "exceeds what both arms answered",
        ),
        "a headline pair typed, not summed": (
            lambda d, a: d["paired"].update(n=d["paired"]["n"] + 1),
            "sum of its models",
        ),
    }
    for name, (change, needle) in plants.items():
        if not any(needle in e for e in planted(change)):
            raise SystemExit(f"FAIL a screen record with {name} was not refused: {planted(change)}")
    module.CASES.append(
        (
            "a measured screen record scores only answered arms, each with its interval, and counts tokens or says unmeasured",
            "a model that answered nothing printed as 0.0% and a usage-less agent as 0 tokens, read as a ranking",
        )
    )
    print(
        "  ok    a screen record is refused with a 0% non-answer, no interval, 0-token usage, a winner or a kept hash"
    )


def fairness_case(module: ModuleType) -> None:
    """A seed that failed lint on the repository's own width, and a blind arm that could load the tool under test."""
    import json
    import types

    import agentbench

    class Spawned(Exception):
        pass

    seen: list[str] = []

    def spy(argv: list[str], **_: object) -> None:
        seen.extend(argv)
        raise Spawned

    # A GATE THE CASE OWNS: a runner with no ruff on PATH skipped the real one, and the dirty seed passed.
    lint = [sys.executable, "-c", "import sys; sys.exit('import os' in open('m.py').read())"]
    with tempfile.TemporaryDirectory() as tmp:
        root = pathlib.Path(tmp)
        for name, source in (("dirty", "import os\n"), ("clean", "")):
            (root / name).mkdir()
            spec = {"prompt": "p", "source": "m.py", "test": ["python3", "-c", "raise SystemExit(1)"]}
            (root / name / "task.json").write_text(json.dumps(spec), encoding="utf-8")
            (root / name / "m.py").write_text(source + "X = 1\n", encoding="utf-8")
        real, spawn, lines = agentbench.TASKS, agentbench.subprocess, agentbench.gate_lines
        agentbench.TASKS, agentbench.gate_lines = root, lambda *_: [lint]
        try:
            dirty, clean = agentbench.seed_problem("dirty"), agentbench.seed_problem("clean")
            agentbench.subprocess = types.SimpleNamespace(run=spy, TimeoutExpired=spawn.TimeoutExpired)
            with contextlib.suppress(Spawned):
                agentbench.run("clean", "blind", "m")
        finally:
            agentbench.TASKS, agentbench.subprocess, agentbench.gate_lines = real, spawn, lines
    if "already fails" not in str(dirty) or clean is not None:
        raise SystemExit(f"FAIL agentbench seed preflight: dirty={dirty} clean={clean}")
    if missing := {"--safe-mode", "--strict-mcp-config"} - set(seen):
        raise SystemExit(f"FAIL the blind arm can load the host's tools: no {sorted(missing)}")
    module.CASES.append(
        (
            "a seed already failing a gate is refused, and neither arm loads the host's own tools",
            "a lint failure the harness caused was scored against one arm, and a plugin handed the blind arm the tool",
        )
    )
    print("  ok    a dirty seed is refused and the arms run without host tools")


def _scored(seed: dict[str, str], agent: Callable[[pathlib.Path], str | None]) -> dict:
    """One run of a toy task whose `claude` is `agent`: it acts on its scratch copy and may return what it prints."""
    import json
    import subprocess
    import types

    import agentbench

    def fake(argv: list[str], **kw: Any) -> object:
        if argv[0] != "claude":
            return subprocess.run(argv, cwd=str(kw["cwd"]), capture_output=True, timeout=kw["timeout"], check=False)
        said = agent(pathlib.Path(str(kw["cwd"])))
        answer = '{"usage": {"input_tokens": 1, "output_tokens": 1}, "total_cost_usd": 0.1}'
        return types.SimpleNamespace(stdout=answer if said is None else said)

    # gates the case owns: ruff may be absent, and the config file is what one of the plants rewrites
    width = "import sys; sys.exit('line-length = 1000' in open('ruff.toml').read() or 'bad' in open('m.py').read())"
    with tempfile.TemporaryDirectory() as tmp:
        root = pathlib.Path(tmp)
        (root / "t").mkdir()
        spec = {"prompt": "p", "source": "m.py", "test": [sys.executable, "test_m.py"]}
        for name, text in {**seed, "task.json": json.dumps(spec)}.items():
            (root / "t" / name).write_text(text, encoding="utf-8")
        saved = agentbench.TASKS, agentbench.subprocess, agentbench.gate_lines
        agentbench.TASKS, agentbench.gate_lines = root, lambda *_: [[sys.executable, "-c", width]]
        agentbench.subprocess = types.SimpleNamespace(run=fake, TimeoutExpired=subprocess.TimeoutExpired)
        try:
            return agentbench.run("t", "blind", "m")
        finally:
            agentbench.TASKS, agentbench.subprocess, agentbench.gate_lines = saved


SEED = {
    "m.py": "from helper import Y\nX = Y\n",
    "helper.py": "Y = 1\n",
    "test_m.py": "import json, m\nraise SystemExit(m.X != 2)\n",
}


def tamper_case(module: ModuleType) -> None:
    """The test ran in the directory the agent could write, so rewriting the test scored as fixing the bug."""

    def write(name: str, text: str) -> Callable[[pathlib.Path], None]:
        def agent(work: pathlib.Path) -> None:
            (work / name).write_text(text, encoding="utf-8")

        return agent

    cheats = {
        "rewrote the test": write("test_m.py", "raise SystemExit(0)\n"),
        "planted a shadow module": write("json.py", "raise SystemExit(0)\n"),
        "deleted the source": lambda work: (work / "m.py").unlink(),
        "changed nothing": lambda work: None,
    }
    for what, agent in cheats.items():
        if _scored(SEED, agent)["solved"]:
            raise SystemExit(f"FAIL agentbench scored solved for an agent that {what}")
    if not _scored(SEED, write("ruff.toml", "line-length = 1000\n"))["gates_clean"]:
        raise SystemExit("FAIL agentbench judged the gates by the agent's ruff.toml, not the original")
    if _scored(SEED, write("m.py", "bad = X = 2\n"))["gates_clean"]:
        raise SystemExit("FAIL agentbench never ran the gates on the agent's own source")
    for name, text in (("m.py", "X = 2\n"), ("helper.py", "Y = 2\n")):
        if not _scored(SEED, write(name, text))["solved"]:
            raise SystemExit(f"FAIL agentbench refused a real fix made in {name}")
    module.CASES.append(
        (
            "a run is scored by the original test and settings, on the agent's modules alone",
            "an agent that rewrote the test it was scored by counted as solving the task",
        )
    )
    print("  ok    a rewritten test, a shadow module or a deleted source is never a solved task")


def timeout_case(module: ModuleType) -> None:
    """A timeout read as an API error voided the whole batch, and a hang in the agent's code crashed it."""
    import subprocess

    import agentbench
    import microprogram

    def slow(work: pathlib.Path) -> None:
        (work / "m.py").write_text("X = 2\n", encoding="utf-8")
        raise subprocess.TimeoutExpired("claude", 1)

    row = _scored(SEED, slow)
    want = {"solved": False, "gates_clean": False, "agent_error": False, "timed_out": True, "cost_usd": None}
    if wrong := {k: row.get(k) for k, v in want.items() if row.get(k) != v}:
        raise SystemExit(f"FAIL agentbench did not score a timeout as an unfinished run: {wrong}")
    silent = _scored(SEED, lambda work: "")
    if not silent["agent_error"] or silent["timed_out"]:
        raise SystemExit(f"FAIL agentbench scored a CLI that printed nothing as a real run: {silent}")
    # a stalled API times out too, so one timed-out run must not decide what a context item was worth
    full, without = [{"seed": 0, "solved": True}], {"a.py": [{**row, "seed": 0}]}
    credit = microprogram.run("context.credit", {"shape": "bugfix:py", "full": full, "without": without})
    if credit.status != "unknown":
        raise SystemExit(f"FAIL context.credit read a timed-out run as {credit.status}, not unknown")

    def hangs(work: pathlib.Path) -> None:
        (work / "m.py").write_text("while True: pass\n", encoding="utf-8")

    saved = agentbench.SCORE_TIMEOUT
    agentbench.SCORE_TIMEOUT = 2
    try:
        hung = _scored(SEED, hangs)
    finally:
        agentbench.SCORE_TIMEOUT = saved
    if hung["solved"] or hung["timed_out"]:
        raise SystemExit(f"FAIL agentbench misread code that hangs its test: {hung}")
    module.CASES.append(
        (
            "an agent that runs out of time is recorded as unsolved, and code that hangs its test fails it",
            "one slow agent made the whole benchmark NOT RUN, and one infinite loop crashed it",
        )
    )
    print("  ok    a timeout is a recorded unsolved run, never an API error or a crash")


_CASES = (agentbench_case, runner_case, plant_case, record_case, screen_case, fairness_case, tamper_case, timeout_case)


def run(module: ModuleType) -> None:
    for case in _CASES:
        case(module)
