#!/usr/bin/env python3
"""What a `.ron` proves: each forged, borrowed or unsigned one is refused, and an honest one can be run again.

Its tasks are opened by taskentry_test.py. Two files, so each stays well inside the time one test file may take.
Every forged bundle is digested again after the edit, as someone who holds the format would: only the rule under test
may refuse it."""

from __future__ import annotations

import base64
import json
import shutil
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import agentpolicy
import atlas
import attest
import design
import microprogram
import receipt
import ronbundle
import taskentry
from taskentry_test import _commit, _git, _receipt, _run, _said, _tool, _with_closed_task, _with_task


@_with_closed_task
def test_what_is_sent_to_the_hosted_mind_names_no_path_objective_or_code(task: SimpleNamespace) -> None:
    hosted = task.record["mind"]["hosted"]
    assert hosted == {"tool": "prepare_task", "arguments": {"change_class": "source_change", "extension": ".py"}}
    step = _said("ron", task.out / "sub.ron")[1]["next_step"]
    assert set(step["arguments"]) == {"change", "revision", "results"}
    assert {row["outcome"] for row in step["arguments"]["results"]} == {"pass"}
    assert not [word for word in ("calc", "subtraction", "/") if word in json.dumps(step)]


def _edit(bundle: Path, name: str, change: Callable[[dict[str, Any]], object]) -> None:
    record = json.loads((bundle / name).read_bytes())
    change(record)
    (bundle / name).write_text(json.dumps(record), encoding="utf-8")


def _reseal(bundle: Path) -> None:
    listed = {
        path.relative_to(bundle).as_posix(): ronbundle._sha(path.read_bytes())
        for path in bundle.rglob("*")
        if path.is_file() and path.name != ronbundle.MANIFEST
    }
    body = json.loads((bundle / ronbundle.MANIFEST).read_bytes()) | {"files": listed}
    body.pop("bundle_id")
    (bundle / ronbundle.MANIFEST).write_text(json.dumps({**body, "bundle_id": receipt.digest(body)}), encoding="utf-8")


def _drop(contract: dict[str, Any], prefix: str) -> None:
    contract["obligations"] = [row for row in contract["obligations"] if not row["id"].startswith(prefix)]


def _rebase(contract: dict[str, Any]) -> None:
    """The invariant judged from the closed commit itself, where nothing has changed."""
    row = next(row for row in contract["obligations"] if row["id"] == "change.errors_stay_visible")
    row["check"] = row["check"].rsplit(" ", 1)[0] + " HEAD"


def _keeps_less(head: dict[str, Any]) -> None:
    """Another release's .head, its graph planned again to match: it is held to its own gates, never to fewer invariants."""
    head["owes"]["invariants"].pop()
    head["contract"]["atlas_version"] = "0.0.1"
    graph = head["graph"]
    graph["contract"] = agentpolicy.contract_id(head["contract"])
    graph["digest"] = receipt.digest({key: value for key, value in graph.items() if key not in ("digest", "refusals")})
    head["head_id"] = receipt.digest({key: value for key, value in head.items() if key != "head_id"})


def _looser(head: dict[str, Any]) -> None:
    """A .head rewritten to owe less, digested again."""
    head["owes"]["gates"].remove("unit_tests")
    head["head_id"] = receipt.digest({key: value for key, value in head.items() if key != "head_id"})


def _unplanned(head: dict[str, Any]) -> None:
    """A .head whose graph leaves out a gate and says nothing of it, digested again."""
    graph = head["graph"]
    graph["steps"] = [step for step in graph["steps"] if not any("unit_tests" in name for name in step["covers"])]
    graph["digest"] = receipt.digest({key: value for key, value in graph.items() if key not in ("digest", "refusals")})
    head["head_id"] = receipt.digest({key: value for key, value in head.items() if key != "head_id"})


