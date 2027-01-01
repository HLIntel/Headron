#!/usr/bin/env python3
"""The entry layer: a `.head` opens a task and a `.ron` closes it, so the proof answers the question that was asked.

A `.headron` program is written by a person. `headron head` resolves it once into a `.head`: the compiled contract,
the commit it starts from, the gates and checks it owes, the files to read with their digests, the lessons and the
local Mind route. Every command that takes a task contract takes a `.head` too (headronlang.load_contract).
`headron ron` closes it: it derives what the change owes, holds the diff to the declared scope, runs the owed gates
under the contract's own verdicts and its one budget and packs a `.ron` that carries its `.head`. The bundle format is unchanged: the
`.head`, the closing record and each check record are evidence files, so every existing verifier still reads it.

  headron head <program>.headron [--out FILE.head]     open: write the .head
  headron head <file>.head                             read: is it intact, and has a file it names moved since
  headron ron <file>.head [--out DIR.ron] [--run] [--receipt FILE]... [--evidence FILE]... [--claim TEXT]...
              [--key KEY]                                                                                close
  headron ron <bundle>.ron [--tree] [--reproduce] [--attest FILE [--key KEY]] [--attested FILE]
              [--signed-by ID --trust FILE [--revoked FILE]]                                             verify

  exit 0 done; 1 a finding, and nothing was written; 2 refused input; 3 intact, but an obligation is open or no .head says what was asked

A `.head` is never rewritten. Progress is a checkpoint beside it: closing without --run, or before every check holds,
packs an open `.ron` that carries the `.head`, the commit and what is still owed, and whoever holds that bundle goes on
from its evidence/task.head. --reproduce works out what the change owes again, from the checkout and not from the
bundle, and runs it: the one answer here that does not rest on the bundle's writer.

Without --out a file goes to HEADRON_HOME/tasks, outside the tree: an untracked file there makes the tree dirty, and
no evidence covers a dirty tree. Nothing here calls the network. the `hosted` entry in a `.head` and `next_step` in a
verified `.ron` are ready arguments for Headron's hosted Mind; they hold declared names, gate results and a commit,
never a path, the objective or code.

proves: a .head edited without its digest is refused; a closed .ron holds the .head it answers, every changed file
  is inside that contract's scope, every owed gate has an obligation or a stated reason, every acceptance check has an
  obligation, each check record is for that command on that tree and exited 0, and a receipt that proves an
  obligation names the commit that was closed and the policy the task was opened under; no claim proves an
  obligation; a task closes only under the contract it was opened with, and only while the program it was opened from
  still compiles to it; with --reproduce, that the changed files, the owed gates and their exit codes are what they say
does_not_prove: who wrote either file (sign the bundle, check it with --signed-by); that a check was run by an honest
  writer, who can recompute every digest (--reproduce runs it again); that the change is right, which no check says; that a receipt was measured with nothing uncommitted; that evidence
  supplied by hand shows what its obligation states, which is why it is counted apart
closed_by: taskentry_test.py and taskproof_test.py, which plant each of these and a scope escape, a dropped gate, a failed check and a dirty tree
"""

from __future__ import annotations

import argparse
import contextlib
import json
import re
import shlex
import tempfile
from pathlib import Path
from typing import Any

import agenteffects
import agentpolicy
import agentrun
import agentvocab
import atlasindex
import atomicfile
import attest
import changeproof
import dirscope
import graphrun
import headronir
import headronlang
import knowledge
import microprogram
import mind
import obligations
import repomap
import ronbundle
import taskattest
import verify as verifier
from atlascore import ROOT, diff_names, git_run, headron_home, ls_files, resolved_once, text_of
from changerules import INVARIANTS, PREFIX
from gateplace import operating_card_ref
from receipt import DESIGN_KIND, digest, verify_any
from taskproof import (
    CHECK_SCHEMA,
    CLAIMS_IN_BUNDLE,
    CLOSE_IN_BUNDLE,
    CLOSE_SCHEMA,
    GONE,
    HEAD_IN_BUNDLE,
    KINDS,
    NO_CLAIM,
    RUN_DIGESTS,
    RUN_IN_BUNDLE,
    answers,
    file_digest,
    ledger,
    moved,
    owes,
    parse_head,
    policy_problem,
    run_problems,
    says,
    verify,
)

