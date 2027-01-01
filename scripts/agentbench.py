#!/usr/bin/env python3
"""Does an agent FINISH more real tasks with Headron? The arm every other bench here marks NOT RUN.

WHY (3.18.0). abtest and taskbench measure answers — the right command, the right checks — and a reviewer
said plainly what that leaves open: nothing here measured whether an agent completes a real change. This
does. Each task under benchmarks/agent/ is a small module with a planted bug and a test that fails because
of it. A headless agent gets a scratch copy and a tool allowance of read, edit and the task's own test
runner. Two arms, same model, same prompt:
  blind   the task alone
  headron    the task plus what `headron gate` prints for the file, and "done only when each exits 0"
SCORING IS AN EXIT CODE: the task's own test after the agent stops (solved), and Headron's gates on the
source (gates_clean). Both run in a FRESH folder: the original test, settings and modules, with only the agent's
version of the task's own modules laid over them. A file the agent added is not carried across, so a fix must live
in a module the task shipped. An agent that runs out of time is a result, unsolved and not clean, with its cost
unknown; only an API failure is NOT RUN. Cost is what the CLI reports — seconds, turns, tokens, dollars — null
when absent.

WHAT IT DOES NOT PROVE: a few small tasks written in this repository, one model, one run each.
It is a sample, K is printed, and a difference of one task is noise. The agent can read the test it is scored by,
and its module runs inside that test's process, so code written to fool the test still can. Its folder is
not a sandbox: `python3 -c` can write outside it, to the task files scoring reads afterwards. A stalled API that
outlasts the time limit looks the same as a slow agent.

  python scripts/agentbench.py [--model haiku] [--record]     spends 2 agent runs per task
"""

from __future__ import annotations

import json
import pathlib
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
import tomllib
from typing import Any

from atlascore import ROOT, atlas, text_of

TASKS = ROOT / "benchmarks" / "agent"
TIMEOUT = 300
SCORE_TIMEOUT = 120
TOOLS = "Read,Edit,Write,Bash(python3 -m pytest:*),Bash(ruff format:*),Bash(python3 -c:*)"


def gate_lines(task: str, source: str) -> list[list[str]]:
    """What `headron gate` prints for the file, with the path rewritten to the scratch copy's."""
    from agentpolicy import required_gates  # noqa: PLC0415
    from gateplace import gate_record  # noqa: PLC0415

    rel = f"benchmarks/agent/{task}/{source}"
    rows = [gate_record(rel, g)["argv"] for g in required_gates({"change_class": "source_change"})]
    return [[source if a == rel else a for a in argv] for argv in rows if argv]


def format_config() -> str:
    """The repository's line length as a ruff.toml: without it the gate judges seeds at ruff's default width."""
    width = tomllib.loads(text_of(ROOT / "pyproject.toml"))["tool"]["ruff"]["line-length"]
    return f"line-length = {width}\n"


def lay_out(task: str, work: str) -> None:
    """The task as shipped, with the settings its gates read: what the agent starts from and what it is scored in."""
    for f in (TASKS / task).iterdir():
        if f.is_file() and f.name != "task.json":
            shutil.copy(f, work)
    pathlib.Path(work, "ruff.toml").write_text(format_config(), encoding="utf-8")


def passes(argv: list[str], work: str) -> bool:
    """Exit 0 inside the time limit; code that hangs its own check fails it."""
    try:
        done = subprocess.run(argv, cwd=work, capture_output=True, timeout=SCORE_TIMEOUT, check=False)
    except subprocess.TimeoutExpired:
        return False
    return done.returncode == 0


