#!/usr/bin/env python3
"""port — plug any agent into everything Headron knows about what it is touching: one call, three lenses, five frames.

WHY (3.46.0). Headron answers seventy-odd questions, and an agent only ever met the one a hook asked for: the
rest of its value was invisible until someone knew to ask. The port is the socket. Point it at a file, a
directory or a repository and it hands back, in one compact record, what applies there — route, tier, place,
labels, the gates with their exact commands, the ledger's lessons with their moves, the documents to read,
and the NEXT commands worth running — so the next step is taken from Headron rather than guessed.

    headron port [<target>] [--lens narrow|code|codebase] [--frame codebase|chat|tree|model|agent]
              [--runtime <id>] [--json | --line]

LENSES are distances. `narrow` is one file (what must pass before it changes); `code` is one place (what it
is, what it proves, its traps and documents); `codebase` is the whole tree, sorted by TIER — frontend,
middle-frontend, middle, middle-backend, backend, database — so an agent attacking a system sees which layer
a change lands in before it opens a file. The lens is inferred from the target and may be forced.
FRAMES are audiences. `codebase` (default) carries everything; `chat` drops commands for a model with no
shell; `tree` leads with documents and places; `model` adds the model route and the context budgets; `agent`
adds the PLUG — how this runtime loads Headron and which three hooks keep it plugged in.

THE LINE is the braille of the record: fixed glyphs in a fixed order (atlas.yaml/port/glyphs), coloured by
tier when a terminal allows it and plain under NO_COLOR or a pipe, so a person scans it and a model parses it.
EVERY COMMAND HAS A SOCKET: `port_menu_errors` refuses a `headron` command no lens lists in its next steps —
nothing Headron can do stays out of an agent's sight (the rail against its benefits going unused).

WHAT IT DOES NOT PROVE: that a gate passes or a lesson applies — it routes to the things that decide both.
"""

from __future__ import annotations

import json
import os
import shlex
import sys
from collections import Counter
from pathlib import Path

import changerules
import contextcost
from atlascore import ROOT, atlas, ls_files, resolved_once, route_for, text_of, worktree
from dirscope import layer_gates, layer_label, layer_of, layers, stack_tiers, tier_of
from gateplace import gate_record, plan_record
from importgraph import reach
from localtools import find_tool, local_bin_dirs
from presentation import MODES, colors, heading, paint

LENSES = ("narrow", "code", "codebase")
FRAMES = ("codebase", "chat", "tree", "model", "agent")


REACH_MARKS = {"imports": "↓", "used_by": "↑", "tests": "tests "}  # what a module needs, what needs it


def spec() -> dict:
    return dict(atlas().get("port") or {})


def _tracked(tree: Path, under: str = "") -> list[str]:
    return ls_files(tree, under or ".")


def lens_for(tree: Path, rel: str) -> str:
    if rel in ("", "."):
        return "codebase"
    if (tree / rel).is_dir() and not (tree / rel).resolve().is_relative_to(tree.resolve()):
        raise ValueError(f"REFUSED: {rel} is outside {tree}, so it has no tracked files to list; run port inside it")
    return "code" if (tree / rel).is_dir() else "narrow"


def narrow(tree: Path, rel: str) -> dict:
    import dirscope  # noqa: PLC0415
    import knowledge  # noqa: PLC0415

    route = route_for(rel)
    gates = []
    if route:
        plan = plan_record(rel, route, "default", "source_change", [])
        local = local_bin_dirs(tree / rel)
        for gate in plan.get("required_gates") or []:
            argv = gate_record(rel, gate).get("argv")
            # INSTALLED IS SAID ON THE ROW (B10): a gate printed without it reads as runnable here, and a
            # missing tool then surfaces as `command not found` blamed on the edit.
            gates.append(
                {
                    "gate": gate,
                    "run": shlex.join(argv) if argv else None,
                    "installed": bool(argv) and bool(find_tool(argv[0], local=local)),
                }
            )
    place_name, place = dirscope.scope_for(rel) if tree == resolved_once(ROOT) else ("", {})
    labels = [f"lang/{route}"] if route else []
    labels += [str(place.get("label"))] if place.get("label") else []
    return {
        "route": route,
        "place": place_name or None,
        "labels": labels,
        "gates": gates,
        "lessons": knowledge.lessons_for(rel),
        "traps": [
            *(edit_traps(tree, rel) if tree == resolved_once(ROOT) else []),
            *filter(None, [changerules.keeps(rel)]),
        ],
        **_pointers(tree, rel),
    }