HEAD_SCHEMA = "headron-head/1"
HOSTED_SUFFIX = re.compile(r"\.[A-Za-z0-9]{1,16}")
POLICY_MOVED = (
    "the policy moved since the task was opened: another Headron release, or .atlas.yaml edited. Open it again"
)
RUN_FIELDS = ("started_at", "ended_at", "output_bytes", "output_sha256", "containment")  # agentrun.Step's own names
OUTPUT_KEPT = 20_000  # characters of a check's output kept in its record, from the end


def refused(why: object) -> ValueError:
    """An input this layer will not act on; `atlas.main` prints it as one line and exits 2."""
    return ValueError(f"REFUSED: {why}")


def _dump(record: object) -> str:
    return json.dumps(record, indent=2, sort_keys=True) + "\n"


def _commit(root: Path, name: str) -> str:
    done = git_run(root, "rev-parse", "--verify", "--quiet", "--end-of-options", f"{name}^{{commit}}", timeout=30)
    if done.returncode:
        raise refused(f"{name} names no commit in {root}; a task starts from one")
    return done.stdout.strip()


def _repository(start: Path) -> Path:
    done = git_run(start, "rev-parse", "--show-toplevel", timeout=30)
    if done.returncode:
        raise refused(f"{start} is not inside a git repository, so there is no tree to prove anything on")
    return Path(done.stdout.strip())


# ---- .head


def _context(target: str, language: str, root: Path) -> list[dict[str, str]]:
    """The files to read first, each by digest: the target, the language's guide and card, the place's own page."""
    named = [("target", root, target)]
    if language:
        named += [("guide", ROOT, f"languages/{language}/README.md"), ("card", ROOT, operating_card_ref(language))]
    if resolved_once(root) == resolved_once(ROOT):  # a place page describes Headron's own directories
        named.append(("place", ROOT, str((dirscope.scope_record(target) or {}).get("reference"))))
    found = [(role, name, file_digest(base / name)) for role, base, name in named if name]
    return [{"role": role, "path": name, "sha256": held} for role, name, held in found if held]


def _reads(contract: dict[str, Any], target: str, root: Path) -> dict[str, Any]:
    """The parts worth reading, from repomap: the target's own, what they call, what calls them, and what the objective's
    words find. Each is a line range and its file's digest, never its text, so a `.head` carries no code. These files may
    change as part of the task, so none is counted as moved."""
    found = repomap.repository_map(root, [target] if target else [], str(contract["objective"]))
    parts = [{key: part[key] for key in ("role", "path", "lines", "name", "sha256")} for part in found["parts"]]
    return {
        "left_out": found["left_out"],
        "parts": parts,
        "unread": found["unread"],
        "map_bytes": found["bytes"],
        "map_tokens_estimated": found["tokens"],
        "files_selected": len({part["path"] for part in parts}),
    }


def _parts(root: Path, base: str, changed: list[str]) -> dict[str, Any]:
    """What the change did, part by part, and who calls what it changed, so whoever reads the `.ron` need not work it
    out again. A file the index does not read, or too large to, is named in `changed` alone."""
    changes, _ = changeproof.read(root, base, changed, tuple(sorted(atlasindex.INDEXED_SUFFIXES)))
    return repomap.touched(root, [(one.path, one.before, one.after) for one in changes])


def _mind(contract: dict[str, Any], target: str) -> dict[str, Any]:
    """The local Mind's route for the declared change, and the arguments the hosted one takes. Declared names only."""
    change = str(contract["change_class"])
    found = mind.classify({"files": [target] if target else [], "change_class": change})
    plan, route = mind.plan(found), mind.route(found)
    hosted: dict[str, Any] = {"change_class": change}
    if modifiers := list(contract.get("risk_modifiers") or []):
        hosted["risk_modifiers"] = modifiers
    if HOSTED_SUFFIX.fullmatch(suffix := Path(target).suffix):
        hosted["extension"] = suffix
    return {
        "risk": found.risk,
        "agent": route.agent_id,
        "tier": route.tier,
        "isolated": plan.isolation_required,
        "attempts": plan.recovery_budget,
        "hosted": {"tool": "prepare_task", "arguments": hosted},
    }


def _policy(contract: dict[str, Any], root: Path) -> str:
    """The digest a receipt for this task names as its policy, by verify's own rule; "" where there is none to read."""
    argv = ["--base", str(contract["base_commit"]), "--change", str(contract["change_class"])]
    return verifier.consumer_pin(root, argv)["digest"] or ""


def _policy_moved(head: dict[str, Any], root: Path) -> bool:
    """Would a receipt made now name another policy than this task was opened under? A checkout without the starting
    commit cannot say, and is refused where the commit is needed."""
    return bool(head.get("policy") and (now := _policy(head["contract"], root)) and now != head["policy"])


