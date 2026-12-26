#!/usr/bin/env python3
"""Task Obligation Ledger: a task's requirements kept outside the model's context, each bound to its proof.

An agent's checklist lives in its context window, and compaction rewrites that window: a requirement stated
early in a long task is the first thing a summary drops, and a "done" the agent remembers is a claim, not a
check. This ledger keeps each obligation on disk, under HEADRON_HOME, as append-only observations:

  add    an obligation: a statement and the procedure that proves it (a microprogram name or a command)
  cover  the changed files an extracted obligation answers for
  bind   the ledger to the one contract it answers, by agentpolicy.contract_id, when extract first reads it
  close  it: the evidence ref that proved it and the git tree that evidence covers

An agent need not type its own list. `extract` derives it from a task contract (scripts/headronlang.py) and the
files the task changed: each changed file x required gate resolves through the atlas as `headron gate` does, and
each acceptance check is owed. `coverage` names every way the ledger falls short of that list.

The current state is derived by folding the observations, never stored. An obligation is PROVEN only while its
evidence covers the tree being read; after any commit, or with uncommitted changes, the same evidence reads
UNKNOWN, because it no longer covers what is there. `task.obligations` (scripts/microprogram.py) answers ok only
when every obligation is proven on the current tree, and names the first open one as its next step.

  python scripts/obligations.py add <task> <id> --statement TEXT --check PROCEDURE
  python scripts/obligations.py close <task> <id> --evidence REF [--state proven|not-run|unknown]
  python scripts/obligations.py show <task> [--json]          # exit 0 only when every obligation is proven
  python scripts/obligations.py extract <task> <contract> [--root DIR]   # exit 1 when a changed file is a gap
  python scripts/obligations.py coverage <task> <contract> [--root DIR]  # exit 0 only when the ledger is whole

proves: an obligation names a procedure before it can be recorded, a proven obligation names evidence and the
  tree it covers, evidence on another, a dirty or an unknown tree reads unknown, the log is append-only, and a corrupt
  line is refused rather than skipped; extraction is idempotent, a ledger answers one contract and
  refuses another, a changed file no route reads is a gap, a file
  changed after extraction (committed or not), a dropped obligation and a drifted check each read short, a drift
  refuses extract, and a contract with no base_commit is refused
does_not_prove: that the evidence ref checks what the statement says (the procedure named is the instrument); what
  the objective's prose asks for; that a deleted file needed nothing; that the changes stay inside allowed_paths;
  extract chdirs the whole process into the task root while it resolves gates (an overrun leaves it there)
closed_by: microprogram_test.py (obligation_cases), which plants stale evidence, a procedure-less obligation,
  a done claim with no evidence, a close outside any git tree, a corrupt line, and the ledger read back by a fresh process;
  (extract_cases), which plants another contract, a ledger bound to none, a dropped obligation, an unrouted file, a file changed and then committed after
  extraction, a drifted check, a second extraction, a contract with no base_commit and a root outside any git tree
"""

from __future__ import annotations

import argparse
import contextlib
import hashlib
import json
import re
import sys
from pathlib import Path
from typing import Any

import agentpolicy
from atlascore import git_run, headron_home, text_of

STATES = ("pending", "not-run", "unknown", "proven")
NAME = re.compile(r"[a-z0-9][a-z0-9._-]{0,79}")


class LedgerError(ValueError):
    """An observation that may not be recorded, or a ledger line that cannot be read."""


def path(task: str) -> Path:
    if not NAME.fullmatch(task):
        raise LedgerError(f"task {task!r} is not a slug ([a-z0-9._-], 1-80 chars)")
    return headron_home() / "obligations" / f"{task}.jsonl"


UNKNOWN_TREE = "unknown-tree"