def score(task: str, spec: dict[str, Any], gates: list[list[str]], agent_dir: str) -> tuple[bool, bool]:
    """(solved, gates_clean) from a fresh copy, because the agent can write to every file in its own."""
    with tempfile.TemporaryDirectory() as fresh:
        lay_out(task, fresh)
        for module in pathlib.Path(fresh).glob("*.py"):
            if module.name in spec["test"] or module.name.startswith("test_") or module.name == "conftest.py":
                continue
            theirs = pathlib.Path(agent_dir, module.name)
            module.unlink()  # a module the agent deleted stays deleted, never the original in its place
            if theirs.is_file():
                shutil.copy(theirs, module)
        return passes(spec["test"], fresh), all(passes(g, fresh) for g in gates)


def seed_problem(task: str) -> str | None:
    """Why this task cannot measure an arm: before any agent, its gates must pass and its test must fail."""
    spec = json.loads(text_of(TASKS / task / "task.json"))
    with tempfile.TemporaryDirectory() as work:
        lay_out(task, work)
        for g in gate_lines(task, spec["source"]):
            if g[0] == "pytest":
                continue
            if not passes(g, work):
                return f"{task}: the untouched seed already fails `{shlex.join(g)}`"
        if passes(spec["test"], work):
            return f"{task}: the untouched seed already passes its test"
    return None


def run(task: str, arm: str, model: str) -> dict:
    spec = json.loads(text_of(TASKS / task / "task.json"))
    gates = [g for g in gate_lines(task, spec["source"]) if g[0] != "pytest"]
    prompt = spec["prompt"]
    if arm == "headron_small":
        from knowledge import TIERS  # noqa: PLC0415

        arm_extra = "\n".join(TIERS["small"])
    else:
        arm_extra = ""
    if arm in ("headron", "headron_small"):
        prompt += (
            "\n\nHeadron, this repository's verification contract, says these commands prove a change to "
            f"{spec['source']}:\n"
            + "\n".join(shlex.join(g) for g in gates + [spec["test"]])
            + "\nRun them. You are done only when every one exits 0."
            + (f"\n{arm_extra}" if arm_extra else "")
        )
    with tempfile.TemporaryDirectory() as work:
        lay_out(task, work)
        timed_out = False
        start = time.monotonic()
        try:
            done = subprocess.run(
                [
                    "claude",
                    "-p",
                    "--output-format",
                    "json",
                    "--model",
                    model,
                    "--setting-sources",
                    "",  # noqa: S607
                    # settings alone leave plugin tools loaded, and a plugin can hand the blind arm Headron itself
                    "--safe-mode",
                    "--strict-mcp-config",
                    "--permission-mode",
                    "acceptEdits",
                    "--allowedTools",
                    TOOLS,
                ],
                input=prompt,
                cwd=work,
                capture_output=True,
                text=True,
                timeout=TIMEOUT,
                check=False,
            )
            out: dict[str, Any] = json.loads(done.stdout)  # no output is a dead CLI, not a run
        except subprocess.TimeoutExpired:
            out, timed_out = {}, True
        except json.JSONDecodeError:
            out = {"is_error": True}
        seconds = round(time.monotonic() - start, 1)
        # an agent stopped mid-edit did not finish, and an untouched seed passes its gates: neither earns a mark
        solved, clean = (False, False) if timed_out else score(task, spec, gates, work)
    usage = out.get("usage") or {}
    return {
        "solved": solved,
        "gates_clean": clean,
        "seconds": seconds,
        "turns": out.get("num_turns"),
        "tokens": (usage.get("input_tokens", 0) + usage.get("output_tokens", 0)) if usage else None,
        "cost_usd": out.get("total_cost_usd"),
        "agent_error": bool(out.get("is_error")),
        "timed_out": timed_out,
    }