def open_head(program: Path, root: Path) -> dict[str, Any]:
    """A `.head` from a `.headron` program or a contract file, on the commit `root` stands at."""
    contract = headronlang.load_contract(program)
    if problems := agentpolicy.contract_errors(contract) or agentrun.plan_drift(contract):
        raise refused("; ".join(problems[:5]))
    contract["base_commit"] = _commit(root, str(contract.get("base_commit") or "HEAD"))
    target = str(contract.get("target") or "")
    with contextlib.chdir(root):  # a plan reads its target from the working directory
        graph = headronir.plan(contract)
    # A missing target may be what the task is for. Every other refusal holds at the close too, so it is said now.
    if never := [f"{row['at']}: {row['why']}" for row in graph["refusals"] if row["code"] != "target"]:
        raise refused(f"this task could never close: {'; '.join(never[:5])}")
    body = {
        "schema": HEAD_SCHEMA,
        "task": contract["task_id"],
        "tree": obligations.tree(root),
        "contract": contract,
        "owes": owes(contract),
        "graph": graph,
        "context": _context(target, str(contract.get("route") or ""), root),
        "reads": _reads(contract, target, root),
        "lessons": knowledge.lessons_for(target) if target else [],
        "mind": _mind(contract, target),
    }
    if policy := _policy(contract, root):
        body["policy"] = policy
    return {**body, "head_id": digest(body)}


def _source(head: dict[str, Any]) -> Path:
    """Where this machine remembers which program a task was opened from. It holds a local path, so it never travels."""
    return headron_home() / "tasks" / f"{ledger(head)}.source"


def _program_moved(head: dict[str, Any]) -> str:
    """Why the program a task was opened from no longer says what its `.head` says, or "". A program that is gone
    cannot disagree: the `.head` holds the whole contract."""
    source = _source(head)
    program = Path(text_of(source)) if source.is_file() else None
    if program is None or not program.is_file():
        return ""
    try:
        same = agentpolicy.contract_id(headronlang.load_contract(program)) == agentpolicy.contract_id(head["contract"])
    except (OSError, ValueError, SystemExit):
        same = False
    return "" if same else f"{program.name} changed since the task was opened from it. Open it again"


def read_head(path: Path) -> dict[str, Any]:
    head, findings = parse_head(path.read_bytes())
    if findings:
        raise refused(f"{path.name}: {'; '.join(findings[:5])}")
    return head


# ---- .ron


Ran = dict[tuple[str, ...], agentrun.Step]  # each command the graph ran, by its folder and words


def _command(check: str) -> tuple[str, list[str]]:
    argv = shlex.split(check)
    if argv[:1] == ["cd"] and argv[2:3] == ["&&"]:  # gateplace.pasteable's one other shape
        return argv[1], argv[3:]
    return ".", argv


def _run_graph(head: dict[str, Any], root: Path, budget: agentrun.Budget) -> tuple[dict[str, Any], Ran, list[str]]:
    """The plan of a `.head`, compiled again on this tree and run: its record, its commands, and why it did not pass."""
    if not head.get("graph") or _gone(head, root):
        return {}, {}, []
    with contextlib.chdir(root):
        folders = {step["id"]: step["cwd"] for step in headronir.plan(head["contract"])["steps"]}
        run = graphrun.execute(head["contract"], budget)
    if run["program"] is None and head["graph"]["digest"] is None:  # still no file to plan for
        return {}, {}, []
    made = {step["id"]: agentrun.Step(**step["command"]) for step in run["steps"] if step.get("command")}
    ran = {(folders[name], *step.argv): step for name, step in made.items()}
    if run["verdict"] == "pass":
        return run, ran, run_problems(head, run, {key: run[key] for key in RUN_DIGESTS})
    why = [f"{row['at']}: {row['why']}" for row in run["refusals"]]
    for step in run["steps"]:
        held = made.get(step["id"])
        if step.get("holds") is False and step["covers"]:
            why.append(f"{step['covers'][0]}: {step['said']}")
        elif step["state"] == "ok":
            continue
        elif held:
            why.append(f"{', '.join(step['covers'])}: `{shlex.join(held.argv)}` {_failure(held) or step['said']}")
        elif step["id"].startswith(PREFIX) or step["state"] == "failed":  # an invariant, a scope or a number unread
            why.append(f"{step['id']}: answered {step['said']}")
    return run, ran, why or [f"the graph answers {run['verdict']}"]


