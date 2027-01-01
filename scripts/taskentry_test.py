#!/usr/bin/env python3
"""`headron head` and `headron ron`: a task opened, worked, closed and verified, and each way it stays open.

The gates are stand-ins on PATH, so what is tested is the entry layer and not a tool. taskproof_test.py tests what
the closed task proves."""

from __future__ import annotations

import atexit
import contextlib
import functools
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Callable, Iterator
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest import mock

import agentpolicy
import atlas
import atlascore
import extension
import headronlang
import microprogram
import obligations
import receipt
import ronbundle
import taskentry
import verify
from taskproof import file_digest  # noqa: E402

PROGRAM = """task add-sub {
  objective "Add subtraction."
  target calc.py
  route python
  profile default
  change source_change
  status planned
  scope {
    allow calc.py
    allow kept
    forbid kept/fixed.py
  }
  commands {
    allow python3
    allow pytest
    allow ruff
  }
  effects {
    network denied
    side_effects none
    execute
  }
  budget {
    files_changed 3
  }
  prove {
    change.tests_keep_strength
    change.errors_stay_visible
    formatter
    compiler_or_typechecker
    unit_tests
    focused_tests
    diff_review
  }
  accept {
    contract
  }
}
"""


def _git(*args: str) -> str:
    done = subprocess.run(["git", *args], check=True, capture_output=True, text=True, timeout=60)
    return done.stdout.strip()


def _commit(**files: str) -> str:
    for name, text in files.items():
        path = Path(name.replace("__", "/") + ".py")
        path.parent.mkdir(exist_ok=True)
        path.write_text(text, encoding="utf-8")
    _git("add", "-A")
    _git("commit", "-qm", "work")
    return _git("rev-parse", "HEAD")


def _said(*argv: str | Path) -> tuple[int, dict[str, Any], str]:
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = atlas.main([*map(str, argv), "--json"])
    return code, json.loads(out.getvalue() or "{}"), err.getvalue()


def _tool(folder: Path, name: str, body: str = "exit 0") -> None:
    (folder / name).write_text(f"#!/bin/sh\n{body}\n", encoding="utf-8")
    (folder / name).chmod(0o755)


def _receipt(path: Path, commit: str, state: str = "PASS", check: str = "policy_pinned", policy: str = "") -> Path:
    """A verify receipt for the open task: under its policy, by verify's own rule, unless another is named."""
    policy = policy or verify.consumer_pin(Path.cwd(), ["--base", "HEAD", "--change", "source_change"])["digest"]
    rows = [{"id": check, "verdict": state, "why": ""}]
    made = receipt.build(rows, base_commit=commit, policy_digest=policy, input_digest="b" * 64, head_commit=commit)
    path.write_text(json.dumps(made), encoding="utf-8")
    return path


@functools.cache
def _top() -> Path:
    """One place for every repository here: a saved one is put back where it was made, so no path in it moves."""
    scratch = tempfile.TemporaryDirectory()
    atexit.register(scratch.cleanup)
    return Path(scratch.name).resolve()


@contextlib.contextmanager
def _inside(top: Path) -> Iterator[None]:
    before = Path.cwd()
    moved = {"HEADRON_HOME": str(top / "home"), "PATH": f"{top / 'tools'}{os.pathsep}{os.environ['PATH']}"}
    with mock.patch.dict(os.environ, moved):
        os.chdir(top / "repo")
        try:
            yield
        finally:
            os.chdir(before)


def _named(top: Path) -> SimpleNamespace:
    """The parts of an opened task; `out` holds what must stay outside the tree."""
    head = top / "out" / "sub.head"
    record = json.loads(head.read_bytes())
    return SimpleNamespace(
        out=top / "out", tools=top / "tools", base=record["contract"]["base_commit"], head=head, record=record
    )


