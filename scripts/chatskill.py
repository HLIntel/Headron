#!/usr/bin/env python3
"""The claude.ai skill: Headron for a chat, with or without a sandbox, generated whole from atlas.yaml.

atlasgen maps these builders into GENERATED_FILES, so `index --write` writes them and `check` fails
on any drift; release.yml zips models/chat/headron as the upload.
"""

from __future__ import annotations

import re
import shlex

from atlascore import ROOT, atlas, read, routes
from entryglance import glance_lines

# The claude.ai upload: outside skills/, so Claude Code's plugin never loads it twice. contextcost caps
# its description like every shipped skill's.
CHAT_SKILL = "models/chat/headron"
CHAT_SKILL_ASSET = "headron-chat-skill.zip"  # unversioned, so releases/latest/download/ always resolves


def install_lines(owner: str, repository: str) -> list[str]:
    """How ANY chat given the repository turns models/chat/headron into an installed skill: build it, or link it."""
    files = sorted(CHAT_SKILL_FILES)
    return [
        "## Install the chat skill (optional)",
        "",
        "If the user asks to install it, the skill makes guidance available to compatible chats: "
        "the rules, the gates per change class, a proof card, every recorded failure shape "
        "and every language's gate commands, with nothing to fetch or run.",
        "",
        "1. **You can create files** (code execution, an artifact or file tool): fetch each path below from `R` and "
        f"return ONE zip whose root folder is `headron/`, each file at its path under `{CHAT_SKILL}/`. Hand "
        "the user the zip.",
        f"2. **You cannot**: give the user https://github.com/{owner}/{repository}/releases/latest/download/"
        f"{CHAT_SKILL_ASSET}",
        "3. Tell the user: claude.ai → Settings → Capabilities → Skills → Upload skill, choose the zip, "
        "then start a new chat. For Google agents (Antigravity, Gemini, Google AI Studio) or Muse, "
        "import or load the same `headron/` folder.",
        "4. Until it is installed, work from this file for the rest of the session.",
        "",
        "- " + " · ".join(f"`{p}`" for p in files),
        "",
    ]


CHAT_SKILL_DESCRIPTION = (
    "Engineering discipline for code, plans, reviews, debugging and done-claims: label "
    "evidence, name the proving gate, catch known failure shapes."
)
CHAT_SKILL_TOP_SHAPES = 12  # the most-sighted shapes inline; the rest load from references/ only on demand
# A shape whose text names this repository's own code (`branchstate.py`, `headron verify`) teaches nothing on
# someone else's code, so it never goes inline (a chat review, 3.52.0: those entries "just cost tokens").
_REPO_CODE = re.compile(
    r"\b([a-z_]+)\.py\b|`(?:python3? )?(?:scripts/)?([a-z_]+)(?:\.py)?[ `]|\bheadron [a-z]+|\batlas\.[a-z_]+"
)