def _gone(head: dict[str, Any], root: Path) -> list[str]:
    """The not_owed line for a plan whose file the change deleted, or moved: no command is left to run on it."""
    target = str(head["contract"].get("target") or "")
    if not (head.get("graph") or {}).get("digest") or (root / target).is_file():
        return []
    return [f"{GONE}{target}: the file it was for is gone"]


def _failure(step: agentrun.Step) -> str:
    """Why a step does not count, or ""."""
    if not step.ran:
        return f"refused by {step.control}: {step.why}" if step.control else f"did not run: {step.why}"
    last = (step.output.strip().splitlines() or ["no output"])[-1]
    return "" if step.passed else f"failed: {step.why or last[:200]}"


RUNS = ("gate.", PREFIX)  # the obligations this file answers by running something


def _run_check(
    row: dict[str, Any], budget: agentrun.Budget, root: Path, tree: str, ran: Ran
) -> tuple[dict[str, Any], str]:
    """One owed gate, from the graph's run or on what is left of its budget: its record, and why it does not count."""
    where, argv = _command(row["check"])
    step = ran.get((where, *argv)) or budget.run(argv, root / where)
    if not step.ran:
        return {}, _failure(step)
    record = {"schema": CHECK_SCHEMA, "check": row["check"], "tree": tree, "exit_code": step.exit_code}
    record |= {name: getattr(step, name) for name in RUN_FIELDS}
    return {**record, "output": step.output[-OUTPUT_KEPT:]}, _failure(step)


def _changed(root: Path, base: str) -> list[str]:
    try:
        # Without --no-renames a file moved out of a forbidden path is listed only where it landed.
        return sorted(
            {*diff_names(root, "--no-renames", base), *ls_files(root, flags=("--others", "--exclude-standard"))}
        )
    except ValueError as error:
        raise refused(error) from None


def _hold(oid: str, row: dict[str, Any], contract: dict[str, Any], root: Path, tree: str) -> tuple[dict[str, Any], str]:
    """One owed change invariant, judged in this process: its record, and why it does not count or "". It only reads the
    repository, so it asks no permission of the contract."""
    held = microprogram.run(oid, {"root": str(root), "base": contract["base_commit"]})
    record = {"schema": CHECK_SCHEMA, "check": row["check"], "tree": tree, "exit_code": 0 if held.status == "ok" else 1}
    said = held.output or {}
    if len(json.dumps(said)) > OUTPUT_KEPT:  # the paths are in evidence/close.json too; a cut record is no JSON
        said = {**said, "read": len(said["read"])}
    why = "" if held.status == "ok" else f"answered {held.status}: {'; '.join(held.evidence_refs)[:400]}"
    return {**record, "output": json.dumps(said, indent=1)}, why


def _checks(
    head: dict[str, Any], rows: dict[str, dict[str, Any]], root: Path, tree: str
) -> tuple[dict[str, Any], dict[str, dict[str, Any]], list[str]]:
    """The one way a task's checks run, to close it and to reproduce it: its graph first, then each owed gate the graph
    has no command for and each change invariant, all on one budget. The graph's record, one per check that passed, and
    findings."""
    budget = agentrun.Budget(head["contract"])
    run, ran, findings = _run_graph(head, root, budget)
    records: dict[str, dict[str, Any]] = {}
    moved_by = "the graph"
    for oid, row in rows.items() if not findings else ():
        if obligations.tree(root) != tree:
            break
        if oid.startswith(PREFIX):
            record, why = _hold(oid, row, head["contract"], root, tree)
        else:
            record, why = _run_check(row, budget, root, tree, ran)
        moved_by = f"{oid}: `{row['check']}`"
        findings += [f"{moved_by} {why}"] if why else []
        records |= {} if why else {oid: record}
    if obligations.tree(root) != tree:  # every record would be for another tree
        return run, {}, [*findings, f"{moved_by} changed the tree it was checking"]
    return run, records, findings


def _prove(head: dict[str, Any], root: Path, tree: str, stage: Path) -> tuple[list[Path], dict[str, str], list[str]]:
    """Run what the task owes: the record files written to `stage`, the graph run's digests, and findings."""
    task, made = ledger(head), []
    rows = {oid: row for oid, row in obligations.current(task).items() if oid.startswith(RUNS)}
    run, records, findings = _checks(head, rows, root, tree)
    for oid, record in records.items():
        made.append(stage / f"{oid}.json")
        made[-1].write_text(_dump(record), encoding="utf-8")
        obligations.close(task, oid, f"evidence/{oid}.json", at=tree)
    if run:
        made.append(stage / Path(RUN_IN_BUNDLE).name)
        made[-1].write_text(_dump(run), encoding="utf-8")
    return made, {key: run[key] for key in RUN_DIGESTS} if run else {}, findings


