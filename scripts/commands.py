#!/usr/bin/env python3
"""What Headron answers, in one place: the parser, the roster, and dispatch to declared instruments.

WHY ITS OWN MODULE (3.7.0). The CLI, the MCP server and any future front end must agree on what
Headron can do. Kept inside atlas.py, the roster was reachable only by parsing help text; here each
reader imports the same parser and the same instrument list, so none of them keeps a copy.

  build_parser()           the argparse tree `headron` answers
  commands(as_json)        every command and instrument, with the sentence that says what it is for
  instruments_on_path()    declared instruments runnable by name, derived from atlas.yaml/instruments
  run_instrument(n, argv)  run one in this process with its own argv; its exit code is returned
  cli_errors()             a command with no help line fails the contract
  command_table()          each subcommand's parser, help line and arguments — the ONE argparse reader
  argparse_reader_errors() a module outside this one reading argparse privates fails the contract
"""

from __future__ import annotations

import argparse
import functools
import json
import re

from atlascore import ROOT, atlas, parsed_python, text_of, tracked
from presentation import MODES, closest


def instruments_on_path() -> dict[str, str]:
    """Declared instruments a user can run by name through this entry point: stem -> what it proves.

    DERIVED FROM atlas.yaml/instruments, never a second list (3.7.0): before this, `enforce`,
    `staleness` and `branchstate` were reachable only as `python scripts/<name>.py` from a checkout,
    so an agent handed `headron` could route and gate but not enforce, land or review drift.
    """
    rows = {}
    for row in (atlas().get("instruments") or {}).values():
        script = str((row or {}).get("script") or "")
        if (
            script.startswith("scripts/")
            and script.endswith(".py")
            and not script.endswith("_test.py")
            and (ROOT / script).is_file()
            and runs_when_executed(text_of(ROOT / script))
        ):
            rows[script.removeprefix("scripts/").removesuffix(".py")] = " ".join(str(row.get("proves") or "").split())
    return rows


_MAIN_GUARD = re.compile(r"""^if __name__ == (["'])__main__\1:[ \t]*(?:#.*)?$""", re.M)


def _inside_triple_quote(prefix: str) -> bool:
    """True when `prefix` may end inside a triple-quoted string; unsure counts as inside (it parses)."""
    return prefix.count('"""') % 2 == 1 or prefix.count("'''") % 2 == 1


def _is_main_guard(test: object) -> bool:
    """`__name__ == "__main__"` either way round. A test that merely MENTIONS `__main__` (`!=`, `in`) runs nothing
    when executed, which is the blind pass this check exists to refuse."""
    import ast

    if not (isinstance(test, ast.Compare) and len(test.ops) == 1 and isinstance(test.ops[0], ast.Eq)):
        return False
    sides = {ast.unparse(test.left), ast.unparse(test.comparators[0])}
    return sides in ({"__name__", "'__main__'"}, {"__name__", '"__main__"'})


@functools.lru_cache(maxsize=512)  # keyed by the source TEXT, so a planted edit is never served stale
def runs_when_executed(source: str) -> bool:
    """A LIBRARY IS NOT AN INSTRUMENT: `headron atlascore` ran a module that only defines, printed nothing and
    exited 0 — a blind run reading as a pass. Runnable: a `__main__` block, or a top-level loop or bare call
    (`main()`, `print()`); `TABLE.update(...)` is setup, not a run."""
    import ast

    # THE COMMON SHAPE ANSWERS WITHOUT A PARSE (3.57.0). MEASURED: every `headron` call, `--version`
    # included, parsed all 69 instrument sources to build its parser — 0.2s of a 0.58s start. A guard at
    # column 0 outside any triple-quoted string is a top-level `if`; any other shape still parses.
    guard = _MAIN_GUARD.search(source)
    if guard and not _inside_triple_quote(source[: guard.start()]):
        return True
    tree = parsed_python(source, "instrument")
    return tree is not None and any(
        isinstance(node, ast.If)
        and _is_main_guard(node.test)
        or isinstance(node, (ast.For, ast.While, ast.With))
        or isinstance(node, ast.Expr)
        and isinstance(node.value, ast.Call)
        and isinstance(node.value.func, ast.Name)
        for node in tree.body
    )


def run_instrument(name: str, argv: list[str]) -> int:
    """Run a declared instrument's own main, in this process, with its own argv."""
    import runpy
    import sys

    saved = sys.argv
    sys.argv = [f"scripts/{name}.py", *argv]
    try:
        runpy.run_path(str(ROOT / "scripts" / f"{name}.py"), run_name="__main__")
    except SystemExit as done:
        if isinstance(done.code, str):  # a refusal's reason: dropped here, it reached the user as a bare 1
            print(done.code, file=sys.stderr)
        return done.code if isinstance(done.code, int) else (0 if done.code is None else 1)
    finally:
        sys.argv = saved
    return 0


