"""Planted agent-registry cases (3.51.0), every one killing a named wrong implementation.

Run inside atlas_test's counted main, like handoff_test and schedtargets_test.
"""

from __future__ import annotations

import atexit
import contextlib
import gzip
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
from functools import partial
from pathlib import Path
from types import ModuleType
from unittest.mock import patch

from atlascore import atlas, files_under
from leaks import network_imports
from testgroups import scratch_git


def pin_suite_home() -> None:
    """THE SUITE NEVER WRITES THE OWNER'S LEDGER (3.54.0): planted refusals and a planted bad.py verify
    reached ~/.headron/field, where the README's field line would have counted them as use."""
    os.environ["HEADRON_HOME"] = tempfile.mkdtemp(prefix="headron-suite-home-")
    atexit.register(shutil.rmtree, os.environ["HEADRON_HOME"], True)


@contextlib.contextmanager
def scratch_home():
    """A HEADRON_HOME of its own for a case that calls `branchstate.land`, whoever runs it (second occurrence:
    the guards' planted landings reached the owner's ledger twice before 3.63.0 from a run outside
    the suite lock). Yields the inherited ledger's size, so the case can prove it untouched on the way out."""
    import agents

    outer = agents.field_stream()
    before = outer.stat().st_size if outer.exists() else -1
    saved = os.environ.get("HEADRON_HOME")
    with tempfile.TemporaryDirectory(prefix="headron-case-home-") as home:
        os.environ["HEADRON_HOME"] = home
        try:
            yield Path(home)
        finally:
            if saved is None:
                os.environ.pop("HEADRON_HOME", None)
            else:
                os.environ["HEADRON_HOME"] = saved
    after = outer.stat().st_size if outer.exists() else -1
    if after != before:
        raise SystemExit(f"FAIL a landing case wrote the inherited field ledger ({before} -> {after} bytes)")


def run(module: ModuleType) -> None:
    """Each planted registry state is refused or counted as the design says, beside its clean twin."""
    import agents

    # Run first, under the suite's own home: a suite that leaks to the owner's ledger fails here.
    name = "the planted suite writes its field ledger under its own home, never the owner's"
    if Path.home() / ".headron" in agents.field_stream().parents:
        raise SystemExit(f"FAIL {name}\n  kills: the suite's planted refusals counted as field use")
    module.CASES.append((name, "the suite's planted refusals counted as field use"))
    print(f"  ok    {name}")
    saved = os.environ.get("HEADRON_HOME")
    with tempfile.TemporaryDirectory(prefix="headron-agents-") as home:
        os.environ["HEADRON_HOME"] = home
        try:
            rows = _rows(agents, home)
        finally:
            if saved is None:
                del os.environ["HEADRON_HOME"]
            else:
                os.environ["HEADRON_HOME"] = saved
    for name, kills, ok in rows:
        if not ok:
            raise SystemExit(f"FAIL {name}\n  kills: {kills}")
        module.CASES.append((name, kills))
        print(f"  ok    {name}")
    shown_cases(module)


def _shown_problems(module: ModuleType) -> list[str]:
    """`failures --shown` seals a field_lesson the field summary counts, and refuses an unknown id unsealed."""
    problems = []
    with tempfile.TemporaryDirectory() as home:
        env = {**os.environ, "HEADRON_HOME": home}

        def headron(*argv: str) -> tuple[int, str]:
            out = subprocess.run(
                [sys.executable, "scripts/atlas.py", *argv],
                cwd=Path(__file__).resolve().parents[1],
                capture_output=True,
                text=True,
                check=False,
                timeout=60,
                env=env,
            )
            return out.returncode, out.stdout

        known = next(iter(module.atlas.atlas().get("agent_failure_modes") or {}))
        rc, _ = headron("failures", "--shown", "not_a_recorded_shape", "--route", "python")
        if rc != 2:
            problems.append(f"an unknown id was not refused: rc={rc}")
        rc, said = headron("failures", "--shown", known, "--route", "python")
        if rc != 0 or "sealed" not in said:
            problems.append(f"a known id was not sealed: rc={rc} {said[:120]!r}")
        rc, said = headron("agents", "--field", "--json")
        try:
            shown = json.loads(said).get("lessons_shown")
        except ValueError:
            shown = None
        if shown != 1:
            problems.append(f"agents --field counted lessons_shown={shown}, want 1 (the refused call sealed nothing)")
    return problems


def shown_cases(module: ModuleType) -> None:
    """A lesson a hook shows an agent reaches the field ledger, so `lessons_shown` is measured (3.54.0)."""
    problems = _shown_problems(module)
    if problems:
        raise SystemExit("FAIL failures --shown:\n  " + "\n  ".join(problems))
    module.CASES.append(
        (
            "`failures --shown` seals a lesson the field summary counts, and refuses an unknown id",
            "lessons printed before every edit while the field ledger reads lessons_shown 0",
        )
    )
    print("  ok    failures --shown seals what it counts and refuses an unknown id")
    for old, new_ in (
        ('if unknown:\n        print(f"refused', 'if False:\n        print(f"refused'),
        ('field("field_lesson", {"route": route, "failures": keys})', "None"),
    ):
        with module.mutated("scripts/agents.py", lambda s, o=old, n=new_: s.replace(o, n, 1)):
            if not _shown_problems(module):
                raise SystemExit(f"FAIL the shown guard missed a planted defect: {old!r} -> {new_!r}")
    print("  ok    2 planted shown defects each caught")
    port_hook_cases(module)
    headline_cases(module)
    schema_cases(module)