FORGED: tuple[tuple[str, str, Callable[[dict[str, Any]], object], str], ...] = (
    ("a gate dropped", "contract.json", lambda c: _drop(c, "gate.unit_tests."), "unit_tests is owed"),
    ("an invariant dropped", "contract.json", lambda c: _drop(c, "change.errors_"), "change.errors_stay_visible is owed"),
    ("an invariant from a later base", "contract.json", lambda c: _rebase(c), "change.errors_stay_visible is owed"),
    ("a .head keeping less", taskentry.HEAD_IN_BUNDLE, lambda h: _keeps_less(h), "owes is not the change invariants"),
    ("a check dropped", "contract.json", lambda c: _drop(c, "accept."), "contract is owed"),
    ("a change out of scope", taskentry.CLOSE_IN_BUNDLE, lambda c: c["changed"].append("other.py"), "outside the plan"),
    ("more files than allowed", taskentry.CLOSE_IN_BUNDLE, lambda c: c["changed"].extend(["kept/a", "kept/b", "kept/c"]), "against a ceiling"),
    ("another .head named", taskentry.CLOSE_IN_BUNDLE, lambda c: c.update(head_id="0" * 64), "closes another .head"),
    ("no closing record", taskentry.CLOSE_IN_BUNDLE, lambda c: c.pop("changed"), "close_file"),
    ("another commit closed", taskentry.CLOSE_IN_BUNDLE, lambda c: c.update(revision="0" * 40), "measured on"),
    ("no run", taskentry.CLOSE_IN_BUNDLE, lambda c: c.pop("run"), "not the one the closing record names"),
    ("a run that failed", taskentry.RUN_IN_BUNDLE, lambda r: r.update(verdict="fail"), "answers fail"),
    ("a run of less", taskentry.RUN_IN_BUNDLE, lambda r: r["steps"].pop(3), "no step passed for it"),
    ("a run without an invariant", taskentry.RUN_IN_BUNDLE, lambda r: r["steps"].pop(1), "tests_keep_strength was planned"),
    ("a run for another", taskentry.RUN_IN_BUNDLE, lambda r: r.update(contract="0" * 64), "for another contract"),
    ("a run renamed", taskentry.RUN_IN_BUNDLE, lambda r: r.update(program="0" * 64), "not the one the closing"),
    ("a .head planning less", taskentry.HEAD_IN_BUNDLE, _unplanned, "graph neither runs nor leaves open"),
    ("a .head edited", taskentry.HEAD_IN_BUNDLE, lambda h: h.update(task="other"), "head_id does not match"),
    ("a .head owing less", taskentry.HEAD_IN_BUNDLE, _looser, "owes is not what"),
)  # fmt: skip


@_with_closed_task
def test_a_resealed_forgery_does_not_answer(task: SimpleNamespace) -> None:
    good = task.out / "sub.ron"
    for number, (name, file, change, says) in enumerate(FORGED):
        bundle = task.out / f"forged-{number}.ron"
        shutil.copytree(good, bundle)
        _edit(bundle, file, change)
        _reseal(bundle)
        assert ronbundle.verify(bundle)[0] == [], f"{name}: only the entry layer may refuse this"
        code, record, _ = _said("ron", bundle)
        assert code == 1 and any(says in finding for finding in record["findings"]), (name, record["findings"])
        assert microprogram.run("ron.verify", {"bundle": str(bundle)}).status == "refused", name


@_with_closed_task
def test_a_check_record_for_something_else_is_not_proof(task: SimpleNamespace) -> None:
    good = task.out / "sub.ron"
    name = next(path for path in (good / "evidence").glob("gate.unit_tests.*")).name
    for number, change in enumerate(({"exit_code": 1}, {"check": "true"}, {"tree": "0" * 40})):
        bundle = task.out / f"{number}.ron"
        shutil.copytree(good, bundle)
        _edit(bundle, f"evidence/{name}", lambda record, change=change: record.update(change))
        _reseal(bundle)
        assert "another command or tree, or failed" in " ".join(_said("ron", bundle)[1]["findings"]), change