def chat_md() -> str:
    """CHAT.md: the atlas for a session that cannot run code, generated from atlas.yaml/chat.

    The route table is the one list here that grows by a row per pack, and it earns it: without
    it a chat must fetch atlas.yaml whole to answer "which pack", the whole-repository read this
    atlas exists to prevent. Grouped by pack, so a pack costs one line however many extensions it has.
    The raw base is stated once and every path is relative to it: the URL repeated cost a line each.
    """
    from atlascore import project_manifests

    chat, ident = atlas()["chat"], atlas()["identity"]
    raw = f"https://raw.githubusercontent.com/{ident['owner']}/{ident['repository']}/main/"
    lines = [
        f"# CHAT.md: {ident['project_name']} for a chat session (contract v{read('VERSION').strip()})",
        "",
        "> For chat assistants with or without tools. GENERATED from `atlas.yaml/chat` by "
        "`python scripts/atlas.py index --write`. Do not edit.",
        "",
        *glance_lines(),
        "",
        "**Start with the task.** Use the smallest relevant context, route changed files to their "
        "declared checks, and run checks when tools are available and authorized. Otherwise state "
        "what remains unverified and give the next actionable step.",
        "",
        # A HOSTED CHAT HAS THE TOOL: Headron Desktop hands this file to its chats with the `headron` MCP
        # tool attached, so the install, the fetches and the first reply below are all for a chat without it.
        '**Hosted** (a `headron` tool is attached): call it with argv — `["route", "<file>"]`, '
        '`["gate", "<file>"]`, `["failures"]` — instead of fetching; skip the skill install and the first '
        "reply. Typed tools answer the same questions by name: `brief_file`, `route_context`, "
        "`get_file_gate`, `plan_file_steps`, `search_failures`, `search_practices`, `list_file_gates`; "
        "the changed-file tools route an agent's work. Names and arguments "
        "are declared in `llms-install.md`. The route is read-only and never runs verification. "
        "The processes below still hold.",
        "",
        f"**Raw base** `R` = `{raw}`. Every path below is relative to `R`: fetch it, never recall it.",
        "",
        *install_lines(ident["owner"], ident["repository"]),
        "## Install (paste once)",
        "",
        "```text",
        chat["install"].rstrip(),
        "```",
        "",
        "## First reply to someone who shared this link",
        "",
        str(atlas()["first_sweep"]["instruction"]),
        "",
        *(f"- **{who}:** {what}" for who, what in atlas()["first_sweep"]["settings"].items()),
        "",
        "## Route a file",
        "",
        "Match the extension or filename, then fetch `languages/<pack>/tools.yaml` and nothing else.",
        "",
    ]
    by_pack: dict[str, list[str]] = {}
    for key, pack in sorted({**routes(), **project_manifests()}.items()):
        by_pack.setdefault(pack, []).append(f"`{key}`")
    lines += [f"- {pack}: {' '.join(keys)}" for pack, keys in sorted(by_pack.items())]
    lines += ["", "## Processes", "", "| process | when | steps | returns | stop when |", "|---|---|---|---|---|"]
    for name, spec in chat["processes"].items():
        # .get, never [...]: a missing field is chat_errors' finding to REPORT, and a generator that
        # raised on it first would crash the check before that guard was reached.
        row = [
            spec.get("when", ""),
            " → ".join(spec.get("steps") or []),
            spec.get("returns", ""),
            spec.get("stop_when", ""),
        ]
        lines.append(f"| **{name}** | " + " | ".join(row) + " |")
    lines += [
        "",
        f"## When someone says {', '.join(atlas()['intents'])}",
        "",
        "| they say | it means | a chat does |",
        "|---|---|---|",
    ]
    lines += [f"| **{verb}** | {spec['means']} | {spec['chat']} |" for verb, spec in atlas()["intents"].items()]
    lines += [
        "",
        "## Who hands what to whom",
        "",
        *(f"- **{who}:** {spec['how']} — hands over {spec['hands']}." for who, spec in atlas()["topologies"].items()),
    ]
    lines += [
        "",
        "## Sources",
        "",
        "- `llms.txt` index · `languages/<pack>/tools.yaml` commands · `docs/systems/decisions.yaml` decision records"
        " · `.agent/facts.json` every published figure · `atlas.yaml` everything, and the most expensive",
        "- measured: `benchmarks/ab-latest.json`, `benchmarks/tasks-latest.json`; what each instrument does and "
        "does not prove: `docs/INSTRUMENTS.md`",
        "- verify here, with no outside service: `headron verify` runs the gates; "
        "`headron proof <path> --verify` runs the proof for a routed path",
        "- an agent with a shell plugs in with `python scripts/atlas.py port <path>` and runs the verdict "
        "`python scripts/atlas.py check`, judged on the exit code",
        # THE PLACES, INLINE: a chat cannot run `headron route <dir>`, so each top-level place is named here
        # with the first clause of its atlas.yaml/directory_scopes `is`; `<dir>/HEADRON.md` holds the rest.
        "- places (`<dir>/HEADRON.md` each: what it proves, its traps): "
        + " · ".join(
            f"`{name}/` {str((row or {}).get('is') or '').split(' — ')[0]}"
            for name, row in sorted((atlas().get("directory_scopes") or {}).items())
            if not name.startswith(".")
        )
        + " · `.<runtime>/` each runtime's own wiring",
    ]
    return "\n".join(lines) + "\n"


def _script_stems() -> set[str]:
    return {p.stem for p in (ROOT / "scripts").glob("*.py")} | {"atlas"}


def repo_internal(spec: dict, stems: set[str]) -> bool:
    """True when a failure shape names a script of this repository or a `headron` verb. The caller lists the
    directory once: listing it per shape cost 244 globs in one contract run."""
    text = " ".join(str(spec.get(f, "")) for f in ("shape", "looks_like", "tell", "prevented_by"))
    found = _REPO_CODE.finditer(text)
    return any(m.group(0).startswith(("headron ", "atlas.")) or (m.group(1) or m.group(2)) in stems for m in found)


def _first_clause(text: str) -> str:
    """The lead clause of a ledger field: the inline list is an index, references/ carries the rest."""
    return re.split(r"; | — |\. ", text.strip(), maxsplit=1)[0].rstrip(".")


def _by_sightings() -> list[tuple[str, dict]]:
    return sorted(atlas()["agent_failure_modes"].items(), key=lambda kv: -int(kv[1].get("sightings") or 0))