def command_table(parser: argparse.ArgumentParser | None = None) -> dict[str, dict]:
    """Each subcommand: its parser, its help line, its arguments (help excluded).

    THE ONE PLACE ARGPARSE INTERNALS ARE READ (3.47.0). argparse has no public way to list a
    subparser's help line or arguments; four modules each reached into the privates, so a stdlib
    change would have broken them one at a time. Every reader calls this instead."""
    parser = parser or build_parser()[0]
    sub = next(a for a in parser._actions if isinstance(a, argparse._SubParsersAction))  # noqa: SLF001
    return {
        c.dest: {
            "parser": sub.choices[c.dest],
            "help": c.help or "",
            "arguments": [a for a in sub.choices[c.dest]._actions if a.dest != "help"],
        }  # noqa: SLF001
        for c in sub._choices_actions
    }  # noqa: SLF001


def argument_bindings(actions: list[argparse.Action]) -> list[dict]:
    """How each argument is spelled in argv, so a client in any language can build a command line."""
    rows = []
    for action in actions:
        many = action.nargs in ("+", "*")
        if not action.option_strings:
            style, flag = "positional_list" if many else "positional", None
        else:
            flag = action.option_strings[-1]
            repeated = isinstance(action, argparse._AppendAction)  # noqa: SLF001
            style = "switch" if action.nargs == 0 else "repeat" if repeated else "list" if many else "value"
        rows.append({"name": action.dest, "flag": flag, "style": style})
    return rows


ARGPARSE_PRIVATE = re.compile(r"\._(?:choices_actions|actions|option_string_actions)\b|_SubParsersAction\b")


def argparse_reader_errors(paths: list | None = None) -> list[str]:
    """Second sighting is a rule: the privates were copied into four modules before command_table."""
    files = paths if paths is not None else [p for p in tracked() if p.suffix == ".py"]
    errors = []
    for path in files:
        path = ROOT / path if not path.is_absolute() else path
        if path.name == "commands.py" or not path.is_file():
            continue
        for number, line in enumerate(text_of(path).splitlines(), 1):
            if ARGPARSE_PRIVATE.search(line):
                errors.append(
                    f"{path.relative_to(ROOT)}:{number} reads argparse internals — call commands.command_table()"
                )
    return errors


def command_roster() -> dict:
    """Every command this entry point answers, with the sentence that says what it is for.

    THE ROSTER A HARNESS, AN MCP SERVER OR A FRONT END READS (3.7.0), so none of them keeps its own
    list of what Headron can do. Records are frozen in tools/headron-commands.schema.json.
    """
    table = command_table()
    rows = [
        {
            "name": name,
            "kind": "command",
            "summary": row["help"],
            "json": any("--json" in a.option_strings for a in row["arguments"]),
            "arguments": [a.option_strings[-1] if a.option_strings else a.dest for a in row["arguments"]],
        }
        for name, row in table.items()
    ]
    rows += [
        {"name": n, "kind": "instrument", "summary": s, "json": False}
        for n, s in sorted(instruments_on_path().items())
        if n not in table
    ]
    return {"schema": "headron-commands/1", "version": atlas().get("version"), "commands": rows}


def commands(as_json: bool) -> int:
    roster = command_roster()
    rows = roster["commands"]
    if as_json:
        print(json.dumps(roster, indent=2))
        return 0
    for row in rows:
        print(f"  {row['name']:<16} {row['kind']:<10} {row['summary'][:96]}")
    print(f"{len(rows)} commands; `headron <command> --help` for one, `headron commands --json` for the record")
    return 0


def cli_errors(parser: argparse.ArgumentParser | None = None) -> list[str]:
    """A command with no help line, or an instrument `headron --help` never names, is one nobody but its
    author can find; a command with no --json and no stated reason is one a program cannot read."""
    parser = parser or build_parser()[0]
    table = command_table(parser)
    return (
        [
            f"command '{name}' has no help line — `headron commands` would list it as a bare name"
            for name, row in table.items()
            if not row["help"].strip()
        ]
        + [
            f"instrument '{name}' runs as `headron {name}` and `headron --help` does not name it (#19)"
            for name in sorted(
                set(instruments_on_path())
                - set(table)
                - set(re.findall(r"[\w-]+", parser.format_help().partition(ROSTER)[2]))
            )
        ]
        + [
            f"command '{name}' takes no --json and COMMAND_ROWS says nothing of why (#16)"
            for name, row in table.items()
            if not any("--json" in a.option_strings for a in row["arguments"]) and not NO_JSON.get(name)
        ]
    )


OUTPUT_SCHEMA = "tools/atlas-output.schema.json"