def tree(root: Path | None = None) -> str:
    """The tree evidence is bound to: HEAD's tree id, marked `+dirty` when anything is uncommitted.

    The root is the repository the task is in (cwd by default), not Headron's own checkout: an agent using the
    installed tool in another repo binds its evidence to that repo. Outside a git tree it is UNKNOWN_TREE,
    which no evidence ever covers.
    """
    root = Path.cwd() if root is None else root
    head = git_run(root, "rev-parse", "HEAD^{tree}", timeout=30)
    if head.returncode:
        return UNKNOWN_TREE
    dirty = git_run(root, "status", "--porcelain", timeout=30)
    return head.stdout.strip() + ("+dirty" if dirty.returncode or dirty.stdout.strip() else "")


def read(task: str) -> list[dict[str, Any]]:
    """Every observation, in order. A line that is not one JSON object is refused: skipping it would drop an
    obligation silently, which is the failure this ledger exists to stop."""
    store = path(task)
    if not store.exists():
        return []
    rows = []
    for number, line in enumerate(text_of(store).splitlines(), 1):
        try:
            row = json.loads(line)
        except json.JSONDecodeError as error:
            raise LedgerError(f"{store}:{number} is not JSON ({error.msg}); repair the line, never delete it") from None
        if not isinstance(row, dict) or not NAME.fullmatch(str(row.get("id", ""))):
            raise LedgerError(f"{store}:{number} names no obligation id")
        rows.append(row)
    return rows


def _text(row: dict[str, Any], field: str) -> str:
    value = row.get(field)
    return value.strip() if isinstance(value, str) else ""


def _replay_error(row: dict[str, Any], state: dict[str, dict[str, Any]]) -> str:
    """Why a row may not be replayed, or "". Replay holds the same rules as add() and close(): a hand-edited
    line that skipped them would otherwise read as an obligation met."""
    op, oid = row.get("op"), row["id"]
    if op == "add":
        if oid in state:
            return f"re-adds {oid}"
        return "" if _text(row, "statement") and _text(row, "check") else f"adds {oid} without a statement and check"
    if op == "bind":
        return "" if _text(row, "contract") else "binds no contract"
    if op not in ("cover", "close"):
        return f"has unknown op {op!r}"
    if oid not in state:
        return f"{op}s {oid} before it was added"
    if op == "cover":
        paths = row.get("paths")
        ok = isinstance(paths, list) and all(isinstance(p, str) and p for p in paths)
        return "" if ok else f"covers {oid} with paths that are not a list of file names"
    if row.get("state") not in STATES[1:]:
        return f"closes {oid} as undeclared state {row.get('state')!r}"
    # The tree is standing()'s rule, not replay's: a legacy proven row on an unknown tree reads unknown there.
    if row["state"] == "proven" and not (_text(row, "evidence") and isinstance(row.get("tree"), str)):
        return f"closes {oid} proven without evidence or a tree"
    return ""


def current(task: str) -> dict[str, dict[str, Any]]:
    """The derived state: each obligation's statement and procedure, plus its latest close. Replay is strict:
    a row add() or close() would have refused stops the read instead of being skipped or believed."""
    state: dict[str, dict[str, Any]] = {}
    for number, row in enumerate(read(task), 1):
        error = _replay_error(row, state)
        if error:
            raise LedgerError(f"{path(task)}:{number} {error}; repair the line, never delete it")
        oid = row["id"]
        if row["op"] == "bind":
            continue
        if row["op"] == "add":
            state[oid] = {"statement": row["statement"], "check": row["check"], "state": "pending"}
        elif row["op"] == "cover":  # extract: the files this obligation answers for
            state[oid]["paths"] = sorted(set(state[oid].get("paths") or ()) | set(row["paths"]))
        else:
            state[oid].update(state=row["state"], evidence=row.get("evidence", ""), tree=row.get("tree", ""))
    return state


def standing(row: dict[str, Any], now: str) -> str:
    """proven only while the evidence covers `now`; proven evidence for another or a dirty tree is unknown."""
    if row["state"] != "proven":
        return row["state"]
    covered = row.get("tree") == now and now != UNKNOWN_TREE and not now.endswith("+dirty")
    return "proven" if covered else "unknown"