def _class_gates(name: str) -> list[str]:
    """A change class's gates with `extends` resolved, parent first, each gate once."""
    spec = atlas()["verification_policy"]["profiles"][name]
    inherited = [g for parent in spec.get("extends") or [] for g in _class_gates(parent)]
    return list(dict.fromkeys(inherited + list(spec.get("required") or [])))


def _pack_gate_command(pack: str, gate: str) -> str:
    """Render the same runnable gate the policy resolves, or its disclosed absence."""
    from agentpolicy import gate_resolution

    path = f"languages/{pack}/tools.yaml"
    if not (ROOT / path).is_file():  # a planted tree drops packs; the route guard reports that, not this table
        return "none"
    result = gate_resolution(pack, gate)
    if result.get("state") != "runnable":
        if result.get("needs") == "target":
            return "not runnable; supply a project-specific target or schema"
        return "not runnable; see pack guidance"
    argv = result["argv"]
    command = shlex.join(argv).replace("|", "&#124;")
    input_markers = ("sys.argv[1:]", "System.argv()", "for f in ARGS", "commandArgs(TRUE)")
    if gate == "compiler_or_typechecker" and (
        argv in (["bash", "-n"], ["jq", "empty"], ["rustc"])
        or any(marker in arg for arg in argv for marker in input_markers)
    ):
        command += " <file>"
    elif argv[-1] == "--config":
        command += " <config-file>"
    return f"`{command}`"


def chat_skill() -> str:
    """models/chat/headron/SKILL.md: Headron for any chat — every rule, gate and lesson INLINE.

    CHAT.md routes a chat to files it must fetch and commands it cannot run, so in a plain chat it
    delivers almost nothing (measured by use, 3.52.0). This carries the content itself: claim labels,
    the gates per change class, the most-sighted failure shapes with their tells, and a proof card the
    answer ends on. The long tail sits in references/, which a skill runtime loads only when asked.
    """
    chat = atlas()["chat"]
    modes = atlas()["agent_failure_modes"]
    stems = _script_stems()
    top = [kv for kv in _by_sightings() if not repo_internal(kv[1], stems)][:CHAT_SKILL_TOP_SHAPES]
    lines = [
        "---",
        "name: headron",
        f"description: {CHAT_SKILL_DESCRIPTION}",
        "---",
        "",
        f"# Headron in a chat (contract v{read('VERSION').strip()})",
        "",
        "GENERATED from atlas.yaml by `python scripts/atlas.py index --write`. Do not edit.",
        "",
        "Apply to every answer that writes, reviews, plans or debugs code, or claims something works. "
        "Make every claim checkable. If you can run the gate (a sandbox, code execution), run it and "
        "label the result CONFIRMED; if you cannot, name the command that would check it.",
        "",
        "Scale the ceremony to the change: a snippet of a few lines, a one-line fix or a question with no "
        "change gets one line naming its gate, never the full card.",
        "",
        "## Rules for every answer",
        "",
        "Where a rule says CHAT.md or tools.yaml, read `references/routes.md`: it carries both.",
        "",
        "## MCP, when the chat has it",
        "",
        "A `headron` tool or the typed MCP tools answer the route and gate questions without "
        "fetching: `brief_file` / `route_context` for the file, `search_failures` for its lessons, "
        "`get_file_gate` for the one command, `list_file_gates` for scope and verdicts; `headron` "
        "with argv reaches any other read-only "
        "verb. Names and arguments are declared in `llms-install.md` — never guess one. The route "
        "is read-only and never runs verification: a tool answer is a plan, not a passed check.",
        "",
        chat["install"].rstrip(),
        "",
        "## End every multi-file, risky or done-claiming answer with a proof card",
        "",
        "```text",
        "CHANGE   what changes, in one line",
        "CLASS    the change class below that it falls in",
        "GATES    each gate for that class, with the command for this language (references/routes.md)",
        "PROVEN   what this chat established, labelled CONFIRMED (run or fetched here) / INFERRED",
        "UNPROVEN what still needs a run, and the command that runs it",
        "SHAPES   any failure shape below this answer risks, by id",
        "```",
        "",
        "## Gates per change class",
        "",
        "Pick the narrowest class that covers the change; a change can be in more than one.",
        "",
    ]
    lines += [f"- **{name}**: {', '.join(_class_gates(name))}" for name in atlas()["verification_policy"]["profiles"]]
    lines += ["", "## Processes", ""]
    lines += [
        f"- **{name}** ({spec.get('when', '')}): {' → '.join(spec.get('steps') or [])}. "
        f"Returns {spec.get('returns', '')}. Stop when {spec.get('stop_when', '')}."
        for name, spec in chat["processes"].items()
    ]
    lines += [
        "",
        "## The failure shapes seen most often",
        "",
        "Before you answer, check your own draft against these. Each one was a real, repeated mistake; "
        "shapes about Headron's own code stay in references/.",
        "",
    ]
    lines += [
        f"- **{key}**: tell: {_first_clause(spec['tell'])}. Do instead: {_first_clause(spec['prevented_by'])}."
        for key, spec in top
    ]
    lines += [
        "",
        "## Load only when needed",
        "",
        "- `references/routes.md`: file extension → language pack → the command for each gate",
        f"- `references/shapes.md`: one line per recorded failure shape ({len(modes)}): id, scope, tell. "
        "Find the one that fits, then read only its `## <id>` section of `references/failures.md`",
        f"- `references/moves.md`: every proven move ({len(atlas()['agent_success_patterns'])}), "
        "with when it applies and how to verify it",
        "",
        "## When you or the user get something wrong",
        "",
        "Say so in the same answer, then give a ready-to-paste ledger entry: `id` (snake_case shape "
        "name), `shape`, `looks_like`, `tell`, `prevented_by`. One entry per shape, never per incident.",
    ]
    return "\n".join(lines) + "\n"