def output_schema_errors(parser: argparse.ArgumentParser | None = None, schema: dict | None = None) -> list[str]:
    """Every `--json` command has its record frozen in OUTPUT_SCHEMA, and every record id is declared.

    EARNED BY A REVIEW (3.47.0): the documents said every `--json` record was frozen here, and the schema
    held only a minority of the commands that take `--json`; `port`, the command the entry file tells an
    agent to run first, emitted `headron-port/1` against no declaration. Two halves, because an id can ship two
    ways: a command that takes `--json` needs a `$defs/<command>` entry, offered at the top level, that
    pins its id; and a literal `headron-<name>/<n>` id written in an instrument must be the `const` of some
    schema under tools/, so a record emitted outside the command roster is declared somewhere too.
    """
    import re  # noqa: PLC0415

    parser = parser or build_parser()[0]
    tools: dict[str, dict] = {p.name: json.loads(text_of(p)) for p in sorted((ROOT / "tools").glob("*.schema.json"))}
    schema = schema if schema is not None else tools.get(OUTPUT_SCHEMA.rsplit("/", 1)[1], {})
    defs, offered = schema.get("$defs") or {}, {str(r.get("$ref")) for r in schema.get("oneOf") or []}
    roster_ids = {str(((s.get("properties") or {}).get("schema") or {}).get("const")) for s in tools.values()}
    sub = next(a for a in parser._actions if isinstance(a, argparse._SubParsersAction))  # noqa: SLF001
    errors = []
    for name, cmd in sub.choices.items():
        if not any("--json" in a.option_strings for a in cmd._actions) or f"headron-{name}/1" in roster_ids:  # noqa: SLF001
            continue
        props = (defs.get(name) or {}).get("properties") or {}
        pinned = (props.get("command") or {}).get("const") == name or re.fullmatch(
            rf"headron-{re.escape(name)}/\d+", str((props.get("schema") or {}).get("const"))
        )
        if f"#/$defs/{name}" not in offered or not pinned:
            errors.append(
                f"`headron {name} --json` emits a record {OUTPUT_SCHEMA} does not freeze — add $defs/{name} "
                "pinning its id and offer it in the top-level oneOf"
            )
    declared = {
        str(c) for s in tools.values() for c in re.findall(r'"const":\s*"(headron-[a-z-]+/\d+)"', json.dumps(s))
    }
    for path in sorted((ROOT / "scripts").glob("*.py")):
        if path.name.endswith("_test.py"):
            continue
        for rid in sorted(set(re.findall(r"[\"'](headron-[a-z-]+/\d+)[\"']", text_of(path))) - declared):
            errors.append(f"scripts/{path.name} emits record id {rid} that no tools/*.schema.json declares")
    return errors


def _arg(*flags: str, **kw: object) -> tuple[tuple[str, ...], dict]:
    return flags, kw


def forwarded_argv(args: argparse.Namespace, name: str) -> list[str]:
    """A parsed command's flags, back as argv for the script that owns them. Walked from the command's row, so
    a flag declared there cannot be dropped on the way."""
    argv = ["--json"] if getattr(args, "json", False) else []
    for flags, _ in next(row[3] for row in COMMAND_ROWS if row[0] == name):
        value = getattr(args, flags[0].lstrip("-").replace("-", "_"), None)
        argv += [flags[0]] if value is True else [flags[0], str(value)] if value not in (None, False) else []
    return argv