def _append(task: str, row: dict[str, Any]) -> dict[str, Any]:
    store = path(task)
    store.parent.mkdir(parents=True, exist_ok=True)
    with store.open("a", encoding="utf-8") as log:  # append, never rewrite: an earlier close stays as recorded
        log.write(json.dumps(row, sort_keys=True) + "\n")
    return row


def add(task: str, oid: str, statement: str, check: str) -> dict[str, Any]:
    if not NAME.fullmatch(oid):
        raise LedgerError(f"obligation id {oid!r} is not a slug")
    if not statement.strip() or not check.strip():
        raise LedgerError(f"{oid}: an obligation needs a statement and the procedure that proves it")
    if oid in current(task):
        raise LedgerError(f"{oid} is already recorded for {task}; close it, never re-add it")
    return _append(task, {"op": "add", "id": oid, "statement": statement.strip(), "check": check.strip()})


def close(task: str, oid: str, evidence: str, state: str = "proven", at: str | None = None) -> dict[str, Any]:
    if state not in STATES[1:]:
        raise LedgerError(f"{oid}: close state {state!r} is not one of {STATES[1:]}")
    if oid not in current(task):
        raise LedgerError(f"{oid} is not an obligation of {task}; add it first")
    if state == "proven" and not evidence.strip():
        raise LedgerError(f"{oid}: proven names the evidence ref that proved it (a receipt, a log, a commit)")
    at = tree() if at is None else at
    if state == "proven" and (at == UNKNOWN_TREE or at.endswith("+dirty")):
        raise LedgerError(f"{oid}: evidence on {at} covers no committed tree; commit, re-run the check, close")
    return _append(task, {"op": "close", "id": oid, "state": state, "evidence": evidence.strip(), "tree": at})


def _contract(contract_path: str | Path) -> dict[str, Any]:
    import headronlang  # noqa: PLC0415

    try:
        contract = headronlang.load_contract(contract_path)
    except (OSError, ValueError, SystemExit) as error:
        raise LedgerError(f"{contract_path}: not a readable task contract ({error})") from None
    if not isinstance(contract, dict):
        raise LedgerError(f"{contract_path}: a task contract is one object")
    return contract


def _changed(contract: dict[str, Any], root: Path) -> list[str]:
    """Every file the task changed since its base_commit, committed or not, plus untracked files. A contract with
    no base_commit is refused: against HEAD, a change committed after extraction would vanish from the list. A
    deleted file owes no gate; a git that cannot answer refuses, since no files would pass every check."""
    from atlascore import diff_names, ls_files  # noqa: PLC0415

    if not contract.get("base_commit"):
        raise LedgerError("the task contract names no base_commit; without it a committed change is invisible")
    base = str(contract["base_commit"])
    try:
        tracked = diff_names(root, "--diff-filter=d", base)
    except ValueError as error:
        raise LedgerError(f"cannot list what changed against {base} in {root}: {error}") from None
    try:
        new = ls_files(root, flags=("--others", "--exclude-standard"))
    except SystemExit as error:  # the one reader refuses a git that cannot answer; here it is a ledger error
        raise LedgerError(f"cannot list untracked files in {root}: {error}") from None
    return sorted(set(tracked) | set(new))


def _gates(contract: dict[str, Any]) -> list[str]:
    try:
        gates = agentpolicy.required_gates(contract)
    except SystemExit as error:  # an unknown class or modifier refuses there; here it is a ledger error
        raise LedgerError(str(error)) from None
    return list(dict.fromkeys([*gates, *(str(g) for g in contract.get("required_gates") or [])]))


def accept_id(check: str) -> str:
    """The obligation id of an acceptance check; a .ron is held to it."""
    slug = re.sub(r"[^a-z0-9._]+", "-", check.lower()).strip("-._")[:60]
    exact = slug == check
    return f"accept.{slug}" if exact else f"accept.{slug or 'check'}.{hashlib.sha256(check.encode()).hexdigest()[:6]}"


def invariant_check(name: str, contract: dict[str, Any]) -> str:
    """The command that answers for a change invariant from the commit the contract starts at."""
    return f"headron mind --micro {name} {contract.get('base_commit') or 'origin/HEAD'}"