def _pointers(tree: Path, rel: str) -> dict:
    """Where to go next from one of this repository's scripts: the code it touches, its tests and its layer's checks."""
    if tree != resolved_once(ROOT):
        return {}
    near = reach(Path(rel).stem) if rel.startswith("scripts/") and rel.endswith(".py") else None
    return {**({"reach": near} if near else {}), "checks": list(layer_gates([rel]))}


def edit_traps(tree: Path, rel: str) -> list[str]:
    """Gate failures an edit to `rel` can cause, said BEFORE the edit: an entry path's byte budget, the shipped
    install's byte cap, the import pin on the core, and the generated facts a new file changes. Each was found
    only at commit, after the work was done."""
    traps = []
    for name, row in contextcost.measure().items():
        files = [str(f).split(" (one of ")[0] for f, _ in row["files"]]
        if rel in files and row["budget"]:
            traps.append(
                f"entry path '{name}' is {row['bytes']} of {row['budget']} B ({row['budget'] - row['bytes']} left): "
                f"growing {rel} past it fails python scripts/atlas.py check — take bytes out, never raise the budget"
            )
    install = contextcost.footprint()
    if rel in install["files"]:
        cap = int(install["declared"].get("module_bytes") or 0)
        traps.append(
            f"{rel} ships in every install: {install['bytes']} of {cap} B ({cap - install['bytes']} left): growing past "
            "it fails python scripts/atlas.py check — put the code in a module that does not ship"
        )
    if rel == "scripts/atlascore.py":
        pin = (atlas().get("code_shape") or {}).get("core_imports")
        traps.append(
            f"{rel} may import {pin} sibling module(s), lazy ones included: one more fails python scripts/astshape.py — "
            "pass the value in, or put the code in the caller"
        )
    if (tree / rel).is_file() and rel not in _tracked(tree, rel):
        traps.append(
            f"{rel} is untracked: a new file changes generated facts — run python scripts/atlas.py index --write "
            "before committing"
        )
    return traps


def code(tree: Path, rel: str) -> dict:
    import dirscope  # noqa: PLC0415

    files, tiers = _tracked(tree, rel), stack_tiers(tree)
    record = {
        "routes": dict(Counter(r for r in map(route_for, files) if r).most_common(6)),
        "tiers": dict(Counter(tier_of(f, tiers) for f in files).most_common()),
        "read": [f for f in files if f.endswith(".md") and f.count("/") <= rel.count("/") + 2][:12],
    }
    top = rel.split("/", 1)[0]
    if tree == resolved_once(ROOT) and top in dirscope.scopes():
        row = dirscope.scopes()[top] or {}
        record.update(
            {
                "place": top,
                "is": row.get("is"),
                "proves": row.get("proves") or [],
                "traps": list(row.get("traps") or []),
            }
        )
    return record


def codebase(tree: Path) -> dict:
    files, tiers = _tracked(tree), stack_tiers(tree)
    entries = [e for e in ("README.md", "AGENTS.md", "CLAUDE.md", "llms.txt", ".atlas.yaml") if (tree / e).is_file()]
    return {
        "files": len(files),
        "entries": entries,
        "tiers": dict(Counter(tier_of(f, tiers) for f in files).most_common()),
        "routes": dict(Counter(r for r in map(route_for, files) if r).most_common(8)),
    }


def plug(runtime: str | None) -> dict:
    rows = {str(r.get("id")): r for r in atlas().get("runtime_entry") or []}
    row = rows.get(runtime or "", {})
    return {
        "runtime": runtime,
        "loads": row.get("loads"),
        "adapter": row.get("adapter"),
        "hooks": dict(spec().get("hooks") or {}),
        "runtimes": sorted(rows),
    }