_ON = {"action": "store_true"}
_DISPLAY = tuple(_arg(flag, **_ON, help=desc) for flag, desc in MODES.items())
RUN_BY_NAME = ("slot",)  # handed to its instrument before any parser reads it, so the instrument owns its flags
# EVERY COMMAND, ONE ROW (#26): name, help line, the --json cell, the other arguments. The --json cell
# means one of two things (#16): text that starts "emit" is the flag's help; any other text says WHY the
# command takes no --json. `cli_errors` refuses a command whose parser carries neither.
COMMAND_ROWS: tuple[tuple[str, str, str, tuple], ...] = (
    (
        "commands",
        "every command and instrument, as text or JSON",
        "emit the roster as a JSON record",
        (_arg("--inventory", **_ON, help="emit the installed Core discovery contract as JSON"),),
    ),
    (
        "capabilities",
        "operation ids with their CLI verb and MCP tool, read from tools/operations.json",
        "emit one compact JSON object",
        (),
    ),
    (
        "check",
        "the whole contract",
        "emit every finding with its severity as a record",
        (
            _arg(
                "--fix",
                **_ON,
                help="repair what is MECHANICAL — regenerate drifted blocks, tighten a ratchet to what "
                "the tree costs — then re-check. It never raises a bound and never repairs a decision",
            ),
        ),
    ),
    (
        "slot",
        "run a heavy suite in the one machine-wide slot: BUSY (75) names the holder; `headron slot -- <command>`",
        "not offered: the command's own output is the record",
        (),
    ),
    (
        "verify",
        "every done gate once: PASS, FAIL or NOT RUN, by exit code",
        "emit the verdicts as a record",
        (
            *_DISPLAY,
            _arg("--changed", **_ON, help="only the changed files' own gates, plus the contract"),
            _arg("--fresh", **_ON, help="with --changed, ignore byte-identical local evidence and re-measure"),
            _arg("--base", default=None, help="consumer trees: diff base when origin is missing (ref or commit)"),
            _arg(
                "--change", default=None, help="verify one declared change class, such as source_change or api_change"
            ),
            _arg("--jobs", default=None, help="workers for the read-only gates: a positive integer (default up to 8)"),
            _arg(
                "--receipt", default=None, help="write a receipt to this path; a whole run only, never with --changed"
            ),
        ),
    ),
    (
        "proof",
        "one deterministic agent result: scope, planned gates and measured verdicts when requested",
        "emit the proof record as JSON",
        (
            _arg("path", help="the artifact the agent changed or is about to change"),
            _arg("--task", default="default", help="a key of atlas.yaml/task_profiles"),
            _arg("--change", default="source_change", help="a key of verification_policy/profiles"),
            _arg(
                "--modifier",
                action="append",
                default=[],
                dest="modifiers",
                help="a key of atlas.yaml/risk_modifiers; repeatable, and it only ADDS gates",
            ),
            _arg("--verify", **_ON, help="run the changed-files verifier and attach only its stable verdict evidence"),
        ),
    ),
    (
        "invariants",
        "every hard invariant and the function that enforces it",
        "a violated invariant fails `headron check`, whose --json carries it as a finding",
        (),
    ),
    ("doctor", "local prerequisites; packprobe checks language tools", "emit the environment as a record", ()),
    (
        "init",
        "set up a repository: machine, languages, checks, agent wiring, first run",
        "emit the setup as a record",
        (
            _arg("--dry-run", **_ON, help="preview setup without modifying files or installing hooks"),
            _arg("--no-wiring", **_ON, help="leave agent instructions, settings and Git hooks unchanged"),
            _arg("--no-run", **_ON, help="list the checks without running them"),
        ),
    ),
    (
        "index",
        "regenerate the generated documents (--write) or show the drift",
        "it writes or diffs generated files; the exit code is the verdict",
        (_arg("--write", **_ON),),
    ),
    (
        "learn",
        "the guide, card and tools one language needs, and nothing else",
        "it prints documents for a model to read; `headron route --json` is the record",
        (_arg("language", help="a route (python, go) or a file to route"),),
    ),
    (
        "process",
        "a named process: gates, artifacts, when to stop or escalate",
        "emit the process as a JSON record",
        (_arg("id", nargs="?", default=None, help="a key of atlas.yaml/processes"),),
    ),
    (
        "index-search",
        "search the chunk index; every hit carries its citation",
        "each hit is already a citation line: path, lines, blob and contract version",
        (_arg("query", nargs="+"), _arg("--limit", type=int, default=5)),
    ),
    (
        "slice",
        "the smallest whole-statement slice of a Python file that answers for named symbols",
        "emit the slice record as JSON",
        (
            _arg("path", help="a Python file"),
            _arg("symbols", nargs="+", help="top-level names the slice must answer for; closure brings what they read"),
        ),
    ),
    (
        "find",
        "search: embeddings, prefixes, pointers",
        "emit hits as JSON",
        (
            _arg("query", nargs="+", help="search query, symbol, acronym, or single letter"),
            _arg("--limit", type=int, default=5, help="max hits to return"),
            _arg("--tier", default=None, help="filter by stack tier (frontend, middle, backend, database)"),
            _arg("--shard", default=None, help="filter by architectural shard"),
            _arg("--path", default=None, help="filter by path substring"),
            _arg("--exclude", default=None, help="exclude paths or symbols matching term"),
            _arg("--exact", **_ON, help="only match exact symbols"),
            _arg("--snippet", **_ON, help="include inline code snippet preview"),
            _arg("--line", **_ON, help="emit each hit as a compact single line"),
        ),
    ),
    (
        "do",
        "a pack action for a file (build, test, run); printed unless --run",
        "it prints one command, or runs it and the output is the tool's own",
        (
            _arg("path"),
            _arg("action", nargs="?", default=None, help="a key of atlas.yaml/pack_actions"),
            _arg("--run", **_ON, help="execute it; printing is the default"),
        ),
    ),
    (
        "pick",
        "choose a language along a declared axis",
        "it prints atlas.yaml/language_selection, which is already the structured form",
        (_arg("axis", nargs="?", default=None, help="a key of atlas.yaml/language_selection"),),
    ),
    (
        "decide",
        "a system-design decision: options, when, failure, proof",
        "emit the record as JSON",
        (_arg("id", nargs="?", default=None, help="a key of docs/systems/decisions.yaml"),),
    ),
    (
        "decide-engine",
        "classify a file or command using the compiled decision engine",
        "emit the verdict as a JSON record",
        (
            _arg("target", help="a file path or shell command to classify"),
            _arg("--mode", choices=["file", "command"], default="file", help="classify as file or command"),
        ),
    ),
    (
        "pipeline",
        "one file end to end: ingest, classify, verify, exit",
        "emit the pipeline record as JSON",
        (
            _arg("path", help="a file path to run through the pipeline"),
            _arg("--change", default="source_change", help="the change class"),
        ),
    ),
    (
        "judge",
        "a closed question answered with p: act above the declared bar, else ask",
        "it reads docs/systems/judgments.yaml, which is already the structured form",
        (
            _arg("id", nargs="?", default=None, help="a key of docs/systems/judgments.yaml"),
            _arg("answer", nargs="?", default=None),
            _arg("p", nargs="?", default=None, help="the probability of that answer, 0..1"),
            _arg("--fact", action="append", default=[], help="a declared fact; it forces its answer"),
            _arg("--calibrate", default=None, metavar="TSV", help="score every bar against id/answer/p/pass|fail rows"),
            _arg("--state", default=None, help="the state the student rung answers from; - reads stdin"),
            _arg("--to", default=None, help="where the student bundle is: home | repo | DIR"),
        ),
    ),
    (
        "revise",
        "what rests on a claim, transitively; exit 1 while a refuted claim still carries dependents",
        "emit the schema 1 record of the claim, its standing and every dependent to revise",
        (
            _arg("claim", nargs="?", default=None, help="a key of docs/systems/claims.yaml; none checks them all"),
            _arg("--on", default=None, help="a ref (symbol:mod.name, atlas:a/b, file:path): the claims it rests on"),
        ),
    ),
    (
        "propose",
        "draft a revision for every refuted claim with dependents, outside the tree; it never lands one",
        "emit the schema 1 record of the drafts written, or of the errors a draft still carries (--check)",
        (_arg("--check", default=None, metavar="DRAFT", help="hold one draft to the adaptation proof fields"),),
    ),
    (
        "links",
        "this release's addresses and the commands each companion reads; exit 1 when one is gone",
        "emit the schema 1 record the site build and Headron Desktop read",
        (),
    ),
    (
        "model",
        "which rung answers each judgment, read from the attached student bundle; NOT RUN on a bad sha",
        "emit the schema 1 record Headron Desktop's Model page parses",
        (
            _arg(
                "--to",
                default=None,
                help="home | repo | DIR; default ./.headron/model when attached, else HEADRON_HOME/model",
            ),
        ),
    ),
    (
        "intake",
        "a prompt as a task: file, role, change class, gates, next; or the questions it lacks",
        "emit the task as JSON",
        (
            # OPTIONAL WITH --brief (3.60.0): Headron Desktop hands `headron intake --brief --json` on every turn with no
            # prompt, and the required argument made each of those calls a usage error before any packet was built.
            _arg("prompt", nargs="*", help="the prompt, as the user wrote it; optional with --brief"),
            _arg("--brief", **_ON, help="add the per-turn packet a host injects: file briefs and lessons, in budget"),
        ),
    ),
    # `cmd`, NOT `command`: argparse would overwrite the subcommand name the dispatcher reads (3.27.0).
    (
        "shell",
        "refuse shell whose verdict or effect differs from what its writer reads",
        "emit the verdict as a record",
        (
            _arg("cmd", nargs="*", help="the shell string, exactly as it would run"),
            _arg("--hook", **_ON, help="read a PreToolUse record on stdin; a refusal asks, never denies"),
        ),
    ),
    (
        "delegate",
        "what a handoff to another agent must carry, and why",
        "emit the brief as JSON",
        (_arg("--task", default=None, help="what the delegate is for"),),
    ),
    (
        "handoff",
        "a bounded handoff for one artifact: route, context and acceptance",
        "emit the capsule as JSON",
        (
            _arg("path", help="the artifact the recipient may work on"),
            _arg("--task", default=None, help="the outcome this artifact serves"),
            _arg("--change", default="source_change", help="a declared verification change class"),
        ),
    ),
    (
        "cadence",
        "the time-boxed session as a clock: phases, reserve, expiry rule",
        "emit the schedule as JSON",
        (_arg("--minutes", type=float, default=None, help="scale the declared box to this many minutes"),),
    ),
    (
        "schedtargets",
        "every active scheduled job's target exists on this host",
        "one FAIL or WARN line per job; the exit code is the verdict",
        (
            _arg("--root", default=None, help="a fixture home to sweep instead of the real one"),
            _arg("--platform", default=None, help="darwin or linux; defaults to this host"),
        ),
    ),
    (
        "mind",
        "classify a change, plan verification, route to an agent, or show health",
        "emit the mind API result as JSON",
        (
            _arg("--classify", **_ON, help="classify the given files"),
            _arg("--plan", **_ON, help="generate a verification plan"),
            _arg("--route", **_ON, help="select an authorized agent"),
            _arg("--direct", **_ON, help="synthesize one-shot orchestration directive"),
            _arg("--search", default=None, help="search codebase via fast index"),
            _arg("--micro", default=None, help="run one registered microprogram (`list` names them)"),
            _arg("--health", **_ON, help="show health telemetry"),
            _arg("--receipts", **_ON, help="gather and verify audit receipts over time"),
            _arg("--limit", type=int, default=None, help="maximum receipts to return (1 to 100)"),
            _arg("files", nargs="*", help="files to classify"),
        ),
    ),
    (
        "polyglot",
        "project language fingerprint, cross-boundary contracts and capability plans",
        "emit the polyglot record as JSON",
        (
            _arg("path", nargs="?", default=".", help="project root or file to inspect"),
            _arg("--capabilities", **_ON, help="list available native verification capabilities"),
            _arg("--boundaries", **_ON, help="list discovered cross-language contract boundaries"),
            _arg("--plan", type=int, default=None, help="plan verification for a capability ID (e.g. 200, 220)"),
            _arg(
                "--explain", type=int, default=None, help="explain a capability ID and why it is available or missing"
            ),
        ),
    ),
    (
        "bridge",
        "keyless public sources: discover a provider, retrieve one answer with evidence, read it in pages",
        "emit the bridge record as JSON",
        (
            _arg("--discover", **_ON, help="rank providers against --query and --category; offline"),
            _arg("--retrieve", default=None, help="fetch one operation of this provider, read-only"),
            _arg("--read", default=None, help="page through the stored document with this resource id"),
            _arg("--check", **_ON, help="validate every manifest; offline"),
            _arg("--doctor", **_ON, help="probe every operation live; flags changed schemas"),
            _arg("--provider", default=None, help="the one provider --doctor probes"),
            _arg("--category", default=None, help="the category --discover keeps"),
            _arg("--operation", default=None, help="the operation --retrieve runs; default is the manifest's"),
            _arg("--query", default=None, help="the --discover words, or the value of the operation's query parameter"),
            _arg("--params", default=None, help="the operation's other parameters as a JSON object of strings"),
            _arg("--section", default=None, help="a declared section name or a JSON Pointer for --read"),
            _arg("--offset", type=int, default=None, help="the character --read starts at"),
            _arg("--refresh", **_ON, help="fetch even when the store holds a fresh answer"),
        ),
    ),
    (
        "ask",
        "answer a plain question deterministically from policy, evidence and capabilities",
        "emit the help dispatch record as JSON",
        (
            _arg("query", nargs="?", default="", help="the plain question or Help inquiry to answer"),
            _arg("--root", default=".", help="project root path"),
            _arg("--plan", default="trust", help="plan tier: trust, standard, team, enterprise"),
            _arg("--runtime", default="offline", help="runtime mode: offline, browser, local_driver"),
        ),
    ),
    (
        "sweep",
        "fast semantic sweep of repository tiers, shards, pointers and tunnels",
        "emit the sweep record as JSON",
        (
            _arg("target", nargs="?", default=".", help="target path or directory; defaults to repo root"),
            _arg("--line", **_ON, help="emit as a compact single glyph line"),
        ),
    ),
    (
        "role",
        "what an agent in a role may do, hands back, and when it ends",
        "emit the role as JSON",
        (_arg("name", nargs="?", default=None, help="a key of atlas.yaml/agent_roles"),),
    ),
    (
        "resume",
        "where interrupted work stands, and the one next action",
        "emit the state as JSON",
        (_arg("--line", **_ON, help="one line: branch, uncommitted files, proof and next action"),),
    ),
    (
        "run",
        "run a command or agent here and record what changed while it ran",
        "emit the record as JSON, on stderr after a command because stdout is the command's own",
        (_arg("cmd", nargs=argparse.REMAINDER, help="-- the command; without one, the last recorded run"),),
    ),
    (
        "completion",
        "shell completion for every command, instrument and flag",
        "it always prints a shell script",
        (_arg("shell", choices=["bash", "zsh", "fish"], help="the shell to complete in"),),
    ),
    (
        "steps",
        "ordered plan for one runtime, entry to return",
        "emit the steps as JSON",
        (
            _arg("path"),
            _arg(
                "--runtime",
                default="",
                help="a runtime_entry id (cursor, claude, openai_codex, hermes, ...). Empty: resolve from HEADRON_AGENT / host signals",
            ),
            _arg("--change", default="source_change", help="a key of verification_policy/profiles"),
            _arg(
                "--tier",
                default="mid",
                choices=["small", "mid", "frontier"],
                help="scaffolding for the model's size: small adds a work loop and a scope fence",
            ),
        ),
    ),
    (
        "failures",
        "mistakes agents made here, each with its guard",
        "emit the ledger as JSON",
        (
            _arg(
                "id", nargs="?", default=None, help="a key of atlas.yaml/agent_failure_modes, a file, or an error text"
            ),
            _arg(
                "--for",
                dest="for_",
                default=None,
                help="a file or task: only the shapes most relevant to it, with their tells",
            ),
            _arg("--limit", type=int, default=3, help="how many shapes --for returns"),
            _arg(
                "--match",
                default=None,
                metavar="TEXT",
                help="an error text: the shapes whose declared signature it matches (exit 1 when none does)",
            ),
            _arg(
                "--draft", default=None, help="what just happened: prepares the ledger entry for <id>, writes nothing"
            ),
            _arg(
                "--shown",
                action="append",
                default=None,
                metavar="ID",
                help="a shape a hook just showed an agent: sealed as a field_lesson event (repeatable; exit 2 on an unknown id)",
            ),
            _arg("--route", default=None, help="with --shown: the route of the file the lesson was shown for"),
        ),
    ),
    (
        "successes",
        "the moves that replaced recorded failures: what to do, when, and how to prove it",
        "emit the moves as JSON",
        (
            _arg(
                "id",
                nargs="?",
                default=None,
                help="a key of atlas.yaml/agent_success_patterns, a file, or an error text",
            ),
            _arg("--for", dest="for_", default=None, help="a file or task: only the moves most relevant to it"),
            _arg("--limit", type=int, default=3, help="how many moves --for returns"),
        ),
    ),
    (
        "md",
        "Markdown by class: living capped and reachable, records append-only, generated left alone",
        "one finding per line; the exit code is the verdict",
        (
            _arg("repo", nargs="?", default=None, help="a repository; the caller's own when omitted"),
            _arg("--staged", **_ON, help="the commit gate: a staged record may only grow"),
            _arg("--base", default=None, help="a ref: may this branch have rewritten a record?"),
        ),
    ),
    (
        "landed",
        "is every branch change in the base? Ask before deleting",
        "the exit code is the answer; the rest lists what the base lacks",
        (
            _arg("branch", help="a branch or ref, e.g. origin/feature"),
            _arg("--base", default="origin/main", help="the ref the work should have reached"),
        ),
    ),
    (
        "brainstorm",
        "a strategic brainstorm as a checked record: diverge, pre-mortem, converge, prove",
        "emit the findings as a record",
        (
            _arg("record", nargs="*", help="a brainstorm record (.yaml); with --new, the question"),
            _arg("--new", **_ON, help="print a skeleton record for the question"),
        ),
    ),
    (
        "inspect",
        "read an office or archive file: kind, PASS/FAIL/NOT RUN, findings and a receipt; never extracts",
        "emit the record as JSON",
        (_arg("files", nargs="+", help="one or more .xlsx, .xlsm, .docx, .pptx, .zip or .pdf files"),),
    ),
    (
        "data",
        "read tables from CSV/TSV/JSON/JSONL/Excel/Markdown, check one against a schema, trace a report's numbers, or recompute formulas",
        "emit the record as JSON",
        (
            _arg(
                "action",
                choices=["read", "check", "trace", "calc"],
                help="read tables, check a schema, trace numbers, or recompute Excel formulas",
            ),
            _arg("files", nargs="+", help="data files to read or check; for trace, the report (.md or .txt)"),
            _arg("--schema", help="check: a JSON schema of table, min_rows, columns, extra_columns, sha256"),
            _arg("--source", action="append", help="trace: a data file the report's numbers come from (repeat)"),
            _arg("--formula", help='calc: evaluate one Excel expression, e.g. "=SUM(B2:B9)", against the file'),
            _arg("--limit", type=int, default=20, help="max rows, findings or numbers listed"),
        ),
    ),
    (
        "task",
        "compile, run, resume or inspect a task image: a .headron contract and its gate results on refs/headron/tasks",
        "emit the image state as JSON",
        (
            _arg("action", choices=["compile", "run", "resume", "inspect"], help="what to do with the image"),
            _arg("target", help="a .headron or .json contract; for inspect, a task id"),
            _arg("--execute", **_ON, help="run: run each resolvable gate (default: controls only)"),
        ),
    ),
    (
        "port",
        "route, tier, gates, lessons, next commands for a file or tree",
        "emit the record as JSON",
        (
            _arg("target", nargs="?", default=".", help="a file, a directory, or . for the tree"),
            _arg("--lens", choices=["narrow", "code", "codebase"], help="force the distance; inferred otherwise"),
            _arg(
                "--frame",
                choices=["codebase", "chat", "tree", "model", "agent"],
                default="codebase",
                help="the audience: chat drops commands, model adds routes, agent adds the plug",
            ),
            _arg("--runtime", default=None, help="a runtime_entry id, for --frame agent"),
            *_DISPLAY,
            _arg("--sweep", **_ON, help="perform a fast semantic sweep: tiers, shards, pointers, tunnels"),
            _arg("--hook", **_ON, help="read a PostToolUse record on stdin; answer the edited file's plug"),
            _arg(
                "--guard", **_ON, help="read a PreToolUse record on stdin; ask before a hand edit to a generated file"
            ),
        ),
    ),
    (
        "why",
        "why a rule is asymmetric, from atlas.yaml/asymmetries",
        "it prints atlas.yaml/asymmetries, which is already the structured form",
        (_arg("id", nargs="?", default=None, help="a key of atlas.yaml/asymmetries"),),
    ),
    (
        "gate",
        "the one command a gate runs for a file",
        "emit the resolution as a JSON record",
        (
            _arg("path"),
            _arg("gate", nargs="?", help="a key of atlas.yaml/gate_tools; omit it for every gate the change needs"),
            _arg("--change", default="source_change", help="the change class, when no gate is named"),
        ),
    ),
    (
        "route",
        "pack, card, manifest, lane and the rule that resolved a path",
        "emit the route as a JSON record",
        (_arg("path"),),
    ),
    (
        "compile",
        "a .headron program as the task contract every control reads",
        "it always prints its record as JSON",
        (
            _arg("path", help="a .headron program"),
            _arg(
                "--explain",
                **_ON,
                help="add where each element is decided, the labels it carries and the place it works in",
            ),
            _arg("--labels", **_ON, help="print only the labels this program files under, one per line"),
        ),
    ),
    (
        "plan",
        "the gates a task and change class need for a path",
        "emit the plan as a JSON record",
        (
            _arg("path"),
            _arg("--task", default="default", help="a key of atlas.yaml/task_profiles"),
            _arg("--change", default=None, help="a key of atlas.yaml/verification_policy/profiles"),
            _arg(
                "--modifier",
                action="append",
                default=[],
                dest="modifiers",
                help="a key of atlas.yaml/risk_modifiers; repeatable, and it only ADDS gates",
            ),
            _arg(
                "--headron",
                **_ON,
                help="emit a starter .headron program for this plan — route, profile, change class and "
                "gates as resolved, with the allowances derived from the gate commands and the effects from those "
                "allowances",
            ),
            _arg(
                "--objective",
                default=None,
                help="one sentence: what would make this task DONE. Required by --headron, "
                "because it is the one field nothing in the tree can derive",
            ),
        ),
    ),
)
NO_JSON = {name: why for name, _, why, _ in COMMAND_ROWS if not why.startswith("emit")}


