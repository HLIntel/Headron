"""A contract's compiled graph, run once under the contract's one budget, with a record of every step.

headronir lowers the contract on the tree as it stands; chiplet orders the steps, runs each once and blocks what needs
one that failed; agentrun.Budget starts every command. Paths are read from the working directory, which is the
repository the contract is about. It writes nothing there: the caller keeps the record.

proves: `pass` means the change stayed in scope and every command in the graph exited 0 and every named change invariant holds, on the file contents the
  graph names, within one budget; a command that failed is `fail`; one that was refused, stopped, missing or blocked,
  or whose file changed under it, is `incomplete` and never a pass
does_not_prove: what `open` lists, which no command answers; that the tree outside the target stayed the same
closed_by: graphrun_test.py
"""

from __future__ import annotations

from dataclasses import asdict
from pathlib import Path
from typing import Any

import agentrun
import changerules
import chiplet
import gatesteps
import headronir
from taskproof import file_digest

SCHEMA = "headron.run/1"


def _moved(content: dict[str, str], root: Path) -> str:
    """The first file that no longer says what the graph was compiled from, or ""."""
    return next((name for name, held in content.items() if file_digest(root / name) != held), "")


def _gate(budget: agentrun.Budget, root: Path, ran: dict[tuple[str, ...], agentrun.Step]) -> chiplet.Unit:
    """`gate:run`: one command through the budget. Only a pass is an answer, so what needs a failed one is blocked."""

    def run(given: dict[str, Any], _seconds: float) -> chiplet.Answer:
        if name := _moved(given["content"], root):
            return chiplet.Answer(False, {}, f"{name} changed after the graph was compiled")
        step = budget.run(given["argv"], root / given["cwd"])
        ran[given["cwd"], *given["argv"]] = step
        if name := _moved(given["content"], root):
            return chiplet.Answer(False, {}, f"it changed {name}, the file it was checking")
        return chiplet.Answer(step.passed, {"passed": step.passed}, step.why or f"exit {step.exit_code}")

    return chiplet.Unit(
        {"argv": "list", "cwd": "text", "content": "record"},
        {"passed": "boolean"},
        run,
        effects=frozenset({"spawn"}),
        timeout_s=agentrun.STEP_SECONDS,
    )


def execute(contract: dict[str, Any], budget: agentrun.Budget | None = None) -> dict[str, Any]:
    """The run as one JSON record: the plan it carries out, the digests that name it, its verdict and every step.

    `program` names the graph with its file contents, and `evidence` the graph with every answer. Pass a budget to
    share it with other work for the same contract.
    """
    budget, root = budget or agentrun.Budget(contract), Path.cwd()
    record = headronir.lower(contract)
    said = {"schema": SCHEMA, "contract": record["contract"], "domains": record["domains"]}
    said["plan"] = headronir.plan(contract)["digest"]
    said |= {"program": None, "evidence": None, "verdict": "incomplete", "open": record["open"]}
    said |= {"refusals": record["refusals"], "steps": [], "budgets_used": budget.used}
    if record["graph"] is None:
        return said
    ran: dict[tuple[str, ...], agentrun.Step] = {}
    gate = _gate(budget, root, ran)
    table = gatesteps.first_of(
        headronir.units(contract, root), chiplet.checks, lambda ref: gate if ref == gatesteps.GATE else None
    )
    nodes = {node["id"]: node["in"] for node in record["graph"]["nodes"]}
    limits = chiplet.Budget(steps=len(nodes), wall_s=max(budget.left()[0], 0.0))
    done = chiplet.run_program(record["graph"], table, limits, frozenset({"spawn"}))
    failed = False
    for step in done.steps:
        row = {"id": step.node, "op": record["ops"][step.node], "state": step.state, "said": step.summary}
        if step.ref == gatesteps.GATE:
            key = (nodes[step.node]["cwd"], *nodes[step.node]["argv"])
            command = None if step.state == "blocked" else ran.get(key)
            failed = failed or bool(command and command.ran and not command.passed and not command.stopped)
            row |= {"command": asdict(command) if command else None}
        elif step.ref.startswith(changerules.PREFIX):  # an invariant that is broken is an answer: the change fails
            failed = failed or (step.output or {}).get("status") == "refused"
        elif step.ref.startswith("check:"):  # a condition that was read and does not hold
            row |= {"holds": (step.output or {}).get("holds")}
            failed = failed or row["holds"] is False
        said["steps"].append(row | {"covers": record["covers"].get(step.node, [])})
    verdict = "fail" if failed else "pass" if done.value is True else "incomplete"
    return said | {"program": done.program_digest, "evidence": done.digest, "verdict": verdict}
