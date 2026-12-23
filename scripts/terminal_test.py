"""Terminal cases: whose repository is reported, what a refusal says, what a plain or non-UTF-8 terminal gets."""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import ModuleType
from typing import Any, cast

ROOT = cast(Any, None)  # bound by run() from the running atlas_test module
ASCII = {"LC_ALL": "C", "PYTHONUTF8": "0", "PYTHONIOENCODING": "ascii"}


def _headron(cwd: Path, *argv: str, **env: str) -> tuple[int, str, str]:
    out = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "atlas.py"), *argv],
        cwd=cwd,
        env=os.environ | {"HEADRON_ROOT": str(ROOT), "CODE_DEVELOPMENT_ROOT": str(ROOT)} | env,
        capture_output=True,
        encoding="utf-8",
        errors="replace",
        check=False,
        timeout=90,
    )
    return out.returncode, out.stdout, out.stderr


def _repository(home: Path) -> Path:
    """A consumer's repository on a branch this atlas never has."""
    repo = home / "consumer"
    repo.mkdir()
    subprocess.run(["git", "init", "-q", "-b", "consumer-only"], cwd=repo, check=True, timeout=30)
    (repo / "a.py").write_text("x = 1\n", encoding="utf-8")
    return repo


def _tree_problems() -> list[str]:
    with tempfile.TemporaryDirectory(prefix="headron-terminal-") as scratch:
        home = Path(scratch).resolve()
        repo, plain = _repository(home), home / "plain"
        plain.mkdir()
        with ThreadPoolExecutor(4) as pool:
            asked = pool.submit(_headron, repo, "resume", "--json")
            line = pool.submit(_headron, repo, "resume", "--line")
            # this pair of flags is refused after the tree is chosen, so a planted run stops there, not after the whole done set
            outside = [
                pool.submit(_headron, plain, *argv)
                for argv in (("verify", "--changed", "--receipt", "x.json"), ("resume",))
            ]
        problems = []
        rc, said, err = asked.result()
        state = json.loads(said) if rc == 0 else {}
        if state.get("branch") != "consumer-only" or state.get("uncommitted") != 1:
            problems.append(f"resume did not report the caller's repository: rc={rc} {said[:160]!r} {err[-160:]!r}")
        rc, said, _ = line.result()
        if rc or not said.startswith("consumer-only  1 uncommitted  unproven  next: ") or said.count("\n") != 1:
            problems.append(f"resume --line is not one line about the caller's repository: rc={rc} {said[:160]!r}")
        for verb, ran in zip(("verify", "resume"), outside, strict=True):
            rc, said, err = ran.result()
            if rc != 2 or said or not err.startswith("REFUSED: ") or str(plain) not in err:
                problems.append(f"{verb} outside a repository answered for another tree: rc={rc} {said[:80]!r}")
        return problems


def _refusal_problems() -> list[str]:
    wanted = {
        ("rout",): (2, "did you mean route"),
        ("verfy",): (2, "(did you mean verify?)"),
        ("route", "--jsno", "a.py"): (2, "(did you mean --json?)"),
        ("help", "route"): (0, "usage: headron route"),
        ("-V",): (0, "headron "),
    }
    with ThreadPoolExecutor(4) as pool:
        ran = {argv: pool.submit(_headron, ROOT, *argv) for argv in wanted}
    problems = []
    for argv, (code, text) in wanted.items():
        rc, out, err = ran[argv].result()
        if rc != code or text not in (err if code else out) or len(err) > 400:
            problems.append(f"{' '.join(argv)}: rc={rc} {(err or out)[:160]!r}")
    return problems


def _encoding_problems() -> list[str]:
    asked = (("commands",), ("gate", "README.md"), ("doctor",))
    with ThreadPoolExecutor(3) as pool:
        ran = [pool.submit(_headron, ROOT, *argv, **ASCII) for argv in asked]
    found = [(argv, done.result()) for argv, done in zip(asked, ran, strict=True)]
    problems = [f"{' '.join(argv)}: {err[-160:]!r}" for argv, (_, out, err) in found if "Traceback" in err or not out]
    # a tool of our own: whether an installed one prints past ASCII depends on the machine
    tool = [sys.executable, "-c", "import os; os.write(1, bytes([0xE2, 0x9C, 0x93, 0xFF]))"]
    asks = f"import doctor; print(ascii(doctor._run({tool!r})))"
    env = os.environ | ASCII
    done = subprocess.run(
        [sys.executable, "-c", asks],
        cwd=ROOT / "scripts",
        env=env,
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
    )
    if done.stdout.strip() != ascii((True, "\u2713\ufffd")):
        problems.append(f"doctor misread a tool's output: {done.stdout[-80:]!r} {done.stderr[-160:]!r}")
    return problems


def _completion_problems() -> list[str]:
    from atlas import build_parser  # noqa: PLC0415

    problems = []
    for shell in ("bash", "zsh", "fish"):
        rc, said, _ = _headron(ROOT, "completion", shell)
        missing = [name for name in build_parser()[1].choices if name not in said]
        if rc or missing:
            problems.append(f"completion {shell}: rc={rc}, missing {missing[:3]}")
        if shell == "bash":
            probe = said + "\nCOMP_WORDS=(headron route --js); COMP_CWORD=2; _headron; echo ${COMPREPLY[@]}\n"
            ran = subprocess.run(["bash", "-c", probe], capture_output=True, text=True, check=False, timeout=30)
            if ran.stdout.split() != ["--json"]:
                problems.append(f"bash did not complete `route --js`: {ran.stdout[:80]!r} {ran.stderr[:80]!r}")
    return problems