def missing_runners(tasks: list[str]) -> list[str]:
    """Programs scoring needs that cannot start here, before an agent is paid for.

    A task test whose runner (`python -m <module>`) is absent never passes, and a gate whose tool is absent
    never ran: neither is a result."""
    missing: set[str] = set()
    for task in tasks:
        spec = json.loads(text_of(TASKS / task / "task.json"))
        test = spec["test"]
        missing |= {g[0] for g in gate_lines(task, spec["source"]) if g[0] != "pytest" and not shutil.which(g[0])}
        probe = "import importlib.util,sys; sys.exit(importlib.util.find_spec(sys.argv[1]) is None)"
        if (
            test[1:2] == ["-m"]
            and subprocess.run([test[0], "-c", probe, test[2]], capture_output=True, timeout=60, check=False).returncode
        ):
            missing.add(f"{test[0]} -m {test[2]}")
    return sorted(missing)


# Each test_* function in the scratch copy, called directly: no runner, so a missing pytest reads as an error, never a fail
_PROBE = """
import importlib, json, pathlib, sys
sys.path.insert(0, ".")
out = {}
for f in sorted(pathlib.Path(".").glob("test_*.py")):
    try:
        mod = importlib.import_module(f.stem)
    except BaseException as exc:
        out[f.stem] = "error:" + type(exc).__name__
        continue
    for name in sorted(n for n in dir(mod) if n.startswith("test_")):
        try:
            getattr(mod, name)()
            out[name] = "pass"
        except AssertionError:
            out[name] = "assert"
        except BaseException as exc:
            out[name] = "error:" + type(exc).__name__
print(json.dumps(out))
"""
PLANT_SEEDS = range(32)  # PYTHONHASHSEED values: a plant whose verdict hangs on set order passes some of them


def test_outcomes(task: str, source_text: str | None = None, seed: int = 0) -> dict[str, str]:
    """{test name: pass | assert | error:<Type>} for the task's tests against its plant, or against `source_text`."""
    spec = json.loads(text_of(TASKS / task / "task.json"))
    with tempfile.TemporaryDirectory() as work:
        for f in (TASKS / task).iterdir():
            if f.is_file() and f.name != "task.json":
                shutil.copy(f, work)
        if source_text is not None:
            (pathlib.Path(work) / spec["source"]).write_text(source_text, encoding="utf-8")
        done = subprocess.run(
            [sys.executable, "-I", "-c", _PROBE],
            cwd=work,
            env={"PYTHONHASHSEED": str(seed), "PATH": "/usr/bin:/bin"},
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )
    try:
        return json.loads(done.stdout or "{}")
    except json.JSONDecodeError:
        return {"probe": f"error:exit {done.returncode}"}


def plant_errors(tasks: list[str]) -> list[str]:
    """A plant must FAIL its own test, by assertion, on every hash seed: a test the plant passes hands out free solves."""
    errors = []
    for task in tasks:
        for seed in PLANT_SEEDS:
            got = test_outcomes(task, seed=seed)
            broken = sorted(n for n, v in got.items() if v.startswith("error"))
            if broken or not got:
                errors.append(f"{task}: the plant's tests do not run (seed {seed}): {broken or 'no test_* found'}")
                break
            if "assert" not in got.values():
                errors.append(f"{task}: the plant PASSES its own test (seed {seed}), so solved is free")
                break
    return errors


EXTERNAL_RECORDS = "benchmarks/freebench-*.json"  # cross-model runs made outside this script, kept as reported