_PARSERS: dict[tuple, tuple] = {}
ROSTER = "Instruments (run by name): "


def build_parser() -> tuple[argparse.ArgumentParser, argparse._SubParsersAction]:
    """The argparse tree, built once per content (3.50.0). MEASURED: one contract run rebuilt it for every
    reader, a few dozen times; every reader only parses or lists it. Keyed on the one value it is built FROM,
    the version; the instrument roster is read when help is asked for (_Parser), never to route a file."""
    key = (atlas().get("version"),)
    if key not in _PARSERS:
        _PARSERS.clear()
        _PARSERS[key] = _built_parser()
    return _PARSERS[key]


def as_typed(argv: list[str]) -> list[str]:
    """`help` and `help X`, the spellings people try first, as the flag every command already answers."""
    if argv[:1] != ["help"]:
        return argv
    return [*argv[1:2], "--help"]


def parsed(parser: argparse.ArgumentParser, argv: list[str]) -> argparse.Namespace:
    """Parse, and refuse an unknown command or flag by naming the nearest one instead of all of them."""
    table = command_table(parser)
    if argv and not argv[0].startswith("-") and argv[0] not in table:
        near = closest(argv[0], [*table, *instruments_on_path()])
        parser.error(f"invalid choice: {argv[0]!r}{near}; `headron commands` lists every one")
    args, extra = parser.parse_known_args(argv)
    if extra:
        flags = [flag for action in table[args.command]["arguments"] for flag in action.option_strings]
        near = closest(next((word for word in extra if word.startswith("-")), ""), flags)
        table[args.command]["parser"].error(f"unrecognized arguments: {' '.join(extra)}{near}")
    return args


