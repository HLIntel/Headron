"""A landing merges only after the commit's own runs pass, where the base requires no checks."""

import ast
import json
import subprocess
from collections.abc import Callable
from pathlib import Path
from typing import Any

import atlasparse
import mergehold

HEAD = "a" * 40
FAST = ".github/workflows/fast.yml"
LATE = ".github/workflows/late.yaml"
PR = "on: pull_request"


def run(status: str = "completed", conclusion: str | None = "success") -> dict[str, Any]:
    return {
        "id": 7,
        "name": "Product verification",
        "status": status,
        "conclusion": conclusion,
        "html_url": "https://x/1",
        "path": FAST,
        "event": "pull_request",
    }


def job(conclusion: str | None = "failure", runner: int | None = 0, steps: int = 0) -> dict[str, Any]:
    return {"conclusion": conclusion, "runner_id": runner, "steps": [{}] * steps}


def ask(
    answers: list[list[dict[str, Any]]],
    classic: str = "0",
    rules: str = "",
    declared: dict[str, str] | None = None,
    code: int = 0,
    tip: str = "same",
    jobs: list[dict[str, Any]] | None = None,
    here: tuple[str, ...] = (),
    unlisted: int = 0,
) -> tuple[str, float]:
    """refusal() against planted run lists, one per ask, on a clock that only sleeping moves.

    `jobs` is what the forge lists for a run, `unlisted` how many more it counts, `here` the workflows passed locally.
    """
    started = [job(runner=5, steps=3)]
    clock, asks = [0.0], iter(answers)
    files = {FAST: PR} if declared is None else declared
    last: list[list[dict[str, Any]]] = [[]]

    def gh(*args: str) -> subprocess.CompletedProcess[str]:
        if "/rules/" in args[1]:
            return subprocess.CompletedProcess(args, code, rules, "")
        if "/branches/" in args[1]:
            return subprocess.CompletedProcess(args, code, classic, "")
        if "/jobs?" in args[1]:
            assert "/runs/7/" in args[1] and "filter=all" in args[1], "an earlier attempt would be hidden"
            listed = started if jobs is None else jobs
            return subprocess.CompletedProcess(
                args, 0, json.dumps({"jobs": listed, "total_count": len(listed) + unlisted}), ""
            )
        assert HEAD in args[1], "the runs asked for are not this commit's"
        last[0] = next(asks, last[0])
        return subprocess.CompletedProcess(args, 0, json.dumps({"workflow_runs": last[0]}), "")

    def sleep(seconds: float) -> None:
        clock[0] += seconds

    def git(verb: str, *args: str) -> str:
        if verb == "ls-tree":
            assert HEAD in args and ".github/workflows/" in args
            return "\0".join(files)
        if verb == "show":
            assert args[0].startswith(HEAD + ":")
            return files[args[0].split(":", 1)[1]]
        return {"merge-base": "same", "rev-parse": tip}.get(verb, "")

    return mergehold.refusal("main", HEAD, gh, git, here.__contains__, sleep, lambda: clock[0]), clock[0]


def test_waits_for_every_run():
    going = [run(), run("in_progress", None)]
    assert ask([[], going, going, [run(), run()]]) == ("", 3 * mergehold.RUN_POLL)


def test_red_run_refuses_without_waiting_for_the_rest():
    why, waited = ask([[run("in_progress", None), run(conclusion="failure")]])
    assert "Product verification answered failure" in why and waited == 0
    assert "cancelled" in ask([[run(conclusion="cancelled")]])[0]


def test_no_run_is_not_a_pass():
    assert "no workflow ran" in ask([[]])[0]
    assert ask([[]], declared={})[0] == ""


def test_a_job_that_never_started_is_settled_only_by_a_local_pass():
    red, blocked = [[run(conclusion="failure")]], [job(), job("skipped", None)]
    assert ask(red, jobs=blocked, here=(FAST,)) == ("", 0)
    assert ask(red, jobs=[*blocked, job("success", 5, 3)], here=(FAST,)) == ("", 0)
    for here in ((), (LATE,)):
        assert mergehold.UNSTARTED in ask(red, jobs=blocked, here=here)[0], here
    assert ask(red, jobs=blocked, here=(FAST,), tip="moved")[0] == mergehold.MOVED


def test_a_job_that_started_and_failed_refuses_over_a_local_pass():
    red = [[run(conclusion="failure")]]
    ran = job(runner=5, steps=3)
    for jobs in ([ran], [job(), ran], [job(runner=5)], [job(steps=1)], [job("skipped", None)], []):
        why = ask(red, jobs=jobs, here=(FAST,))[0]
        assert "answered failure" in why and mergehold.UNSTARTED not in why, jobs
    assert "answered failure" in ask(red, jobs=[job()], here=(FAST,), unlisted=1)[0], "a partial list was believed"
    pushed = [[dict(run(conclusion="failure"), event="push")]]
    assert "answered failure" in ask(pushed, jobs=[job()], here=(FAST,))[0]


def test_a_local_pass_answers_for_a_run_the_forge_never_gave():
    assert ask([[]], here=(FAST,))[0] == ""
    filtered = {FAST: PR, LATE: "on:\n  pull_request:\n    types: [opened]"}
    assert ask([[]], declared=filtered, here=(FAST,))[0] == ""
    assert ask([[]], declared={FAST: PR, LATE: PR}, here=(FAST,))[0] == mergehold.NO_RUN
    waiting = [[run("queued", None)]]
    why, waited = ask(waiting, jobs=[job(None)], here=(FAST,))
    assert why == "" and waited >= mergehold.RUN_GRACE, "a queued run had no time to start"
    assert "did not finish" in ask(waiting, jobs=[job(None, 5, 1)], here=(FAST,))[0], "a running job was not waited for"