def record_errors(doc: dict[str, Any]) -> list[str]:
    """What an external cross-model record must hold before any of its numbers is read (the first freebench run):
    a declared error policy wherever a model errored, the served model for a router chain, no score
    for a model the source could not score, and no winner, since one run per model does not order a tie."""
    errors: list[str] = []
    if doc.get("obtained_by") != "reported_external" or not doc.get("raw_records"):
        errors.append("an external record declares obtained_by: reported_external and where its raw records are")
    if "runs" in doc:
        errors.extend(paired_record_errors(doc))
    elif not doc.get("arm"):
        errors.append("an external record declares its arm: blind numbers rank models, not Headron's effect")
    blob = json.dumps(doc).lower()
    for word in ("winner", "champion"):
        if f'"{word}' in blob:
            errors.append(f"a key names a {word}: one run per model does not order models inside its noise")
    for rnd, row in (doc.get("rounds") or {}).items():
        tasks = row.get("tasks")
        for lane, got in (row.get("lanes") or {}).items():
            where = f"{rnd}/{lane}"
            score, records, errs = got.get("score"), got.get("records"), got.get("errors")
            if not isinstance(score, (int, float)) or not 0 <= score <= 1:
                errors.append(f"{where}: no score in [0, 1]; a model the source could not score belongs in `excluded`")
            if not (isinstance(records, int) and isinstance(errs, int) and 0 <= errs <= records == tasks):
                errors.append(f"{where}: records {records} and errors {errs} must be counted over all {tasks} tasks")
            elif errs and not doc.get("error_policy"):
                errors.append(f"{where}: {errs} errored records and no error_policy, so a 0 may be a non-answer")
            if lane.startswith("freeroute-") and not got.get("resolved_model"):
                errors.append(f"{where}: a router chain names no resolved_model, so its score has no model")
    return errors


_PAIRED_COUNTS = ("pairs", "blind", "headron")


def _keys(node: object) -> set[str]:
    """Every dict key in a JSON document, lowercased: a claim is a key, never words inside a reading."""
    if isinstance(node, dict):
        return {str(k).lower() for k in node} | {k for v in node.values() for k in _keys(v)}
    if isinstance(node, list):
        return {k for v in node for k in _keys(v)}
    return set()


def paired_record_errors(doc: dict[str, Any]) -> list[str]:
    """What an external PAIRED blind-vs-headron record must hold (the first freebench A/B run, two runs, 4 tasks):
    what each arm was shown, since a prompt-token saving is set by that and not measured; when a pair is dropped;
    whether each count was reported or inferred from reported totals; a task the blind arm was never given the
    input for kept out of the code-only sum; a defective task excluded with its cause and no counts; and no lift
    without the discordant pairs that would test it."""
    errors: list[str] = []
    arms = doc.get("arms") or {}
    for arm in ("blind", "headron"):
        if not (arms.get(arm) or {}).get("context"):
            errors.append(f"arms/{arm}: no context: a paired record says what each arm was shown")
    if not doc.get("pairing"):
        errors.append("no pairing policy: a paired record declares when a pair is dropped")
    keys = _keys(doc)
    if any("lift" in k for k in keys) and not any("discordant" in k for k in keys):
        errors.append("a key names a lift and no discordant pairs: without them no difference is tested")
    runs = doc.get("runs") or {}
    if not runs:
        errors.append("a paired record holds no run: it would prove nothing")
    for name, run in runs.items():
        tasks, excluded = run.get("tasks") or {}, run.get("excluded") or {}
        if not tasks:
            errors.append(f"{name}: no scored task")
        code_only = dict.fromkeys(_PAIRED_COUNTS, 0)
        for task, row in tasks.items():
            where = f"{name}/{task}"
            n, b, h = (row.get(k) for k in _PAIRED_COUNTS)
            if not (all(isinstance(v, int) for v in (n, b, h)) and n > 0 and 0 <= b <= n and 0 <= h <= n):
                errors.append(f"{where}: blind {b} and headron {h} must each be counted over its {n} pairs")
                continue
            if row.get("basis") not in ("reported", "inferred"):
                errors.append(f"{where}: no basis: each count is reported, or inferred from reported totals")
            if task in excluded:
                errors.append(f"{where}: both scored and excluded")
            if row.get("blind_input") != "absent":
                for k, v in zip(_PAIRED_COUNTS, (n, b, h), strict=True):
                    code_only[k] += v
        if (run.get("code_only") or {}) != code_only:
            errors.append(
                f"{name}: code_only {run.get('code_only')} is not {code_only}, the sum of its tasks the blind arm"
                " was given the input for"
            )
        for task, row in excluded.items():
            if not row.get("cause"):
                errors.append(f"{name}/{task}: excluded with no cause")
            if any(k in row for k in _PAIRED_COUNTS):
                errors.append(f"{name}/{task}: an excluded task carries no number")
    return errors