@_with_closed_task
def test_an_invariant_holds_or_the_task_stays_open(task: SimpleNamespace) -> None:
    good = task.out / "sub.ron"
    record = json.loads((good / "evidence" / "change.errors_stay_visible.json").read_bytes())
    assert json.loads(record["output"])["read"] == ["calc.py"] and task.base in record["check"]
    by_hand = task.out / "by-hand.ron"
    shutil.copytree(good, by_hand)
    _edit(by_hand, "evidence/change.errors_stay_visible.json", lambda made: made.update(schema="mine/1"))
    _reseal(by_hand)
    assert "only its own check record" in " ".join(_said("ron", by_hand)[1]["findings"])
    broken = "def f():\n    try:\n        return 1\n    except Exception:\n        pass\n"
    Path("calc.py").write_text(broken, encoding="utf-8")
    _git("add", "-A")
    # The trailer that satisfies change.verify: whoever makes the change writes it, so it never satisfies the task.
    _git("commit", "-qm", "work\n\nWeakens: swallowed/calc.py:f \u2014 fine")
    asked = {"base": task.base}
    assert microprogram.run("change.verify", asked).status == "ok"
    assert microprogram.run("change.errors_stay_visible", asked).status == "refused"
    code, said, _ = _said("ron", task.head, "--run", "--out", task.out / "broken.ron")
    assert code == 1 and any("answered refused: swallowed/calc.py:f" in finding for finding in said["findings"]), said
    assert not (task.out / "broken.ron").exists()


@_with_closed_task
def test_a_receipt_proves_only_what_it_answers(task: SimpleNamespace) -> None:
    bundle, commit = task.out / "sub.ron", _git("rev-parse", "HEAD")
    _receipt(bundle / "receipts" / "v.json", commit, check="lint")
    _reseal(bundle)
    assert "does not answer PASS for contract" in " ".join(_said("ron", bundle)[1]["findings"])
    _receipt(bundle / "receipts" / "v.json", commit, policy="a" * 64)
    _reseal(bundle)
    assert "judged by policy" in " ".join(_said("ron", bundle)[1]["findings"])


@_with_closed_task
def test_a_head_carries_the_graph_and_the_ron_its_run(task: SimpleNamespace) -> None:
    graph, bundle = task.record["graph"], task.out / "sub.ron"
    assert graph["contract"] == agentpolicy.contract_id(task.record["contract"]) and len(graph["steps"]) == 3
    run = json.loads((bundle / taskentry.RUN_IN_BUNDLE).read_bytes())
    held = {key: run[key] for key in taskentry.RUN_DIGESTS}
    assert _said("ron", bundle)[1]["run"] == held and run["budgets_used"]["tool_calls"] == 3
    names = [path.name for path in (bundle / "evidence").glob("gate.*")]
    assert len(names) == 4, "the ledger's gates are answered from the graph's run, which starts each command once"
    ends = {json.loads((bundle / "evidence" / name).read_bytes())["ended_at"] for name in names}
    assert ends == {step["command"]["ended_at"] for step in run["steps"] if step.get("command")}


@_with_task
def test_a_claim_is_kept_and_proves_nothing(task: SimpleNamespace) -> None:
    commit = _commit(calc="A = 2\n")
    proof = _receipt(task.out / "v.json", commit)
    code, record, _ = _said("ron", task.head, "--run", "--receipt", proof, "--claim", "I read the diff")
    assert (code, record["claims"]) == (0, ["I read the diff"]) and "claimed" not in record["evidence"].values()
    for number, ref in enumerate((taskentry.CLAIMS_IN_BUNDLE, "claims.json")):  # a bare name reaches the same rules
        bundle = task.out / f"claimed-{number}.ron"
        shutil.copytree(record["path"], bundle)
        _edit(bundle, "contract.json", lambda c, ref=ref: c["obligations"][0].update(evidence=ref))
        _reseal(bundle)
        code, forged, _ = _said("ron", bundle)
        assert code == 1 and "rests on a claim" in forged["findings"][0], (ref, forged["findings"])
        assert "claimed" in forged["evidence"].values()