class _Parser(argparse.ArgumentParser):
    """`headron --help` names every instrument. MEASURED: finding them reads every instrument's source, 10 ms of a
    150 ms call that prints no help, so the roster is read when help is written, and is never stale."""

    def format_help(self) -> str:
        return f"{super().format_help()}\n{ROSTER}{', '.join(sorted(instruments_on_path()))}\n"


def _built_parser() -> tuple[argparse.ArgumentParser, argparse._SubParsersAction]:
    parser = _Parser(
        prog="headron",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        description="""Headron / Independent verification

  Get started    doctor   init    port
  Plan changes   route    gate    plan
  Check work     enforce  verify  ci
  Review proof   proof    receipt failures

Run headron commands for the full inventory or headron COMMAND --help.""",
    )
    parser.add_argument("-V", "--version", action="version", version=f"headron {atlas().get('version')}")
    sub = parser.add_subparsers(dest="command", required=True, metavar="COMMAND", parser_class=argparse.ArgumentParser)
    for name, help_line, json_cell, args in COMMAND_ROWS:
        command = sub.add_parser(name, help=help_line)
        for flags, kw in args + ((_arg("--json", **_ON, help=json_cell),) if name not in NO_JSON else ()):
            command.add_argument(*flags, **kw)
    return parser, sub