SCREEN_RECORDS = "benchmarks/screen-*.json"  # cross-model screens measured here by multimodel_bench, kept as measured


def screen_record_errors(doc: dict[str, Any]) -> list[str]:
    """What a measured screen record must hold before any of its numbers is read (the universal census screen):
    every model it scores ANSWERED (a model with no answer sits in `excluded` with its cause, never as 0% or N/A),
    each rate carries its interval, tokens are counted or "unmeasured" (never a 0 standing for no usage), the
    error samples hold no account id, request hash or date, and nothing is crowned inside one run's noise."""
    errors: list[str] = []
    if doc.get("obtained_by") != "measured_live" or not doc.get("raw_records"):
        errors.append("a screen record declares obtained_by: measured_live and where its raw records are")
    if doc.get("repeats") != 1 or not isinstance(doc.get("tasks"), int):
        errors.append("a screen record declares repeats: 1 and its task count, so no reader takes a rate for an edge")
    blob = json.dumps(doc)
    for word in ("winner", "champion"):
        if f'"{word}' in blob.lower():
            errors.append(f"a key names a {word}: one run per model does not order models inside its noise")
    if (
        re.search(r"[0-9a-f]{32,}", blob)
        or re.search(r"\d{4}-\d{2}-\d{2}", blob)
        or re.search(r"user_[A-Za-z0-9]{6,}", blob)
    ):
        errors.append("a vendor body kept a request hash, an account id or a date: the public record carries none")
    lanes, excluded = doc.get("lanes") or {}, doc.get("excluded") or {}
    if not lanes:
        errors.append("a screen record scores no model: it would prove nothing")
    for lane, got in lanes.items():
        if lane in excluded:
            errors.append(f"{lane}: both scored and excluded")
        arms = got.get("arms") or {}
        if not arms:
            errors.append(f"{lane}: no answered arm; a model with no answer belongs in `excluded`")
        for arm, a in arms.items():
            where, n, c, ci = f"{lane}/{arm}", a.get("answered"), a.get("correct"), a.get("ci95")
            if not (isinstance(n, int) and isinstance(c, int) and 0 <= c <= n and n > 0):
                errors.append(f"{where}: correct {c} of answered {n}; an arm with no answer is left out, never 0%")
                continue
            if not (isinstance(ci, list) and len(ci) == 2 and 0 <= ci[0] <= c / n <= ci[1] <= 1):
                errors.append(f"{where}: no 95% interval around {c}/{n}; a rate without one reads as a ranking")
            tok = a.get("tokens")
            if tok != "unmeasured" and not (isinstance(tok, int) and tok > 0):
                errors.append(f'{where}: tokens {tok!r}; an answer with no usage is "unmeasured", never 0')
        pair = got.get("paired") or {}
        cap = min((a.get("answered") or 0 for a in arms.values()), default=0) if len(arms) == 2 else 0
        n = pair.get("n")
        if not (isinstance(n, int) and 0 <= n <= cap and all(0 <= pair.get(k, -1) <= n for k in ("blind", "headron"))):
            errors.append(
                f"{lane}: paired {pair} exceeds what both arms answered ({cap}); a pair is one task, both answered"
            )
    total = doc.get("paired") or {}
    for k in ("n", "blind", "headron"):
        if total.get(k) != sum((g.get("paired") or {}).get(k, 0) for g in lanes.values()):
            errors.append(f"paired {k} is not the sum of its models: the headline pair is counted, never typed")
    for lane, why in excluded.items():
        if not (isinstance(why, dict) and why.get("reason")) or {"score", "correct", "ci95"} & set(why):
            errors.append(f"{lane}: an excluded model names its reason and carries no number")
    return errors