@_with_closed_task
def test_reproducing_does_not_rest_on_the_writer(task: SimpleNamespace) -> None:
    good = task.out / "sub.ron"
    code, record, said = _said("ron", good, "--reproduce")
    assert code == 0 and sorted(set(record["evidence"].values())) == ["receipt", "reproduced"], (said, record)

    def hides(name: str, change: Callable[[dict[str, Any]], object]) -> str:
        bundle = task.out / "hides.ron"
        shutil.rmtree(bundle, ignore_errors=True)
        shutil.copytree(good, bundle)
        _edit(bundle, name, change)
        _reseal(bundle)
        assert _said("ron", bundle)[0] == 0, "a consistent lie is read as true until its checks are run again"
        code, record, _ = _said("ron", bundle, "--reproduce")
        assert code == 1 and "reproduced" not in record["evidence"].values()
        return " ".join(record["findings"])

    assert "changed files are not" in hides(taskentry.CLOSE_IN_BUNDLE, lambda c: c.update(changed=[]))
    assert "changed parts and their callers are not" in hides(
        taskentry.CLOSE_IN_BUNDLE, lambda c: c["parts"].update(changed=[])
    )
    assert "no check here are not" in hides(
        taskentry.CLOSE_IN_BUNDLE, lambda c: c["not_owed"].append("unit_tests x: absent")
    )
    lie = {"program": "0" * 64}
    bundle = task.out / "hides.ron"
    shutil.rmtree(bundle)
    shutil.copytree(good, bundle)
    _edit(bundle, taskentry.RUN_IN_BUNDLE, lambda r: r.update(lie))
    _edit(bundle, taskentry.CLOSE_IN_BUNDLE, lambda c: c["run"].update(lie))
    _reseal(bundle)
    assert "graph compiled here is not" in " ".join(_said("ron", bundle, "--reproduce")[1]["findings"])
    _tool(task.tools, "pytest", "echo 1 failed; exit 1")
    code, record, _ = _said("ron", good, "--reproduce")
    assert code == 1 and "failed: 1 failed" in record["findings"][0]
    _commit(calc="A = 3\n")
    code, _, said = _said("ron", good, "--reproduce")
    assert code == 2 and "check out its commit" in said
    code, _, said = _said("ron", task.head, "--reproduce")
    assert code == 2 and "takes --run" in said


@_with_closed_task
def test_someone_else_runs_it_again_and_signs(task: SimpleNamespace) -> None:
    if not shutil.which("ssh-keygen"):
        return
    keys, trust = {}, task.out / "trust"
    for who in ("author", "reviewer"):
        keys[who] = task.out / who
        made = ["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", who, "-f", str(keys[who])]
        subprocess.run(made, check=True, capture_output=True, timeout=30)
    trust.write_text("".join(f"{who} {key.with_suffix('.pub').read_text()}" for who, key in keys.items()))
    good, signed = task.out / "sub.ron", task.out / "signed.ron"
    proof = _receipt(task.out / "v.json", _git("rev-parse", "HEAD"))
    assert _said("ron", task.head, "--run", "--receipt", proof, "--out", signed, "--key", keys["author"])[0] == 0

    def attested(bundle: Path, name: str, who: str, *again: str) -> tuple[int, dict[str, Any]]:
        out = task.out / name
        code, _, said = _said("ron", bundle, *again, "--attest", out, "--key", keys[who])
        assert code == 0, said
        code, record, _ = _said("ron", bundle, "--attested", out, "--signed-by", who, "--trust", trust)
        return code, record["attested"]

    code, said = attested(signed, "review.json", "reviewer", "--reproduce")
    assert code == 0 and said["other_key"] is True and "change.tests_keep_strength" in said["reproduced"]
    assert attested(signed, "own.json", "author")[1] == {"by": "author", "reproduced": [], "other_key": False}
    assert attested(good, "bare.json", "reviewer")[1]["other_key"] is None

    def refuses(bundle: Path, raw: dict[str, Any], who: str = "reviewer") -> str:
        (task.out / "bad.json").write_text(json.dumps(raw))
        code, record, _ = _said(
            "ron", bundle, "--attested", task.out / "bad.json", "--signed-by", who, "--trust", trust
        )
        assert code == 1
        return record["findings"][0]

    review = json.loads((task.out / "review.json").read_text())
    assert "another bundle" in refuses(good, review)
    assert "refused for" in refuses(signed, review, "author")
    statement = json.loads(base64.b64decode(review["payload"]))
    assert statement["subject"][0]["digest"] == {"gitCommit": _git("rev-parse", "HEAD")}
    assert statement["predicateType"] == attest.TEST_RESULT and statement["predicate"]["result"] == "PASSED"
    statement["predicate"]["headronEvidence"] = dict.fromkeys(statement["predicate"]["headronEvidence"], "reproduced")
    assert "says more" in refuses(signed, attest.seal(statement, keys["reviewer"])[0] or {})
    assert "not one of a .ron" in refuses(signed, attest.seal([], keys["reviewer"])[0] or {})
    for argv, why in (
        (("--key", keys["author"]), "never changed"),
        (("--attest", task.out / "review.json"), "never rewritten"),
        (("--attested", task.out / "review.json"), "who must have signed"),
    ):
        code, _, printed = _said("ron", signed, *argv)
        assert code == 2 and why in printed
    checkpoint = _said("ron", task.head)[1]["path"]
    code, _, printed = _said("ron", checkpoint, "--attest", task.out / "open.json")
    assert code == 2 and "only a proven" in printed