def _open(top: Path) -> None:
    """A repository with a task opened on its first commit."""
    for name in ("repo", "out", "tools"):
        (top / name).mkdir(parents=True)
    for name in ("ruff", "pytest"):
        _tool(top / "tools", name)
    with _inside(top):
        _git("init", "-q", "-b", "main")
        _git("config", "user.email", "t@example.invalid")
        _git("config", "user.name", "t")
        Path("ruff.toml").touch()
        base = _commit(calc="A = 1\n", kept__fixed="B = 1\n")
        out = top / "out"
        (out / "sub.headron").write_text(PROGRAM, encoding="utf-8")
        code, record, said = _said("head", out / "sub.headron", "--out", out / "sub.head")
        assert (code, record.get("mode"), record["head"]["contract"]["base_commit"]) == (0, "open", base), said


def _close(top: Path) -> None:
    """The task done honestly: worked, committed, run and receipted."""
    _put_back(_open)
    with _inside(top):
        task = _named(top)
        proof = _receipt(task.out / "v.json", _commit(calc="A = 2\n"))
        code, record, said = _said("ron", task.head, "--run", "--receipt", proof, "--out", task.out / "sub.ron")
        assert (code, record.get("standing"), record.get("findings")) == (0, "proven", []), (said, record)


@functools.cache
def _saved(make: Callable[[Path], None]) -> Path:
    """What `make` leaves, kept aside. Opening and closing a task is most of a case's time, and each is done once."""
    work, kept = _top() / "work", _top() / f"saved{make.__name__}"
    shutil.rmtree(work, ignore_errors=True)
    make(work)
    shutil.copytree(work, kept, symlinks=True)
    return kept


def _put_back(make: Callable[[Path], None]) -> Path:
    kept, work = _saved(make), _top() / "work"
    shutil.rmtree(work, ignore_errors=True)
    return shutil.copytree(kept, work, symlinks=True)


def _with(make: Callable[[Path], None]) -> Callable[[Callable[[SimpleNamespace], None]], Callable[[], None]]:
    """A case on its own copy of a saved task, so nothing one case does reaches the next."""

    def wrap(case: Callable[[SimpleNamespace], None]) -> Callable[[], None]:
        def opened() -> None:
            top = _put_back(make)
            with _inside(top):
                case(_named(top))

        opened.__name__, opened.__doc__ = case.__name__, case.__doc__
        return opened

    return wrap


_with_task, _with_closed_task = _with(_open), _with(_close)


@_with_task
def test_a_task_is_opened_on_what_it_will_read(task: SimpleNamespace) -> None:
    head = task.record
    assert head["contract"]["base_commit"] == task.base
    assert head["owes"]["checks"] == ["contract"] and "unit_tests" in head["owes"]["gates"]
    assert headronlang.load_contract(task.head) == head["contract"], "a .head is a contract wherever one is read"
    reads = head["reads"]["parts"]
    assert head["reads"]["files_selected"] == len({part["path"] for part in reads})
    assert head["reads"]["map_bytes"] > 0 and head["reads"]["map_tokens_estimated"] > 0
    assert [(p["role"], p["path"], p["sha256"]) for p in reads if p["role"] == "here"] == [
        ("here", "calc.py", file_digest(Path("calc.py")))
    ], "the parts to read are the target's own, by digest"
    assert "A = 1" not in task.head.read_text(encoding="utf-8"), "a .head carries line ranges and never code"


@_with_closed_task
def test_a_closed_task_is_verified(task: SimpleNamespace) -> None:
    head, bundle = task.record, task.out / "sub.ron"
    code, record, _ = _said("ron", bundle, "--tree")
    assert code == 0 and record["head_id"] == head["head_id"]
    assert [(part["how"], part["path"]) for part in record["parts"]["changed"]] == [("changed", "calc.py")]
    assert set(record["evidence"].values()) == {"ran", "receipt"} and record["claims"] == [], record["evidence"]
    assert record["proof"]["receipt"] == 1 and record["proof"]["ran"] == record["total"] - 1
    assert any(line.startswith("diff_review ") for line in record["not_owed"]), "a gate with no tool is still named"
    assert ronbundle.main(["verify", str(bundle)]) == 0, "the bundle format did not move"
    asked = microprogram.run("ron.verify", {"bundle": str(bundle)})
    assert (asked.status, asked.output["contract_id"]) == ("ok", agentpolicy.contract_id(head["contract"]))
    _commit(calc="A = 3\n")
    assert _said("ron", bundle, "--tree")[0] == 3, "evidence for another tree is not evidence for this one"


