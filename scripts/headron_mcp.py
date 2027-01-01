#!/usr/bin/env python3
"""Headron as an MCP server: the same commands `headron` answers, offered as tools over stdio.

The generic tool runs the same commands as the CLI. Typed tools derive their schemas from its parser.

THE TYPED TOOLS (3.60.0) are the questions an agent asks before it edits a file (`brief_file`,
`route_context`, `get_file_gate`, `plan_file_steps`, `search_failures`, `search_practices`, `list_file_gates`;
the verbs `port`, `route`, `gate`, `steps`, `failures`, `successes`, `proof`), each a named tool with a schema
read off its verb's parser (`FEATURED`). Names before 3.66.0 still call (`RENAMED`). They are the same verbs with the arguments renamed to public names, `--json` forced,
paths checked and resolved against the client's directory, and the resolution echoed back. A verb not in
`FEATURED` is not callable by name; the `headron` tool still takes its argv.

THE MCP ROUTE IS READ-ONLY BY CONSTRUCTION. Flags that write (`--write`, `--run`, `--fix`) and flags
that run declared verification (`proof --verify`) never appear in a tool's schema and are refused if
sent; instruments (which include landing and pushing) are not offered at all. A client cannot set them
wrongly because it cannot set them.

Transport: newline-delimited JSON-RPC 2.0 on stdin/stdout. Calls run in a bounded child process.
Results carry the exit verdict and a record or text.

  python scripts/headron_mcp.py                 serve on stdio
  python scripts/headron_mcp.py --check         speak the protocol to itself once; the exit code is the verdict
  claude mcp add headron -e HEADRON_ROOT=<atlas> -- headron-mcp    register an installed copy with Claude Code
  Uses HEADRON_ROOT (atlas) and HEADRON_CLIENT_DIR (project working directory).
"""

from __future__ import annotations

import argparse
import concurrent.futures
import contextlib
import json
import os
import selectors
import signal
import subprocess
import sys
import threading
import time
import traceback
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from typing import Any

import agents
import extension
import gaterunner
import mcp_apps
import mcp_bridge
import resilience
import untrusted
from atlascore import ROOT, atlas
from commands import command_table
from mcp_resources import read as _read_resource
from mcp_resources import resources as _list_resources
from mcp_tools import FEATURED, MIND_API, RENAMED, TOOL, UNOFFERED
from mind_verifier import NoRedirect as _NoRedirect
from mind_verifier import hosted_config as _hosted_mind_config
from mind_verifier import url_refusal as _url_refusal
from mind_verifier import verify_key as _verify_mind_key

# THE WRITES THIS ROUTE MAKES (3.51.0) are outside the tree: a heartbeat in the agent registry, so a
# client that runs only this server is still counted, and a paired device's renewed token (mcp_apps.py).
# Both fail open: a missed beat or a refused renewal never fails a local call.
CLIENT: dict[str, str | None] = {"name": None}
_OMIT_ENV = ("HEADRON_MIND_KEY", "HEADRON_MIND_TOKEN")


def _beat(ended: bool = False) -> None:
    """A heartbeat, or the session's end at stdin EOF. A client that never named itself is not beaten.

    UNNAMED IS A PROBE (3.54.0): 110 of 117 registry records were `mcp-client` in /private/tmp, 108 of
    them under a second old — the in-process `--check` and test spawns, never a client. The protocol
    makes `clientInfo` required, so a real client always names itself and nothing is lost by this.
    """
    if not CLIENT["name"]:
        return
    try:
        (agents.end if ended else agents.beat)(CLIENT["name"], f"mcp-{os.getpid()}", "mcp", os.getcwd())
    except (agents.BeatError, OSError) as exc:
        print(f"headron-mcp: no beat recorded: {exc}", file=sys.stderr)


