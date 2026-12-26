#!/usr/bin/env python3
"""Every command in COMMAND_ROWS, given every unusable value for every argument it declares, answers without crashing.

The calls are derived from the table that builds the parser, so a new command or flag is covered the day it is
declared. An uncaught exception exits 1, which reads as a FAIL verdict that nothing measured; a dead process
reads as no answer at all. A call with `--json` that exits 0 prints JSON and nothing else. Each call is one forked child over warm imports, so the whole table takes seconds.
"""

from __future__ import annotations

import importlib
import json
import os
import re
import signal
import subprocess
import sys
import tempfile
import traceback
from collections.abc import Iterator
from pathlib import Path

import atlas
import commands
import graph

# WRITES, RUNS OR WAITS: each of these starts gates, installs or changes the caller's tree, so none is called here.
ACTS = frozenset({"slot", "run", "verify", "init", "check", "landed", "index"})
FILES = {"undecodable": b"\xff\xfe\x00caf\xe9", "malformed": b"{", "wrong-shape": b"[1, 2]", "too-deep": b"[" * 100_000}
WORDS = ("", "no-such", "../../outside", "a\x01b", "folder", "-1", '{"a": 1}', "x" * 5000, "\udcff")
CRASHED = 70
CALL_SECONDS = 240  # a hang, never a slow machine: the slowest call takes a few seconds alone
NOWHERE = "http://127.0.0.1:9"


def calls() -> list[tuple[str, ...]]:
    """Each command with each value in its positionals, then in each option beside a path that is fine."""
    return list(dict.fromkeys(call for row in commands.rows() if row[0] not in ACTS for call in _calls(row)))


def _calls(row: tuple) -> Iterator[tuple[str, ...]]:
    name, _, _, arguments = row
    as_json = () if name in commands.NO_JSON else ("--json",)
    named = [(flags[0], dict(keywords)) for flags, keywords in arguments]
    positional = [keywords for flag, keywords in named if not flag.startswith("-")]
    required = sum(keywords.get("nargs") not in ("?", "*") for keywords in positional)
    for value in (*FILES, *WORDS):
        words = [value] * (required or bool(positional))
        yield (name, *words)
        yield (name, *words, *as_json)
        for flag, keywords in named:
            if keywords.get("action") == "store_true":
                yield (name, flag, *words)
            elif flag.startswith("-"):
                yield (name, *["scripts/atlas.py"] * required, f"{flag}={value}")


def _child(argv: tuple[str, ...], said: Path) -> int:
    """The exit code `headron ARGV` would have, or CRASHED with the reason last in `said`."""
    answer = said.with_suffix(".out")
    with said.open("w") as errors, answer.open("w") as output:
        os.dup2(os.open(os.devnull, os.O_RDONLY), 0)
        os.dup2(output.fileno(), 1)
        os.dup2(errors.fileno(), 2)
        sys.stdin = open(0, encoding="utf-8", closefd=False)  # noqa: SIM115
        sys.stdout = open(1, "w", encoding="utf-8", closefd=False)  # noqa: SIM115  a runner's capture is not fd 1
        sys.stderr = open(2, "w", encoding="utf-8", errors="backslashreplace", closefd=False)  # noqa: SIM115
        signal.alarm(CALL_SECONDS)
        try:
            code = atlas.main(list(argv))
        except SystemExit as left:
            code = left.code if isinstance(left.code, int) else int(left.code is not None)
        except BaseException:  # noqa: BLE001  every escape is the finding
            traceback.print_exc()
            code = CRASHED
        sys.stdout.flush()
        if code == 0 and "--json" in argv:
            try:
                json.loads(answer.read_bytes())
            except ValueError:
                print("--json exited 0 and printed something that is not JSON", file=sys.stderr)
                code = CRASHED
        sys.stderr.flush()
    answer.unlink()
    return code