@_with_task
def test_closing_without_running_leaves_the_gates_open(task: SimpleNamespace) -> None:
    _commit(calc="A = 2\n")
    code, record, _ = _said("ron", task.head)
    assert (code, record["standing"], record["proven"]) == (3, "open", 0)
    assert _said("ron", task.head)[1]["path"] != record["path"], "a second close never rewrites the first"


@_with_task
def test_a_receipt_that_closes_nothing_says_why(task: SimpleNamespace) -> None:
    proof = _receipt(task.out / "v.json", _commit(calc="A = 2\n"), state="NOT RUN", check="formatter:calc.py")
    code, record, _ = _said("ron", task.head, "--run", "--receipt", proof)
    assert (code, record["standing"], record["open"]["check"]) == (3, "open", "contract")
    assert [line.partition(":")[0] for line in record["unanswered"]] == ["formatter"], record["unanswered"]
    assert "  receipt formatter:calc.py NOT RUN" in taskentry._ron_text(record)
    assert "unanswered" not in _said("ron", record["path"])[1], "a bundle read later names only what it holds"


@_with_task
def test_a_close_that_misses_packs_nothing(task: SimpleNamespace) -> None:
    def refused(*argv: str | Path) -> str:
        code, record, said = _said("ron", task.head, "--out", task.out / "no.ron", *argv)
        assert code in (1, 2) and not (task.out / "no.ron").exists()
        return " ".join(record.get("findings", [])) + said

    Path("calc.py").write_text("A = 2\n", encoding="utf-8")
    assert "uncommitted" in refused("--run")
    commit = _commit(calc="A = 2\n")
    assert "measured on" in refused("--receipt", _receipt(task.out / "old.json", task.base))
    (task.out / "bad.json").write_text(
        (task.out / "old.json").read_text().replace(task.base, "0" * 40), encoding="utf-8"
    )
    assert "receipt_id does not match" in refused("--receipt", task.out / "bad.json")
    _tool(task.tools, "pytest", "echo 1 failed; exit 1")
    assert "failed: 1 failed" in refused("--run")
    _tool(task.tools, "pytest", "touch litter")
    assert "changed the tree" in refused("--run")
    Path("litter").unlink()
    assert commit == _git("rev-parse", "HEAD")
    assert "judged by policy" in refused("--receipt", _receipt(task.out / "loose.json", commit, policy="a" * 64))
    _commit(other="C = 1\n")
    assert "outside the plan: other.py" in refused("--run")


@_with_task
def test_a_file_moved_out_of_a_forbidden_path_is_a_change_there(task: SimpleNamespace) -> None:
    _git("mv", "kept/fixed.py", "kept/free.py")
    _commit()
    code, record, _ = _said("ron", task.head)
    assert code == 1 and "kept/fixed.py" in record["findings"][0]


@_with_task
def test_a_head_is_never_rewritten_and_an_open_ron_is_its_checkpoint(task: SimpleNamespace) -> None:
    before = task.head.read_bytes()
    code, _, said = _said("head", task.out / "sub.headron", "--out", task.head)
    assert code == 2 and "never rewritten" in said and task.head.read_bytes() == before
    commit = _commit(calc="A = 2\n")
    checkpoint = _said("ron", task.head)[1]
    assert checkpoint["standing"] == "open" and set(checkpoint["evidence"].values()) == {"unresolved"}
    with mock.patch.dict(os.environ, {"HEADRON_HOME": str(task.out / "another machine")}):
        receipt_file = _receipt(task.out / "v.json", commit)
        carried = Path(checkpoint["path"]) / taskentry.HEAD_IN_BUNDLE
        code, record, said = _said("ron", carried, "--run", "--receipt", receipt_file)
    assert (code, record["standing"], record["head_id"]) == (0, "proven", task.record["head_id"]), said


