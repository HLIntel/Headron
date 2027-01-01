#!/usr/bin/env python3
"""Whether a `.ron` answers the `.head` it carries, read from the files alone. scripts/taskentry.py writes both.

Kept apart from the writer so that a reader (`headron ron <bundle>`, the ron.verify and head.verify microprograms)
runs nothing, asks git nothing and needs no Mind.

proves: see entry.py, which states the limits of the pair
does_not_prove: anything the bundle's writer could have made up: every digest here can be recomputed
closed_by: taskentry_test.py, which forges a bundle against each rule and digests it again
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

import agenteffects
import agentpolicy
import agentvocab
import obligations
import ronformat
from atlascore import ROOT, atlas, text_of
from changerules import PREFIX
from receipt import DESIGN_KIND, digest, parse_receipt, verify_any

CHECK_SCHEMA, CLOSE_SCHEMA = "headron-check/1", "headron-close/1"
HEAD_IN_BUNDLE, CLOSE_IN_BUNDLE = "evidence/task.head", "evidence/close.json"
CLAIMS_IN_BUNDLE, RUN_IN_BUNDLE = "evidence/claims.json", "evidence/run.json"
GONE = "graph "  # how not_owed says that the file the plan was for is no longer there
RUN_DIGESTS = ("plan", "program", "evidence")  # what close.json names of the run it carries
CLAIM_SCHEMA = "headron-claim/1"
KINDS = ("reproduced", "ran", "receipt", "supplied", "claimed", "unresolved")  # strongest first
NO_CLAIM: dict[str, Any] = {"schema": CLAIM_SCHEMA, "says": []}
CONSUMER_CONTRACT = "policy_pinned"  # the check `headron verify` answers only outside Headron's own tree


def owes(contract: dict[str, Any]) -> dict[str, list[str]]:
    """The gates, acceptance checks and change invariants a contract is held to."""
    checks = (contract.get("acceptance") or {}).get("required_checks") or []
    owed = {"gates": agentpolicy.required_gates(contract), "checks": [str(check) for check in checks]}
    # Named only when the program asks for one, so a .head without invariants keeps the bytes it always had.
    return owed | ({"invariants": list(contract["invariants"])} if contract.get("invariants") else {})


def _graph_problem(head: dict[str, Any]) -> str:
    """Why the plan a `.head` carries is not this contract's, or "". A .head from before `graph` has none."""
    if not (graph := head.get("graph")):
        return ""
    if graph["contract"] != agentpolicy.contract_id(head["contract"]):
        return "graph is planned for another contract"
    if graph["digest"] is None:
        return "" if graph["refusals"] else "graph has neither a digest nor a refusal"
    if graph["digest"] != digest({key: value for key, value in graph.items() if key not in ("digest", "refusals")}):
        return "graph does not match its digest"
    named = {label.partition(":")[0] for label in [*graph["open"], *(c for s in graph["steps"] for c in s["covers"])]}
    missing = [gate for gate in head["owes"]["gates"] if gate not in named]
    return f"graph neither runs nor leaves open {', '.join(missing)}" if missing else ""


def run_problems(head: dict[str, Any], run: dict[str, Any], named: dict[str, Any]) -> list[str]:
    """Why a run record does not carry out the plan of its `.head`: it is for another contract, it is not the one
    close.json names, it did not pass, or something that had a command when the task began was not answered."""
    if run.get("contract") != agentpolicy.contract_id(head["contract"]):
        return ["the run is for another contract"]
    if {key: run.get(key) for key in RUN_DIGESTS} != named:
        return ["the run is not the one the closing record names"]
    if (run.get("domains") or []) != (head["graph"].get("domains") or []):
        return ["a domain was redefined between the task's opening and its run"]
    if run.get("verdict") != "pass":
        return [f"the run answers {run.get('verdict')}, not pass"]
    good = [
        step for step in run["steps"] if step["state"] == "ok" and (step.get("command") or {}).get("exit_code") == 0
    ]
    passed = {label for step in good if step["command"]["ran"] for label in step["covers"]}
    passed |= {step["id"] for step in run["steps"] if step["state"] == "ok"}
    planned = [label for step in head["graph"]["steps"] for label in step["covers"]]
    planned += head["owes"].get("invariants", [])
    # A condition runs no command of its own, so its answer is the step that covers its line.
    planned += (ensured := head["contract"].get("ensure") or [])
    passed |= {
        label for step in run["steps"] if step.get("holds") is True for label in step["covers"] if label in ensured
    }
    return [
        f"{label} was planned when the task was opened, and no step passed for it"
        for label in planned
        if label not in passed
    ]