MUTATING = {"--write", "--run", "--fix", "--shown"}  # the safe route is incapable of these, not flagged against them
READ_ONLY_EXCLUDED_OPTIONS = {"proof": {"--verify": "it runs declared verification; use the CLI, not read-only MCP"}}
TIMEOUT = 600
GRACE = 2  # seconds a timed-out child gets to stop the gate it started, before SIGKILL
MAX_OUTPUT = 1 << 20
MAX_RPC_BYTES = 1 << 20
# Hints for a client's UI only — a client must treat them as untrusted, so the guarantee stays the construction.
ANNOTATIONS = {"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True, "openWorldHint": False}


def offered() -> list[str]:
    """Every CLI verb this route offers: the command table, less the verbs that run their own argv.

    HEADRON_MCP_VERBS (comma list) narrows that set for one agent. It can only restrict: a name the route
    does not offer is an error, not a silent drop, so a typo never widens nor hides a verb unnoticed.
    """
    verbs = [c for c in command_table() if c not in UNOFFERED]
    granted = os.environ.get("HEADRON_MCP_VERBS")
    if granted is None:
        return verbs
    wanted = [v.strip() for v in granted.split(",") if v.strip()]
    unknown = [v for v in wanted if v not in verbs]
    if unknown:
        raise ValueError(f"HEADRON_MCP_VERBS names verbs this route does not offer: {', '.join(unknown)}")
    return [v for v in verbs if v in wanted]


def _arguments(command: str) -> list[argparse.Action]:
    excluded = MUTATING | set(READ_ONLY_EXCLUDED_OPTIONS.get(command, {}))
    return [a for a in command_table()[command]["arguments"] if not (set(a.option_strings) & excluded)]


def _schema(command: str) -> dict:
    """A JSON Schema for one command's offered arguments."""
    return arguments_schema(_arguments(command))


def arguments_schema(actions: list[argparse.Action]) -> dict:
    """A JSON Schema for a command's arguments, read off argparse — never typed twice."""
    props, required = {}, []
    for action in actions:
        if isinstance(action, argparse._StoreTrueAction):  # noqa: SLF001
            kind = {"type": "boolean"}
        elif action.nargs in ("+", "*") or isinstance(action, argparse._AppendAction):  # noqa: SLF001
            kind = {"type": "array", "items": {"type": "string"}}
        else:
            kind = {"type": {int: "integer", float: "number"}.get(action.type, "string")}
        kind |= {"enum": list(action.choices)} if action.choices else {}
        kind |= {"default": action.default} if action.default not in (None, False, [], argparse.SUPPRESS) else {}
        props[action.dest] = {**kind, "description": action.help or action.dest}
        if not action.option_strings and action.nargs not in ("?", "*"):
            required.append(action.dest)
    return {"type": "object", "properties": props, "required": required, "additionalProperties": False}


def _mind_api_schema(name: str) -> dict:
    """Schema for a Mind API tool: simple arguments, no CLI parser to read off."""
    spec = MIND_API[name]
    props = {}
    for public, dest in spec["args"].items():
        if public == "files":
            props[public] = {"type": "array", "items": {"type": "string"}, "description": "File paths to process"}
        elif public == "limit":
            props[public] = {
                "type": "integer",
                "minimum": 1,
                "maximum": 100,
                "description": "Maximum receipts to return; local default is 20.",
            }
        elif public == "query":
            props[public] = {"type": "string", "description": "Symbol, path fragment or phrase to find"}
        else:
            props[public] = {"type": "string", "description": dest}
    return {"type": "object", "properties": props, "required": spec["required"], "additionalProperties": False}


def _generic_schema() -> dict:
    return {
        "type": "object",
        "properties": {
            "argv": {"type": "array", "items": {"type": "string"}, "minItems": 1},
            "batch": {
                "type": "array",
                "minItems": 1,
                "maxItems": 8,
                "items": {"type": "array", "items": {"type": "string"}, "minItems": 1},
            },
            "parallel": {
                "type": "boolean",
                "default": False,
                "description": "Run a validated read-only batch concurrently; defaults to ordered execution.",
            },
        },
        "additionalProperties": False,
    }


def tools() -> list[dict]:
    """THE GENERIC TOOL, TYPED FEATURED TOOLS, AND MIND API (3.60.0). A tool per command listed 30-odd schemas on every request,
    and a client that budgets its tool list dropped the server whole (3.54.0). So the list is the one `headron` tool,
    which takes the CLI's own argv as a fallback, the `FEATURED` tools an agent reaches for first,
    and the Mind API orchestration tools for classification, planning, and routing."""
    granted = offered()
    # EVERY OFFERED VERB IS NAMED (cli_test guards it): argv still runs them all, for batches. Overlap with a typed
    # tool (Glama disambiguation 3/5) is settled by the description saying the typed tools come first.
    verbs = ", ".join(granted)
    typed = [
        {
            "name": n,
            "description": f"{s['about']} Returns command record and exit code.",
            "inputSchema": _featured_schema(n),
            "annotations": ANNOTATIONS,
        }
        for n, s in FEATURED.items()
        if s["verb"] in granted
    ]
    # Mind may contact its configured verifier or hosted API, including through the generic tool.
    mind_annotations = {**ANNOTATIONS, "openWorldHint": True}
    mind_tools = [
        {"name": n, "description": s["about"], "inputSchema": _mind_api_schema(n), "annotations": mind_annotations}
        for n, s in MIND_API.items()
        if s["verb"] in granted
    ]
    return [
        {
            "name": TOOL,
            "description": f"Fallback: run a read-only Headron CLI argv that no typed tool covers; verbs: {verbs}. "
            "Per-file, changed-set, memory and source questions have typed tools: call those instead. "
            f'{"Programs: mind --micro list. " if "mind" in granted else ""}["commands", "--json"] lists arguments; exit code is the verdict.',
            "inputSchema": _generic_schema(),
            "annotations": mind_annotations,
        },
        *typed,
        *mind_tools,
        *(mcp_bridge.bridge_tools(ANNOTATIONS) if "bridge" in granted else []),
    ]


def manifest() -> str:
    """tools/mcp-tools.json: tool names and argument shapes, for a peer server to hold shared names to.

    Read from the tool tables, not `tools()`: HEADRON_MCP_VERBS narrows that list for one agent.
    """
    schemas = {TOOL: _generic_schema()}
    schemas.update({name: _featured_schema(name) for name in FEATURED})
    schemas.update({name: _mind_api_schema(name) for name in MIND_API})
    schemas.update({t["name"]: t["inputSchema"] for t in mcp_bridge.bridge_tools(ANNOTATIONS)})
    listed = {
        name: {
            "required": sorted(schema.get("required", [])),
            "arguments": {arg: spec.get("type") for arg, spec in schema.get("properties", {}).items()},
        }
        for name, schema in schemas.items()
    }
    return json.dumps({"schema": 1, "tools": listed, "renamed": RENAMED}, indent=2, sort_keys=True) + "\n"


def _cli_argv(argv: object) -> list[str]:
    """The CLI's argv, admitted only as the typed route would admit it. EXACT OPTIONS ONLY: argparse expands
    a prefix, so `--wri` would reach `--write`; a token is an option this route offers, or a plain value."""
    if not isinstance(argv, list) or not argv or not all(isinstance(t, str) for t in argv):
        raise ValueError("'argv' is a non-empty list of strings, the verb first")
    command, *rest = argv
    if command in UNOFFERED:
        raise ValueError(f"'{command}' refused: {UNOFFERED[command]}, so the read-only route does not offer it")
    if command not in command_table():
        raise ValueError(f"no command '{command}'; [\"commands\"] names every one")
    excluded = READ_ONLY_EXCLUDED_OPTIONS.get(command, {})
    for token in rest:
        if (option := token.split("=", 1)[0]) in excluded:
            raise ValueError(f"'{option}' refused: {excluded[option]}")
    offered = {o for a in _arguments(command) for o in a.option_strings}
    for token in rest:
        if token.startswith("-") and token.split("=", 1)[0] not in offered:
            raise ValueError(f"'{token}' refused: not an option '{command}' offers over MCP — writes are refused here")
    return argv


def _argv(command: str, arguments: dict) -> list[str]:
    if command in UNOFFERED:
        raise ValueError(f"'{command}' refused: {UNOFFERED[command]}, so the read-only route does not offer it")
    known = {a.dest: a for a in _arguments(command)}
    if unknown := sorted(set(arguments) - set(known)):
        writes = set(unknown) & {a.dest for a in command_table()[command]["arguments"]}
        why = " — writes are refused on this route" if writes else f"; it takes {sorted(known)}"
        raise ValueError(f"'{command}' takes no argument(s) {unknown} over MCP{why}")
    argv, tail = [command], []
    for dest, action in known.items():
        if dest not in arguments:
            continue
        value = arguments[dest]
        # ONE VALUE IS ONE WORD (3.50.x): a list for a single-value argument became separate words, so
        # `do {"action": ["check", "--run"]}` ran the file; a leading dash is an option, never a value.
        if isinstance(value, list) and action.nargs in (None, "?") and not isinstance(action, argparse._AppendAction):  # noqa: SLF001
            raise ValueError(f"'{dest}' takes one value, not a list")
        if any(str(v).startswith("-") for v in (value if isinstance(value, list) else [value])):
            raise ValueError(f"'{dest}' refused: a value starting with '-' would be read as an option")
        if action.choices and any(v not in action.choices for v in (value if isinstance(value, list) else [value])):
            raise ValueError(f"'{dest.rstrip('_')}' must be one of {list(action.choices)}, not {value!r}")
        if not action.option_strings:
            tail += [str(v) for v in value] if isinstance(value, list) else [str(value)]
        elif isinstance(action, argparse._StoreTrueAction):  # noqa: SLF001
            argv += [action.option_strings[0]] if value else []
        elif isinstance(value, list):
            for v in value:
                argv += [action.option_strings[0], str(v)]
        else:
            argv += [action.option_strings[0], str(value)]
    return argv[:1] + tail + argv[1:]


TYPED = [*FEATURED, *MIND_API, *mcp_bridge.BRIDGE_API]  # tools/list order, after `headron`


def _featured_schema(name: str) -> dict:
    """A typed tool's JSON Schema: its verb's arguments under their public names, each description as the parser wrote it."""
    spec = FEATURED[name]
    base = _schema(spec["verb"])["properties"]
    props = {public: base[dest] for public, dest in spec["args"].items() if dest in base}
    if "path" in props:
        props["path"] = {**props["path"], "description": "Existing path, absolute or relative to the client directory."}
    return {"type": "object", "properties": props, "required": spec["required"], "additionalProperties": False}


def _featured(name: str, arguments: dict) -> tuple[list[str], dict]:
    """A typed tool's argv and the paths it resolved. Every refusal a value can earn is `_argv`'s, the one place
    that checks a value; this adds only the scope and the path rules a parser does not state."""
    spec = FEATURED[name]
    if unknown := sorted(set(arguments) - set(spec["args"])):
        writes = set(unknown) & {a.dest for a in command_table()[spec["verb"]]["arguments"]}
        why = " — writes are refused on this route" if writes else f"; it takes {sorted(spec['args'])}"
        raise ValueError(f"'{name}' takes no argument(s) {unknown} over MCP{why}")
    if missing := [p for p in spec["required"] if p not in arguments]:
        raise ValueError(f"'{name}' needs {missing}")
    if "scope" in spec and not any(arguments.get(p) for p in spec["scope"]):
        raise ValueError(f"'{name}' needs one of {spec['scope']}: the whole ledger is not offered; scope it")
    argv = _argv(spec["verb"], {spec["args"][public]: value for public, value in arguments.items()})
    if not spec.get("text"):
        argv = argv + ["--json"]  # FORCED (3.60.0): the verdict is always a record, never text a client re-parses
    resolved: dict[str, Any] = {}
    for public, must_exist in spec["paths"].items():
        if public not in arguments:
            continue
        given = arguments[public]
        found = []
        for raw in map(str, given if isinstance(given, list) else [given]):
            if os.path.exists(raw):
                found.append(os.path.abspath(raw))  # the client's directory, echoed so the answer names its file
            elif must_exist:
                raise ValueError(
                    f"no such path '{raw}' under {os.getcwd()}: a path is read against the client's directory. "
                    "Pass an absolute path, or set HEADRON_CLIENT_DIR on the server to the project directory."
                )
        if found:
            resolved[public] = found if isinstance(given, list) else found[0]
    return argv, resolved


def _scripts_modules() -> list:
    return [m for m in list(sys.modules.values()) if str(getattr(m, "__file__", "")).startswith(str(ROOT / "scripts"))]


def _source_stamp() -> tuple:
    return tuple(sorted((m.__file__, os.stat(m.__file__).st_mtime_ns) for m in _scripts_modules()))


_WARM: dict = {}


def _forkable() -> bool:
    """FORK ONLY WHAT IS STILL THE SOURCE (3.50.0). The warm parent holds imported code; once a module file
    changes on disk that code is stale, and a fork would answer with it. Every call after that spawns."""
    if not hasattr(os, "fork") or os.environ.get("HEADRON_MCP_ISOLATE"):
        return False
    if not _WARM:
        import atlas as _atlas  # noqa: F401 — the import is the warm-up

        _WARM["stamp"] = _source_stamp()
    return _WARM["stamp"] == _source_stamp()


def _child(argv: list[str], out: int, err: int) -> None:
    """In the fork: the old subprocess's isolation, rebuilt. Fresh caches, read-only env, own fds; never returns."""
    code = 1
    try:
        for module in _scripts_modules():  # every lru_cache, found rather than listed: a list goes stale
            for value in list(vars(module).values()):
                if callable(getattr(value, "cache_clear", None)) and hasattr(value, "cache_info"):
                    value.cache_clear()
        os.environ["HEADRON_READ_ONLY"] = "1"
        for _k in _OMIT_ENV:
            os.environ.pop(_k, None)
        null = os.open(os.devnull, os.O_RDONLY)
        for source, target in ((null, 0), (out, 1), (err, 2)):
            os.dup2(source, target)
        for source in {null, out, err} - {0, 1, 2}:  # a spare write end would hide this child's EOF from the parent
            os.close(source)
        sys.argv = [str(ROOT / "scripts" / "atlas.py"), *argv]
        import atlas as _atlas

        code = _atlas.main(argv) or 0
    except SystemExit as exit_:
        code = exit_.code if isinstance(exit_.code, int) else (0 if exit_.code is None else 1)
        if not isinstance(exit_.code, (int, type(None))):
            print(exit_.code, file=sys.stderr)
    except BaseException:  # noqa: BLE001 — the child's last word is the traceback, as a crashed subprocess's was
        traceback.print_exc()
    finally:
        with contextlib.suppress(Exception):
            sys.stdout.flush()
            sys.stderr.flush()
        os._exit(code if isinstance(code, int) else 1)


def _reaped(pid: int, deadline: float) -> int | None:
    """The child's wait status once it exits, or None when `deadline` passes first. Never blocks past it."""
    found: list[int] = []

    def exited() -> bool:
        done, status = os.waitpid(pid, os.WNOHANG)
        if done:
            found.append(status)
        return bool(done)

    left = max(0.0, deadline - time.monotonic())
    resilience.wait_until(exited, timeout=left, interval=lambda n, _: min(0.001 * (n + 1), 0.05))
    return found[0] if found else None


def _end(pid: int) -> None:
    """Stop the child and everything under it, then reap it.

    SIGTERM comes first because a gate the child started sits in a session of its own, out of reach of a group
    kill: `gaterunner.run` turns that signal into the stop of its own child. SIGKILL to the group ends the rest.
    """
    with contextlib.suppress(ProcessLookupError, PermissionError):
        os.kill(pid, signal.SIGTERM)
    status = _reaped(pid, time.monotonic() + GRACE)
    with contextlib.suppress(ProcessLookupError, PermissionError):  # macOS answers EPERM for a group of zombies
        os.killpg(pid, signal.SIGKILL)
    if status is None:
        os.waitpid(pid, 0)


def _read_both(reads: list[int], deadline: float) -> list[bytes] | None:
    """What each pipe carried up to its EOF, or None when `deadline` passes with one still open."""
    chunks: dict[int, list[bytes]] = {read: [] for read in reads}
    kept = dict.fromkeys(reads, 0)
    with selectors.DefaultSelector() as sel:
        for read in reads:
            sel.register(read, selectors.EVENT_READ)
        while sel.get_map() and time.monotonic() < deadline:
            for key, _ in sel.select(max(0, deadline - time.monotonic())):
                data = os.read(key.fd, 65536)
                if data and kept[key.fd] <= MAX_OUTPUT:  # past the cap: drained, so the child never blocks
                    chunks[key.fd].append(data)
                    kept[key.fd] += len(data)
                elif not data:
                    sel.unregister(key.fd)
        return None if sel.get_map() else [b"".join(chunks[read]) for read in reads]


def _forked(argv: list[str]) -> subprocess.CompletedProcess:
    """Fork, read both pipes, then wait for the exit, all within TIMEOUT. Raises TimeoutExpired as subprocess.run did.

    EOF is not the exit: a child that closed its output and kept running was once waited on with no deadline.
    """
    pipes = [os.pipe(), os.pipe()]
    reads = [read for read, _ in pipes]
    sys.stdout.flush()
    sys.stderr.flush()
    pid = os.fork()
    if pid == 0:
        with contextlib.suppress(OSError):
            os.setpgid(0, 0)
        for read in reads:  # holding its own reader, an orphaned child would block on a full pipe, not end
            os.close(read)
        _child(argv, pipes[0][1], pipes[1][1])
    with contextlib.suppress(OSError):  # both sides set it, so the group exists whichever runs first
        os.setpgid(pid, pid)
    for _, write in pipes:
        os.close(write)
    deadline = time.monotonic() + TIMEOUT
    status = None
    # The child leads its own group, so a signal sent to the server no longer reaches it: end it here instead.
    with gaterunner.stop_children_on_sigterm():
        try:
            output = _read_both(reads, deadline)
            status = None if output is None else _reaped(pid, deadline)
            if output is None or status is None:
                raise subprocess.TimeoutExpired(argv, TIMEOUT)
            text = [raw.decode(errors="replace") for raw in output]
            return subprocess.CompletedProcess(argv, os.waitstatus_to_exitcode(status), *text)
        finally:
            for read in reads:
                os.close(read)
            if status is None:
                _end(pid)


def _spawned(argv: list[str], *, env: dict[str, str]) -> subprocess.CompletedProcess:
    """Spawn atlas.py in a subprocess using bounded streaming pipe capture."""
    res = gaterunner.run(
        [sys.executable, str(ROOT / "scripts" / "atlas.py"), *argv],
        timeout=TIMEOUT,
        env=env,
        keep=MAX_OUTPUT * 4 + 4,
        keep_head=True,
    )
    return subprocess.CompletedProcess(argv, res.returncode, res.stdout, res.stderr)


def _bounded(text: str) -> str:
    """One stream as the client receives it: whole, or its first MAX_OUTPUT characters and a note saying so."""
    if len(text) <= MAX_OUTPUT:
        return text
    return text[:MAX_OUTPUT] + f"\n[headron-mcp: output cut at {MAX_OUTPUT} characters; run it in a shell for the rest]"


def _tagged(result: dict, origin: str) -> dict:
    """A result whose text carries a known steering shape, with that said first and as data beside it.

    A command's output quotes files, logs and pages someone else wrote; an agent reads it beside its own
    instructions. Nothing is removed: the text stays whole and the tag only tells the reader what it holds."""
    tag = untrusted.label(result["content"][0]["text"])
    if tag is None:
        return result
    result["content"][0]["text"] = untrusted.notice(tag, origin) + "\n" + result["content"][0]["text"]
    result["structuredContent"]["untrusted"] = tag
    return result


def _mind_api_argv(name: str, arguments: dict) -> tuple[list[str], dict]:
    """Build argv for a Mind API tool call."""
    spec = MIND_API[name]
    unknown = sorted(set(arguments) - set(spec["args"]))
    if unknown:
        raise ValueError(f"'{name}' takes no argument(s) {unknown}")
    argv = [spec["verb"], spec["flag"]]
    if "limit" in arguments:
        limit = arguments["limit"]
        if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 100:
            raise ValueError("'limit' must be an integer between 1 and 100")
        argv += ["--limit", str(limit)]
    if "value" in spec:  # a flag that takes its argument's value, such as `--search <query>`
        value = str(arguments.get(spec["value"]) or "").strip()
        if not value or value.startswith("-"):
            raise ValueError(f"'{name}' needs a non-empty '{spec['value']}' that does not start with '-'")
        argv.append(value)
    resolved: dict[str, Any] = {}
    if "files" in arguments and arguments["files"]:
        files = arguments["files"]
        if isinstance(files, str):
            files = [files]
        if not isinstance(files, list):
            raise ValueError(f"'{name}' 'files' must be a list of paths")
        # A CHANGED SET NAMES ITS DELETED FILES: `git diff --name-only` lists every file a change
        # removed, and refusing the whole set for one of them failed Mind on any change that deletes code. Mind reads
        # a path by its name and extension, so a missing one still classifies. Only a set where NOTHING exists is
        # refused: that is the wrong client directory, not a deletion.
        raws = [str(f) for f in files]
        resolved_files = [os.path.abspath(raw) for raw in raws if os.path.exists(raw)]
        if raws and not resolved_files and spec["paths"].get("files", False):
            raise ValueError(
                f"no listed path exists under {os.getcwd()} (first: '{raws[0]}'): pass absolute paths or set "
                "HEADRON_CLIENT_DIR; a set may name deleted files, but not only those"
            )
        argv += raws
        if resolved_files:
            resolved["files"] = resolved_files
    return argv + ["--json"], resolved


def _hosted_error(msg: str) -> dict:
    return {"content": [{"type": "text", "text": msg}], "structuredContent": {"exit": 1, "text": msg}, "isError": True}


def _call_hosted_mind_api(name: str, arguments: dict, url: str, key: str | None, resolved: dict) -> dict:
    """Call the hosted Mind REST API over HTTP with authentication.

    File paths never travel in the URL: a request that carries `files` is a POST with a JSON body
    (the contract in integrations/API-CONTRACTS.md allows the body for classify, plan and route).
    Requests without paths keep GET with query params.
    """
    if refused := _url_refusal(url):
        raise ValueError(f"HEADRON_MIND_URL {refused}")
    # The hosted route is the Mind action (classify, plan, route, health, receipts), not the MCP tool name.
    action = MIND_API[name]["flag"].removeprefix("--")
    endpoint = f"{url.rstrip('/')}/mind/{action}"
    request_body: bytes | None = None
    headers = {"Accept": "application/json"}
    if key:
        headers["Authorization"] = f"Bearer {key}"
    if "files" in arguments and arguments["files"]:
        files = arguments["files"] if isinstance(arguments["files"], list) else [arguments["files"]]
        payload: dict = {"files": [str(f) for f in files]}
        if "limit" in arguments and arguments["limit"] is not None:
            payload["limit"] = arguments["limit"]
        request_body = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json"
        method = "POST"
    else:
        query_parts: list[tuple[str, str]] = []
        if "limit" in arguments and arguments["limit"] is not None:
            query_parts.append(("limit", str(arguments["limit"])))
        if query_parts:
            endpoint = f"{endpoint}?{urllib.parse.urlencode(query_parts)}"
        method = "GET"

    req = urllib.request.Request(endpoint, data=request_body, headers=headers, method=method)
    try:
        with urllib.request.build_opener(_NoRedirect()).open(req, timeout=30) as resp:
            raw = resp.read(MAX_OUTPUT + 1)
            if len(raw) > MAX_OUTPUT:
                raise ValueError("hosted Mind API response exceeds the output limit")
            data = raw.decode("utf-8", errors="replace")
            try:
                record = json.loads(data)
            except json.JSONDecodeError:
                raise ValueError("hosted Mind API returned invalid JSON") from None
            if not isinstance(record, dict):
                raise ValueError("hosted Mind API returned a non-object result")
            shown = json.dumps(record, indent=2) if isinstance(record, (dict, list)) else str(record)
            reply = {
                "content": [{"type": "text", "text": shown}],
                "structuredContent": {"exit": 0, "record": record, **({"resolved": resolved} if resolved else {})},
                "isError": False,
            }
            return _tagged(reply, f"hosted {name} output")
    except urllib.error.HTTPError as err:
        err.close()
        return _hosted_error(f"hosted Mind API HTTP {err.code}")
    except urllib.error.URLError:
        return _hosted_error("hosted Mind API connection failed")
    except Exception:  # noqa: BLE001
        return _hosted_error("hosted Mind API returned an invalid or unavailable response")


def call(name: str, arguments: dict) -> dict:
    """`headron {argv}`, typed `FEATURED` tools, and Mind API tools are the listed tools."""
    arguments = arguments or {}
    name = RENAMED.get(name, name)
    if name != TOOL and name not in TYPED:
        if mcp_apps.routes(name):
            return mcp_apps.call(name, arguments)
        return {"content": [{"type": "text", "text": f"no tool '{name}'; tools/list names every one"}], "isError": True}
    try:
        if name == TOOL and "batch" in arguments:
            if set(arguments) - {"batch", "parallel"}:
                raise ValueError(f"'{TOOL}' takes either 'argv' or 'batch' with optional 'parallel'")
            if not isinstance(arguments.get("parallel", False), bool):
                raise ValueError("'parallel' is a boolean")
            if not isinstance(arguments["batch"], list) or not arguments["batch"]:
                raise ValueError("'batch' is a non-empty list of argv lists")
            if len(arguments["batch"]) > 8:
                raise ValueError("'batch' accepts at most 8 argv lists")
            calls = [_cli_argv(item) for item in arguments["batch"]]
            # Validate every member before any command starts: a mixed batch never partly runs.
            if arguments.get("parallel"):
                # This switch is only available to the read-only MCP route.  Keep map()'s input order
                # so a client can pair result N with argv N even when completion order differs.
                with concurrent.futures.ThreadPoolExecutor(max_workers=min(4, len(calls))) as pool:
                    replies = list(pool.map(lambda item: call(TOOL, {"argv": item}), calls))
            else:
                replies = [call(TOOL, {"argv": item}) for item in calls]
            return {
                "content": [{"type": "text", "text": "\n\n".join(reply["content"][0]["text"] for reply in replies)}],
                "structuredContent": {"results": [reply.get("structuredContent") for reply in replies]},
                "isError": any(reply.get("isError") for reply in replies),
            }
        resolved: dict[str, str] = {}
        if name == TOOL:
            argv = _cli_argv(arguments.get("argv"))
            if set(arguments) != {"argv"}:
                raise ValueError(f"'{TOOL}' takes only 'argv' or 'batch'")
        elif name in MIND_API or name in mcp_bridge.BRIDGE_API:
            argv, resolved = (_mind_api_argv if name in MIND_API else mcp_bridge.bridge_argv)(name, arguments)
        else:
            argv, resolved = _featured(name, arguments)
    except ValueError as refused:
        message = str(refused)
        schema = (
            _featured_schema(name)
            if name in FEATURED
            else _mind_api_schema(name)
            if name in MIND_API
            else mcp_bridge.bridge_schema(name)
            if name in mcp_bridge.BRIDGE_API
            else _generic_schema()
        )
        return {
            "content": [{"type": "text", "text": message}],
            "structuredContent": {
                "exit": 1,
                "kind": "invalid_arguments",
                "text": message,
                "expected_input": schema,
                "next": "Correct the request using expected_input before retrying.",
            },
            "isError": True,
        }
    # THE GRANT IS ENFORCED HERE, NOT ONLY IN THE LISTING: a verb outside HEADRON_MCP_VERBS must not run, whatever the client asks.
    # Only when a grant is set: the default route keeps UNOFFERED refused in _cli_argv alone, one guard, one probe.
    if os.environ.get("HEADRON_MCP_VERBS") is not None:
        try:
            granted = offered()
        except ValueError as refused:
            return {"content": [{"type": "text", "text": str(refused)}], "isError": True}
        if argv[0] not in granted:
            msg = f"'{argv[0]}' is not granted to this agent; HEADRON_MCP_VERBS narrows the verbs it is offered"
            return {"content": [{"type": "text", "text": msg}], "isError": True}
    if argv[0] == "mind":
        try:
            _verify_mind_key()
            if name in MIND_API:
                hosted_url, hosted_key = _hosted_mind_config()
                if hosted_url and not MIND_API[name].get("local"):
                    return _call_hosted_mind_api(name, arguments, hosted_url, hosted_key, resolved)
        except ValueError as refused:
            return {"content": [{"type": "text", "text": str(refused)}], "isError": True}
    none_found, name = FEATURED.get(name, {}).get("none_found"), argv[0]
    try:
        # THE CLIENT'S DIRECTORY, NOT THE ATLAS: a relative path names the consumer's file. The first draft
        # ran in ROOT, so `route app.py` answered for a file in the atlas the client never meant.
        done = (
            _forked(argv)
            # fork() from a ThreadPoolExecutor worker can inherit a locked interpreter state.
            # Batch workers take the portable subprocess path; main-thread calls retain the warm fast path.
            if _forkable() and threading.current_thread() is threading.main_thread()
            else _spawned(
                argv, env={k: v for k, v in os.environ.items() if k not in _OMIT_ENV} | {"HEADRON_READ_ONLY": "1"}
            )
        )
    except subprocess.TimeoutExpired:
        return {"content": [{"type": "text", "text": f"headron {name} timed out after {TIMEOUT}s"}], "isError": True}
    stdout, stderr = _bounded(done.stdout), _bounded(done.stderr)
    text = stdout + (f"\n[stderr]\n{stderr}" if stderr.strip() else "")
    # THE VERDICT TRAVELS AS DATA: the text carried the exit code only when stdout was empty, so a client
    # read "a verdict 1 with findings" and "a crash" as the same isError. The record rides beside it.
    try:
        record = json.loads(stdout) if "--json" in argv else None
    except ValueError:
        record = None
    shown = text.strip() or f"exit {done.returncode}"
    # THE TEXT RIDES IN BOTH: a client that renders structuredContent in place of content (Claude Code
    # does) showed a text-mode `route` as {"exit":0} and nothing else — the answer reached no agent.
    reply = {
        "content": [{"type": "text", "text": shown}],
        "structuredContent": {
            "exit": done.returncode,
            **({"record": record} if record is not None else {"text": shown}),
            **({"resolved": resolved} if resolved else {}),
        },
        # NOTHING FOUND IS AN ANSWER: a record with the tool's declared none_found exit is a result, not a broken call.
        "isError": done.returncode != 0 and not (record is not None and done.returncode == none_found),
    }
    return _tagged(reply, f"headron {name} output")


def negotiate(asked: object) -> str:
    """The revision to answer: the client's if supported, else the declared one. Both MCP routes call this."""
    declared = str((atlas().get("external_versions") or {}).get("mcp_specification") or "")
    supported = {str(v) for k, v in (atlas().get("external_versions") or {}).items() if k.startswith("mcp_")}
    return asked if isinstance(asked, str) and asked in supported else declared


def handle(message: dict) -> dict | None:
    """One JSON-RPC message in, one response out (None for a notification)."""
    method, ident = message.get("method"), message.get("id")
    if ident is None:
        return None
    params = message.get("params") or {}
    if method == "initialize":
        CLIENT["name"] = str((params.get("clientInfo") or {}).get("name") or "") or None
        # NEVER ECHO AN UNKNOWN VERSION (3.9.2). The spec: answer the client's version only if the server
        # supports it, else the latest it does. Echoing claimed support for any revision a client named,
        # including one not yet written. Supported = the declared spec plus the published revisions that
        # keep initialize, tools/list and tools/call unchanged — the only methods this route uses.
        result = {
            "protocolVersion": negotiate(params.get("protocolVersion")),
            "capabilities": {
                "tools": {"listChanged": False},
                "resources": {"listChanged": False},
                "prompts": {"listChanged": False},
            },
            "serverInfo": {"name": "Headron MCP", "version": str(atlas().get("version"))},
            "instructions": getattr(extension.load("parts"), "FIRST", "Start with `brief_file`")
            + " on the file you will edit: its route, "
            "gates, lessons and next commands. "
            "`search_failures` and `search_practices` take a file or an error text, never the whole ledger. The `headron` tool takes "
            "any other read-only command's argv; the exit code is the verdict.",
        }
    elif method == "ping":
        result = {}
    elif method == "tools/list":
        result = {"tools": mcp_apps.listed(tools())}
    elif method == "tools/call":
        _beat()
        result = call(str(params.get("name")), params.get("arguments") or {})
    elif method in ("resources/list", "resources/templates/list", "resources/read", "prompts/list", "prompts/get"):
        try:
            result = CONTEXT[method](params)
        except KeyError as missing:
            return {"jsonrpc": "2.0", "id": ident, "error": {"code": -32602, "message": f"unknown: {missing}"}}
        except ValueError as bad:  # a required prompt argument missing: a reply the client can act on, not a crash
            return {"jsonrpc": "2.0", "id": ident, "error": {"code": -32602, "message": str(bad)}}
    else:
        return {"jsonrpc": "2.0", "id": ident, "error": {"code": -32601, "message": f"method not found: {method}"}}
    return {"jsonrpc": "2.0", "id": ident, "result": result}


# CONTEXT ON DEMAND, NOT IN THE TOOL LIST (3.14.0). A tool list is paid on every request; a resource is
# paid only when read. Each atlas.yaml section is one resource, so a client pulls the block a route names
# and nothing else — the progressive disclosure the entry files practise, offered to an MCP client.
# Prompts are the two questions asked most: plan a change to a file, review a diff against its gates.
PROMPTS = {
    "plan-change": ("the ordered steps that prove a change to one file, for this runtime", "path"),
    "review-diff": ("check a pasted diff against the gates its change class requires", "diff"),
}
PROMPT_ARGUMENTS = {
    "path": "the file the change touches, relative to the client's directory",
    "diff": "a unified diff, as `git diff` prints it",
}


def _resources(_params: dict) -> dict:
    return _list_resources(offered)


def _templates(_params: dict) -> dict:
    """No URI templates: every resource is a fixed uri. Answered, not -32601, so a client that probes it stays quiet."""
    return {"resourceTemplates": []}


def _read(params: dict) -> dict:
    return _read_resource(params, offered, call, TOOL)


def _prompts(_params: dict) -> dict:
    return {
        "prompts": [
            {
                "name": n,
                "description": d,
                "arguments": [{"name": arg, "description": PROMPT_ARGUMENTS[arg], "required": True}],
            }
            for n, (d, arg) in PROMPTS.items()
        ]
    }


def _prompt(params: dict) -> dict:
    name, args = str(params.get("name")), params.get("arguments") or {}
    if name not in PROMPTS:
        raise KeyError(name)
    required = PROMPTS[name][1]
    if not args.get(required):  # NO PLACEHOLDER: a missing `path` once rendered as the literal `<path>` in the prompt
        raise ValueError(f"prompt '{name}' needs argument '{required}'")
    text = (
        f"Run `headron steps {args['path']}` (or the steps tool) and follow each step in order; "
        "stop at the first gate that fails and report it with its exit code."
        if name == "plan-change"
        else "For this diff: name each file's route, the gates its change class requires, and any "
        "agent_failure_modes shape it matches; the verdict is a gate's exit code, never your reading.\n\n"
        + str(args.get("diff", ""))
    )
    return {"description": PROMPTS[name][0], "messages": [{"role": "user", "content": {"type": "text", "text": text}}]}


CONTEXT = {
    "resources/list": _resources,
    "resources/templates/list": _templates,
    "resources/read": _read,
    "prompts/list": _prompts,
    "prompts/get": _prompt,
}


def _guarded(handler: Callable[[dict], dict | None], message: object) -> dict | None:
    """ONE BAD MESSAGE MUST NOT END THE SESSION: a batch, a bare value or a handler's exception killed the
    stdio loop, and the client saw only a dropped connection. Each now answers as a JSON-RPC error."""
    request_id = message.get("id") if isinstance(message, dict) else None
    valid_id = request_id is None or type(request_id) in (int, str)
    if (
        not isinstance(message, dict)
        or message.get("jsonrpc") != "2.0"
        or not isinstance(message.get("method"), str)
        or not valid_id
        or not isinstance(message.get("params", {}), (dict, type(None)))
    ):
        return {
            "jsonrpc": "2.0",
            "id": request_id if valid_id else None,
            "error": {"code": -32600, "message": "invalid request: one JSON object with object params"},
        }
    try:
        return handler(message)
    except Exception as crash:  # noqa: BLE001 — the boundary: every failure becomes a reply
        # The text can quote a local path or a setting, so it stays on this machine's stderr.
        print(f"[headron-mcp] {message['method'][:80]!r} failed: {type(crash).__name__}: {crash}", file=sys.stderr)
        return {
            "jsonrpc": "2.0",
            "id": message.get("id"),
            "error": {"code": -32603, "message": f"internal error ({type(crash).__name__}); detail on server stderr"},
        }


def self_check() -> int:
    """`--check`: initialize, list, call and refuse once, in process; prints one line per probe."""
    _app = lambda tool: mcp_apps.APP_TOOL.fullmatch(tool["name"])  # noqa: E731 — paired apps are not probed
    probes = [
        ("initialize", {"protocolVersion": "0"}, lambda r: r["result"]["serverInfo"]["name"] == "Headron MCP"),
        ("tools/list", {}, lambda r: [t["name"] for t in r["result"]["tools"] if not _app(t)] == [TOOL, *TYPED]),
        (
            "tools/call",
            {"name": TOOL, "arguments": {"argv": ["route", "x.py", "--json"]}},
            lambda r: r["result"]["structuredContent"]["exit"] == 0 and "record" in r["result"]["structuredContent"],
        ),
        ("tools/call", {"name": TOOL, "arguments": {"argv": ["index", "--wri"]}}, lambda r: r["result"]["isError"]),
        ("tools/call", {"name": TOOL, "arguments": {"argv": ["slot", "true"]}}, lambda r: r["result"]["isError"]),
        (
            "tools/call",
            {"name": "route_context", "arguments": {"path": os.path.abspath(__file__)}},  # a probe runs in any cwd
            lambda r: (
                r["result"]["structuredContent"]["exit"] == 0
                and r["result"]["structuredContent"]["record"]["command"] == "route"
                and r["result"]["structuredContent"]["resolved"]["path"].endswith("scripts/headron_mcp.py")
            ),
        ),
        ("tools/call", {"name": "index", "arguments": {"write": True}}, lambda r: r["result"]["isError"]),
        (
            "tools/call",
            {"name": "get_file_gate", "arguments": {"path": ["x.py", "--run"]}},
            lambda r: "one value" in r["result"]["content"][0]["text"],
        ),
        (
            "tools/call",
            {"name": "brief_file", "arguments": {"target": "--run"}},
            lambda r: "refused" in r["result"]["content"][0]["text"],
        ),
        (
            "tools/call",
            {"name": "search_failures", "arguments": {}},
            lambda r: "whole ledger" in r["result"]["content"][0]["text"],
        ),
        (
            "tools/call",
            {"name": "get_health", "arguments": {}},
            lambda r: (
                r["result"]["structuredContent"]["exit"] == 0
                and r["result"]["structuredContent"]["record"]["command"] == "mind"
            ),
        ),
        ("resources/list", {}, lambda r: bool(r["result"]["resources"])),
        ("resources/templates/list", {}, lambda r: r["result"]["resourceTemplates"] == []),
    ]
    failed = 0
    for number, (method, params, holds) in enumerate(probes, 1):
        reply = _guarded(handle, {"jsonrpc": "2.0", "id": number, "method": method, "params": params})
        try:
            ok = bool(holds(reply))
        except (KeyError, TypeError, IndexError):
            ok = False
        failed += not ok
        print(f"{'PASS' if ok else 'FAIL'}  {method} {params.get('name', '')}".rstrip())
    print(f"headron-mcp --check: {len(probes) - failed} of {len(probes)} probes held")
    return 1 if failed else 0


def serve(handler: Callable[[dict], dict | None] | None = None) -> int:
    """The stdio loop, shared: the edit route passes its own handler rather than copying this.

    THE CLIENT'S DIRECTORY IS SET ONCE, HERE (3.60.0). Runtimes start a stdio server wherever they like — often
    `/` or `$HOME` — so a relative path would resolve against the wrong tree. `HEADRON_CLIENT_DIR` moves the
    process there before the first message; the typed tools and the `headron` tool's child both inherit it, so the
    two routes agree. Unset, the server keeps the directory it was started in.
    """
    handler = handler or handle
    base = os.environ.get("HEADRON_CLIENT_DIR")
    if base:
        try:
            os.chdir(base)
        except OSError as exc:
            print(f"headron-mcp: HEADRON_CLIENT_DIR '{base}' is not a usable directory: {exc}", file=sys.stderr)
            return 2
    while line := sys.stdin.readline(MAX_RPC_BYTES + 1):
        if len(line.encode("utf-8")) > MAX_RPC_BYTES:
            if not line.endswith("\n"):
                while (tail := sys.stdin.readline(MAX_RPC_BYTES + 1)) and not tail.endswith("\n"):
                    pass
            reply = {"jsonrpc": "2.0", "id": None, "error": {"code": -32600, "message": "request exceeds maximum size"}}
            sys.stdout.write(json.dumps(reply) + "\n")
            sys.stdout.flush()
            continue
        if not line.strip():
            continue
        try:
            message = json.loads(line)
        except (ValueError, RecursionError):
            reply = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "parse error"}}
        else:
            reply = _guarded(handler, message)
        if reply is not None:
            sys.stdout.write(json.dumps(reply) + "\n")
            sys.stdout.flush()
    if handler is handle:
        _beat(ended=True)  # stdin closed: the client disconnected cleanly, so the record says so
    return 0


if __name__ == "__main__":
    raise SystemExit(self_check() if "--check" in sys.argv[1:] else serve())