def record(
    target: str, lens: str | None, frame: str, runtime: str | None, tree: Path | None = None, sweep: bool = False
) -> dict:
    """One record for a target. `tree` defaults to the caller's worktree; a target given relative to an
    explicit tree is read there, so a generator draws this atlas from any directory, inside git or not."""
    if tree is None:  # the CLI: a target is relative to where the caller stands
        tree = worktree()
        rel = os.path.relpath(Path(target).resolve(), tree) if target not in ("", ".") else "."
    else:  # a generator: a target is relative to the tree it names, wherever the process stands
        rel = target if target not in ("", ".") else "."
    rel = "." if rel == "." else rel.replace(os.sep, "/")
    lens = lens or lens_for(tree, "" if rel == "." else rel)
    body = narrow(tree, rel) if lens == "narrow" else code(tree, rel) if lens == "code" else codebase(tree)
    out = {
        "schema": "headron-port/1",
        "atlas_version": str(atlas().get("version")),
        "target": rel,
        "lens": lens,
        "frame": frame,
        "tier": tier_of(rel, stack_tiers(tree)) if lens == "narrow" else None,
        "layer": layer_of(rel, layers(tree)) if lens == "narrow" and layers(tree) else None,
        **body,
        "next": list((spec().get("menus") or {}).get(lens) or []),
    }
    if frame == "chat":
        out = {k: v for k, v in out.items() if k not in ("gates", "next")}
    elif frame == "model":
        policy = atlas().get("context_policy") or {}
        out["model"] = {
            "routes": atlas().get("model_routes") or {},
            "mcp_server_tokens": policy.get("mcp_server_tokens"),
        }
    elif frame == "agent":
        out["plug"] = plug(runtime)
        from contextcost import entry_accounting  # noqa: PLC0415

        out["entry_accounting"] = entry_accounting("E1" if lens != "narrow" else "E2")
        if lens == "codebase":  # the branch, not a file: how far the default branch moved under it (3.53.0)
            out["upstream"] = upstream(tree)
    if sweep or (frame == "agent" and lens == "codebase"):
        import sweep as sw  # noqa: PLC0415

        out["sweep"] = sw.sweep_record(tree)
    out["line"] = line(out, color=False)
    return out


def upstream(tree: Path) -> dict:
    """The upstream count beside its bound; a None count is NOT RUN (no origin ref), never a clean 0."""
    from upstream import upstream_count  # noqa: PLC0415

    policy = atlas().get("branch_policy") or {}
    base = policy.get("default_base") or "main"
    return {
        "count": upstream_count(tree, base),
        "base": base,
        "bound": (policy.get("upstream_bound") or {}).get("max_behind_commits"),
    }


def line(rec: dict, color: bool) -> str:
    """The braille of the record: fixed glyphs, fixed order, one line — atlas.yaml/port/glyphs names each."""
    g, colours = spec().get("glyphs") or {}, spec().get("colors") or {}
    lens_glyph = (g.get("lens") or {}).get(rec["lens"], "?")
    parts = [f"{lens_glyph} {rec['target']}"]
    if rec.get("tier"):
        tier = rec["tier"]
        parts.append(paint(f"{(g.get('tier') or {}).get(tier, '·')}{tier}", colours.get(tier), color))
    if rec.get("layer"):
        parts.append(layer_label(rec["layer"]))
    if rec.get("tiers"):
        parts.append(
            " ".join(
                paint(f"{(g.get('tier') or {}).get(t, '·')}{n}", colours.get(t), color)
                for t, n in rec["tiers"].items()
                if t != "none"
            )
        )
    parts += [x for x in (rec.get("route"), rec.get("place") and f"{g.get('place', '⌂')}{rec['place']}") if x]
    if rec.get("gates"):
        parts.append(paint(f"{g.get('gate', 'req:')}{len(rec['gates'])}", colours.get("gate"), color))
    if near := rec.get("reach"):
        parts.append(" ".join(f"{mark}{len(near[key])}" for key, mark in REACH_MARKS.items()))
    if rec.get("lessons"):
        parts.append(paint(f"{g.get('lesson', '⚠')}{len(rec['lessons'])}", colours.get("lesson"), color))
    if up := rec.get("upstream"):
        over = up["count"] is None or up["bound"] is not None and up["count"] > up["bound"]
        shown = "?" if up["count"] is None else up["count"]
        parts.append(paint(f"{g.get('upstream', '↓')}{shown}", colours.get("lesson") if over else None, color))
    if rec.get("next"):
        parts.append(f"{g.get('next', '→')} {invocation(rec['next'][0], rec['target'])}")
    return " │ ".join(parts)


