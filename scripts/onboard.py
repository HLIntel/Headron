#!/usr/bin/env python3
"""`headron init`: the first five minutes in a repository, in one command.

WHY (3.57.0). Timed in clean clones of three public repositories (Python, TypeScript, Go), every step of the
documented path took seconds, and none of them answered a newcomer: `headron doctor` checked this project's own
instruments and ended on `python scripts/atlas.py check`, a file the newcomer does not have; `headron port .`
printed glyphs; nothing wired an agent. This walks the path once, in the user's words:
  1 THIS MACHINE   git, and every tool a check here calls: found, or what it costs to lack it
  2 THIS REPO      tracked files per language
  3 CHECKS         the checks a change to each language must pass, with the command
  4 AGENTS         AGENTS.md (Codex, and anything that reads it), CLAUDE.md, .mcp.json, .codex/config.toml,
                   .cursor/mcp.json; no absolute path in any of them, so a committed file works in every clone
  5 GIT HOOK       a commit whose file fails its own language's check is refused; a hook already there still runs first
  6 FIRST RUN      those checks run once on today's code, so a failure an agent meets later is not blamed on it
Wiring is idempotent and marker-delimited: a second run changes no byte, and text outside the markers is kept.
Exit 0 when the repository is set up (a failing check on today's code is information, not a setup failure);
1 when it is not a git repository.

  headron init [--dry-run] [--no-wiring] [--no-run] [--json]
"""

from __future__ import annotations

import contextlib
import hashlib
import io
import json
import shlex
import shutil
import subprocess
import time
import tomllib
from collections import Counter
from pathlib import Path
from typing import TYPE_CHECKING

import atomicfile
from atlascore import atlas, ls_files
from entryglance import INIT_FILES
from localtools import find_tool
from textguard import valid_sections
from verifyinputs import is_atlas_checkout

if TYPE_CHECKING:
    import argparse

BEGIN, END = "<!-- BEGIN headron (written by `headron init`; edit outside these markers) -->", "<!-- END headron -->"
AGENTS_BLOCK = """## Checking a change with Headron

- Before editing a file: `headron gate <file>` prints the checks a change to it must pass.
- After a change: `headron verify` runs those checks; exit 0 only when every one passed.
- Then `headron proof <file> --verify` shows one file's proof: each check's result and what did not run.
- NOT RUN means a check could not run here. It is never a pass: say so, do not claim done."""
CLAUDE_BLOCK = "@AGENTS.md"
CODEX_TABLE = "[mcp_servers.headron]"
CODEX_BLOCK = f'# written by `headron init`\n{CODEX_TABLE}\ncommand = "headron-mcp"\n'
CLAUDE_MCP = {"command": "headron-mcp", "args": []}  # Claude Code starts a project's servers in the project
# PORTABLE CURSOR ENTRY (3.63.0). Cursor reads only .cursor/mcp.json, never a root .mcp.json, so before this
# entry Cursor got no Headron at all. Cursor's launch directory is undocumented: HEADRON_CLIENT_DIR, from
# Cursor's own ${workspaceFolder}, makes relative paths resolve in the project on every machine. HEADRON_ROOT is
# left unset: it names an atlas, which a consumer project is not. uvx needs only uv, not a prior tool install.
CURSOR_MCP = {
    "command": "uvx",
    "args": ["--from", "headron-software", "headron-mcp"],
    "env": {"HEADRON_CLIENT_DIR": "${workspaceFolder}"},
}
SKIP_DIRS = ("node_modules/", "vendor/", "dist/", "build/", "third_party/")


def _git(tree: Path, *args: str) -> tuple[int, str]:
    done = subprocess.run(["git", *args], cwd=tree, capture_output=True, text=True, check=False, timeout=600)
    return done.returncode, done.stdout


