"""Atlas router + repository contract.

Design (0.9.7): atlas.yaml is the single source of truth. Every list below is
read from it, every document section that restates it is generated from it, and
every count the contract resolves is printed, so a clean pass is always legible.
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Any, cast

import dirscope
from agentpolicy import action_command, command_verdict, gate_command, process_record, required_gates
from atlascore import ROOT, atlas, label_for, operating_card, route_for, route_with_evidence, strict_yaml, text_of
from boundedinput import fault, one_of, routed
from capability_catalog import answer, core_inventory
from commands import (
    RUN_BY_NAME,
    as_typed,
    build_parser,
    command_roster,
    commands,
    forwarded_argv,
    instruments_on_path,
    parsed,
    run_instrument,
)
from dirscope import PRECEDENCE_IMPLEMENTED
from gateplace import gate_record, operating_card_ref, pasteable, plan_record
from headronlang import compile_command, plan_program
from knowledge import decide, pick, why
from presentation import clear_progress, safe_streams
from verifyinputs import caller_tree


def gate(path_value: str, gate_name: str | None, as_json: bool, change: str = "source_change") -> int:
    """Print the command alone. 0 answered, 2 not. No gate named: every gate the change needs (3.3.0)."""
    if gate_name is None:
        rs = [gate_record(path_value, g) for g in required_gates({"change_class": change})]
        print(json.dumps(rs, indent=2)) if as_json else None
        for n, r in enumerate([] if as_json else rs, 1):
            print(f"{n}. {r['gate']}: " + (pasteable(r) if r["argv"] else f"{r['state']} — {r['why']}"))
        return 0 if all(r["state"] in __import__("agents").ANSWERED for r in rs) else 2
    record = gate_record(path_value, gate_name)
    if as_json:
        print(json.dumps(record, indent=2))
    elif record["argv"]:
        print(pasteable(record))
    else:
        print(f"{record['state']}: {record['why']}")
    return __import__("agents").gate_answer(record)


def route_record(path_value: str) -> dict:
    """The route as DATA. An agent parsing printed lines re-implements the router by regex."""
    language, rule, evidence = route_with_evidence(path_value)
    record: dict[str, object] = {
        "schema": 1, "command": "route", "path": path_value,
        "route": language, "resolved_by": rule, "evidence": evidence,
        # THE THIRD AXIS. `route` says what LANGUAGE a file is and the change class says what PROOF
        # it needs; neither says anything about the PLACE — and `allowed_paths` in every task
        # contract has always been written in places. `headron route scripts` answered `none`.
        "scope": dirscope.scope_record(path_value),
        # WHAT THIS ROUTER DOES NOT DECIDE. atlas.yaml declares six precedence rules and this
        # implementation resolves two; the other four belong to the caller — an explicit override,
        # a project manifest, an issue label, a generic fallback. Until 2.12.0 a consumer had no
        # way to learn that from the record, so it could read `resolved_by: artifact_extension` and
        # never know a manifest rule ABOVE it was never consulted. A silently skipped precedence
        # level is the same defect as a silently skipped test.
        "precedence": [
            {"rule": name, "resolved_here": name in PRECEDENCE_IMPLEMENTED}
            for name in ((atlas().get("routing_policy") or {}).get("precedence") or [])],
    }
    if not language:
        return record
    base = ROOT / "languages" / language
    manifest = cast("dict[str, Any]", strict_yaml(text_of(base / "tools.yaml"), str(base / "tools.yaml")) if (base / "tools.yaml").exists() else {})
    record.update({
        "guide": f"languages/{language}/README.md",
        "operating_card": operating_card_ref(language),
        "tool_manifest": f"languages/{language}/tools.yaml",
        "manifest_present": bool(manifest),
        "authority": (manifest or {}).get("authority", {}),
        # WHICH CLAIM EACH TOOL SUPPORTS. A flat map of roles invites the reading that a green
        # compiler answers for behaviour; this splits it, and the classes with NO tool are the
        # half worth printing — they say what this pack cannot answer rather than implying it can.
        "authority_by_class": {
            name: {role: (manifest or {}).get("authority", {}).get(role)
                   for role in (spec or {}).get("roles") or []}
            for name, spec in (atlas().get("authority_classes") or {}).items()},
        "authority_gaps": {
            name: str((spec or {}).get("closed_by"))
            for name, spec in (atlas().get("authority_classes") or {}).items()
            if not ((spec or {}).get("roles") or [])},
        "default_tools": ((manifest or {}).get("policy") or {}).get("default_tools", []),
        "label": label_for(language),
        "branch_lane": f"lang/{language}/<topic>",
        "worktree": f"../headron-software-wt/{language.replace('/', '-')}-<topic>",
        "runtime": "models/vscode/README.md",
        "mcp": "integrations/MCP-LANGUAGE-MATRIX.md",
        "operations": "docs/wiki/LANGUAGE-OPERATIONS.md",
        "verification": "docs/VERIFY.md",
    })
    record["lessons"] = __import__("knowledge").lessons_for(path_value)
    return record


def route(path_value: str, as_json: bool = False) -> int:
    record = route_record(path_value)
    if as_json:
        print(json.dumps(record, indent=2, sort_keys=False))
        return 0 if record["route"] else 2
    if not record["route"]:
        print(f"no Atlas route for {path_value}")
        print(f"why: {record['evidence']}")
        return 2
    language = record["route"]
    manifest = str(record["tool_manifest"])
    if not record["manifest_present"]:
        manifest += " (MISSING — generic tool policy applies; see tools/README.md)"
    print(f"language/domain: {language}")
    print(f"resolved by: {record['resolved_by']}")
    caller = [p["rule"] for p in record["precedence"] if not p["resolved_here"]]
    print(f"resolved by the CALLER, not here: {', '.join(caller)}")
    print(f"evidence: {record['evidence']}")
    print(f"guide: {record['guide']}")
    print(f"operating card: {record['operating_card'].split('#')[0]} (section: Operating card)")
    print(f"tool manifest: {manifest}")
    for name, tools in (record.get("authority_by_class") or {}).items():
        named = ", ".join(f"{r}={v}" for r, v in tools.items() if v)
        print(f"authority [{name}]: {named or 'none declared by this pack'}")
    for name, closer in (record.get("authority_gaps") or {}).items():
        print(f"NOT answered by any tool in this pack [{name}]: {closer}")
    print(f"runtime: {record['runtime']}")
    print(f"mcp: {record['mcp']} -> use only the justified profile")
    print(f"operations: {record['operations']}")
    print(f"issue label: {record['label']}")
    print(f"work branch: {record['branch_lane']} (temporary; merge to main)")
    print(f"worktree: {record['worktree']}")
    print(f"verify: {record['verification']}")
    __import__("knowledge").print_lessons(path_value)
    return 0


def plan(path_value: str, task: str, change: str | None, as_json: bool = False,
         modifiers: list[str] | None = None, as_headron: bool = False,
         objective: str | None = None) -> int:
    language = routed(path_value, route_for(path_value))
    profiles = atlas().get("task_profiles") or {}
    gates = (atlas().get("verification_policy") or {}).get("profiles") or {}
    tiers = (atlas().get("verification_policy") or {}).get("tiers") or {}
    one_of("task profile", task, profiles)
    record = plan_record(path_value, language, task, change, modifiers)
    if as_headron:
        text, refusal = plan_program(record, objective, change)
        print(refusal if refusal else text, end="" if text else "\n")
        return 2 if refusal else 0
    if as_json:
        print(json.dumps(record, indent=2, sort_keys=False))
        return 0
    return plan_text(record, language, task, change, modifiers, gates, tiers)


def plan_text(record: dict, language: str, task: str, change: str | None,
              modifiers: list[str] | None, gates: dict, tiers: dict) -> int:
    """The same record, rendered. A reader gets prose; a consumer gets the record."""
    print(f"language/domain: {language}")
    print(f"guide: {record['guide']}")
    print(f"operating card: {record['operating_card'].split('#')[0]} (section: Operating card)")
    print(f"tool manifest: {record['tool_manifest']}")
    print(f"task: {task}")
    print("tools:")
    for tool in record["tools"]:
        print(f"- {tool}")
    if change:
        floor = set((gates.get(change) or {}).get("required") or [])
        print(f"required gates ({change}" + (f" + {', '.join(modifiers or [])}" if modifiers else "") + "):")
        for gate in record["required_gates"] or []:
            argv, why = gate_command(language, gate)
            source = "class" if gate in floor else "task or modifier"
            print(f"- {gate} [{source}] -> " + (" ".join(argv) if argv else f"NOT RUNNABLE HERE ({why})"))
        offered = [n for n, applies in record["risk_modifier_catalog"].items()
                   if applies == change and n not in (modifiers or [])]
        if offered:
            print("risk modifiers available for this class: " + ", ".join(sorted(offered)))
    else:
        print("required gates: pass --change <" + "|".join(record["change_classes"]) + ">")
    print("verification tiers: " + " -> ".join(record["verification_tiers"])
          if record["verification_tiers"] else "verification tiers: none declared in atlas.yaml")
    print(f"verification: {record['verification']} + applicable native language checks")
    print(f"branch/worktree: {record['branch_policy']}")
    return 0


def proof(path_value: str, task: str, change: str, modifiers: list[str], measure: bool, as_json: bool) -> int:
    from workflow_runner import proof_record  # noqa: PLC0415 — runs gates through verify, read only by this verb

    record, code = proof_record(path_value, task, change, modifiers, measure)
    if as_json:
        print(json.dumps(record, indent=2, sort_keys=False))
    else:
        print(f"verdict: {record['verdict']}")
        print(f"route: {record['route']}")
        print("planned gates: " + ", ".join(record["required_gates"]))
        for row in record["verification"]["rows"]:
            print(f"{row['verdict']:<8} {row['id']}: {row['why']}")
            if row["argv"]:
                print("         command: " + json.dumps(row["argv"]))
    return code


def learn(language: str) -> int:
    """Turn an operating card into the seven-pass mastery loop."""
    target = language if operating_card(language) is not None else route_for(language)
    card = operating_card(target) if target else None
    if card is None or target is None:
        print(f"no operating card for {language}")
        return 2
    def field(name: str) -> str:
        m = re.search(rf"\*\*{name}:\*\*\s*(.+)", card)
        return m.group(1).strip() if m else "(not on the card)"
    manifest_path = ROOT / "languages" / target / "tools.yaml"
    tools = cast("dict[str, Any]", strict_yaml(text_of(manifest_path), str(manifest_path)) if manifest_path.exists() else {})
    raw_auth = tools.get("authority", {})
    # A role may declare several tools that are needed TOGETHER; render it as such.
    auth = {k: " + ".join(str(i) for i in v) if isinstance(v, list) else v for k, v in raw_auth.items()}
    verify = (tools.get("provenance") or {}).get("verify") or []
    print(f"language: {target}")
    print(f"card: {operating_card_ref(target).split('#')[0]} (section: Operating card)")
    print(f"fast path: {field('Fast path')}")
    print(f"native authority: {field('Native authority')}")
    print(f"research: {field('Research')}")
    print("mastery loop (one pass each, record the lesson at the end):")
    steps = [
        ("read reference", f"docs {auth.get('docs', '(none)')}"),
        ("trace real code", f"research {auth.get('research', '(none)')}"),
        ("reproduce a tiny example", f"run with {auth.get('compiler_or_runtime', '(none)')}"),
        ("modify it", f"format with {auth.get('formatter', 'none')}; language server {auth.get('lsp', 'none')}"),
        ("break it on purpose", f"tests {auth.get('test', 'none')}; fuzz {auth.get('fuzz', 'none')}"),
        ("verify", f"security {auth.get('security', 'none')}; debugger {auth.get('debugger', 'none')}"),
        ("benchmark", f"profiler {auth.get('profiler', 'none')}"),
        ("record the lesson", "one fact per note; a measured number beats a summary"),
    ]
    for i, (step, how) in enumerate(steps, 1):
        print(f"  {i}. {step}: {how}")
    if verify:
        print("confirm before relying on: " + ", ".join(verify))
    print(f"avoid: {field('Avoid')}")
    __import__("knowledge").print_lessons(f"{target} {field('Avoid')}")
    return 0


def do(path_value: str, action: str | None, execute: bool) -> int:
    """`atlas do <file> <action>` — the pack's own tool, resolved and PRINTED before it is run.

    Printing is the default and running is opt-in, because this resolves a command from a
    declaration and the reader should see which one before it touches their tree.
    """
    language = routed(path_value, route_for(path_value))
    actions = atlas().get("pack_actions") or {}
    if action is None:
        print(f"{path_value} -> {language}")
        for name in sorted(actions):
            argv, why_not = action_command(language, name, path_value)
            print(f"  {name:<9} " + (" ".join(argv) if argv else f"unavailable — {why_not}"))
        return 0
    argv, reason = action_command(language, action, path_value)
    if argv is None:
        print(f"cannot run '{action}' for {language}: {reason}")
        return 2
    verdict = command_verdict({"allowed_commands": [argv[0].rsplit("/", 1)[-1]]}, argv)
    if not verdict.allowed:
        print(f"refused by the declared floor [{verdict.control}]: {verdict.reason}")
        return 2
    print(f"{language} {action} ({reason}): {' '.join(argv)}")
    if not execute:
        print("not run — add --run to execute it")
        return 0
    # The caller's cwd: the path was typed relative to it, and ROOT is the atlas, not the tree acted on.
    return subprocess.run(argv, cwd=Path.cwd(), check=False, timeout=600).returncode

def process(name: str | None, as_json: bool) -> int:
    """`atlas process <id>` — the external reference for a named process."""
    registry = atlas().get("processes") or {}
    if name is None:
        if as_json:
            print(json.dumps({"schema": 1, "command": "process_index", "atlas_version": str(atlas().get("version")),
                              "processes": [{"id": key, "task_profile": spec.get("task_profile"),
                                             "change_class": spec.get("change_class"), "returns": spec.get("returns")}
                                            for key, spec in sorted(registry.items())]}, indent=2))
            return 0
        for key, spec in sorted(registry.items()):
            print(f"{key:<20} profile {spec.get('task_profile'):<18} class {spec.get('change_class')}")
        print(f"{len(registry)} processes; `atlas process <id> --json` for one")
        return 0
    record = process_record(one_of("process", name, sorted(registry)))
    if as_json:
        print(json.dumps(record, indent=2, sort_keys=False))
        return 0
    print(f"process: {record['process']} (atlas {record['atlas_version']})")
    print(f"task profile: {record['task_profile']} -> {', '.join(record['tools'])}")
    print(f"change class: {record['change_class']}")
    for step in record["sequence"]:
        print(f"  {step['step']:<14} {step['means']}")
    print("required gates: " + ", ".join(record["required_gates"]))
    print("artifacts: " + ", ".join(record["artifacts"]))
    print("STOP when: " + ", ".join(record["stop_when"]))
    print("ESCALATE when: " + ", ".join(record["escalate_when"]))
    print("RETURNS: " + str((atlas().get("processes") or {}).get(record.get("id") or record.get("process"), {}).get("returns", "")))
    print(f"task contract schema: {record['task_contract_schema']}")
    return 0


def name_other_checkout(command: str) -> None:
    """Say on stderr that the code running is not the checkout the caller stands in.

    SIGHTED: HEADRON_ROOT, exported once for a machine, decides whose code the installed CLI runs, so a branch was
    timed and tested against the main checkout and its result read as the branch's. `verify` and `resume` enter
    the caller's branch themselves. Two stat calls a directory: every command pays this."""
    here = Path.cwd()
    tree = next((d for d in (here, *here.parents) if (d / "atlas.yaml").is_file()), None)
    if tree in (None, ROOT) or command in ("verify", "resume") or not (tree / "scripts" / "atlas.py").is_file():
        return
    print(f"note: {ROOT} ran this, not {tree}; for this checkout run `python scripts/atlas.py`", file=sys.stderr)