# The port hook against a stubbed `port.record`: two lessons, two edits in one session, one edit in another.
_PORT_HOOK = r"""
import json, sys
import port, knowledgecli
port.record = lambda *a, **k: {"route": "python", "line": "plug", "lessons": [{"failure": "a_shape", "do": "the move"}, {"failure": "b_shape"}]}
knowledgecli.lock_drift_note = lambda: ""
for session in sys.argv[2:]:
    knowledgecli.port_hook(json.dumps({"session_id": session, "tool_input": {"file_path": sys.argv[1]}}))
"""


def _port_hook_problems() -> list[str]:
    """Each lesson is rendered and sealed once per session, however many edits the session makes."""
    problems = []
    root = Path(__file__).resolve().parents[1]
    with tempfile.TemporaryDirectory() as home:
        env = {k: v for k, v in os.environ.items() if k != "CLAUDE_CODE_SESSION_ID"} | {"HEADRON_HOME": home}
        out = subprocess.run(
            [sys.executable, "-c", _PORT_HOOK, str(root / "scripts/agents.py"), "s1", "s1", "s2"],
            cwd=root / "scripts",
            capture_output=True,
            text=True,
            check=False,
            timeout=60,
            env=env,
        )
        said = [
            json.loads(x)["hookSpecificOutput"]["additionalContext"]
            for x in out.stdout.splitlines()
            if x.startswith("{")
        ]
        if out.returncode != 0 or len(said) != 3:
            return [f"the hook did not answer three edits: rc={out.returncode} {out.stderr[-300:]!r}"]
        if "lesson a_shape — do: the move" not in said[0] or "lesson b_shape" not in said[0]:
            problems.append(f"a session's first edit did not render its lessons: {said[0]!r}")
        if "lesson" in said[1]:
            problems.append(f"the same session's second edit repeated a lesson: {said[1]!r}")
        if "lesson a_shape" not in said[2]:
            problems.append(f"a second session was never shown the lesson: {said[2]!r}")
        rc = subprocess.run(
            [sys.executable, "scripts/atlas.py", "agents", "--field", "--json"],
            cwd=root,
            capture_output=True,
            text=True,
            check=False,
            timeout=60,
            env=env,
        )
        try:
            shown = json.loads(rc.stdout).get("lessons_shown")
        except ValueError:
            shown = None
        if shown != 4:
            problems.append(f"lessons_shown={shown}, want 4 (2 lessons x 2 sessions; the repeat edit seals none)")
    return problems


def port_hook_cases(module: ModuleType) -> None:
    """The port hook says and seals a lesson once per session (3.63.0: 13 seals per lesson per burst)."""
    problems = _port_hook_problems()
    if problems:
        raise SystemExit("FAIL port hook lessons:\n  " + "\n  ".join(problems))
    module.CASES.append(
        (
            "the port hook renders and seals each lesson once per session",
            "every lesson sealed as shown on every edit while the agent saw only a count",
        )
    )
    print("  ok    the port hook renders and seals each lesson once per session")
    for rel, old, new_ in (
        ("scripts/agents.py", "fresh = [k for k in keys if k not in seen]", "fresh = keys"),
        ("scripts/agents.py", '        if x["failure"] in fresh\n', ""),
        ("scripts/agents.py", 'field("field_lesson", {"route": route, "failures": fresh})', "None"),
    ):
        with module.mutated(rel, lambda s, o=old, n=new_: s.replace(o, n, 1)):
            if not _port_hook_problems():
                raise SystemExit(f"FAIL the port-hook guard missed a planted defect: {old!r} -> {new_!r}")
    print("  ok    3 planted port-hook defects each caught")