def _receipts(
    head: dict[str, Any], paths: list[Path], revision: str, tree: str
) -> tuple[list[Path], list[Path], list[str]]:
    """Code receipts, design receipts and findings. A passing code receipt on this commit closes each acceptance
    check it answers PASS for; a design receipt travels as evidence, since it checks a surface, not the change."""
    code: list[Path] = []
    design: list[Path] = []
    findings: list[str] = []
    checks = {row["check"]: oid for oid, row in obligations.current(ledger(head)).items() if oid.startswith("accept.")}
    for path in paths:
        data = path.read_bytes()
        if problems := verify_any(data):
            findings += [f"{path}: {problem}" for problem in problems]
            continue
        held = json.loads(data)
        if held["kind"] == DESIGN_KIND:
            design.append(path)
            continue
        code.append(path)
        if held.get("verdict") != "PASS":
            continue
        if held.get("head_commit") != revision:
            findings.append(f"{path}: measured on {held.get('head_commit')}, not on {revision}")
            continue
        if problem := policy_problem(held, head):
            findings.append(f"{path}: {problem}; measure it with the `headron verify` line `headron head` prints")
            continue
        for oid in (oid for check, oid in checks.items() if says(held, check)):
            obligations.close(ledger(head), oid, f"receipts/{path.name}", at=tree)
    return code, design, findings


def _unanswered(paths: list[Path]) -> list[str]:
    """Each check that kept a code receipt from closing anything, with its own reason. The receipt travels in the
    bundle, so without this the reader is told only that `contract` is open and not what to fix."""
    receipts = (json.loads(path.read_bytes()) for path in paths)
    rows = (row for held in receipts if held["kind"] != DESIGN_KIND for row in held.get("checks") or [])
    return [f"{row['id']} {row['state']}: {row.get('why', '')}" for row in rows if row["state"] != "PASS"]


def _free(path: Path) -> Path:
    """The path, or the first numbered one beside it: a bundle is never rewritten, and a task may close twice."""
    taken = (path.with_name(f"{path.stem}-{number}{path.suffix}") for number in range(2, 1000))
    return path if not path.exists() else next(one for one in taken if not one.exists())


def _usage(path: Path | None, contract: dict[str, Any], findings: list[str]) -> dict[str, int]:
    """The model host's report of what the task spent, held to the contract's reported axes; {} with none given.

    A report that cannot be read is refused; one over a ceiling is a finding, so nothing is packed."""
    if path is None:
        return {}
    try:
        usage = json.loads(path.read_bytes())
    except (OSError, ValueError) as error:
        raise refused(f"--usage {path}: {error}") from None
    verdict = agenteffects.usage_verdict(contract, usage)
    if not verdict.allowed:
        if not isinstance(usage, dict) or not usage or set(usage) - set(agentvocab.REPORTED_BUDGETS):
            raise refused(f"--usage {path}: {verdict.reason}")
        findings.append(f"usage: {verdict.reason}")
    return usage


def close(args: argparse.Namespace, root: Path) -> tuple[Path, list[str]]:
    """Pack the `.ron` that answers a `.head`: the bundle's path, and findings. On a finding nothing is packed."""
    head = read_head(args.path)
    tree, revision, base = obligations.tree(root), _commit(root, "HEAD"), head["contract"]["base_commit"]
    if tree.endswith("+dirty"):
        raise refused("the tree has uncommitted or untracked files, and no evidence covers it: commit or ignore them")
    if _policy_moved(head, root):
        raise refused(POLICY_MOVED)
    if problem := _program_moved(head):
        raise refused(problem)
    owed = obligations.extract(ledger(head), args.path, root)
    changed = _changed(root, base)
    scope = agentpolicy.scope_verdict(head["contract"], changed)
    findings = [f"no gate resolves: {gap}" for gap in owed["gaps"]] + ([] if scope.allowed else [scope.reason])
    usage = _usage(args.usage, head["contract"], findings)
    out = args.out or _free(headron_home() / "tasks" / f"{ledger(head)}-{tree[:8]}.ron")
    if findings:
        return out, findings
    with tempfile.TemporaryDirectory() as scratch:
        stage = Path(scratch)
        made, run, findings = _prove(head, root, tree, stage) if args.run else ([], {}, [])
        code, design, more = _receipts(head, args.receipt, revision, tree)
        if findings := findings + more:
            return out, findings
        body = {"schema": CLOSE_SCHEMA, "head_id": head["head_id"], "revision": revision}
        body |= {"changed": changed, "not_owed": [*owed["not_owed"], *_gone(head, root)]}
        body |= {"parts": _parts(root, base, changed)} | ({"run": run} if run else {})
        body |= {"usage": usage} if usage else {}
        texts = {HEAD_IN_BUNDLE: text_of(args.path), CLOSE_IN_BUNDLE: _dump(body)}
        if args.claim:
            texts[CLAIMS_IN_BUNDLE] = _dump({**NO_CLAIM, "says": args.claim})
        for name, text in texts.items():
            made.append(stage / Path(name).name)
            made[-1].write_text(text, encoding="utf-8")
        return out, ronbundle.pack(ledger(head), out, code, [*made, *design, *args.evidence], args.key, at=tree)