def owed(contract: dict[str, Any], root: Path) -> tuple[dict[str, dict[str, Any]], list[str], list[str]]:
    """What a contract owes on the files it changed: ({id: statement, check, paths}, gaps, not owed).

    Each changed file x required gate resolves through the atlas, as `headron gate` does. A runnable gate is an
    obligation keyed by its command, so one `pytest` answers for every file it covers. A gate the repository does
    not adopt (unplaced) is not owed. A gate the atlas declares has no tool for that language (absent) is listed as
    unprovable: named, never a pass, never an obligation, since no run could close it. A file no route reads
    (undeclared) is a GAP: the task touched something the contract cannot see. acceptance.required_checks and invariants are owed."""
    from gateplace import gate_record, pasteable  # noqa: PLC0415 -- read only when checked

    owe: dict[str, dict[str, Any]] = {}
    gaps: list[str] = []
    not_owed: list[str] = []
    gates = _gates(contract)
    with contextlib.chdir(root):  # gate_record reads a relative path from the working directory
        for name in _changed(contract, root):
            for gate in gates:
                record = gate_record(name, gate)
                if record["state"] == "runnable" and record["argv"]:
                    cmd = pasteable(record)  # the one renderer `headron gate` prints
                    oid = f"gate.{gate}.{hashlib.sha256(cmd.encode()).hexdigest()[:8]}"
                    owe.setdefault(oid, {"statement": f"{gate} passes", "check": cmd, "paths": []})["paths"].append(
                        name
                    )
                elif record["state"] in ("unplaced", "absent"):
                    label = "not adopted" if record["state"] == "unplaced" else "unprovable"
                    not_owed.append(f"{gate} {name}: {label}, {record['why']}")
                else:
                    gaps.append(f"{gate} {name}: {record['state']}, {record['why']}")
    for check in (contract.get("acceptance") or {}).get("required_checks") or []:
        owe[accept_id(str(check))] = {"statement": "acceptance check passes", "check": str(check), "paths": []}
    for name in contract.get("invariants") or []:  # over the whole change, whatever files it holds
        owe[str(name)] = {"statement": f"{name} holds", "check": invariant_check(str(name), contract), "paths": []}
    return owe, gaps, not_owed


def _binding(task: str, contract: dict[str, Any]) -> tuple[str, bool]:
    """(the contract's id, whether the ledger is already bound to it). A ledger bound to another contract is refused:
    its proofs answer a question this one does not ask. One written before bindings is bound when next extracted."""
    asked = agentpolicy.contract_id(contract)
    bound = {row["contract"] for row in read(task) if row.get("op") == "bind"}
    if bound - {asked}:
        raise LedgerError(
            f"{task} answers contract {min(bound)[:12]}, not {asked[:12]}: a changed contract is a new task"
        )
    return asked, bool(bound)


def _drift(oid: str, row: dict[str, Any], want: dict[str, Any]) -> str:
    if (row["statement"], row["check"]) == (want["statement"], want["check"]):
        return ""
    return f"{oid}: recorded as {row['check']!r}, the contract now owes {want['check']!r}"


def extract(task: str, contract_path: str | Path, root: Path | None = None) -> dict[str, Any]:
    """Record what the contract owes into the ledger. Idempotent: a recorded obligation adds no row, a newly
    changed file it answers for appends one cover row. A drifted obligation refuses before anything is written."""
    root = Path.cwd() if root is None else Path(root)
    contract, have = _contract(contract_path), current(task)
    asked, bound = _binding(task, contract)
    owe, gaps, not_owed = owed(contract, root)
    drifted = [d for oid, want in owe.items() if oid in have and (d := _drift(oid, have[oid], want))]
    if drifted:
        raise LedgerError("; ".join(drifted) + ": a changed obligation is a new task, never an edit")
    written = [] if bound else [_append(task, {"op": "bind", "id": "contract", "contract": asked})]
    for oid, want in owe.items():
        if oid not in have:
            written.append(add(task, oid, want["statement"], want["check"]))
        new = sorted(set(want["paths"]) - set(have.get(oid, {}).get("paths") or ()))
        if new:
            written.append(_append(task, {"op": "cover", "id": oid, "paths": new}))
    return {"written": written, "gaps": gaps, "not_owed": not_owed}