def _headline_problems(module: ModuleType) -> list[str]:
    """The headline only rises: a lost stream is refused against the mark, a pinned break stays green, a new
    break is red, an unreadable mark is never reset, and `--record` never writes a lower snapshot.

    Loaded fresh from disk under its own name, so a planted defect reaches `_record` too, and the suite's
    own `agents` module is never left holding a mutated copy."""
    import importlib.util

    spec = importlib.util.spec_from_file_location("agents_headline_probe", Path(__file__).with_name("agents.py"))
    if spec is None or spec.loader is None:
        return ["agents.py did not load as a module"]
    agents = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(agents)

    problems = []
    saved = os.environ.get("HEADRON_HOME")
    with tempfile.TemporaryDirectory() as home:
        os.environ["HEADRON_HOME"] = home
        env = {**os.environ, "HEADRON_HOME": home}

        def report(*flags: str) -> tuple[int, dict]:
            out = subprocess.run(
                [sys.executable, "scripts/atlas.py", "agents", "--field", *flags],
                cwd=Path(__file__).resolve().parents[1],
                capture_output=True,
                text=True,
                check=False,
                timeout=60,
                env=env,
            )
            try:
                return out.returncode, json.loads(out.stdout)
            except ValueError:
                return out.returncode, {}

        try:
            for kind, body in (("field_refused", {"shape": "x"}),) * 2 + (("field_landed", {"armed": True}),):
                agents.field(kind, body)
            mark = agents.headline_mark()
            rc, said = report()
            high = json.loads(mark.read_text(encoding="utf-8"))["high"] if mark.exists() else {}
            if rc != 0 or said.get("headline", {}).get("refusals") != 2 or high.get("refusals") != 2:
                problems.append(f"the baseline was not set: rc={rc} high={high}")
            stream = agents.field_stream()
            aside = Path(home) / "aside.jsonl"
            stream.rename(aside)
            agents.field("field_landed", {"armed": True})  # a split home: one fresh event, the history gone
            rc, said = report()
            kept = json.loads(mark.read_text(encoding="utf-8"))["high"]
            if (
                rc != agents.HEADLINE_DROPPED
                or kept.get("refusals") != 2
                or "refusals" not in said.get("headline_dropped", {})
            ):
                problems.append(f"a lost stream was shown as the new number: rc={rc} mark={kept}")
            stream.unlink()
            aside.rename(stream)
            with stream.open("a", encoding="utf-8") as handle:
                handle.write("not an event\n")
            prior_mark = mark.read_bytes()
            with patch.object(agents, "_record_snapshot") as write, contextlib.redirect_stdout(io.StringIO()):
                if agents._field_report(True) != 1 or write.called or mark.read_bytes() != prior_mark:
                    problems.append("a refused report changed the mark or published a snapshot")
            if report()[0] != 1:
                problems.append("a new broken chain read green")
            pinned = subprocess.run(
                [sys.executable, "scripts/atlas.py", "agents", "--field", "--accept-breaks"],
                cwd=Path(__file__).resolve().parents[1],
                capture_output=True,
                text=True,
                check=False,
                timeout=60,
                env=env,
            )
            rc, said = report()
            if pinned.returncode != 0 or rc != 0 or said.get("accepted_broken_chains") != 1:
                problems.append(f"a pinned break still read red: accept={pinned.returncode} rc={rc}")
            original = stream.read_bytes()
            stream.write_bytes(original.replace(b"not an event", b"changed after acceptance"))
            if report()[0] != 1:
                problems.append("a second edit to a pinned stream read green")
            stream.write_bytes(original)
            archived = stream.parent / "archive" / f"{stream.name}.gz"
            archived.parent.mkdir(exist_ok=True)
            archived.write_bytes(gzip.compress(stream.read_bytes()))
            stream.unlink()
            rc, said = report()
            if rc != 0 or said.get("accepted_broken_chains") != 1:
                problems.append(f"a pinned break turned red once its month was archived: rc={rc}")
            stream.write_bytes(gzip.decompress(archived.read_bytes()))
            archived.unlink()
            other = stream.with_name("2099-01.jsonl")
            other.write_text("not an event\n", encoding="utf-8")
            rc, said = report()
            if rc != 1 or said.get("new_broken_chains") != 1:
                problems.append(f"a break beside a pinned one read green: rc={rc}")
            other.unlink()
            other.write_text('{"event":"field_verify","body":null}\n', encoding="utf-8")
            if report()[0] != 1:
                problems.append("an invalid event body did not report the break")
            other.unlink()
            mark.write_text("{torn", encoding="utf-8")
            if report()[0] != 2 or mark.read_text(encoding="utf-8") != "{torn":
                problems.append("an unreadable mark was reset, which lets any drop pass")
            snapshot = Path(home) / "field-latest.json"
            snapshot.write_text(json.dumps({"refusals": 5}), encoding="utf-8")
            summary = dict.fromkeys(agents.HEADLINE.values(), 1)
            with contextlib.redirect_stderr(io.StringIO()):
                fell = agents._record_snapshot(summary, snapshot)
            if fell != agents.HEADLINE_DROPPED or "5" not in snapshot.read_text():
                problems.append("--record wrote a snapshot lower than the committed one")
            if agents._record_snapshot(summary | {"refusals": 6, "broken_chain_details": ["private"]}, snapshot) != 0:
                problems.append("--record refused a snapshot that rose")
            if "private" in snapshot.read_text():
                problems.append("--record published a private chain diagnostic")
        finally:
            if saved is None:
                del os.environ["HEADRON_HOME"]
            else:
                os.environ["HEADRON_HOME"] = saved
    return problems


def headline_cases(module: ModuleType) -> None:
    """THE HEADLINE ONLY RISES (3.62.0): verifications, refusals, landings, lessons and sessions."""
    problems = _headline_problems(module)
    if problems:
        raise SystemExit("FAIL the headline one-way limit:\n  " + "\n  ".join(problems))
    module.CASES.append(
        (
            "a lost stream is refused against the headline mark; only a break not pinned is red",
            "a split home or lost month shown as the new, lower headline number",
        )
    )
    print("  ok    the headline refuses a drop, pins a legacy break, and reds a new one")
    for old, new_ in (
        ('if now < int(mark["high"].get(name) or 0)', "if False"),
        ("if _break_id(b) not in pinned", "if True"),
        ('.removesuffix(".gz")', ""),
        ("if isinstance(prior.get(key), int) and summary[key] < prior[key]", "if False"),
        (
            "        return 2\n    summary = field_summary(streams) |",
            '        mark = {"high": {}, "accepted_breaks": []}\n    summary = field_summary(streams) |',
        ),
    ):
        with module.mutated("scripts/agents.py", lambda s, o=old, n=new_: s.replace(o, n, 1)):
            if not _headline_problems(module):
                raise SystemExit(f"FAIL the headline guard missed a planted defect: {old!r} -> {new_!r}")
    print("  ok    5 planted headline defects each caught")