def head_record(data: bytes) -> tuple[dict, list[str]]:
    """An opened task (`.head`) when its shape and its own digest hold, else why not."""
    record = parse_receipt(data)  # the one strict JSON reader: no repeated key, no NaN, a size bound
    if isinstance(record, str):
        return {}, [record.replace("receipt", "record")]
    if problems := record_errors("head_file", record):
        return {}, problems
    if record["head_id"] != digest({key: value for key, value in record.items() if key != "head_id"}):
        return {}, ["head_id does not match the contents: edited or mis-copied"]
    return record, []


def record_errors(name: str, record: object) -> list[str]:
    """What tools/atlas-output.schema.json/$defs/<name> refuses in a record."""
    shared = json.loads(text_of(ROOT / "tools" / "atlas-output.schema.json"))["$defs"]
    return agentpolicy.validate(record, {**shared[name], "$defs": shared}, name)


def parse_head(data: bytes) -> tuple[dict[str, Any], list[str]]:
    """A `.head` and no findings, or {} and what is wrong with it."""
    head, findings = head_record(data)
    if findings:
        return {}, findings
    contract = head["contract"]
    if findings := agentpolicy.contract_errors(contract):
        return {}, findings
    if contract["task_id"] != head["task"] or not contract.get("base_commit"):
        return {}, ["the contract names another task, or no commit it starts from"]
    if problem := _graph_problem(head):
        return {}, [problem]
    # The gates a class owes are this release's; a .head from another release is held to its own list.
    if contract["atlas_version"] == str(atlas().get("version")) and head["owes"] != owes(contract):
        return {}, ["owes is not what the contract's change class and acceptance checks give"]
    if head["owes"].get("invariants", []) != list(contract.get("invariants") or []):
        return {}, ["owes is not the change invariants the contract names"]
    return head, []


def file_digest(path: Path) -> str:
    """The file's sha256; "" for anything that is not a file, which matches no recorded digest."""
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError:
        return ""


def moved(head: dict[str, Any]) -> list[str]:
    """Each guide that changed since the task opened. The target is left out: changing it is the task."""
    guides = [row for row in head["context"] if row["role"] != "target"]
    return [row["path"] for row in guides if file_digest(ROOT / row["path"]) != row["sha256"]]


def ledger(head: dict[str, Any]) -> str:
    """The obligation ledger of this opening. A task opened twice owes twice, so an old close never answers a new one."""
    return f"{head['task'][:70]}.{head['head_id'][:8]}"


def says(held: dict[str, Any], check: str) -> bool:
    """Does this receipt answer PASS for an acceptance check? A repository Headron only verifies has no
    `contract` gate: a whole verify under the pinned policy is the contract there."""
    passed = {row["id"] for row in held.get("checks") or [] if row["state"] == "PASS"}
    return held.get("verdict") == "PASS" and (check in passed or check == "contract" and CONSUMER_CONTRACT in passed)


def policy_problem(held: dict[str, Any], head: dict[str, Any]) -> str:
    """Why a receipt was judged by another policy than the task was opened under, or "". A .head from before
    `policy` was recorded names none, and is held to none."""
    named, used = head.get("policy"), (held.get("policy") or {}).get("digest")
    return (
        ""
        if named in (None, used)
        else f"judged by policy {str(used)[:12]}, and the task was opened under {named[:12]}"
    )


def _held(bundle: Path, name: str, listed: dict[str, str]) -> dict[str, Any]:
    """An evidence file as a JSON object, or {} when it is absent or something else."""
    record = parse_receipt((bundle / name).read_bytes()) if name in listed else ""
    return record if isinstance(record, dict) else {}


def _ref(row: dict[str, Any], listed: dict[str, str]) -> str:
    """The bundle file a row's evidence names, resolved as ronformat.evidence_problems does: a bare file name must
    not reach fewer rules than its full path."""
    named = str(row.get("evidence")).strip()
    name = named.replace("\\", "/").rpartition("/")[2]
    return named if named in listed else next((rel for rel in listed if rel.partition("/")[2] == name), "")