@_with_task
def test_a_policy_that_moved_reopens_the_task(task: SimpleNamespace) -> None:
    assert task.record["policy"] and _said("head", task.head)[1]["moved"] == []
    Path(".atlas.yaml").write_text("{}\n", encoding="utf-8")
    _commit(calc="A = 2\n")
    code, record, _ = _said("head", task.head)
    assert (code, record["moved"]) == (1, ["policy"])
    code, _, said = _said("ron", task.head, "--run")
    assert code == 2 and "the policy moved" in said


@_with_closed_task
def test_a_task_and_its_contract_stay_linked(task: SimpleNamespace) -> None:
    program, asked = task.out / "sub.headron", agentpolicy.contract_id(task.record["contract"])
    assert agentpolicy.contract_id(headronlang.load_contract(program)) == asked, "opening a program keeps its id"
    assert _said("ron", task.out / "sub.ron")[1]["contract_id"] == asked
    program.write_text(PROGRAM.replace("Add subtraction", "Add division"), encoding="utf-8")
    assert _said("head", task.head)[1]["moved"] == ["program"]
    code, _, said = _said("ron", task.head, "--run")
    assert code == 2 and "sub.headron changed" in said
    program.write_text("not a program", encoding="utf-8")
    assert _said("ron", task.head)[0] == 2, "a program that no longer compiles is not the one that was opened"
    program.unlink()
    assert _said("ron", task.head)[0] == 3, "the .head holds the whole contract without its program"
    loose = task.out / "loose.ron"
    tree = _git("rev-parse", "HEAD^{tree}")
    obligations.add("loose", "accept.x", "x holds", "true")
    obligations.close("loose", "accept.x", "v.json", at=tree)
    assert ronbundle.pack("loose", loose, [task.out / "v.json"], at=tree) == []
    code, record, _ = _said("ron", loose)
    assert (code, record["standing"], record.get("contract_id")) == (3, "proven", None), "proven, of no stated task"


def _opened(task: SimpleNamespace, name: str, **changes: object) -> tuple[int, dict[str, Any], str]:
    """The open task's contract with some fields changed, opened as `name`.head."""
    asked = {**task.record["contract"], **changes}
    (task.out / f"{name}.json").write_text(json.dumps(asked), encoding="utf-8")
    return _said("head", task.out / f"{name}.json", "--out", task.out / f"{name}.head")


@_with_task
def test_a_condition_is_measured_before_a_task_closes(task: SimpleNamespace) -> None:
    Path(".git/info/exclude").write_text("bench.json\n", encoding="utf-8")
    line = "bench.json:p95 <= 250"
    typed = extension.load("domains") is not None  # a tree without typed domains binds none
    asked = {**task.record["contract"], "ensure": [line], **({"domains": ["architecture"]} if typed else {})}
    asked["required_gates"] = agentpolicy.required_gates(asked)
    code, record, said = _opened(task, "fast", **asked)
    bound = [row["id"] for row in record["head"]["graph"]["domains"]]
    assert code == 0 and bound[-1:] == (["architecture"] if typed else []), said
    proof = _receipt(task.out / "v.json", _commit(calc="A = 2\n"))
    for wrote, answer in (("", "no file bench.json"), ("300", f"{line}: 300 <= 250 does not hold"), ("240", "")):
        _tool(task.tools, "pytest", f"echo '{{\"p95\": {wrote}}}' > bench.json" if wrote else "exit 0")
        code, record, said = _said("ron", task.out / "fast.head", "--run", "--receipt", proof)
        assert (code == 0) == (not answer) and answer in " ".join(record["findings"]), (said, record)
    assert _said("ron", record["path"])[0] == 0
    run = json.loads((Path(record["path"]) / taskentry.RUN_IN_BUNDLE).read_bytes())
    head, named = taskentry.read_head(task.out / "fast.head"), {key: run[key] for key in taskentry.RUN_DIGESTS}
    assert not taskentry.run_problems(head, run, named)
    kept = [step for step in run["steps"] if line not in step["covers"]]
    for steps in (kept, [{**step, "holds": step["covers"] != [line]} for step in run["steps"]]):
        assert line in " ".join(taskentry.run_problems(head, {**run, "steps": steps}, named)), "a forged pass"
    assert _opened(task, "gone", **{**asked, "task_id": "gone"})[0] == 0
    _git("rm", "-q", "calc.py")
    proof = _receipt(task.out / "w.json", _commit(kept__other="M = 1\n"))
    code, record, _ = _said("ron", task.out / "gone.head", "--run", "--receipt", proof)
    assert code == 1 and "conditions are measured" in " ".join(record["findings"]), record


