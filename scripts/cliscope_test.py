"""What a bare argument means, and how a refusal reads: planted cases for the ledger verbs and `port`.

Run by cli_test inside the core shard of `scripts/atlas_test.py`, which owns the tree lock and the case count."""

from __future__ import annotations

import subprocess
import sys
import tempfile
from pathlib import Path
from types import ModuleType
from typing import Any, cast

ROOT = CASES = mutated = atlas = cast(Any, None)  # bound by run() from the running atlas_test module


def run(module: ModuleType) -> None:
    global ROOT, CASES, mutated, atlas
    ROOT, CASES, mutated, atlas = module.ROOT, module.CASES, module.mutated, module.atlas
    draft_cases()
    ledger_scope_cases()
    refusal_cases()


def _draft_problems() -> list[str]:
    """`failures <id> --draft` refuses a non-id, bumps a known id, and prints an entry line that splits back exactly."""
    import shlex

    def headron(*argv: str) -> tuple[int, str]:
        out = subprocess.run(
            [sys.executable, "scripts/atlas.py", "failures", *argv],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=False,
            timeout=60,
        )
        return out.returncode, out.stdout

    problems = []
    rc, said = headron("Not An Id", "--draft", "x")
    if rc != 2 or "refused" not in said:
        problems.append(f"a non-id was not refused: rc={rc} {said[:120]!r}")
    known = next(iter(atlas.atlas().get("agent_failure_modes") or {}))
    rc, said = headron(known, "--draft", "x")
    if rc != 0 or "bump" not in said or "safeedit" in said:
        problems.append(f"a known id did not get its bump: rc={rc} {said[:120]!r}")
    text = "an agent's hook read the tree from $PWD; `x`"
    rc, said = headron("a_draft_probe_shape", "--draft", text)
    line = next((ln for ln in said.splitlines() if ln.startswith("python ")), "")
    try:  # an unquoted line is the defect itself: report it, never crash on it
        argv = shlex.split(line) if line else []
    except ValueError as exc:
        return [*problems, f"a new id's entry line does not split: {exc}: {line[:160]!r}"]
    if (
        rc != 0
        or argv[:6]
        != ["python", "scripts/safeedit.py", "entry", "atlas.yaml", "agent_failure_modes", "a_draft_probe_shape"]
        or f"looks_like={text}" not in argv
    ):
        problems.append(f"a new id's entry line does not split back to its text: rc={rc} {line[:160]!r}")
    return problems


def draft_cases() -> None:
    """Recording a mistake is one command, so the ledger is fed mid-task rather than remembered (3.50.0)."""
    problems = _draft_problems()
    if problems:
        raise SystemExit("FAIL failures --draft:\n  " + "\n  ".join(problems))
    CASES.append(
        (
            "`failures <id> --draft` refuses a non-id, bumps a known one, and quotes a new entry exactly",
            "a ledger fed only when an agent hand-quotes YAML, so mistakes go unrecorded or break the parse",
        )
    )
    print("  ok    failures --draft refuses, bumps, and quotes a new entry that splits back exactly")
    for old, new_ in (
        ("if not _re.fullmatch(", "if False and not _re.fullmatch("),
        ("_shlex.quote(x) for x in", "x for x in"),
        ("command = None if known is not None else", "command = None if True else"),
    ):
        with mutated("scripts/knowledge.py", lambda s, o=old, n=new_: s.replace(o, n, 1)):
            if not _draft_problems():
                raise SystemExit(f"FAIL the draft guard missed a planted defect: {old!r} -> {new_!r}")
    print("  ok    3 planted draft defects each caught")


def _atlas_from(cwd: str | Path, *argv: str) -> tuple[int, str, str]:
    out = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "atlas.py"), *argv],
        cwd=cwd,
        capture_output=True,
        text=True,
        check=False,
        timeout=60,
    )
    return out.returncode, out.stdout, out.stderr