def reproduce(bundle: Path, root: Path) -> tuple[list[str], list[str]]:
    """Run again, here, what a `.ron` says ran: the obligations reproduced, and findings.

    What is owed comes from this checkout and the `.head`, never from the bundle's own list, so a writer who left out a
    changed file, a gate or its reason is found, and only a command Headron derives itself is run."""
    contract = ronbundle.verify(bundle)[1]
    answer = answers(bundle, contract)[0] if contract else {}
    if not contract or not answer:
        raise refused(f"{bundle} carries no .head, so there is nothing to work its checks out from")
    if (here := obligations.tree(root)) != contract["tree"]:
        raise refused(
            f"the bundle is for tree {contract['tree'][:12]} and this checkout is {here}: check out its commit"
        )
    if _policy_moved(answer["head"], root):
        raise refused(POLICY_MOVED)
    asked, rows = answer["head"]["contract"], {row["id"]: row for row in contract["obligations"]}
    owed, gaps, not_owed = obligations.owed(asked, root)
    findings = [f"no gate resolves: {gap}" for gap in gaps]
    if _changed(root, asked["base_commit"]) != answer["changed"]:
        findings.append("the changed files are not the ones the bundle lists")
    elif answer["parts"] not in (None, _parts(root, asked["base_commit"], answer["changed"])):
        findings.append("the changed parts and their callers are not the ones the bundle lists")
    if sorted([*not_owed, *_gone(answer["head"], root)]) != sorted(answer["not_owed"]):
        findings.append("the gates with no check here are not the ones the bundle lists")
    findings += [f"{oid} is owed here, and the bundle does not hold it" for oid in owed if oid not in rows]
    if findings:
        return [], findings
    proven = {oid: row for oid, row in owed.items() if oid.startswith(RUNS) and rows[oid]["state"] == "proven"}
    run, records, findings = _checks(answer["head"], proven, root, here) if proven else ({}, {}, [])
    if proven and run.get("program") != (answer["run"] or {}).get("program"):
        findings.append("the graph compiled here is not the one the bundle says it ran")
    return [] if findings else list(records), findings


# ---- commands


def _head_text(record: dict[str, Any]) -> str:
    head, said = record["head"], record["head"]["mind"]
    policy = f"   policy {head['policy'][:12]}" if head.get("policy") else ""
    policy = f"   contract {record['contract_id'][:12]}{policy}"
    lines = [f"HEAD {head['task']}  {head['head_id'][:12]}  {record['path']}", f"  {head['contract']['objective']}"]
    lines += [f"  start  {head['contract']['base_commit'][:12]}   agent {said['agent']}, risk {said['risk']}{policy}"]
    lines += [f"  MOVED  {POLICY_MOVED}"] if "policy" in record["moved"] else []
    lines += ["  MOVED  its .headron changed since. Open it again"] if "program" in record["moved"] else []
    lines += [
        f"  read   {row['path']}" + ("  MOVED" if row["path"] in record["moved"] else "") for row in head["context"]
    ]
    lines += [
        f"  {part['role']:<6} {part['path']}:{part['lines'][0]}-{part['lines'][1]}  {part['name']}"
        for part in record["reads"]
        if part["role"] != "here" and part["lines"]
    ]
    lines += [f"  owes   {', '.join(head['owes']['gates'])}", f"  accept {', '.join(head['owes']['checks'])}"]
    lines += [
        f"  keep   {name.removeprefix(PREFIX)}: {INVARIANTS[name.removeprefix(PREFIX)]}"
        for name in owes(head["contract"]).get("invariants", [])
    ]
    if graph := head.get("graph"):
        state = (
            f"{graph['digest'][:12]}, {len(graph['steps'])} commands"
            if graph["digest"]
            else "none until its file exists"
        )
        lines.append(f"  graph  {state}")
    lines += [f"  lesson {lesson['tell']}" for lesson in head["lessons"]]
    receipt = str(Path(record["path"]).with_suffix(".json"))
    # Named in full: a receipt judged under another change class or another base's policy is refused at the close.
    base = f" --base {head['contract']['base_commit'][:12]} --change {head['contract']['change_class']}"
    lines += ["next: do the work and commit it, then", f"  headron verify{base} --receipt {shlex.quote(receipt)}"]
    return "\n".join([*lines, f"  headron ron {shlex.quote(record['path'])} --run --receipt {shlex.quote(receipt)}"])