def coverage(task: str, contract_path: str | Path, root: Path | None = None) -> list[str]:
    """Every way the ledger falls short of the contract on the files changed now; empty only when it is whole."""
    root = Path.cwd() if root is None else Path(root)
    contract, have = _contract(contract_path), current(task)
    bound = _binding(task, contract)[1]
    owe, gaps, _ = owed(contract, root)
    findings = [f"gap {gap}" for gap in gaps] + ([] if bound else [f"{task} names no contract; extract binds it"])
    for oid, want in owe.items():
        row = have.get(oid)
        if row is None:
            findings.append(f"{oid} not recorded ({want['check']})")
        elif drift := _drift(oid, row, want):
            findings.append(drift)
        elif missing := sorted(set(want["paths"]) - set(row.get("paths") or ())):
            findings.append(f"{oid} does not cover {', '.join(missing[:5])}")
    return findings


def report(task: str, now: str) -> tuple[str, dict[str, dict[str, Any]], str]:
    """(status, rows, next) for task.obligations: ok only when every obligation is proven on `now`."""
    rows = {oid: {**row, "state": standing(row, now)} for oid, row in current(task).items()}
    if not rows:
        return "unknown", rows, f"record the task's obligations: `python scripts/obligations.py add {task} <id> ...`"
    open_rows = [(oid, row) for oid, row in rows.items() if row["state"] != "proven"]
    if not open_rows:
        return "ok", rows, ""
    oid, row = open_rows[0]
    status = "unknown" if all(r["state"] == "unknown" for _, r in open_rows) else "refused"
    return status, rows, f"prove {oid}: run `{row['check']}`, then close it with the evidence ref"


def _contract_verb(args: argparse.Namespace) -> int:
    """extract: record, print rows written and gaps; coverage: print findings. 0 whole, 1 a gap or finding."""
    if args.cmd == "extract":
        done = extract(args.task, args.contract, args.root)
        print(json.dumps(done))
        return 1 if done["gaps"] else 0
    findings = coverage(args.task, args.contract, args.root)
    print("\n".join(f"  {f}" for f in findings) or f"{args.task}: every owed obligation is recorded")
    return 1 if findings else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="obligations", description=(__doc__ or "obligations").splitlines()[0])
    sub = parser.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("add")
    a.add_argument("task")
    a.add_argument("id")
    a.add_argument("--statement", required=True)
    a.add_argument("--check", required=True)
    c = sub.add_parser("close")
    c.add_argument("task")
    c.add_argument("id")
    c.add_argument("--evidence", default="")
    c.add_argument("--state", default="proven", choices=STATES[1:])
    s = sub.add_parser("show")
    s.add_argument("task")
    s.add_argument("--json", action="store_true")
    for verb in ("extract", "coverage"):  # what the task contract owes on the files changed, against the ledger
        e = sub.add_parser(verb)
        e.add_argument("task")
        e.add_argument("contract")
        e.add_argument("--root", type=Path, default=None)
    args = parser.parse_args(argv)
    try:
        if args.cmd in ("extract", "coverage"):
            return _contract_verb(args)
        if args.cmd == "add":
            print(json.dumps(add(args.task, args.id, args.statement, args.check)))
            return 0
        if args.cmd == "close":
            print(json.dumps(close(args.task, args.id, args.evidence, args.state)))
            return 0
        status, rows, next_step = report(args.task, tree())
    except LedgerError as error:
        print(f"obligations: {error}", file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps({"status": status, "obligations": rows, "next": next_step}))
    else:
        print(f"{args.task}: {status}")
        print("\n".join(f"  {row['state']:<8} {oid}: {row['statement']}" for oid, row in rows.items()))
        if next_step:
            print(f"  next: {next_step}")
    return 0 if status == "ok" else 1


if __name__ == "__main__":
    raise SystemExit(main())