def activate_hooks(tree: Path) -> str:
    """Put the commit check in this clone, and say what happened.

    `HEADRON INIT` PROMISED A REFUSAL AT COMMIT AND INSTALLED NOTHING. Measured from a wheel in a fresh repository: a
    syntax error committed with exit 0, because this only ever looked for a tracked .githooks, which is Headron's own
    layout. Headron's own clone points at that directory; every other repository gets the hook `enforce` installs.
    """
    import enforce  # noqa: PLC0415

    if not is_atlas_checkout(tree):
        told = io.StringIO()
        with contextlib.chdir(tree), contextlib.redirect_stdout(told):  # stdout stays one JSON record under --json
            enforce.install()
        return told.getvalue().strip()
    code, current = _git(tree, "config", "core.hooksPath")
    current = current.strip() if code == 0 else ""
    if current == ".githooks":
        return "core.hooksPath is .githooks (already active)"
    if current:
        return f"core.hooksPath is {current}, not .githooks: left alone (set it by hand if that is wrong)"
    _git(tree, "config", "core.hooksPath", ".githooks")
    return "core.hooksPath set to .githooks: pre-commit and pre-push run in this clone now"


def scan(tree: Path) -> dict[str, list[str]]:
    """Tracked files by language, generated and vendored directories left out."""
    from atlascore import route_for  # noqa: PLC0415

    by: dict[str, list[str]] = {}
    for rel in ls_files(tree):
        if any(rel.startswith(d) or f"/{d}" in rel for d in SKIP_DIRS):
            continue
        language = route_for(rel)
        if language and (tree / rel).is_file():
            by.setdefault(language, []).append(rel)
    return by


def _sample(files: list[str]) -> str:
    """The file whose checks stand for its language: the most common suffix, outside tests, shortest path."""
    suffix = Counter(Path(f).suffix for f in files).most_common(1)[0][0]
    pool = [f for f in files if Path(f).suffix == suffix]
    plain = [f for f in pool if "test" not in f.lower()] or pool
    return min(plain, key=lambda f: (f.count("/"), len(f), f))


def checks(tree: Path, by: dict[str, list[str]]) -> list[dict]:
    """Each language's checks, from the one producer `headron verify` uses."""
    from consumergates import consumer_records  # noqa: PLC0415
    from dirscope import consumer_pin  # noqa: PLC0415

    samples = {_sample(files): language for language, files in by.items()}
    out = []
    for rec in consumer_records(tree, sorted(samples), consumer_pin() or "source_change"):
        argv = rec.get("argv") or []
        tool = argv[0] if argv else ""
        found = bool(tool) and bool(find_tool(tool, tree / rec["path"]))  # the same test `headron verify` applies
        out.append(
            {
                "language": samples[rec["path"]],
                "file": rec["path"],
                "check": str(rec.get("gate")),
                "argv": argv,
                "state": "ready" if rec.get("state") == "runnable" and found else _state(rec, tool, found),
                "why": str(rec.get("why") or "")[:160],
            }
        )
    return out


def _state(rec: dict, tool: str, found: bool) -> str:
    if rec.get("state") == "absent":
        return "no tool"  # the language has no established tool for this check: an answer, not a gap
    return f"{tool} not installed" if tool and not found else "cannot run"


def _block(text: str, block: str) -> str:
    """`text` with the Headron block in place: replaced between the markers, appended when there are none."""
    framed = f"{BEGIN}\n{block}\n{END}"
    if BEGIN in text or END in text:
        if not valid_sections(text, [(BEGIN, END)]):
            raise ValueError("ambiguous Headron markers")
        head, rest = text.split(BEGIN, 1)
        return head + framed + rest.split(END, 1)[1]
    return (text.rstrip("\n") + "\n\n" if text.strip() else "") + framed + "\n"


def _mcp(text: str, entry: dict) -> str:
    data = json.loads(text) if text.strip() else {}
    if not isinstance(data, dict) or not isinstance(data.get("mcpServers", {}), dict):
        raise ValueError("expected a server table")
    servers = data.setdefault("mcpServers", {})
    if "headron" in servers:
        return text  # the user's own entry wins, whatever it says
    servers["headron"] = entry
    return json.dumps(data, indent=2) + "\n"


def _codex(text: str) -> str:
    data = tomllib.loads(text)
    if not isinstance(data.get("mcp_servers", {}), dict):
        raise ValueError("expected a server table")
    if "headron" in data.get("mcp_servers", {}):
        return text
    result = (text.rstrip("\n") + "\n\n" if text.strip() else "") + CODEX_BLOCK
    tomllib.loads(result)  # Refuse conflicts, including an inline mcp_servers table.
    return result


HEADRON_BADGE = (
    "[![Gated by Headron](https://headron.tech/assets/gated-by-headron.svg)]"
    "(https://headron.tech/coding-agent-quality-gates.html)"
)