def head_command(args: argparse.Namespace) -> tuple[dict[str, Any], int]:
    root = _repository(Path.cwd())
    if args.path.suffix == ".head":
        head, path = read_head(args.path), args.path
    else:
        head = open_head(args.path, root)
        path = args.out or headron_home() / "tasks" / f"{ledger(head)}.head"
        if path.suffix != ".head":
            raise refused(f"{path} must end in .head")
        if path.exists():
            raise refused(f"{path} exists, and a .head is never rewritten: name another file with --out")
        path.parent.mkdir(parents=True, exist_ok=True)
        atomicfile.write_text(path, _dump(head))
        _source(head).parent.mkdir(parents=True, exist_ok=True)
        atomicfile.write_text(_source(head), str(args.path.resolve()))
    record = {"mode": "read" if path == args.path else "open", "path": str(path), "head": head}
    record["contract_id"] = agentpolicy.contract_id(head["contract"])
    record["moved"] = moved(head) + (["policy"] if _policy_moved(head, root) else [])
    record["moved"] += ["program"] if _program_moved(head) else []
    record["reads"] = repomap.standing(root, head.get("reads", {}).get("parts", []))
    return record, 1 if record["moved"] else 0


def _ron_text(record: dict[str, Any]) -> str:
    lines = [f"FAIL  {finding}" for finding in record["findings"]]
    if not record["intact"]:
        return "\n".join(lines)
    lines.append(f"RON {record['task']}  {record['standing']}  {record['proven']}/{record['total']}  {record['path']}")
    held = list(record["evidence"].values())
    lines.append("  evidence " + ", ".join(f"{held.count(how)} {how}" for how in KINDS if how in held))
    if "head_id" in record:
        lines.append(f"  answers {record['head_id'][:12]}, contract {record['contract_id'][:12]}")
    elif not record["findings"]:
        lines.append("  UNLINKED  carries no .head, so nothing here says what the task was asked to prove")
    for part in record.get("parts", {}).get("changed", []):
        lines.append(f"  {part['how']:<8} {part['path']}:{part['lines'][0]}-{part['lines'][1]}  {part['name']}")
    for part in record.get("parts", {}).get("callers", []):
        lines.append(f"  calls it {part['path']}:{part['lines'][0]}-{part['lines'][1]}  {part['name']}")
    lines += [f"  no check  {line[:140]}" for line in record.get("not_owed", [])]
    lines += [f"  claim, proves nothing  {said}" for said in record.get("claims", [])]
    if usage := record.get("usage"):
        spent = ", ".join(f"{name} {value}" for name, value in sorted(usage.items()))
        lines.append(f"  spent  {spent}, by the model host's word, within the contract's budget")
    if unreported := record.get("unreported"):
        lines.append(f"  not checked  the cap on {', '.join(unreported)}: the model host reported no spend")
    lines += [f"  open  {oid}: {why}" for oid, why in sorted(record["unbound"].items())]
    lines += [f"  receipt {line[:200]}" for line in record.get("unanswered", [])]
    if still := record.get("open"):
        lines.append(f"next: prove {still['id']} (`{still['check']}`), then close again")
        if "head_id" in record:
            lines.append(f"  headron ron {shlex.quote(str(Path(record['path']) / HEAD_IN_BUNDLE))} --run")
    who = f"signed by {record['signed_by']}" if "signed_by" in record else "signature not checked"
    if word := sum(how in ("ran", "receipt", "supplied") for how in held):
        again = "" if "reproduced" in held else "; --reproduce runs the checks again"
        lines.append(f"  {who}: {word} of {len(held)} rest on the bundle writer's word{again}")
    if said := record.get("attested"):
        key = {True: "another key than the bundle's", False: "the bundle's own key", None: "a key; the bundle has none"}
        lines.append(f"  attested by {said['by']}: ran {len(said['reproduced'])} again; {key[said['other_key']]}")
    if record["standing"] == "proven":
        lines.append("  its checks answered on this tree; that does not make the change right")
    return "\n".join(lines)