def _gate_lesson_lines(rec: dict, verbose: bool) -> list[str]:
    out: list[str] = []
    for gate in rec.get("gates") or []:
        missing = (
            "  [NOT INSTALLED here: NOT RUN, never a pass]" if gate["run"] and not gate.get("installed", True) else ""
        )
        if verbose or missing or rec["frame"] == "agent":
            out.append(f"  gate {gate['gate']}: {gate['run'] or 'no runnable command declared'}{missing}")
    if verbose or rec["frame"] == "agent":
        for lesson in rec.get("lessons") or []:
            out.append(f"  lesson {lesson['failure']}" + (f" — do: {lesson['do']}" if lesson.get("do") else ""))
    return out


def _extra_lines(rec: dict, verbose: bool) -> list[str]:
    out: list[str] = []
    for key in REACH_MARKS:
        if names := (rec.get("reach") or {}).get(key):
            more = f" +{len(names) - 12}" if len(names) > 12 else ""
            out.append(f"  {key.replace('_', ' ')}: {' '.join(names[:12])}{more}")
    if rec.get("checks"):
        out.append(f"  checks: {' '.join(rec['checks'])}  (python scripts/verify.py --changed)")
    if rec.get("plug"):
        p = rec["plug"]
        out.append(f"  plug {p['runtime'] or '<--runtime>'}: loads {p['loads']} · adapter {p['adapter']}")
        out += [f"  hook {when}: {run}" for when, run in p["hooks"].items()]
    if rec.get("sweep"):
        sw_top = rec["sweep"].get("topology") or {}
        out.append(
            f"  sweep: {sw_top.get('total_files')} files across {len(sw_top.get('tiers') or {})} tiers · "
            f"{len(sw_top.get('shards') or {})} shards · {len(rec['sweep'].get('tunnels') or [])} tunnels"
        )
        out.append(
            f"  instant search: {rec['sweep'].get('instant_search', {}).get('symbol_lookup', 'headron find <query>')}"
        )
    if rec.get("next"):
        import commands  # noqa: PLC0415

        table = commands.command_table()
        out.extend(["NEXT COMMAND", "  " + invocation(rec["next"][0], rec["target"], table)])
        if verbose:
            out.extend("  " + invocation(c, rec["target"], table) for c in rec["next"][1:])
    return out


def text(rec: dict, color: bool, verbose: bool = False) -> str:
    out = [f"{heading('PORT', color)}  v{rec['atlas_version']}", rec["target"]]
    for key, label in (
        ("route", "Language"),
        ("tier", "Tier"),
        ("layer", "Layer"),
        ("place", "Scope"),
        ("lens", "View"),
    ):
        if rec.get(key):
            out.append(f"  {label:<18}{rec[key]}")
    for key, label in (("gates", "Required checks"), ("lessons", "Relevant lessons")):
        if key in rec:
            out.append(f"  {label:<18}{len(rec[key] or [])}")
    if rec.get("tiers") or rec.get("upstream"):
        out.append(line(rec, color))
    out += _gate_lesson_lines(rec, verbose)
    if rec.get("proves"):
        out.append("  proves: " + " · ".join(rec["proves"]))
    out += [f"  trap {trap}" for trap in rec.get("traps") or []]
    if rec.get("read"):
        out.append("  read: " + " · ".join(rec["read"][:6]))
    return "\n".join(out + _extra_lines(rec, verbose))


TARGET_DESTS = ("path", "language")  # positionals the port's own target fills


def invocation(command: str, target: str, table: dict[str, dict] | None = None) -> str:
    """`headron <command>` with every REQUIRED positional filled: the target where the parser names a path,
    the first choice where it lists choices, `<dest>` elsewhere. Read from the parser, never typed, so a printed
    next step is one an agent can run (B: `headron gate` printed bare exited 2). `port_menu_errors` parses each one back — the renderer is its proof."""
    import commands  # noqa: PLC0415

    row = (commands.command_table() if table is None else table).get(command) or {}
    words = ["headron", command]
    for action in [a for a in row.get("arguments") or [] if not a.option_strings and a.nargs not in ("?", "*")]:
        words.append(
            shlex.quote(target)
            if action.dest in TARGET_DESTS
            else str(action.choices[0])
            if action.choices
            else f"<{action.dest}>"
        )
    return " ".join(words)


PLUG = "atlas.py port"


def loaded_text(rel: str) -> str:
    """What a runtime reads from its entry file, with Claude Code's `@path` imports expanded one level."""
    text = text_of(ROOT / rel) if (ROOT / rel).is_file() else ""
    return "\n".join(
        text_of(ROOT / ln[1:].strip()) if ln.startswith("@") and (ROOT / ln[1:].strip()).is_file() else ln
        for ln in text.splitlines()
    )