def _workflow(text: str) -> str:
    if text.strip() and "headron" in text.lower():
        return text
    version = str(atlas().get("version") or "3.67.0")
    block = (
        "name: Headron\n\n"
        "on:\n"
        "  pull_request:\n\n"
        "permissions:\n"
        "  contents: read\n\n"
        "jobs:\n"
        "  verify:\n"
        "    runs-on: ubuntu-latest\n"
        "    timeout-minutes: 15\n"
        "    steps:\n"
        "      - uses: actions/checkout@v4\n"
        f"      - uses: HLIntel/Headron@v{version}\n"
    )
    return (text.rstrip("\n") + "\n\n" if text.strip() else "") + block


def _badge(text: str) -> str:
    if "gated-by-headron.svg" in text:
        return text
    lines = text.splitlines(keepends=True)
    for idx, line in enumerate(lines):
        if line.lstrip().startswith("# "):
            suffix = "\n" if line.endswith("\n") else "\n"
            lines.insert(idx + 1, f"\n{HEADRON_BADGE}{suffix}")
            return "".join(lines)
    return f"{HEADRON_BADGE}\n\n" + text


WIRING = {
    INIT_FILES["instructions"]: lambda t: _block(t, AGENTS_BLOCK),
    INIT_FILES["include"]: lambda t: _block(t, CLAUDE_BLOCK),
    INIT_FILES["server"]: lambda t: _mcp(t, CLAUDE_MCP),
    INIT_FILES["server_toml"]: _codex,
    INIT_FILES["workspace_server"]: lambda t: _mcp(t, CURSOR_MCP),
    INIT_FILES["workflow"]: _workflow,
    INIT_FILES["badge"]: _badge,
}


def _publish(path: Path, old: bytes | None, new: str) -> None:
    """Stage beside the target so a write failure cannot truncate existing settings."""
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.is_symlink() or path.parent.is_symlink() or (path.read_bytes() if path.exists() else None) != old:
        raise ValueError("settings changed during setup")
    atomicfile.write_text(path, new)


def wire(tree: Path, write: bool) -> list[dict]:
    """A broken optional integration must leave the other files usable."""
    if not write:
        return _wire(tree, False)
    key = hashlib.sha256(bytes(tree.resolve())).hexdigest()
    lock = Path.home() / ".headron" / "locks" / f"wire-{key}.lock"
    try:
        with atomicfile.locked(lock):
            return _wire(tree, True)
    except OSError as error:
        return [
            {"file": rel, "result": "skipped", "why": f"setup lock unavailable ({type(error).__name__})"}
            for rel in WIRING
        ]


def _wire(tree: Path, write: bool) -> list[dict]:
    out = []
    for rel, edit in WIRING.items():
        path = tree / rel
        try:
            if path.is_symlink() or path.parent.is_symlink():
                raise ValueError("linked configuration")
            if rel == INIT_FILES["badge"] and not path.is_file():
                out.append({"file": rel, "result": "skipped", "why": "no README.md"})
                continue
            original = path.read_bytes() if path.exists() else None
            old = (original or b"").decode()
            new = edit(old)
            result = "unchanged" if new == old else "updated" if path.is_file() else "written"
            if write and new != old:
                _publish(path, original, new)
        except (ValueError, OSError) as error:
            out.append(
                {
                    "file": rel,
                    "result": "skipped",
                    "why": f"cannot safely update configuration ({type(error).__name__})",
                }
            )
            continue
        out.append({"file": rel, "result": result if write else f"would be {result}"})
    return out


def first_run(tree: Path, found: list[dict]) -> list[dict]:
    """Run each ready check once on the code as it is; one command shared by many files runs once."""
    from verify import run_gate  # noqa: PLC0415

    rows, ran = [], []
    for c in found:
        if c["state"] != "ready" or c["argv"] in ran:
            continue
        ran.append(c["argv"])
        row = run_gate({"id": f"{c['check']}:{c['file']}", "argv": c["argv"]}, cwd=tree)  # bounded by verify's TIMEOUT
        rows.append(c | {"verdict": row["verdict"], "seconds": row.get("seconds"), "why": str(row.get("why") or "")})
    return rows