def _attest(args: argparse.Namespace, bundle: Path, record: dict[str, Any]) -> None:
    """Write what a proven `.ron` shows as an in-toto Statement, in a signed envelope when a key is named."""
    if record["standing"] != "proven" or "head_id" not in record:
        raise refused("only a proven .ron that carries its .head is attested")
    made: dict[str, Any] | None = taskattest.ron_statement(bundle, record)
    if args.key:
        made, record["findings"] = attest.seal(made, args.key)
    if made:
        atomicfile.write_text(args.attest, _dump(made))


def ron_command(args: argparse.Namespace) -> tuple[dict[str, Any], int]:
    if bool(args.signed_by) != bool(args.trust):
        raise refused("--signed-by and --trust go together")
    if args.attested and not args.signed_by:
        raise refused("--attested takes --signed-by and --trust: who must have signed it")
    if args.attest and args.attest.exists():
        raise refused(f"{args.attest} exists, and an attestation is never rewritten")
    if args.key and args.path.suffix == ".ron" and not args.attest:
        raise refused("--key signs a bundle as it is closed, or an --attest file; a .ron is never changed")
    if args.usage and args.path.suffix != ".head":
        raise refused("--usage is reported when a .head is closed; a .ron is never changed")
    if args.reproduce and args.path.suffix != ".ron":
        raise refused("--reproduce runs a .ron's checks again; closing a .head takes --run")
    path = args.path
    if path.suffix == ".head":
        try:
            path, findings = close(args, _repository(Path.cwd()))
        except obligations.LedgerError as error:
            raise refused(error) from None
        if findings:
            return {"mode": "close", "path": str(path), "intact": False, "findings": findings}, 1
    elif path.suffix != ".ron":
        raise refused(f"{str(path)[:200]!r} is neither a .head to close nor a .ron to verify")
    mode = "verify" if path == args.path else "close"
    record: dict[str, Any] = {"mode": mode, "path": str(path)} | verify(path, obligations.tree() if args.tree else None)
    if mode == "close" and record["standing"] == "open" and (short := _unanswered(args.receipt)):
        record["unanswered"] = short
    if record["intact"] and args.attested and not record["findings"]:
        raw = args.attested.read_bytes()
        record["attested"], record["findings"] = taskattest.ron_attested(
            path, record, raw, args.signed_by, args.trust, args.revoked
        )
    elif record["intact"] and args.signed_by:
        data, signature = (path / ronbundle.MANIFEST).read_bytes(), path / ronbundle.SIGNATURE
        trust = (args.signed_by, args.trust, args.revoked)
        unsigned = ronbundle.verify_detached(data, signature, *trust, ronbundle.NAMESPACE)
        record["findings"] += unsigned
        record |= {} if unsigned else {"signed_by": args.signed_by}
    if record["intact"] and args.reproduce and not record["findings"]:
        done, record["findings"] = reproduce(path, _repository(Path.cwd()))
        record["evidence"] |= dict.fromkeys(done, "reproduced")
    if args.attest and not record["findings"]:
        _attest(args, path, record)
    return record, 1 if record["findings"] else 0 if record["standing"] == "proven" and "head_id" in record else 3


def run(args: argparse.Namespace) -> int:
    """`headron head` and `headron ron`. commands.COMMAND_ROWS declares their arguments."""
    for name in ("path", "out", "key", "trust", "revoked", "attest", "attested", "usage"):
        value = getattr(args, name, None)
        setattr(args, name, Path(value) if value else None)
    if args.path is None:
        raise refused("name a file")
    args.receipt, args.evidence = ([Path(name) for name in getattr(args, kind, [])] for kind in ("receipt", "evidence"))
    record, code = head_command(args) if args.command == "head" else ron_command(args)
    if args.json:
        print(json.dumps({"command": args.command, "schema": 1, **record}, indent=2, ensure_ascii=False))
    else:
        print(_head_text(record) if args.command == "head" else _ron_text(record))
    return code