def kind(row: dict[str, Any], bundle: Path, listed: dict[str, str], unbound: dict[str, str]) -> str:
    """What an obligation rests on, one of KINDS, by the bundle's own files: never better than its writer's word."""
    if row["state"] != "proven" or row["id"] in unbound:
        return "unresolved"
    ref = _ref(row, listed)
    if (schema := _held(bundle, ref, listed).get("schema")) == CLAIM_SCHEMA:
        return "claimed"
    if schema == CHECK_SCHEMA and HEAD_IN_BUNDLE in listed:  # without its .head nothing holds a check record to a task
        return "ran"
    return "receipt" if ref.startswith("receipts/") else "supplied"


def _row_problem(
    row: dict[str, Any], ref: str, held: dict[str, Any], tree: str, revision: str, head: dict[str, Any]
) -> str:
    if held.get("schema") == CLAIM_SCHEMA:
        return "rests on a claim; what a model or a person says was done proves nothing"
    if held.get("schema") == CHECK_SCHEMA:
        ran = (held.get("check"), held.get("tree"), held.get("exit_code"))
        return "" if ran == (row["check"], tree, 0) else "its check record is for another command or tree, or failed"
    if ref and row["id"].startswith(PREFIX):
        return "only its own check record proves a change invariant; run it with --run"
    if row["id"].startswith("gate.") and ref.startswith("receipts/"):
        return "a receipt names gates, not the command this obligation is; run it with --run"
    if ref.startswith("receipts/"):
        if held.get("head_commit") != revision:
            return f"its receipt was measured on {held.get('head_commit')}, not on {revision}"
        if problem := policy_problem(held, head):
            return f"its receipt was {problem}"
        return "" if says(held, row["check"]) else f"its receipt does not answer PASS for {row['check']}"
    return ""


def answers(bundle: Path, contract: dict[str, Any]) -> tuple[dict[str, Any], list[str]]:
    """Does an intact bundle answer the `.head` it carries? ({head, revision, proof, not_owed}, findings); {} when it has none.

    Read after ronformat.verify: every listed file already matches its digest."""
    listed = json.loads((bundle / ronformat.MANIFEST).read_bytes())["files"]
    if HEAD_IN_BUNDLE not in listed:
        return {}, []
    head, findings = parse_head((bundle / HEAD_IN_BUNDLE).read_bytes())
    if findings:
        return {}, [f"{HEAD_IN_BUNDLE}: {finding}" for finding in findings]
    closing = _held(bundle, CLOSE_IN_BUNDLE, listed)
    if findings := record_errors("close_file", closing):
        return {}, [f"{CLOSE_IN_BUNDLE}: {finding}" for finding in findings]
    if closing["head_id"] != head["head_id"] or contract["task"] != ledger(head):
        return {}, ["the bundle closes another .head than the one it carries"]
    rows, revision = contract["obligations"], closing["revision"]
    ids = {row["id"] for row in rows}
    scope = agentpolicy.scope_verdict(head["contract"], closing["changed"])
    findings = [] if scope.allowed else [scope.reason]
    findings += [
        f"{gate} is owed, and the bundle holds no check for it and no reason"
        for gate in head["owes"]["gates"]
        if not any(oid.startswith(f"gate.{gate}.") for oid in ids)
        and not any(line.startswith(f"{gate} ") for line in closing["not_owed"])
    ]
    findings += [
        f"{check} is owed, and no obligation names it"
        for check in head["owes"]["checks"]
        if obligations.accept_id(check) not in ids
    ]
    if (usage := closing.get("usage")) and not (spent := agenteffects.usage_verdict(head["contract"], usage)).allowed:
        findings.append(f"usage: {spent.reason}")
    held_to = {row["id"]: row["check"] for row in rows}
    findings += [
        f"{name} is owed, and no obligation runs it from the commit the task starts at"
        for name in head["owes"].get("invariants", [])
        if held_to.get(name) != obligations.invariant_check(name, head["contract"])
    ]
    proof = {"ran": 0, "receipt": 0, "supplied": 0}
    for row in (row for row in rows if row["state"] == "proven"):
        ref = _ref(row, listed)
        if problem := _row_problem(row, ref, _held(bundle, ref, listed), contract["tree"], revision, head):
            findings.append(f"{row['id']}: {problem}")
        elif (how := kind(row, bundle, listed, {})) in proof:
            proof[how] += 1
    ran = proof["ran"]  # a checkpoint holds none, and owes no run
    gone = any(line.startswith(GONE) for line in closing["not_owed"])  # --reproduce holds that line to the checkout
    if closing.get("run") or (ran and not gone and (head.get("graph") or {}).get("digest")):
        if bad := record_errors("run_file", run := _held(bundle, RUN_IN_BUNDLE, listed)):
            findings.append(f"{RUN_IN_BUNDLE}: {bad[0]}")
        else:
            findings += run_problems(head, run, closing.get("run") or {})
    elif head["contract"].get("ensure") and all(row["state"] != "pending" for row in rows):
        findings.append("the program's conditions are measured by its graph's run, and the bundle holds none")
    for name in (name for name in listed if name.startswith("evidence/") and name.endswith(".json")):
        if (held := _held(bundle, name, listed)).get("kind") == DESIGN_KIND:
            findings += [f"{name}: {problem}" for problem in verify_any((bundle / name).read_bytes())]
            findings += [f"{name}: the design checks answer FAIL"] if held.get("verdict") == "FAIL" else []
    if bad := record_errors("claim_file", claims := _held(bundle, CLAIMS_IN_BUNDLE, listed) or NO_CLAIM):
        findings += [f"{CLAIMS_IN_BUNDLE}: {finding}" for finding in bad]
    answer = {"head": head, "revision": revision, "proof": proof, "not_owed": closing["not_owed"]}
    return {
        **answer,
        "run": closing.get("run"),
        "changed": closing["changed"],
        "parts": closing.get("parts"),
        "claims": claims["says"],
        "usage": closing.get("usage"),
    }, findings