def build(tree: Path, wiring: bool, run: bool) -> dict:
    start = time.monotonic()
    by = scan(tree)
    found = checks(tree, by) if by else []
    machine = [{"tool": "git", "found": bool(shutil.which("git"))}] + [
        {"tool": t, "found": not any(c["state"] == f"{t} not installed" for c in found)}
        for t in sorted({c["argv"][0] for c in found if c["argv"]})
    ]
    return {
        "schema": 1,
        "command": "init",
        "atlas_version": str(atlas().get("version")),
        "repository": tree.name,
        "machine": machine,
        "languages": {language: len(files) for language, files in sorted(by.items(), key=lambda kv: -len(kv[1]))},
        "checks": found,
        "wiring": wire(tree, wiring),
        "first_run": first_run(tree, found) if run else [],
        "seconds": round(time.monotonic() - start, 1),
        "exit": 0,
    }


def text(rec: dict, hooks: str) -> str:
    headline = (
        f"headron init: {rec['repository']} (DRY RUN — preview only, no files or hooks modified)"
        if rec.get("dry_run")
        else f"headron init: {rec['repository']}"
    )
    out = [headline, "", "1. This machine"]
    out += [f"   {'found  ' if m['found'] else 'MISSING'} {m['tool']}" for m in rec["machine"]]
    if not all(m["found"] for m in rec["machine"]):
        out.append("   A check whose tool is missing reports NOT RUN until you install it.")
    out += ["", "2. This repository"]
    out += [f"   {n:>5} {language} file(s)" for language, n in rec["languages"].items()] or ["   no file Headron knows"]
    out += ["", "3. What a change must pass (`headron gate <file>` shows them for any file)"]
    for c in rec["checks"]:
        how = shlex.join(c["argv"]) if c["argv"] else f"no established tool does this for {c['language']}"
        out.append(f"   {c['language']:<12} {c['check']:<24} {c['state']:<16} {how}")
    out += ["", "4. Agents and project settings"]
    out += [f"   {w['result']:<10} {w['file']}{'  ' + w['why'] if w.get('why') else ''}" for w in rec["wiring"]]
    out += ["", "5. Git hooks", f"   {hooks}"]
    if rec["first_run"]:
        out += ["", "6. First run, on the code as it is now (before any change of yours)"]
        out += [f"   {r['verdict']:<8} {r['language']:<12} {r['check']:<24} {r['why'][:70]}" for r in rec["first_run"]]
        if any(r["verdict"] != "PASS" for r in rec["first_run"]):
            out.append("   These already fail or cannot run today: a change of yours did not cause them.")
    if "NOT RUN" in "\n".join(out):
        out += ["", "NOT RUN: the check could not run here, so it proves nothing; it is never counted as a pass."]
    next_step = (
        f"DRY RUN completed in {rec['seconds']}s. Run `headron init` to write files and wire hooks."
        if rec.get("dry_run")
        else f"Set up in {rec['seconds']}s. Next: change a file, then `headron verify` and `headron proof <file> --verify`."
    )
    out += ["", next_step]
    return "\n".join(out)


def main(args: argparse.Namespace) -> int:
    code, top = _git(Path.cwd(), "rev-parse", "--show-toplevel")
    if code != 0:
        print("headron init: run it inside a git repository (`git init` first, then commit once)")
        return 1
    tree = Path(top.strip()).resolve()
    dry_run = getattr(args, "dry_run", False)
    wiring = not getattr(args, "no_wiring", False) and not dry_run
    hooks = (
        "skipped (--dry-run: preview only)"
        if dry_run
        else (activate_hooks(tree) if wiring else "skipped (--no-wiring)")
    )
    if is_atlas_checkout(tree):  # Headron's own repository is set up by its contract, never wired by this
        note = f"this is Headron's own repository; it is already set up (`headron verify` checks it). Hooks: {hooks}"
        empty = {"machine": [], "languages": {}, "checks": [], "wiring": [], "first_run": [], "seconds": 0.0}
        rec = {"schema": 1, "command": "init", "atlas_version": str(atlas().get("version")), "repository": tree.name}
        print(json.dumps(rec | empty | {"note": note, "exit": 0}, indent=2) if args.json else f"headron init: {note}")
        return 0
    rec = build(tree, wiring, not getattr(args, "no_run", False) and not dry_run)
    rec["hooks"] = hooks
    if dry_run:
        rec["dry_run"] = True
    print(json.dumps(rec, indent=2) if args.json else text(rec, hooks))
    return rec["exit"]