@_with_task
def test_a_task_that_could_never_close_is_not_opened(task: SimpleNamespace) -> None:
    budgets = {**task.record["contract"]["budgets"], "tool_calls": 1}
    for name, change in (("few", {"budgets": budgets}), ("denied", {"allowed_commands": ["python3", "ruff"]})):
        code, _, said = _opened(task, name, **change)
        assert code == 2 and "could never close" in said and not (task.out / f"{name}.head").exists(), said
    budgets["tool_calls"] = 3  # enough for the target alone: one more changed file has nothing left to run on
    assert _opened(task, "tight", budgets=budgets)[0] == 0
    _commit(calc="A = 2\n", kept__more="C = 1\n")
    code, record, _ = _said("ron", task.out / "tight.head", "--run")
    assert code == 1 and any("tool_calls" in finding for finding in record["findings"]), record["findings"]


def test_every_shipped_program_can_be_opened() -> None:
    """A tracked example that `headron head` refuses teaches a reader a task that cannot be started."""
    programs = [name for name in atlascore.tracked() if name.suffix == ".headron"]
    assert programs, "no program is tracked, so nothing was checked"
    for program in programs:
        with contextlib.chdir(atlas.ROOT):
            head = taskentry.open_head(program, atlas.ROOT)
        assert head["owes"]["gates"], program


@_with_task
def test_a_graph_follows_a_file_that_is_made_or_deleted(task: SimpleNamespace) -> None:
    code, record, said = _opened(task, "made", target="kept/new.py")
    assert code == 0 and record["head"]["graph"]["digest"] is None, said
    commit = _commit(kept__new="N = 1\n")
    proof = _receipt(task.out / "v.json", commit)
    code, record, _ = _said("ron", task.out / "made.head", "--run", "--receipt", proof)
    assert code == 0 and record["run"]["program"], "a file that now exists is planned for at the close"
    _git("rm", "-q", "calc.py")
    proof = _receipt(task.out / "w.json", _commit(kept__other="M = 1\n"))
    code, record, said = _said("ron", task.head, "--run", "--receipt", proof)
    assert code == 0 and "run" not in record and "graph calc.py: the file it was for is gone" in record["not_owed"], (
        said
    )
    assert _said("ron", record["path"], "--reproduce")[0] == 0