def main(argv: list[str]) -> int:
    model = argv[argv.index("--model") + 1] if "--model" in argv else "haiku"
    if not shutil.which("claude"):
        print("agentbench: NOT RUN — no `claude` CLI on this machine; nothing is simulated in its place")
        return 2
    tasks = sorted(p.name for p in TASKS.iterdir() if (p / "task.json").is_file())
    only = argv[argv.index("--tasks") + 1].split(",") if "--tasks" in argv else tasks
    arms = argv[argv.index("--arms") + 1].split(",") if "--arms" in argv else ["blind", "headron"]
    tasks = [t for t in tasks if t in only]
    if missing := missing_runners(tasks):
        # a runner that is absent fails every task alike, so the bench would record "0 solved" for the machine, not the agent
        print(f"agentbench: NOT RUN — what scores a task cannot start here: {', '.join(missing)}; nothing spent")
        return 2
    if bad := plant_errors(tasks):
        # ratelimit's plant passed its own test in the first external freebench run: every arm "solved" it without a change
        print(f"agentbench: NOT RUN — a task cannot score a fix: {'; '.join(bad)}; nothing spent")
        return 2
    if unfair := [why for t in tasks if (why := seed_problem(t))]:
        # a seed already failing a gate charges whichever arm was not told the gates for a defect it never wrote
        print(f"agentbench: NOT RUN — a seed cannot measure an arm: {'; '.join(unfair)}; nothing spent")
        return 2
    results = {t: {arm: run(t, arm, model) for arm in arms} for t in tasks}
    for arm in arms:
        rows = [results[t][arm] for t in tasks]
        print(
            f"{arm:<6} solved {sum(r['solved'] for r in rows)}/{len(rows)} · gates clean {sum(r['gates_clean'] for r in rows)}/{len(rows)}"
            f" · {sum(r['seconds'] for r in rows):.0f}s · ${sum(r['cost_usd'] or 0 for r in rows):.3f}"
        )
    print(f"K = {len(tasks)} tasks × {len(arms)} arms, one run each, model {model} — a sample, not an edge")
    if late := [f"{t}/{arm}" for t in tasks for arm in arms if results[t][arm].get("timed_out")]:
        print(f"timed out after {TIMEOUT}s, scored unsolved, cost unknown and not in the totals: {', '.join(late)}")
    errored = [f"{t}/{arm}" for t in tasks for arm in arms if results[t][arm]["agent_error"]]
    if errored:
        # an agent that never answered is not an agent that failed: its 0 solved and its clean gates (nothing was edited) say nothing
        print(
            f"agentbench: NOT RUN for {len(errored)} of {len(tasks) * len(arms)} runs (agent API error): {', '.join(errored)}; nothing recorded"
        )
        return 2
    if "--record" in argv and arms == ["blind", "headron"]:
        (ROOT / "benchmarks" / "agent-latest.json").write_text(
            json.dumps(
                {
                    "_why": "agentbench.py: real bug-fix tasks, solved = the original test exits 0 on the agent's modules in a fresh copy",
                    "measured_at": str(atlas().get("version")),
                    "model": model,
                    "arms": {
                        arm: {
                            "solved": sum(results[t][arm]["solved"] for t in tasks),
                            "gates_clean": sum(results[t][arm]["gates_clean"] for t in tasks),
                            "timed_out": sum(bool(results[t][arm].get("timed_out")) for t in tasks),
                            "attempted": len(tasks),
                        }
                        for arm in ("blind", "headron")
                    },
                    "tasks": results,
                },
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
    return 0


if __name__ == "__main__":
    if {"-h", "--help"} & set(sys.argv[1:]):  # a script with no parser would RUN on --help
        print((__doc__ or sys.argv[0]).strip())
        sys.exit(0)
    sys.exit(main(sys.argv[1:]))