def plug_line(runtime: str) -> str:
    """The socket as one line, for the file a runtime loads — generated, so no entry file names it by hand."""
    frame = "chat" if runtime == "chat" else "agent"
    hooks = " · ".join(f"{when} `{run}`" for when, run in (spec().get("hooks") or {}).items())
    return f"**Plug in:** `python scripts/{PLUG} <file|dir|.> --frame {frame}`: route, tier, gates, lessons, next steps. Hooks: {hooks}."


def declared_only(path: str) -> str | None:
    """Why a hand edit to this path is a write to the OUTPUT, or None. Read from atlas.yaml, never retyped.

    atlas.yaml itself is the declaration: it is changed through `safeedit.py`, which refuses an edit that
    matches 0 or 2 places and reads the YAML back. A generated file is rewritten by `index --write`."""
    from pathlib import Path  # noqa: PLC0415

    import dirscope  # noqa: PLC0415
    from atlascore import ROOT, atlas  # noqa: PLC0415

    try:
        rel = Path(path).expanduser().resolve().relative_to(resolved_once(ROOT)).as_posix()
    except (OSError, ValueError):
        return None  # a file in another repository is not this atlas's to guard
    if rel == "atlas.yaml":
        return (
            "atlas.yaml is changed through scripts/safeedit.py (replace_once / write_yaml_verified), not a direct edit"
        )
    if rel in set(atlas().get("generated_files") or []) | dirscope.generated_references():
        return f"{rel} is GENERATED: change atlas.yaml, then `python scripts/atlas.py index --write`"
    return None


def port_menu_errors() -> list[str]:
    """Every `headron` command is reachable from some lens, and every runtime's entry file names the port —
    nothing Headron can do stays out of an agent's sight, and no runtime arrives unplugged."""
    import commands  # noqa: PLC0415

    parser, sub = commands.build_parser()
    listed = {c for menu in (spec().get("menus") or {}).values() for c in menu or []}
    errors = [
        f"headron {name} is on no port menu (atlas.yaml/port/menus) — an agent plugged in would never be told it exists"
        for name in sorted(sub.choices)
        if name not in listed and name != "port"
    ]
    errors += [
        f"atlas.yaml/port/menus names `{c}`, which is not a headron command" for c in sorted(listed - set(sub.choices))
    ]
    unknown = [t for t in atlas().get("stack_tiers") or {} if t not in ((spec().get("glyphs") or {}).get("tier") or {})]
    errors += [
        f"{row.get('loads')}: runtime `{row.get('id')}` loads it and it does not name `{PLUG}` — the runtime "
        "is not plugged in"
        for row in atlas().get("runtime_entry") or []
        if PLUG not in loaded_text(str(row.get("loads")))
    ]
    table = commands.command_table(parser)
    for printed in (invocation(name, "README.md", table) for name in sorted(listed & set(sub.choices))):
        argv = [w if not w.startswith("<") else "x" for w in printed.split()[1:]]
        try:
            with open(os.devnull, "w") as sink, __import__("contextlib").redirect_stderr(sink):
                parser.parse_args(argv)
        except SystemExit:
            errors.append(
                f"port prints `{printed}`, which `headron` refuses to parse — a next step an agent cannot run"
            )
    return errors + [f"tier `{t}` has no glyph in atlas.yaml/port/glyphs/tier" for t in unknown]


def main(argv: list[str]) -> int:
    import argparse  # noqa: PLC0415

    parser = argparse.ArgumentParser(prog="headron port")
    parser.add_argument("target", nargs="?", default=".")
    parser.add_argument("--lens", choices=LENSES)
    parser.add_argument("--frame", choices=FRAMES, default="codebase")
    parser.add_argument("--runtime", default=None, choices=plug(None)["runtimes"])
    parser.add_argument("--json", action="store_true")
    for flag, help_text in MODES.items():
        parser.add_argument(flag, action="store_true", help=help_text)
    parser.add_argument("--sweep", action="store_true", help="perform a fast semantic sweep")
    args = parser.parse_args(argv)
    rec = record(args.target, args.lens, args.frame, args.runtime, sweep=args.sweep)
    color = colors(args.plain)
    print(
        json.dumps(rec, indent=2)
        if args.json
        else rec["target"]
        if args.quiet
        else line(rec, color)
        if args.line
        else text(rec, color, args.verbose)
    )
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