def _verbose_problems() -> list[str]:
    """`verify --verbose` streams a consumer's rows, the ones no gate ran for included, and says each once."""
    with tempfile.TemporaryDirectory() as home:
        _, out, err = _headron(_repository(Path(home).resolve()), "verify", "--verbose")
    rows = [line for line in out.splitlines() if line.startswith(("PASS ", "FAIL ", "NOT RUN "))]
    declared = next((int(n) for n in re.findall(r" of (\d+) declared gates", out)), 0)
    if len(rows) != declared or not any("changed_files" in row for row in rows):
        return [f"{len(rows)} rows shown for {declared} declared: {rows} {err[-200:]}"]
    return []


def _progress_problems() -> list[str]:
    """A terminal gets one line that is gone before the report; anything else gets no byte."""
    probe = (
        "import sys; sys.path.insert(0, sys.argv[1]); import presentation as p; "
        "sink, _ = p.row_sink(sys.argv[2:], 'mytree'); sink({'id': 'lint', 'verdict': 'PASS'}); "
        "p.clear_progress(); p.clear_progress()"
    )

    def said(terminal: bool, *argv: str, term: str = "xterm") -> bytes:
        ours, theirs = os.openpty() if terminal else os.pipe()
        try:
            command = [sys.executable, "-c", probe, str(ROOT / "scripts"), *argv]
            env = os.environ | {"TERM": term, "COLUMNS": "80"}
            subprocess.run(command, stderr=theirs, env=env, check=True, timeout=30)
            if not terminal:
                os.close(theirs)
                theirs = -1
                return os.read(ours, 4096)
            os.set_blocking(ours, False)
            try:
                return os.read(ours, 4096)
            except BlockingIOError:
                return b""
        finally:
            os.close(ours)
            if theirs >= 0:
                os.close(theirs)

    problems = []
    shown = said(True)
    if b"verify mytree: 1 checked, last lint PASS" not in shown or not shown.endswith(b"\r\x1b[K"):
        problems.append(f"a terminal did not get one cleared progress line: {shown!r}")
    for name, got in (
        ("a pipe", said(False)),
        ("--json", said(True, "--json")),
        ("--quiet", said(True, "--quiet")),
        ("a dumb terminal", said(True, term="dumb")),
    ):
        if got:
            problems.append(f"{name} received progress bytes: {got!r}")
    return problems


PLANTS = (
    (
        _tree_problems,
        "`resume` and `verify` act on the caller's repository, and refuse outside one",
        "a consumer told this atlas's own branch, or a plain directory whose verify proved the installed tree",
        (
            ("scripts/verifyinputs.py", "if tree == resolved_once(ROOT) and not here", "if False and not here"),
            ("scripts/knowledgecli.py", "git_run(tree, *args", "git_run(ROOT, *args"),
        ),
    ),
    (
        _refusal_problems,
        "an unknown command or flag names the nearest one, and `help X` and -V answer",
        "a typo answered with every command name, or a flag typo with no hint",
        (
            ("scripts/presentation.py", 'if near else ""', 'if False else ""'),
            ("scripts/commands.py", 'if argv[:1] != ["help"]:', "if True:"),
        ),
    ),
    (
        _encoding_problems,
        "a terminal that cannot encode a character gets its escape, never a traceback",
        "`gate`, `commands` and `doctor` crashing under an ASCII locale",
        (
            ("scripts/atlas.py", "    safe_streams()\n", ""),
            ("scripts/doctor.py", 'encoding="utf-8", errors="replace"', "text=True"),
        ),
    ),
    (
        _completion_problems,
        "completion covers every declared command and completes a flag",
        "a completion script that omits a command or breaks its shell",
        (("scripts/terminal.py", "for flag in action.option_strings]", "for flag in ()]"),),
    ),
    (
        _verbose_problems,
        "`verify --verbose` shows every consumer row once",
        "a row printed as it lands and again in the report, or never",
        (
            ("scripts/verify.py", "            streamed=live_stream,\n", ""),
            ("scripts/verify.py", "already showed\n            on_row(row)", "already showed\n            pass"),
            ("scripts/presentation.py", "if any(row is one for one in shown):", "if not row:"),
        ),
    ),
    (
        _progress_problems,
        "progress reaches a terminal only and is cleared before the report",
        "control bytes written into a pipe, a log or a JSON reader",
        (
            ("scripts/presentation.py", "self.on = sys.stderr.isatty() and", "self.on ="),
            ("scripts/presentation.py", "        LIVE.pop().clear()", "        LIVE.pop()"),
        ),
    ),
)


def prove(cases: tuple, module: ModuleType) -> None:
    """Each case holds on this tree, and fails under every defect planted for it."""
    for problems_of, name, refuses, plants in cases:
        if problems := problems_of():
            raise SystemExit(f"FAIL {name}:\n  " + "\n  ".join(problems))
        module.CASES.append((name, refuses))
        for path, old, new_ in plants:
            with module.mutated(path, lambda s, o=old, n=new_: s.replace(o, n, 1)):
                if not problems_of():
                    raise SystemExit(f"FAIL {name}: missed a planted defect: {old!r} -> {new_!r}")
        print(f"  ok    {name}; {len(plants)} planted defects caught")


def run(module: ModuleType) -> None:
    global ROOT
    ROOT = module.ROOT
    prove(PLANTS, module)