def _ledger_scope_problems() -> list[str]:
    """A bare file or error text gets the answer its flag gives; an unknown id is still refused."""
    problems = []
    for verb, asked, flag in (
        ("failures", "scripts/atlas.py", "--for"),
        ("failures", "ValueError: substring not found", "--match"),
        ("successes", "scripts/atlas.py", "--for"),
        ("successes", "commit message with backticks in a heredoc", "--for"),
    ):
        bare, flagged = _atlas_from(ROOT, verb, asked), _atlas_from(ROOT, verb, flag, asked)
        if bare[0] != 0 or not bare[1].strip() or bare != flagged:
            problems.append(f"{verb} {asked!r} is not {verb} {flag}: rc={bare[0]} {bare[1][:120]!r}")
    for verb in ("failures", "successes"):
        rc, said, _ = _atlas_from(ROOT, verb, "a_shape_nobody_recorded")
        if rc != 2 or "a_shape_nobody_recorded" not in said:
            problems.append(f"{verb} did not refuse an unknown id: rc={rc} {said[:120]!r}")
    rc, said, _ = _atlas_from(ROOT, "successes", "a_shape_nobody_recorded", "--for", "scripts/atlas.py")
    if rc != 2:
        problems.append(f"successes dropped an unknown id because --for came with it: rc={rc} {said[:120]!r}")
    return problems


def ledger_scope_cases() -> None:
    """The MCP instructions offer `failures` and `successes` a file or an error text; both were refused as unknown ids."""
    if problems := _ledger_scope_problems():
        raise SystemExit("FAIL ledger scope:\n  " + "\n  ".join(problems))
    CASES.append(
        (
            "`failures` and `successes` answer a bare file or error text, and refuse an unknown id",
            "an instruction naming an argument shape the command refuses, so an agent is told no lesson exists",
        )
    )
    for path, old, new_ in (
        ("scripts/knowledge.py", "if failure_ids(asked):", "if False:"),
        ("scripts/knowledge.py", 'return {"for_": asked}', 'return {"id": asked}'),
        ("scripts/knowledge.py", 'return {"id": asked} if asked else {}', 'return {"for_": asked} if asked else {}'),
        ("scripts/knowledgecli.py", '{"id": a.id} if a.for_ else', "{} if a.for_ else"),
    ):
        with mutated(path, lambda s, o=old, n=new_: s.replace(o, n, 1)):
            if not _ledger_scope_problems():
                raise SystemExit(f"FAIL the ledger scope case missed a planted defect: {old!r} -> {new_!r}")
    print("  ok    failures and successes take a file or an error text; 4 planted defects each caught")


def _refusal_problems() -> list[str]:
    """Outside a repository, or pointed at a directory outside it, `port` refuses in one line."""
    problems = []
    with tempfile.TemporaryDirectory() as bare:
        for cwd, target in ((bare, "foo.py"), (ROOT, bare)):
            rc, _, err = _atlas_from(cwd, "port", target)
            if rc != 2 or not err.startswith("REFUSED: ") or len(err.splitlines()) != 1:
                problems.append(f"port {target} from {cwd}: rc={rc} {err[-160:]!r}")
    return problems


def refusal_cases() -> None:
    """`headron port <file>` outside a git repository printed a traceback: the first command a new install runs."""
    if problems := _refusal_problems():
        raise SystemExit("FAIL refusals:\n  " + "\n  ".join(problems))
    CASES.append(
        (
            "a command run outside a repository, or on a directory outside it, refuses in one line and exits 2",
            "a refusal raised as an exception nobody catches, so a correct `no` reads as a crash",
        )
    )
    for rel, old, new_ in (
        ("scripts/atlas.py", 'if not str(refused).startswith("REFUSED: "):', "if True:"),
        ("scripts/port.py", "if (tree / rel).is_dir() and not", "if False and not"),
    ):
        with mutated(rel, lambda s, o=old, n=new_: s.replace(o, n, 1)):
            if not _refusal_problems():
                raise SystemExit(f"FAIL the refusal case missed a planted defect: {old!r} -> {new_!r}")
    print("  ok    port refuses outside a repository in one line; 2 planted defects each caught")