def test_late_run_passes():
    late = dict(run(), path=LATE + "@refs/heads/main", event="pull_request_target")
    files = {FAST: PR, LATE: "'on': [push, pull_request_target]"}
    assert ask([[run()], [run(), late]], declared=files) == ("", mergehold.RUN_POLL)


def test_late_run_fails():
    late = dict(run(conclusion="failure"), path=LATE)
    why, waited = ask([[run()], [run(), late]], declared={FAST: PR, LATE: PR})
    assert "answered failure" in why and waited == mergehold.RUN_POLL


def test_missing_run_outlasts_grace():
    runs = [run(), dict(run(), path=LATE, event="push")]
    why, waited = ask([runs], declared={FAST: PR, LATE: "on: {pull_request: null}"})
    assert LATE in why and waited == mergehold.RUN_WAIT


def test_filtered_run_gets_grace():
    for key in ("paths", "paths-ignore", "branches", "branches-ignore", "types"):
        files = {FAST: PR, LATE: f"on:\n  pull_request:\n    {key}: [docs]"}
        why, waited = ask([[run()]], declared=files)
        assert not why and mergehold.RUN_GRACE <= waited < mergehold.RUN_GRACE + mergehold.RUN_POLL, key


def test_expression_is_no_trigger():
    files = {FAST: "on: push\njobs:\n  build:\n    if: github.event_name == 'pull_request'"}
    assert ask([[]], declared=files)[0] == ""


def test_unparseable_workflow_refuses():
    why, waited = ask([[run()]], declared={FAST: PR, LATE: "on: ["})
    assert LATE in why and "parse" in why and waited == 0


def test_endless_run_and_silent_forge_refuse():
    assert "did not finish" in ask([[run("queued", None)]])[0]
    assert "did not say" in ask([[run()]], code=1)[0]


def test_an_unreadable_answer_is_no_answer():
    for code, body in ((0, ""), (0, "<html>"), (0, "{}"), (0, "[]"), (1, '{"workflow_runs": []}')):
        assert mergehold.run_list(subprocess.CompletedProcess([], code, body, "")) is None, (code, body)
    assert mergehold.run_list(subprocess.CompletedProcess([], 0, '{"workflow_runs": []}', "")) == []


def test_forge_that_holds_the_merge_is_left_to_it():
    assert ask([[run(conclusion="failure")]], classic="2") == ("", 0)
    assert ask([[run(conclusion="failure")]], rules="deletion\nrequired_status_checks\n") == ("", 0)
    assert ask([[run(conclusion="failure")]], rules="deletion\n")[0] != ""


def test_a_base_that_moved_during_the_wait_refuses():
    assert ask([[run()]], tip="newer")[0] == mergehold.MOVED


def test_a_sweep_arms_nothing_where_arming_would_merge_at_once():
    def forge(classic: str, code: int = 0) -> Callable[..., subprocess.CompletedProcess[str]]:
        return lambda *args: subprocess.CompletedProcess(args, code, "" if "/rules/" in args[1] else classic, "")

    prs = [{"number": 66}]
    assert mergehold.armable(prs, "main", forge("0")) == []
    assert mergehold.armable(prs, "main", forge("0", code=1)) == [], "a silent forge was read as holding"
    assert mergehold.armable(prs, "main", forge("3")) == prs


def unheld_fakes(source: str) -> list[int]:
    """The line of each stand-in for a landing that leaves the real wait, up to RUN_WAIT, in place."""
    keyed = [
        (node.lineno, {key.value for key in node.keys if isinstance(key, ast.Constant)})
        for node in atlasparse.walked(ast.parse(source))
        if isinstance(node, ast.Dict)
    ]
    return [line for line, keys in keyed if "_pull_request" in keys and "mergehold" not in keys]


def test_no_planted_landing_can_really_wait():
    """MEASURED at 3.71.0: two of five fakes left the wait in, and a release shard ran into its 840 s limit."""
    assert unheld_fakes('f = {"_pull_request": 1}') == [1], "the guard does not see a fake without the stub"
    assert unheld_fakes('f = {"_pull_request": 1, "mergehold": 2}') == []
    sources = {path.name: path.read_text(encoding="utf-8") for path in Path(__file__).parent.glob("*_test.py")}
    assert sum(text.count('"_pull_request": ') for text in sources.values()) >= 5, "no landing fake was found to judge"
    assert {name: lines for name, text in sources.items() if (lines := unheld_fakes(text))} == {}


if __name__ == "__main__":
    test_waits_for_every_run()
    test_red_run_refuses_without_waiting_for_the_rest()
    test_no_run_is_not_a_pass()
    test_a_job_that_never_started_is_settled_only_by_a_local_pass()
    test_a_job_that_started_and_failed_refuses_over_a_local_pass()
    test_a_local_pass_answers_for_a_run_the_forge_never_gave()
    test_late_run_passes()
    test_late_run_fails()
    test_missing_run_outlasts_grace()
    test_filtered_run_gets_grace()
    test_expression_is_no_trigger()
    test_unparseable_workflow_refuses()
    test_endless_run_and_silent_forge_refuse()
    test_an_unreadable_answer_is_no_answer()
    test_forge_that_holds_the_merge_is_left_to_it()
    test_a_base_that_moved_during_the_wait_refuses()
    test_a_sweep_arms_nothing_where_arming_would_merge_at_once()
    test_no_planted_landing_can_really_wait()
    print("mergehold_test: PASS")