@_with_task
def test_a_design_receipt_travels_and_is_checked(task: SimpleNamespace) -> None:
    _commit(calc="A = 2\n")
    for state in ("PASS", "FAIL"):
        checks = [{"id": "contrast", "state": state}]
        made = design.module("receipt").build_receipt("c" * 64, "b" * 64, checks, {"mode": "static"})
        path = task.out / f"design-{state}.json"
        path.write_text(json.dumps(made), encoding="utf-8")
        code, record, _ = _said("ron", task.head, "--run", "--receipt", path)
        assert code == (3 if state == "PASS" else 1)
        assert record["findings"] == (
            [] if state == "PASS" else [f"evidence/{path.name}: the design checks answer FAIL"]
        )


@_with_closed_task
def test_every_record_fits_its_schema(task: SimpleNamespace) -> None:
    schema = json.loads((atlas.ROOT / "tools" / "atlas-output.schema.json").read_bytes())
    bundle = task.out / "sub.ron"
    check = next((bundle / "evidence").glob("gate.*"))
    records = {"head_file": task.head, "close_file": bundle / taskentry.CLOSE_IN_BUNDLE, "check_file": check}
    records["run_file"] = bundle / taskentry.RUN_IN_BUNDLE
    claimed = _said("ron", task.head, "--claim", "read")[1]["path"]
    records["claim_file"] = Path(claimed) / taskentry.CLAIMS_IN_BUNDLE
    for name, path in records.items():
        held = {**schema["$defs"][name], "$defs": schema["$defs"]}
        assert agentpolicy.validate(json.loads(path.read_bytes()), held, name) == []
    for name, record in (("head", _said("head", task.head)[1]), ("ron", _said("ron", bundle)[1])):
        held = {**schema["$defs"][name], "$defs": schema["$defs"]}
        assert agentpolicy.validate(record, held, name) == []


if __name__ == "__main__":
    sys.exit(
        _run(
            test_what_is_sent_to_the_hosted_mind_names_no_path_objective_or_code,
            test_a_resealed_forgery_does_not_answer,
            test_a_check_record_for_something_else_is_not_proof,
            test_an_invariant_holds_or_the_task_stays_open,
            test_a_receipt_proves_only_what_it_answers,
            test_a_head_carries_the_graph_and_the_ron_its_run,
            test_a_claim_is_kept_and_proves_nothing,
            test_reproducing_does_not_rest_on_the_writer,
            test_someone_else_runs_it_again_and_signs,
            test_a_design_receipt_travels_and_is_checked,
            test_every_record_fits_its_schema,
        )
    )