def next_step(answer: dict[str, Any], rows: list[dict[str, Any]], still_open: set[str]) -> dict[str, Any]:
    """The hosted Mind's `next_step` arguments: the declared change and each gate's outcome on the closed commit."""
    contract, gates = answer["head"]["contract"], {}
    for row in rows:
        kind, _, rest = row["id"].partition(".")
        if kind == "gate" and row["state"] != "pending":
            gate = rest.rpartition(".")[0]
            gates[gate] = gates.get(gate, True) and row["id"] not in still_open
    change = {"change_class": contract["change_class"], "risk_modifiers": list(contract.get("risk_modifiers") or [])}
    results = [
        {"gate": gate, "outcome": "pass" if passed else "blocked", "revision": answer["revision"]}
        for gate, passed in gates.items()
    ]
    return {"tool": "next_step", "arguments": {"change": change, "revision": answer["revision"], "results": results}}


def verify(bundle: Path, now: str | None = None) -> dict[str, Any]:
    """Integrity, then whether it answers its `.head`, then standing on `now` or the bundle's own tree."""
    findings, contract = ronformat.verify(bundle)
    if contract is None:
        return {"intact": False, "findings": findings}
    answer, findings = answers(bundle, contract)
    rows, tree = contract["obligations"], now or contract["tree"]
    unbound = ronformat.evidence_problems(bundle, rows)
    proven, first = ronformat.standing(rows, tree, unbound)
    record = {"intact": True, "findings": findings, "task": contract["task"], "tree": tree, "proven": proven}
    record |= {"total": len(rows), "standing": "open" if first else "proven", "unbound": unbound}
    listed = json.loads((bundle / ronformat.MANIFEST).read_bytes())["files"]
    record["evidence"] = {row["id"]: kind(row, bundle, listed, unbound) for row in rows}
    if first:
        record["open"] = {"id": first, "check": next(row["check"] for row in rows if row["id"] == first)}
    if answer and not findings:
        still = {row["id"] for row in rows if ronformat.standing([row], tree, unbound)[1]}
        record |= {name: answer[name] for name in ("proof", "not_owed", "claims")}
        record |= {name: answer[name] for name in ("run", "parts", "usage") if answer[name]}
        capped = set(answer["head"]["contract"].get("budgets") or {}) & set(agentvocab.REPORTED_BUDGETS)
        if unreported := sorted(capped - set(answer["usage"] or {})):
            record["unreported"] = unreported
        record["head_id"] = answer["head"]["head_id"]
        record["contract_id"] = agentpolicy.contract_id(answer["head"]["contract"])
        record["next_step"] = next_step(answer, rows, still)
    return record