def crashes(wanted: list[tuple[str, ...]], where: Path) -> list[str]:
    """One line per call that raised, was killed or outlived its limit."""
    running: dict[int, int] = {}
    found = []
    for index in range(len(wanted) + (width := os.cpu_count() or 2)):
        if len(running) >= width or index >= len(wanted) and running:
            pid, status = os.wait()
            call, said = wanted[done := running.pop(pid)], where / str(done)
            if (code := os.waitstatus_to_exitcode(status)) == CRASHED or code < 0:
                last = (said.read_text(encoding="utf-8", errors="replace").strip().splitlines() or ["no output"])[-1]
                shown = " ".join(ascii(word)[:40] for word in call)
                found.append(f"headron {shown}: {f'signal {-code}' if code < 0 else last[:160]}")
            said.unlink(missing_ok=True)
        if index < len(wanted):
            if (pid := os.fork()) == 0:
                os._exit(_child(wanted[index], where / str(index)))
            running[pid] = index
    return found


def _warm() -> None:
    """Load what the commands load, once, in the parent: a forked child then only answers. MEASURED: 92 s to 29 s."""
    dispatched = re.findall(r'__import__\("(\w+)"\)', (Path(atlas.__file__).with_name("knowledgecli.py")).read_text())
    for name in sorted(set(dispatched)):
        importlib.import_module(name)
    graph.get_graph()


def _probe(wanted: list[tuple[str, ...]]) -> list[str]:
    """Run the calls from a scratch repository holding the unusable files, offline and read-only."""
    _warm()
    before, environment = Path.cwd(), dict(os.environ)
    with tempfile.TemporaryDirectory() as scratch:
        work, where = Path(scratch) / "work", Path(scratch) / "said"
        (work / "folder").mkdir(parents=True)
        where.mkdir()
        for name, content in FILES.items():
            (work / name).write_bytes(content)
        subprocess.run(["git", "init", "-q", str(work)], check=True, timeout=60)
        os.environ.update(HEADRON_HOME=f"{scratch}/home", HEADRON_READ_ONLY="1")
        os.environ.update(dict.fromkeys(("HTTPS_PROXY", "HTTP_PROXY", "https_proxy", "http_proxy"), NOWHERE))
        os.environ.pop("HEADRON_DEBUG", None)
        os.chdir(work)
        try:
            return crashes(wanted, where)
        finally:
            os.chdir(before)
            os.environ.clear()
            os.environ.update(environment)


def test_no_declared_argument_crashes_a_command() -> None:
    assert (wanted := calls()), "COMMAND_ROWS yielded no calls"
    found = _probe(wanted)
    assert not found, f"{len(found)} of {len(wanted)} calls crashed:\n" + "\n".join(found[:20])


def test_a_defect_is_still_a_crash() -> None:
    """The probe can fail: a defect planted in a command is reported, never turned into a refusal."""
    from unittest.mock import patch

    for planted in (KeyError("planted"), ValueError("planted")):
        with patch.object(atlas, "_run", side_effect=planted):
            found = _probe([("route", "x")])
        assert len(found) == 1 and "planted" in found[0], found


def test_an_unreadable_input_is_a_refusal() -> None:
    from contextlib import redirect_stderr
    from io import StringIO
    from unittest.mock import patch

    for unreadable in (json.JSONDecodeError("bad", "{", 1), FileNotFoundError(2, "absent", "x"), RecursionError()):
        with patch.object(atlas, "_run", side_effect=unreadable), redirect_stderr(StringIO()) as said:
            assert atlas.main(["route"]) == 2
        assert said.getvalue().startswith("REFUSED: ") and said.getvalue().count("\n") == 1


def main() -> int:
    test_an_unreadable_input_is_a_refusal()
    test_a_defect_is_still_a_crash()
    test_no_declared_argument_crashes_a_command()
    print(f"cli-inputs: {len(calls())} calls derived from COMMAND_ROWS, none crashed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