def field_call_sites(root: Path, schema: dict) -> list[str]:
    """Every literal `field(...)` / `agents.field(...)` in a non-test script, checked against the declared kinds
    and keys, so a write `field()` would drop at run time (it fails open) fails the suite instead. A body held
    in a variable (`cilocal.record_landing`) has its kind checked here and its keys at run time."""
    import ast

    from atlascore import parsed_python, walked

    envelope = __import__("agents").ENVELOPE
    problems = []
    for path in sorted(root.glob("*.py")):
        if path.name.endswith("_test.py"):
            continue
        for node in walked(parsed_python(path.read_text(encoding="utf-8"), str(path)) or ast.Module([], [])):
            if not isinstance(node, ast.Call) or not node.args:
                continue
            fn = node.func
            named = isinstance(fn, ast.Name) and fn.id == "field" and path.name == "agents.py"
            if not (
                named
                or (isinstance(fn, ast.Attribute) and fn.attr == "field" and getattr(fn.value, "id", "") == "agents")
            ):
                continue
            where = f"{path.name}:{node.lineno}"
            kind = node.args[0]
            if not (isinstance(kind, ast.Constant) and isinstance(kind.value, str)):
                problems.append(f"{where}: field kind is not a literal")
                continue
            if kind.value not in schema:
                problems.append(f"{where}: undeclared field kind {kind.value!r}")
                continue
            body = node.args[1] if len(node.args) > 1 else None
            for key in body.keys if isinstance(body, ast.Dict) else []:
                if (
                    isinstance(key, ast.Constant)
                    and key.value not in (schema[kind.value] or {})
                    and key.value not in envelope
                ):
                    problems.append(f"{where}: {kind.value} has undeclared key {key.value!r}")
    return problems


def _schema_problems() -> list[str]:
    """A declared write is sealed; an undeclared kind, key or out-of-set value is refused and leaves the stream
    byte for byte; the call-site scan is clean here and reports each planted miss. Loaded fresh from disk, so a
    planted defect in agents.py reaches the run."""
    import importlib.util

    from atlascore import atlas

    spec = importlib.util.spec_from_file_location("agents_schema_probe", Path(__file__).with_name("agents.py"))
    if spec is None or spec.loader is None:
        return ["agents.py did not load as a module"]
    agents = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(agents)
    schema = atlas()["agent_policy"]["audit"]["fields"]
    problems = []
    with scratch_home():
        for kind, body in (
            ("field_landed", {"armed": False, "result_code": 65, "attempts": 1, "reason": "gate", "gate": "x.py"}),
            ("field_landed", {"armed": True, "result_code": 0, "attempts": 1}),
            ("field_lesson", {"route": "python", "failures": ["a"]}),
            ("field_gate_refused", {"gate": "g", "route": None, "state": "undeclared"}),
            ("field_compaction", {"phase": "due", "session": "s", "tokens_used": 9}),
            ("session_ended", {"agent": "a", "source": "hook"}),
        ):
            if agents.field(kind, body) is None:
                problems.append(f"a declared write was refused: {kind} {body}")
        for kind, body in (
            ("field_bogus", {}),
            ("field_lesson", {"route": "python", "rout": "python"}),
            ("field_landed", {"reason": "bogus"}),
            ("field_landed", {"armed": "yes"}),
            ("field_lesson", {"route": "cobol"}),
            ("field_compaction", {"phase": "later"}),
            ("session_ended", {"source": "cron"}),
        ):
            before = agents.field_stream().stat().st_size
            with contextlib.redirect_stderr(io.StringIO()):
                sealed = agents.field(kind, body)
            if sealed is not None or agents.field_stream().stat().st_size != before:
                problems.append(f"an undeclared write was sealed: {kind} {body}")
    scripts = Path(__file__).resolve().parent
    problems += [f"call site: {p}" for p in field_call_sites(scripts, schema)]
    with tempfile.TemporaryDirectory() as planted:
        (Path(planted) / "agents.py").write_text(
            'field("field_bogus", {})\nfield("field_lesson", {"rout": 1})\nfield(kind, {})\n', encoding="utf-8"
        )
        if len(field_call_sites(Path(planted), schema)) != 3:
            problems.append("the call-site scan missed a planted undeclared kind, key or computed kind")
    if not field_call_sites(scripts, {k: v for k, v in schema.items() if k != "field_handoff"}):
        problems.append("the call-site scan passed a live writer whose kind was undeclared")
    return problems


def schema_cases(module: ModuleType) -> None:
    """A FIELD KIND IS A RELATION, ITS KEYS ITS ROLES: atlas.yaml/agent_policy.audit.fields declares both."""
    problems = _schema_problems()
    if problems:
        raise SystemExit("FAIL the field schema:\n  " + "\n  ".join(problems))
    module.CASES.append(
        (
            "a field write with an undeclared kind, key or out-of-set value is refused, and a literal call site is checked",
            "three field kinds written for months and every write dropped, because nothing declared them",
        )
    )
    print("  ok    the field schema refuses an undeclared kind, key or value, at the write and at the call site")
    for old, new_ in (
        (
            "        if key not in roles:\n            raise",
            "        if key not in roles:\n            continue\n            raise",
        ),
        ("        if not any(value == a and type(value) is type(a)", "        if False and not any(value == a"),
        ("        field_refusal(kind, body)\n", ""),
        ("        if key in ENVELOPE:\n", "        if True:\n"),
    ):
        with module.mutated("scripts/agents.py", lambda s, o=old, n=new_: s.replace(o, n, 1)):
            if not _schema_problems():
                raise SystemExit(f"FAIL the field-schema guard missed a planted defect: {old!r} -> {new_!r}")
    print("  ok    4 planted field-schema defects each caught")


def _clear(home: str) -> None:
    for path in (Path(home) / "sessions").glob("*"):
        path.unlink()


def _count(agents: ModuleType, now: float) -> list[tuple[str, str]]:
    return [(r["agent"], r["source"]) for r in agents.live(agents.records(now)[0], now)]


def _network_modules(root: Path) -> list[str]:
    """Every .py under root that imports a network library, by path relative to root, through the one scan `check` runs."""
    return [
        path.relative_to(root).as_posix()
        for path in files_under(root)
        if path.suffix == ".py" and network_imports(path.read_text(encoding="utf-8", errors="ignore"))
    ]