def main(argv: list[str] | None=None) -> int:
    safe_streams()
    name_other_checkout(next(iter(sys.argv[1:] if argv is None else argv), ""))
    try:
        return _run(argv)
    except Exception as error:  # a declared refusal or an unreadable input is an answer; a defect stays a crash
        said = str(error) if isinstance(error, ValueError) and str(error).startswith("REFUSED: ") else None
        if said is None and (why := fault(error)):
            said = f"REFUSED: {why}"
        if said is None:
            raise
        print(said, file=sys.stderr)
        return 2
    finally:
        clear_progress()


def _run(argv: list[str] | None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    parser, sub = build_parser()
    argv = as_typed(argv)
    if argv and (argv[0] in RUN_BY_NAME or argv[0] not in sub.choices and argv[0] in instruments_on_path()):
        return run_instrument(argv[0], argv[1:])
    args = parsed(parser, argv)
    if args.command == "capabilities":
        return answer(args.json)
    if args.command == "commands":
        if args.inventory:
            from microprogram import registry_rows
            print(json.dumps(core_inventory(command_roster(), registry_rows()), indent=2))
            return 0
        return commands(args.json)
    if args.command in ("verify", "resume"):
        from branchstate import _own_checkout  # noqa: PLC0415
        from consumergates import enter_lane  # noqa: PLC0415
        verifies = args.command == "verify"
        vargv = forwarded_argv(args, "verify") if verifies else argv
        caller_tree()
        lane = _own_checkout()
        if lane is not None:  # a branch proves itself with its own gates and policy, never the installed tree's
            enter_lane(lane, "verify.py" if verifies else "atlas.py", vargv)
        if verifies:
            from verify import main as verify_main  # noqa: PLC0415
            return verify_main(vargv)
    if args.command == "proof":
        return proof(args.path, args.task, args.change, args.modifiers, args.verify, args.json)
    if args.command == "init":
        from onboard import main as init_main

        return init_main(args)
    if args.command == "learn":
        return learn(args.language)
    if args.command == "do":
        return do(args.path, args.action, args.run)
    if args.command == "pick":
        return pick(args.axis)
    if args.command == "why":
        return why(args.id)
    if args.command == "decide":
        return decide(args.id, args.json)
    if args.command == "decide-engine":
        from decide_cli import decide_engine  # noqa: PLC0415
        return decide_engine(args.target, args.mode, args.json)
    if args.command == "pipeline":
        from decide_cli import run_pipeline_cmd  # noqa: PLC0415
        return run_pipeline_cmd(args.path, args.change, args.json)
    from knowledgecli import COMMANDS  # noqa: PLC0415
    if args.command in COMMANDS:
        return COMMANDS[args.command](args)
    if args.command == "process":
        return process(args.id, args.json)
    if args.command == "compile":
        if getattr(args, "graph", False):  # the option exists only where the part that answers it does
            return __import__("extension").load("parts").graph(args.path)
        return compile_command(args.path, args.labels, args.explain, args.plan)
    if args.command == "route":
        return route(args.path, args.json)
    if args.command == "gate":
        return gate(args.path, args.gate, args.json, args.change)
    return plan(args.path, args.task, args.change, args.json, args.modifiers, args.headron, args.objective)


if __name__ == "__main__":
    raise SystemExit(main())