@_with_task
def test_the_mind_reads_a_head_before_work_starts(task: SimpleNamespace) -> None:
    def ask(path: Path | str) -> microprogram.MicroResult:
        return microprogram.run("head.verify", {"head": str(path)})

    assert ask(task.head).status == "ok" and ask(task.head).output["owes"] == task.record["owes"]
    assert ask("").status == ask(task.out / "none.head").status == "refused"
    edited = task.out / "edited.head"
    edited.write_text(task.head.read_text(encoding="utf-8").replace("subtraction", "division"), encoding="utf-8")
    assert ask(edited).status == "refused"
    assert _said("head", edited)[0] == 2
    renamed = Path(shutil.copy(edited, task.out / "edited.json"))  # what a browser or a mail client makes of the name
    for altered in (edited, renamed):
        try:
            loaded = headronlang.load_contract(altered)  # where the runner, the sandbox and the ledger read a contract
        except headronlang.HeadronSyntaxError as error:
            loaded = str(error)
        assert "head_id does not match" in loaded, altered.name
    kept = Path(shutil.copy(task.head, task.out / "kept.json"))
    assert headronlang.load_contract(kept) == headronlang.load_contract(task.head)
    stale = json.loads(task.head.read_bytes())
    next(row for row in stale["context"] if row["role"] == "guide")["sha256"] = "0" * 64
    stale["head_id"] = receipt.digest({key: value for key, value in stale.items() if key != "head_id"})
    edited.write_text(json.dumps(stale), encoding="utf-8")
    assert ask(edited).status == "unknown" and _said("head", edited)[0] == 1


@_with_task
def test_what_the_host_spent_is_held_to_the_budget(task: SimpleNamespace) -> None:
    budgets = {**task.record["contract"]["budgets"], "output_tokens": 500, "cost_microusd": 4000}
    assert _opened(task, "paid", budgets=budgets)[0] == 0
    proof = _receipt(task.out / "v.json", _commit(calc="A = 2\n"))
    spent = task.out / "spent.json"
    for report, refusal in (("[]", "it named none"), ('{"tool_calls": 1}', "it named ['tool_calls']")):
        spent.write_text(report, encoding="utf-8")
        code, _, said = _said("ron", task.out / "paid.head", "--run", "--receipt", proof, "--usage", spent)
        assert code == 2 and refusal in said, said
    spent.write_text('{"output_tokens": 400, "cost_microusd": 4001}', encoding="utf-8")
    code, record, _ = _said("ron", task.out / "paid.head", "--run", "--receipt", proof, "--usage", spent)
    assert code == 1 and "cost_microusd would reach 4001" in " ".join(record["findings"]), record
    spent.write_text('{"output_tokens": 400}', encoding="utf-8")
    code, record, said = _said("ron", task.out / "paid.head", "--run", "--receipt", proof, "--usage", spent)
    assert (code, record.get("unreported")) == (0, ["cost_microusd"]), (said, record)
    assert "unreported" in _said("ron", Path(record["path"]))[1], "reading it again still says so"
    spent.write_text('{"output_tokens": 400, "cost_microusd": 3999}', encoding="utf-8")
    code, record, said = _said("ron", task.out / "paid.head", "--run", "--receipt", proof, "--usage", spent)
    assert (code, record.get("usage")) == (0, {"output_tokens": 400, "cost_microusd": 3999}), (said, record)
    code, record, said = _said("ron", record["path"])
    assert code == 0 and record["usage"]["cost_microusd"] == 3999, said
    assert _said("ron", Path(record["path"]), "--usage", spent)[0] == 2, "a .ron is never changed"


def _run(*cases: Callable[[], None]) -> int:
    for case in cases:
        case()
        print(f"  ok    {case.__name__}")
    return 0


if __name__ == "__main__":
    sys.exit(
        _run(
            test_a_task_is_opened_on_what_it_will_read,
            test_a_closed_task_is_verified,
            test_closing_without_running_leaves_the_gates_open,
            test_a_receipt_that_closes_nothing_says_why,
            test_a_close_that_misses_packs_nothing,
            test_a_file_moved_out_of_a_forbidden_path_is_a_change_there,
            test_a_head_is_never_rewritten_and_an_open_ron_is_its_checkpoint,
            test_a_policy_that_moved_reopens_the_task,
            test_a_task_and_its_contract_stay_linked,
            test_a_condition_is_measured_before_a_task_closes,
            test_a_task_that_could_never_close_is_not_opened,
            test_every_shipped_program_can_be_opened,
            test_a_graph_follows_a_file_that_is_made_or_deleted,
            test_the_mind_reads_a_head_before_work_starts,
            test_what_the_host_spent_is_held_to_the_budget,
        )
    )