def _nested_reads(planted: Path) -> tuple[list[str], list[str]]:
    """network_modules over a tree holding a nested worktree (a `.git` FILE) — first outside git, then as a repo."""
    tree = planted / "nested-tree"
    (tree / ".claude" / "worktrees" / "lane").mkdir(parents=True)
    (tree / ".claude" / "worktrees" / "lane" / ".git").write_text("gitdir: /elsewhere\n", encoding="utf-8")
    (tree / ".claude" / "worktrees" / "lane" / "copy.py").write_text("import socket\n", encoding="utf-8")
    (tree / "leak.py").write_text("import urllib.request\n", encoding="utf-8")
    saved = os.environ.get("GIT_DIR")
    stray = planted / "stray"
    subprocess.run(["git", "init", "-q", str(stray)], capture_output=True, check=True, timeout=60)
    (stray / ".git" / "info" / "exclude").write_text("leak.py\n", encoding="utf-8")
    os.environ["GIT_DIR"] = str(stray / ".git")  # a stray repository must not answer for this tree
    try:
        outside = _network_modules(tree)
    finally:
        if saved is None:
            del os.environ["GIT_DIR"]
        else:
            os.environ["GIT_DIR"] = saved
    subprocess.run(["git", "init", "-q", str(tree)], capture_output=True, check=True, timeout=60)
    return outside, _network_modules(tree)


def _lifecycle(agents: ModuleType, home: str, now: float) -> dict:
    """End, resume, the field ledger and the unnamed MCP client, each read back from disk."""
    import agentaudit
    import headron_mcp
    import knowledgecli

    _clear(home)
    agents.beat("codex", "e1", "hook", "/w/e", now=now)
    agents.end("codex", "e1", "hook", "/w/e", now=now)
    rows = agents.records(now)[0]
    out = {"ended": agents.status(rows[0], now), "live_after_end": _count(agents, now)}
    agents.beat("codex", "e1", "hook", "/w/e", now=now + 1)
    out["resumed"] = agents.status(agents.records(now + 1)[0][0], now + 1)
    stream = agents.field_stream()
    out["kinds"] = [e["event"] for e in agentaudit.read_events(stream)]
    out["chain"] = agentaudit.verify(stream)
    secret = "git reset --hard # planted-token-0xfeed"
    with contextlib.redirect_stdout(io.StringIO()):
        knowledgecli.shell_check(secret, as_json=True)
    tail = agentaudit.read_events(stream)[-1]
    out["refused"] = tail["event"] == "field_refused" and tail["body"]["command"] == agentaudit.digest(secret)
    out["leaked"] = "planted-token" in stream.read_text(encoding="utf-8")
    import atlas

    with contextlib.redirect_stdout(io.StringIO()):
        out["gate_code"] = atlas.gate("planted.nosuchext", "formatter", as_json=True)
    row = agentaudit.read_events(stream)[-1]
    out["gate_row"] = row["event"] == "field_gate_refused" and row["body"]["gate"] == "formatter"
    out["fixtures"] = _fixtures(agents, stream)
    out["joins"] = _joins(agents, stream)
    _clear(home)
    saved = headron_mcp.CLIENT["name"]
    headron_mcp.CLIENT["name"] = None
    try:
        headron_mcp._beat()
        headron_mcp._beat(ended=True)
    finally:
        headron_mcp.CLIENT["name"] = saved
    out["unnamed"] = list((Path(home) / "sessions").glob("*.json"))
    return out


def _costs(agents: ModuleType) -> None:
    with tempfile.TemporaryDirectory() as folder, patch.dict(os.environ, {"HEADRON_TASK_ID": "private-task"}):
        stream = Path(folder) / "events"
        with patch.object(agents, "field_stream", return_value=stream):
            for ts, state, wall in ((3, "PASS", 2), (2, "FAIL", 4), (1, "NOT RUN", 6)):
                agents.field(
                    "field_verify",
                    {
                        "ts": ts,
                        "exit": int(state != "PASS"),
                        "full": True,
                        "failed": [],
                        "not_run": [],
                        "planted_suite": state,
                        "wall_seconds": wall,
                    },
                )
            agents.field("field_verify", {"ts": 4, "exit": 1, "full": False, "planted_suite": "REUSED"})
            agents.field("field_landed", {"armed": True})
        rows = [json.loads(line)["body"] for line in stream.read_bytes().splitlines()]
        assert len(rows) == 5 and len({r["task"] for r in rows}) == 1 and b"private-task" not in stream.read_bytes()
        report = agents.field_summary([stream])
        recent, costs = report["verify_recent_planted_suite"], report["verify_task_costs"]
        assert recent["executed"] == 2 and recent["failure_rate"] == 0.5 and recent["window"] == 4
        assert costs["wall_seconds"] == {"tasks": 1, "mean": 12} and costs["cpu_seconds"]["mean"] is None
        assert report["intact_events"] == 5 and report["compromised_events"] == 0
        assert report["events_with_task"] == 5 and report["task_correlation_rate"] == 1.0
        stream.write_bytes(stream.read_bytes().replace(b'"PASS"', b'"FAIL"', 1))
        broken = agents.field_summary([stream])
        assert broken["broken_chains"] == 1 and broken["verify_intact_stream_runs"] == 0
        assert broken["intact_events"] == 0 and broken["compromised_events"] == 5
        assert broken["compromised_verify_runs"] == 4
        assert broken["verify_recent_planted_suite"]["failure_rate"] is None
        assert broken["verify_task_costs"]["verified"] == 0