def chat_skill_routes() -> str:
    """references/routes.md: every pack's gate commands inlined, so a chat never fetches tools.yaml."""
    from atlascore import project_manifests

    by_pack: dict[str, list[str]] = {}
    for key, pack in sorted({**routes(), **project_manifests()}.items()):
        by_pack.setdefault(pack, []).append(f"`{key}`")
    gates = _class_gates("source_change")
    lines = [
        "# Routes: file → pack → gate commands",
        "",
        "GENERATED from the gate resolver and language manifests. Commands may need a file, "
        "project, or configuration operand; replace placeholders and consult the pack manifest before running them. "
        "For absent gates, see `languages/<pack>/tools.yaml` in "
        "https://github.com/HLIntel/Headron; do not treat a tool name as a passing check.",
        "",
        "| pack | files | " + " | ".join(gates) + " |",
        "|---" * (len(gates) + 2) + "|",
    ]
    lines += [
        f"| {pack} | {' '.join(keys)} | " + " | ".join(_pack_gate_command(pack, g) for g in gates) + " |"
        for pack, keys in sorted(by_pack.items())
    ]
    return "\n".join(lines) + "\n"


def chat_skill_shapes() -> str:
    """references/shapes.md: the index into failures.md, so a chat pulls one entry, never the whole ledger."""
    lines = [
        "# Failure shapes: index",
        "",
        "GENERATED from atlas.yaml/agent_failure_modes. `headron` = about Headron's own code.",
        "",
    ]
    stems = _script_stems()
    lines += [
        f"- `{key}` ({'headron' if repo_internal(spec, stems) else 'any'}): {_first_clause(spec['tell'])}"
        for key, spec in _by_sightings()
    ]
    return "\n".join(lines) + "\n"


def chat_skill_failures() -> str:
    """references/failures.md: the whole failure ledger, most-sighted first."""
    modes = _by_sightings()
    lines = ["# Failure shapes", "", "GENERATED from atlas.yaml/agent_failure_modes, most-sighted first.", ""]
    for key, spec in modes:
        lines += [
            f"## {key}",
            "",
            f"- shape: {spec['shape']}",
            f"- looks like: {spec['looks_like']}",
            f"- tell: {spec['tell']}",
            f"- do instead: {spec['prevented_by']}",
            *(["- not yet seen here: taken from public sources"] if not spec.get("sightings") else []),
            "",
        ]
    return "\n".join(lines)


def chat_skill_moves() -> str:
    """references/moves.md: every proven move, with the failures it answers."""
    lines = ["# Proven moves", "", "GENERATED from atlas.yaml/agent_success_patterns.", ""]
    for key, spec in atlas()["agent_success_patterns"].items():
        lines += [
            f"## {key}",
            "",
            f"- move: {spec['move']}",
            f"- when: {spec['when']}",
            f"- verify: {spec['verification']}",
            f"- answers: {', '.join(spec.get('pairs') or [])}",
            "",
        ]
    return "\n".join(lines)


CHAT_SKILL_FILES = {
    f"{CHAT_SKILL}/SKILL.md": chat_skill,
    f"{CHAT_SKILL}/references/routes.md": chat_skill_routes,
    f"{CHAT_SKILL}/references/failures.md": chat_skill_failures,
    f"{CHAT_SKILL}/references/shapes.md": chat_skill_shapes,
    f"{CHAT_SKILL}/references/moves.md": chat_skill_moves,
}