def _replayed(repo: Path) -> dict:
    """The event a landing's detached replay of `repo` records: a planted ci-local.sh seals one, as verify does."""
    import cilocal  # noqa: PLC0415

    script = repo / ".github" / "ci-local.sh"
    script.parent.mkdir()
    seal = "import agents, json; print(json.dumps(agents.field('field_handoff', {'pending_gates': 0})['body']))"
    out = repo.parent / "replayed.json"
    script.write_text(
        f'#!/bin/sh\nPYTHONPATH="{Path(__file__).resolve().parent}" "{sys.executable}" -c "{seal}" > "{out}"\n'
    )
    script.chmod(0o755)
    who = ("-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "commit.gpgsign=false")
    for argv in (("add", "."), (*who, "commit", "-q", "-m", "replay")):
        subprocess.run(["git", *argv], cwd=repo, check=True, capture_output=True, timeout=60)
    assert cilocal.replay_local_ci(repo, "HEAD"), "the planted replay did not run"
    body = json.loads(out.read_text())
    assert body["task_source"] == "lane"
    return body


def _lanes(agents: ModuleType) -> None:
    """An undeclared event belongs to its branch; a declared id wins; a default branch and a detached HEAD have none."""
    clean = {
        k: v
        for k, v in os.environ.items()
        if not k.startswith("GIT_") and k not in ("HEADRON_TASK_ID", "HEADRON_LANE_TASK")
    }
    before = Path.cwd()
    with tempfile.TemporaryDirectory() as folder:
        repo = Path(folder) / "repo"
        repo.mkdir()
        git = partial(scratch_git, repo)

        def event(**extra: str) -> dict:
            with patch.dict(os.environ, extra):
                sealed = agents.field("field_handoff", {"pending_gates": 0})
            assert sealed is not None
            return sealed["body"]

        with patch.dict(os.environ, {**clean, "HEADRON_HOME": str(Path(folder) / "home")}, clear=True):
            try:
                os.chdir(repo)
                assert "task" not in event(), "outside a repository there is no branch"
                git("init", "-q", "-b", "main")
                git("commit", "-q", "--allow-empty", "-m", "x")
                assert "task" not in event(), "a default branch is not one task"
                git("checkout", "-q", "-b", "topic/private-name")
                first, again, named = event(), event(), event(HEADRON_TASK_ID="mine")
                assert first["task"] == again["task"] and first["task_source"] == "lane"
                assert named["task"] != first["task"] and named["task_source"] == "declared"
                elsewhere = event(HEADRON_HOME=str(Path(folder) / "home2"))
                assert elsewhere["task"] != first["task"], "without the machine's salt a branch name is guessable"
                git("checkout", "-q", "-b", "topic/other")
                assert event()["task"] != first["task"], "two branches are two tasks"
                git("update-ref", "refs/remotes/origin/topic/other", "HEAD")
                git("symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/topic/other")
                assert "task" not in event(), "the remote's default branch is not one task"
                git("checkout", "-q", "--detach")
                assert "task" not in event(), "a detached HEAD is no branch"
                git("checkout", "-q", "topic/private-name")
                assert _replayed(repo)["task"] == first["task"], "the landing replay is not the branch it lands"
                assert b"private-name" not in agents.field_stream().read_bytes()
                counts = agents.field_summary([agents.field_stream()])["events_by_task_source"]
                assert counts == {"lane": 4, "declared": 1}, counts
            finally:
                os.chdir(before)


def _fixtures(agents: ModuleType, stream: Path) -> tuple[bool, tuple]:
    """Is a test's write to the owner's ledger refused, and does a planted run already sealed there stay uncounted?"""
    import fieldstats

    stream.unlink()
    for body in ({"input_digest": min(fieldstats.FIXTURE_DIGESTS), "tally": {"PASS": 1}}, {"input_digest": "f" * 64}):
        agents.field("field_verify", body | {"exit": 0})
    s, before = agents.field_summary([stream]), stream.read_bytes()
    with patch.object(agents, "_owner_state", return_value=stream.parents[1]), contextlib.suppress(RuntimeError):
        agents.field("field_verify", {"exit": 0})
    counts = (s["verify_runs"], s["excluded_fixture_runs"], s["verify_check_verdicts"]["PASS"], s["broken_chains"])
    marks, left = [], {"high": {"verifications": 2}, "accepted_breaks": [], "left_out": {}}
    for runs in (2, 3):  # a mark that counted the planted run falls by that one, and by no more
        marks.append(agents._without_planted(left | {"high": {"verifications": runs}}, s)["high"]["verifications"])
    again = agents._without_planted(agents._without_planted(left, s), s)["high"]["verifications"]
    return stream.read_bytes() == before, (*counts, *marks, again)


def _joins(agents: ModuleType, stream: Path) -> dict:
    """Two sessions: one re-fires a shape and recovers a failed verify, one does neither."""
    _costs(agents)
    _lanes(agents)
    stream.unlink()
    saved = os.environ.get("CLAUDE_CODE_SESSION_ID")
    try:
        for session, kinds in (
            (
                "a",
                [
                    ("field_refused", {"shape": "x"}),
                    ("field_refused", {"shape": "x"}),
                    ("field_verify", {"exit": 1}),
                    (
                        "field_verify",
                        {"exit": 0, "spared_seconds": 2.5, "ran_seconds": 7.5, "duplicate_checks_avoided": 0},
                    ),
                ],
            ),
            (
                "b",
                [("field_refused", {"shape": "x"}), ("field_verify", {"exit": 1, "tally": {"FAIL": 1, "REUSED": 3}})],
            ),
            (
                "c",
                [
                    ("field_verify", {"exit": 0, "tally": {"PASS": "corrupt", "NOT RUN": 1}}),
                    ("field_verify", {"exit": 1, "tally": {"PASS": 0, "NOT RUN": 2}}),
                ],
            ),
            (
                "d",
                [
                    (
                        "field_verify",
                        {
                            "exit": 2,
                            "tally": {"PASS": 1, "NOT RUN": 2},
                            "not_run": ["unit_tests:a", "unit_tests:b", "unit_tests:c", "private-name:file"],
                            "spared_seconds": -3,
                            "duplicate_checks_avoided": True,
                        },
                    )
                ],
            ),
        ):
            os.environ["CLAUDE_CODE_SESSION_ID"] = session
            for kind, body in kinds:
                agents.field(kind, body)
    finally:
        if saved is None:
            os.environ.pop("CLAUDE_CODE_SESSION_ID", None)
        else:
            os.environ["CLAUDE_CODE_SESSION_ID"] = saved
    import agentaudit

    agentaudit.append(stream, "field_verify", {"exit": "private/path"})
    agentaudit.append(stream, "field_verify", {"exit": False})
    agentaudit.append(stream, "field_landed", {"reason": "private/reason", "result_code": 65})
    s = agents.field_summary([stream])
    return {
        k: s[k]
        for k in (
            "refusals",
            "refires",
            "sessions_failed",
            "sessions_recovered",
            "broken_chains",
            "verify_other_nonzero",
            "verify_exit_codes",
            "lands_refused_by_reason",
            "verify_check_verdicts",
            "verify_measurements",
            "verify_not_run_gates",
            "verify_chronic_not_run",
            "verify_gaps_held",
            "verify_clean_with_gap",
            "verify_ran_nothing",
        )
    }


def _context_contained(agents: ModuleType, home: str) -> bool:
    """A session id with path parts is recorded, read back and compacted inside the context directory."""
    outside = {path for path in Path(home).rglob("*") if path.is_file()}
    agents.record_token_usage("../../escaped", 10)
    written = {path for path in Path(home).rglob("*") if path.is_file()} - outside
    kept = [path for path in written if path.parent == agents.context_path()]
    read_back = agents.context_summary("../../escaped")["tokens_used"] == 10
    compacted = agents.compact_context("../../escaped")
    for path in (*kept, agents.field_stream()):
        path.unlink()
    escaped = (agents.context_path() / "../../escaped.json").exists()
    return len(kept) == 1 and read_back and bool(compacted) and not escaped


def _rows(agents: ModuleType, home: str) -> list[tuple[str, str, bool]]:
    contained = _context_contained(agents, home)
    agents.handoff("legacy", "done")
    first = agents.handoff("first", "done", scope="task-a")
    second = agents.handoff("second", "done", scope="task-b")
    audit = [json.loads(line) for line in agents.field_stream().read_text().splitlines()]
    handoff_audited = len(audit) == 3 and all(
        event["event"] == "field_handoff" and event["body"].get("task") not in {"legacy", "first", "second"}
        for event in audit
    )
    agents.field_stream().unlink()
    isolated = (
        first != second
        and agents.read_handoff("task-a")["task"] == "first"
        and agents.read_handoff("task-b")["task"] == "second"
        and agents.read_handoff()["task"] == "legacy"
        and agents.read_handoff("missing") is None
        and "task-a" not in str(first)
    )
    try:
        agents.handoff("bad", "done", scope="")
        empty_refused = False
    except agents.BeatError:
        empty_refused = True
    try:
        agents.remove_handoff(None)
        legacy_protected = False
    except agents.BeatError:
        legacy_protected = agents.read_handoff()["task"] == "legacy"
    conflict_refused = agents.main(["--remove-handoff", "task-b", "--read-handoff"]) == 1
    removed = agents.remove_handoff("task-a") and agents.read_handoff("task-a") is None
    removed = removed and not agents.remove_handoff("task-a") and agents.read_handoff("task-b")["task"] == "second"
    now = 1_000_000.0
    agents.beat("claude-code", "s1", "hook", "/w/a", now=now)
    agents.beat("claude-code", "mcp-1", "mcp", "/w/a", now=now)
    agents.beat("cursor", "mcp-2", "mcp", "/w/b", now=now)
    merged = _count(agents, now)
    agents.beat("old", "s0", "hook", "/w/c", now=now - agents.LIVE_SECONDS - 1)
    stale = _count(agents, now)
    _clear(home)
    try:
        agents.from_hook("claude-code", io.StringIO('{"cwd": "/w/a"}'))
        invented = True
    except agents.BeatError:
        invented = False
    written = list((Path(home) / "sessions").glob("*.json")) if (Path(home) / "sessions").exists() else []
    agents.beat("claude-code", "s1", "hook", "/w/a", now=now)
    (Path(home) / "sessions" / "torn.json").write_text("{", encoding="utf-8")
    bad = agents.records(now)[1]
    assert agents.__file__, "the module under test has a source file"
    listed = subprocess.run([sys.executable, agents.__file__], capture_output=True, text=True, check=False, timeout=60)
    blocked = subprocess.run(
        [sys.executable, agents.__file__, "--hook", "x"],
        input="not json",
        capture_output=True,
        text=True,
        check=False,
        timeout=60,
    )
    lifecycle = _lifecycle(agents, home, now)
    root = Path(agents.__file__).resolve().parent.parent
    declared = sorted(atlas()["public_surface"]["network_modules"])
    tree_net = sorted(_network_modules(root))
    with tempfile.TemporaryDirectory(prefix="headron-net-") as planted:
        (Path(planted) / "quiet.py").write_text("import json\n", encoding="utf-8")
        (Path(planted) / "leak.py").write_text("from http.client import HTTPSConnection\n", encoding="utf-8")
        caught = _network_modules(Path(planted))
        nested = _nested_reads(Path(planted))
    return [
        ("handoffs seal an event without task text", "handoff audit is refused or exposes task text", handoff_audited),
        ("scoped handoffs do not overwrite each other or the legacy handoff", "tasks share one handoff", isolated),
        ("an empty handoff scope is refused", "an empty scope silently selects a handoff", empty_refused),
        (
            "removal requires a scope and refuses conflicting operations",
            "removal deletes another handoff",
            legacy_protected and conflict_refused,
        ),
        ("a completed scoped handoff can be removed alone", "task handoffs accumulate without a closer", removed),
        (
            "only the declared modules can open a network connection",
            "a new import that sends data off the machine unannounced",
            tree_net == declared,
        ),
        (
            "a planted network import is caught, its quiet twin is not",
            "a privacy scan that matches only the module names it was shown",
            caught == ["leak.py"],
        ),
        (
            "a worktree nested inside the tree is not read as its source, in git or out of it",
            "root.rglob reading .claude/worktrees copies as this tree's modules",
            nested == (["leak.py"], ["leak.py"]),
        ),
        (
            "a hooked agent that also runs the MCP server counts once",
            "a count of records, not agents",
            merged.count(("claude-code", "hook")) == 1 and ("claude-code", "mcp") not in merged,
        ),
        (
            "an agent with only the MCP server is still counted",
            "a count that only sees hooked agents",
            ("cursor", "mcp") in merged,
        ),
        (
            "a session unseen past the live window is not running",
            "a count of every session ever recorded",
            ("old", "hook") not in stale and len(stale) == len(merged),
        ),
        (
            "a hook payload with no session id is refused, nothing written",
            "an invented session id",
            not invented and not written,
        ),
        (
            "a torn record is reported and fails the listing",
            "a silent skip that shrinks the count",
            bad == ["torn.json"] and listed.returncode == 1 and "UNREADABLE" in listed.stdout,
        ),
        (
            "an ended session leaves the live count at once; a later beat resumes it",
            "a closed agent counted live until its last beat ages out",
            lifecycle["ended"] == "ended" and lifecycle["live_after_end"] == [] and lifecycle["resumed"] == "live",
        ),
        (
            "an end is sealed onto the field ledger under HEADRON_HOME, and the chain verifies",
            "a second ledger, or field events written to the real home by a test",
            lifecycle["kinds"] == ["session_ended"] and lifecycle["chain"] == [],
        ),
        (
            "a refused command or gate reaches the field ledger at once, by shape and digest, never its text",
            "a ledger that copies a command (and any secret in it) verbatim",
            lifecycle["refused"]
            and lifecycle["leaked"] is False
            and lifecycle["gate_code"] == 2
            and lifecycle["gate_row"],
        ),
        (
            "a shape re-fired in its own session is a re-fire; the same shape in another session is not",
            "a re-fire count keyed on the shape alone, across every session",
            lifecycle["joins"]["refusals"] == 3 and lifecycle["joins"]["refires"] == 1,
        ),
        (
            "a session whose verify failed then passed recovered; one that failed last did not",
            "a recovery rate from pass and fail totals, joined to nothing",
            lifecycle["joins"]["sessions_failed"] == 4
            and lifecycle["joins"]["sessions_recovered"] == 1
            and lifecycle["joins"]["broken_chains"] == 0,
        ),
        (
            "a nonzero verification exit outside code 1 is reported as non-successful",
            "an incomplete verification disappearing from the failure and session totals",
            lifecycle["joins"]["verify_other_nonzero"] == 3
            and lifecycle["joins"]["verify_exit_codes"] == {"0": 2, "1": 3, "2": 1, "other": 2}
            and lifecycle["joins"]["lands_refused_by_reason"] == {"other": 1},
        ),
        (
            "check verdicts sum per state across runs, and a corrupt count stays out of the total",
            "a NOT RUN folded into PASS, or a corrupt tally crashing the report",
            lifecycle["joins"]["verify_check_verdicts"] == {"PASS": 1, "REUSED": 3, "FAIL": 1, "NOT RUN": 5}
            and lifecycle["joins"]["verify_measurements"]
            == {
                "wall_seconds": {"runs": 0, "total": None},
                "spared_seconds": {"runs": 1, "total": 2.5},
                "ran_seconds": {"runs": 1, "total": 7.5},
                "duplicate_checks_avoided": {"runs": 1, "total": 0},
            }
            and lifecycle["joins"]["verify_not_run_gates"] == {"unit_tests": 1, "other": 1}
            and not lifecycle["joins"]["verify_chronic_not_run"],
        ),
        (
            "a non-clean run with no failure and an unrun check is a gap held; a clean exit carrying one is counted",
            "an incomplete run missing from the held count, or a clean run with a gap going unseen",
            lifecycle["joins"]["verify_gaps_held"] == 2
            and lifecycle["joins"]["verify_clean_with_gap"] == 1
            and lifecycle["joins"]["verify_ran_nothing"] == 1,
        ),
        (
            "a test writing the owner's ledger is refused, and the planted runs already there are not counted",
            "852 planted verifies published as use",
            lifecycle["fixtures"] == (True, (1, 1, 0, 0, 1, 2, 1)),
        ),
        (
            "an MCP client that never named itself writes no session record",
            "self-check and test spawns counted as agents",
            lifecycle["unnamed"] == [],
        ),
        (
            "a session id that spells a path is recorded inside the context directory",
            "a caller's session id written as a file name, landing outside HEADRON_HOME",
            contained,
        ),
        (
            "a malformed hook input exits 1, never 2",
            "a missed heartbeat that blocks the agent's tool call",
            blocked.returncode == 1 and "no beat recorded" in blocked.stderr,
        ),
    ]
