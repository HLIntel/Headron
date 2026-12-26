#!/usr/bin/env python3
"""declarations_are_read: a block in atlas.yaml that no program reads is a promise, so each is read here.

WHY (3.11.0). An audit grepped every top-level block for a reader and found several with none: issue_routes,
model_routes membership, front_end, drift_review's settings, the paths and verbs inside topologies and
first_sweep, and branch_policy/landed_states. A block nobody reads drifts silently — front_end/reads had
already been split on its commas into six items, half of them fragments, and nothing noticed.
Each check below refuses the one shape that block can rot into; atlasinv registers them as one invariant.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from atlascore import ROOT, atlas, route_targets, text_of

FRONT_END_STATES = {"planned", "built"}


def _cli_verbs() -> set[str]:
    from commands import command_table  # noqa: PLC0415

    return set(command_table())


def _mcp_servers() -> set[str]:
    path = ROOT / ".vscode/mcp.json.example"
    return set((json.loads(text_of(path)).get("servers") or {})) if path.exists() else set()


def issue_route_errors() -> list[str]:
    a = atlas()
    known = (
        set(route_targets())
        | set(a.get("gate_tools") or {})
        | set(a.get("tool_profiles") or {})
        | {str(e.get("id")) for e in a.get("runtime_entry") or []}
        | set(a.get("runtime_roles") or {})
        | _mcp_servers()
        | set(a.get("issue_route_terms") or [])
    )
    return [
        f"issue_routes/{issue} names '{term}': not a route, gate, profile, runtime, MCP server or issue_route_terms word"
        for issue, terms in (a.get("issue_routes") or {}).items()
        for term in terms or []
        if term not in known
    ]


def model_route_errors() -> list[str]:
    a = atlas()
    roles = a.get("runtime_roles") or {}
    members = {str(e.get("id")) for e in a.get("runtime_entry") or []} | set(roles)
    hosts = {r for r, role in roles.items() if role == "multi_agent_host"}
    errors = [
        f"model_routes/{work} names '{m}', which is neither a runtime_entry id nor a runtime_roles key"
        for work, ms in (a.get("model_routes") or {}).items()
        for m in ms or []
        if m not in members
    ]
    errors += [
        f"model_routes/{work} names {m}, a multi_agent_host: a host is not a model"
        for work, ms in (a.get("model_routes") or {}).items()
        for m in ms or []
        if m in hosts
    ]
    return errors


def front_end_errors() -> list[str]:
    spec = atlas().get("front_end") or {}
    errors = (
        []
        if spec.get("status") in FRONT_END_STATES
        else [f"front_end/status '{spec.get('status')}' is not one of {sorted(FRONT_END_STATES)}"]
    )
    for item in spec.get("reads") or []:
        path = str(item).split(" ", 1)[0]
        if "(" in str(item) and ")" not in str(item) or ")" in str(item) and "(" not in str(item):
            errors.append(f"front_end/reads holds a fragment, '{item}' — a flow value split on a comma")
        elif "/" in path and path.endswith(".json") and not (ROOT / path).is_file():
            errors.append(f"front_end/reads names {path}, which is not in the tree")
    return errors


def drift_review_errors() -> list[str]:
    spec = atlas().get("drift_review") or {}
    tiers = spec.get("tiers") or {}
    errors = [] if float(spec.get("horizon_hours") or 0) > 0 else ["drift_review/horizon_hours is not positive"]
    hot, cold = float(tiers.get("hot", 0)), float(tiers.get("cold", 0))
    if not (0 <= hot <= 1 and 0 <= cold <= 1 and hot + cold <= 1):
        errors.append(f"drift_review/tiers hot {hot} + cold {cold} is not a split of one tree")
    return errors


def prose_reference_errors() -> list[str]:
    """Backticked paths and `atlas.py <verb>` inside topologies and first_sweep must still exist."""
    a, verbs = atlas(), _cli_verbs()
    texts = [(f"topologies/{k}", json.dumps(v)) for k, v in (a.get("topologies") or {}).items()]
    texts += [("first_sweep", json.dumps(a.get("first_sweep") or {}))]
    errors: list[str] = []
    for where, text in texts:
        for token in re.findall(r"`([^`]+)`", text):
            words = token.split()
            for w in words:
                if (
                    re.fullmatch(r"[\w./-]+\.(py|md|json|yml|yaml)", w)
                    and "<" not in w
                    and not (ROOT / w).exists()
                    and not (ROOT / "scripts" / w).exists()
                ):
                    errors.append(f"{where} names `{w}`, which is not in the tree")
            at = next((i for i, w in enumerate(words) if w.endswith("atlas.py")), None)
            if at is not None and at + 1 < len(words):
                verb = words[at + 1]
                if not verb.startswith("-") and verb not in verbs:
                    errors.append(f"{where} runs `atlas.py {verb}`, which the CLI does not have")
            for flag in (w for w in words if w.startswith("--")):
                script = next((w for w in words if w.endswith(".py")), None)
                source = ROOT / "scripts" / str(script).split("/")[-1] if script else None
                if source and source.is_file() and flag not in text_of(source):
                    errors.append(f"{where} passes `{flag}` to {script}, which never reads it")
    return errors


def landed_state_errors() -> list[str]:
    """Each declared landing state is one branchstate reports; renaming either side must fail.

    A WHOLE WORD (3.42.0): a substring test read `shipped` as reported because a docstring said
    "unshipped", and the planted state passed."""
    source = text_of(ROOT / "scripts/branchstate.py")
    states = (atlas().get("branch_policy") or {}).get("landed_states") or {}
    return [
        f"branch_policy/landed_states declares '{s}', which branchstate.py never reports"
        for s in states
        if not re.search(rf"\b{re.escape(s)}\b", source)
    ] or ([] if states else ["branch_policy/landed_states is empty"])


SLOW_GUIDES = ("integrations/", "docs/systems/", "docs/wiki/", "languages/")


def guide_reference_errors() -> list[str]:
    """Hand-written guides must not name a harness script or an `atlas.py` verb that no longer exists.

    MEASURED (3.14.0, 60 days of history): generated files change hourly and cannot drift; these guides
    change about daily, are written by hand, and name scripts that change hourly — the one place a
    reference goes stale unseen. The check is that stale edge: every script path and verb they cite.
    """
    from atlascore import tracked  # noqa: PLC0415

    verbs, errors = _cli_verbs(), []
    for path in tracked():
        rel = str(path.relative_to(ROOT))
        if not rel.startswith(SLOW_GUIDES) or path.suffix != ".md":
            continue
        for token in re.findall(r"`([^`\n]+)`", text_of(path)):
            words = token.split()
            errors += [
                f"{rel} names `{w}`, which is not in the tree"
                for w in words
                if re.fullmatch(r"scripts/[\w.-]+\.py", w) and not (ROOT / w).exists()
            ]
            at = next((i for i, w in enumerate(words) if w.endswith("atlas.py")), None)
            if at is not None and at + 1 < len(words) and words[at + 1][0] not in "-<" and words[at + 1] not in verbs:
                errors.append(f"{rel} runs `atlas.py {words[at + 1]}`, which the CLI does not have")
    return errors


# WHAT A WORKFLOW, HOOK OR PLUGIN EXECUTES MUST EXIST (3.58.0). MEASURED: the skill moved to models/chat
# at 3.56.0 and release.yml kept `cd chat`; every check passed, and v3.57.0 was tagged with no release.
# guide_reference_errors reads only script paths in guides. Read: `cd X`, `-C X`, `--file X`,
# `--config X` anywhere, and any token under a tracked top-level directory. A `$`, `/`, `~` or glob
# token is runtime-made, never judged.
_EXEC_OP = re.compile(r"""(?:\bcd|\s-C|--file[= ]|--config[= ])\s*["']?([\w./${}*-]+)""")


def executed_path_errors(sources: dict[str, str] | None = None) -> list[str]:
    """Every literal relative path a workflow `run:`, a .githooks script or a plugin hook names exists."""
    from atlascore import tracked  # noqa: PLC0415

    rels = [str(p.relative_to(ROOT)) for p in tracked()]
    if sources is None:
        sources = {
            r: text_of(ROOT / r)
            for r in rels
            if (r.startswith((".github/workflows/", ".githooks/")) and not r.endswith(".md"))
            or r in (".claude-plugin/plugin.json", "scripts/cipipeline.py")
        }
    tops = sorted({r.split("/")[0] for r in rels if "/" in r})
    under = re.compile(r"(?<![\w$/.{-])((?:%s)/[\w./*-]*[\w*-])" % "|".join(map(re.escape, tops)))
    errors = []
    for rel, text in sources.items():
        for number, line in enumerate(text.splitlines(), 1):
            stripped = line.strip().replace("${CLAUDE_PLUGIN_ROOT}/", "")
            if stripped.startswith(("#", "uses:", "- uses:")):
                continue
            for token in {t.rstrip(".") for t in _EXEC_OP.findall(stripped) + under.findall(stripped)}:
                if not token.startswith(("$", "/", "~")) and not set(token) & set("*{") and not (ROOT / token).exists():
                    errors.append(f"{rel}:{number} executes `{token}`, which is not in the tree")
    return errors


def role_errors() -> list[str]:
    """Every role runs under a declared task profile and process, and says what it hands back and when it ends."""
    a = atlas()
    errors = []
    for name, spec in (a.get("agent_roles") or {}).items():
        spec = spec or {}
        errors += [
            f"agent_roles/{name} names no {f}"
            for f in ("task_profile", "may", "may_not", "hands_back", "ends_when")
            if not str(spec.get(f) or "").strip()
        ]
        if spec.get("task_profile") not in (a.get("task_profiles") or {}):
            errors.append(
                f"agent_roles/{name} runs under task profile '{spec.get('task_profile')}', which is not declared"
            )
        if "writes" in spec and not isinstance(spec["writes"], bool):
            errors.append(
                f"agent_roles/{name}/writes is {spec['writes']!r}, not a boolean — the sandbox "
                "refuses writes only on `false`, so any other value grants them"
            )
        if spec.get("process") and spec["process"] not in (a.get("processes") or {}):
            errors.append(f"agent_roles/{name} follows process '{spec['process']}', which is not declared")
    return errors or ([] if a.get("agent_roles") else ["atlas.yaml declares no agent_roles"])


_PROFILE_ROSTERS = {
    "tools": "tool_profiles",
    "actions": "pack_actions",
    "gates": "gate_tools",
    "context": "context_policy/modes",
    "class_floor": "verification_policy/profiles",
    "controls": "agent_policy/controls",
}


def _class_required(name: str, seen: frozenset[str] = frozenset()) -> set[str]:
    """Every gate a change class requires, including the ones it inherits by `extends`."""
    classes = (atlas().get("verification_policy") or {}).get("profiles") or {}
    spec = classes.get(str(name)) or {}
    out = set(spec.get("required") or [])
    for parent in spec.get("extends") or []:
        if str(parent) not in seen:
            out |= _class_required(str(parent), seen | {str(name)})
    return out


def task_profile_errors() -> list[str]:
    """Every field of every task profile resolves, and `gates` adds to its class floor rather than retyping it.

    WHY (3.61.0). The list was 13 flat lists of free text, and MEASURED on this file 39 of its 54
    distinct names resolved to nothing here — so `task_profiles/security` could retype its own gates
    into a list that DISAGREED with security_sensitive's, and the two `dbhub` spellings printed side
    by side in a generated table. The fields below are only worth having if a name in one of them
    cannot be invented, which is what this reads.
    """
    a = atlas()
    profiles = a.get("task_profiles") or {}
    rosters = {
        "tools": set(a.get("tool_profiles") or {}),
        "actions": set(a.get("pack_actions") or {}),
        "gates": set(a.get("gate_tools") or {}),
        "context": set(((a.get("context_policy") or {}).get("modes")) or {}),
        "class_floor": set(((a.get("verification_policy") or {}).get("profiles")) or {}) | {"none"},
        "controls": set(((a.get("agent_policy") or {}).get("controls")) or {}),
    }
    required_fields = ("tools", "actions", "gates", "context", "class_floor", "pack")
    errors: list[str] = []
    for name, spec in profiles.items():
        if not isinstance(spec, dict):
            errors.append(
                f"task_profiles/{name} is {type(spec).__name__}, not a mapping of declared "
                "fields — a flat list is free text, and a name in it resolves to nothing"
            )
            continue
        errors += [f"task_profiles/{name} names no {f}" for f in required_fields if f not in spec]
        for field, roster in rosters.items():
            value = spec.get(field)
            if value is None:
                continue
            scalar = field in ("context", "class_floor")
            if (scalar and not isinstance(value, str)) or (not scalar and not isinstance(value, list)):
                errors.append(f"task_profiles/{name}/{field} has an invalid type")
                continue
            for member in [value] if scalar else value:
                if str(member) not in roster:
                    errors.append(
                        f"task_profiles/{name}/{field} names '{member}', which "
                        f"{_PROFILE_ROSTERS[field]} does not declare"
                    )
        if not isinstance(spec.get("pack"), bool):
            errors.append(
                f"task_profiles/{name}/pack is {spec.get('pack')!r}, not a boolean — "
                "whether a language pack answers this profile is a fact, not a hint"
            )
        floor = str(spec.get("class_floor") or "")
        if floor == "none" and not str(spec.get("why_no_class") or "").strip():
            errors.append(
                f"task_profiles/{name} takes no class floor and states no why_no_class — "
                "a task that commits nothing has to say so"
            )
        elif floor and floor != "none":
            gates = spec.get("gates")
            retyped = (
                sorted({g for g in gates if isinstance(g, str)} & _class_required(floor))
                if isinstance(gates, list)
                else []
            )
            if retyped:
                errors.append(
                    f"task_profiles/{name}/gates retypes {', '.join(retyped)}, which "
                    f"class floor {floor} already requires — adds only, like risk_modifiers, "
                    "so the two copies cannot disagree"
                )
    # A FLOOR THAT NOTHING COMPARES IS DECORATION. Every process runs under a profile and declares its
    # own change class; that class wins, and this reads that it is not LESS than the profile's floor.
    for pname, pspec in (a.get("processes") or {}).items():
        wanted = str((pspec or {}).get("task_profile") or "")
        if wanted and wanted not in profiles:
            # agent_roles already refuses an undeclared task profile; a process named one unchecked.
            errors.append(f"processes/{pname} runs under task profile '{wanted}', which is not declared")
        spec = profiles.get(wanted) or {}
        floor = str(spec.get("class_floor") or "") if isinstance(spec, dict) else ""
        if not floor or floor == "none":
            continue
        missing = sorted(_class_required(floor) - _class_required(str((pspec or {}).get("change_class"))))
        if missing:
            errors.append(
                f"processes/{pname} declares change class '{(pspec or {}).get('change_class')}', "
                f"which requires neither {' nor '.join(missing)} — but it runs under task "
                f"profile '{pspec.get('task_profile')}', whose floor {floor} does; a floor "
                "is the minimum and a process may not lower it"
            )
    answered = {str(n) for n, spec in profiles.items() if isinstance(spec, dict) and spec.get("pack") is True}
    try:
        schema = json.loads(text_of(ROOT / "tools/tools.schema.json"))
        declared = set(schema["properties"]["profiles"]["required"])
    except (OSError, KeyError, ValueError) as exc:
        return errors + [f"tools/tools.schema.json profiles unreadable: {exc}"]
    if answered != declared:
        errors.append(
            "task_profiles marked `pack: true` are "
            f"{sorted(answered)} but tools/tools.schema.json requires {sorted(declared)} — "
            "two lists for one question, and a pack cannot answer what the schema omits"
        )
    return errors or (["atlas.yaml declares no task_profiles"] if not profiles else [])


COUNTED = (
    r"language|route|pack|gate|test|case|instrument|invariant|file|document|module|script|tool|manifest|"
    r"model|runtime|token|command|check|shape|extension|question|task|entr(?:y|ies)|dependenc(?:y|ies)|line|KiB|MiB|MB"
)
NUMBER = re.compile(r"(?<![\w.v/-])(\d[\d,]*\d|\d{2,})\s+(?:" + COUNTED + r")s?\b", re.I)
# A PERCENTAGE IS A CLAIM TOO (3.22.0). The first guard read only a digit beside a counted noun, so every
# "90% fewer tokens" walked past it — the most quotable shape in the repository, and the one a reader trusts most.
# A ZOOM LEVEL IS A TEST SETTING, not a measurement: "200% zoom" names the condition to check under.
PERCENT = re.compile(r"(?<![\w.-])(?<!zoom )\d{1,3}(?:\.\d+)?\s?%(?! (?:text )?zoom)")
STAMP = re.compile(r"measured at v?\d+\.\d+|\bv?\d+\.\d+\.\d+\b|\b20\d\d-\d\d-\d\d\b")
# THE RULE'S OWN ESCAPES, not an exemption list: "generate it, or NAME THE INSTRUMENT that prints it" —
# so a line naming a scripts/*.py, carrying a source URL, or attributing a quoted law to its author
# (Cargill, Brooks) is already answering the question the guard asks.
SOURCED = re.compile(r"scripts/[\w.-]+\.py|https?://|arXiv:[\d.]+|doi:|\([A-Z][a-z]+(?:[ &-][A-Z][a-z]+)*\)")


def number_drift_errors() -> list[str]:
    """No number typed beside a counted thing in ANY tracked document, unless it is stamped as a record (3.21.0).

    THE OWNER'S HARDEST RULE. A live count is generated or named by the instrument that prints it; a past
    measurement is a record and carries the version it was measured at. Its first sweep found 18: one stale
    ("29 language routes" against 36), three caps restated beside the constants that enforce them (one of
    which, an advisory 80-line function limit, contradicted the enforced cap), and fourteen unstamped
    records. Generated files and blocks are exempt: the build computed those numbers.
    """
    from atlascore import tracked  # noqa: PLC0415

    generated = set(atlas().get("generated_files") or [])
    errors = []
    for path in tracked():
        rel = str(path.relative_to(ROOT))
        if path.suffix not in (".md", ".txt") or rel in generated or not path.is_file():
            continue
        text = re.sub(r"<!-- BEGIN generated.*?<!-- END generated[^>]*-->", "", text_of(path), flags=re.S)
        if text.lstrip().startswith(("# CLAUDE.md", "# AGENTS.md", "<!-- GENERATED")) or "GENERATED by" in text[:400]:
            continue
        for n, line in enumerate(text.splitlines(), 1):
            # A COMMAND LINE IS NOT A SOURCE: `python scripts/atlas.py gate ... # 90% fewer tokens` names the
            # command being documented, not the instrument that measured the claim beside it (3.22.0).
            if STAMP.search(line) or (SOURCED.search(line) and not re.match(r"\s*(\$|python|headron|git|gh)\b", line)):
                continue
            errors += [
                f"{rel}:{n} types '{m.group(0)}' — generate it, name its instrument, or stamp it (measured at vX)"
                for m in list(NUMBER.finditer(line)) + list(PERCENT.finditer(line))
            ]
    return errors


def decision_evidence_errors() -> list[str]:
    """Every decision carries data (a number with a source), a trend and the human side — or waits on the backlog."""
    from knowledge import decision_records  # noqa: PLC0415

    records, backlog = decision_records(), set(atlas().get("decision_evidence_backlog") or [])
    errors = []
    for name, spec in records.items():
        ev = (spec or {}).get("evidence") or {}
        if name in backlog:
            if ev:
                errors.append(f"decision {name} now has evidence — remove it from decision_evidence_backlog")
            continue
        missing = [f for f in ("data", "trend", "human") if not str(ev.get(f) or "").strip()]
        if missing:
            errors.append(
                f"decision {name} carries no evidence {'/'.join(missing)}: data with its source, the trend, who pays"
            )
        elif not re.search(r"\d|UNMEASURED", str(ev["data"])) or not re.search(
            r"https?://|\.py\b|UNMEASURED", str(ev["data"])
        ):
            errors.append(f"decision {name} evidence/data holds no number with a source (or an explicit UNMEASURED)")
    return errors


# uvx flags whose next word is a value, never the tool being run.
_UVX_VALUE_FLAGS = {"--with-requirements", "--with-editable", "--python", "-p", "--index", "--index-url"}


def unpinned_uvx(argv: list) -> list[str]:
    """The package specs in a uvx argv that pin no version; uvx resolves those to the newest release.

    The evidence key hashes argv and the uv binary, so a new release under an unpinned spec would not
    change the key: yesterday's PASS would stand for a tool that never ran."""
    args = [str(a) for a in argv or []]
    if not args or args[0] != "uvx":
        return []
    specs: list[str] = []
    tool, named_by_from, i = "", False, 1
    while i < len(args):
        word = args[i]
        if word in ("--from", "--with"):
            specs.append(args[i + 1] if i + 1 < len(args) else "")
            named_by_from = named_by_from or word == "--from"
            i += 2
        elif word in _UVX_VALUE_FLAGS:
            i += 2
        elif word.startswith("-"):
            i += 1
        else:
            tool = word
            break
    specs += [] if named_by_from else [tool]
    return [s for s in specs if not re.search(r"==|@\d", s)]


def gate_timeout_errors(gate: dict) -> list[str]:
    """A done_set gate's optional `timeout_ms` is a positive integer of milliseconds, or absent.

    verify.gate_timeout falls back to its 900 s default on any other value, so a typo ("900", 0, true) would
    run under a budget nobody declared; the declaration is refused instead of read past."""
    if "timeout_ms" not in gate:
        return []
    raw = gate["timeout_ms"]
    if isinstance(raw, int) and not isinstance(raw, bool) and raw > 0:
        return []
    return [
        f"done_set/{gate.get('id') or '<unnamed>'} timeout_ms must be a positive integer of milliseconds, "
        f"got {raw!r} — verify would run it under its default budget, not the declared one"
    ]


def gate_shard_errors(gate: dict) -> list[str]:
    """A done_set gate's optional `shards` maps ONE environment variable to two or more distinct values, or is absent.

    verify runs the gate once per value with that variable set, each under its own budget, and folds one row.
    A shard variable also listed in `env` is refused: verify sets it on every run, so the caller's value would
    key reuse on a variable that changes nothing measured."""
    if "shards" not in gate:
        return []
    name, raw = gate.get("id") or "<unnamed>", gate["shards"]
    items = list(raw.items()) if isinstance(raw, dict) else []
    var, values = items[0] if len(items) == 1 else ("", None)
    if not re.fullmatch(r"[A-Z][A-Z0-9_]*", str(var)):
        return [f"done_set/{name} shards must map one environment variable name to its values, got {raw!r}"]
    if not (
        isinstance(values, list)
        and len(values) >= 2
        and all(isinstance(v, str) and v for v in values)
        and len(set(values)) == len(values)
    ):
        return [f"done_set/{name} shards {var} needs two or more distinct non-empty values, got {values!r}"]
    if var in (gate.get("env") or []):
        return [f"done_set/{name} lists shard variable {var} in env too — verify sets it per shard, so drop it there"]
    return []


def machine_dependence_errors() -> list[str]:
    """Every done_set gate declares whether its verdict can depend on the machine, and says why if it can.

    WHY (3.33.0). MEASURED at 3.32.0: `own_enforcement` was green on the author's machine and RED in CI on
    the same tree, because this Mac has no dotnet and skipped an F# script that CI fed to a compiler. A
    PASS from such a gate is a LOCAL pass. Nothing in the declaration said which gates carry that risk, so
    a clean local run read as a verdict and cost a full cycle.

    A ROW THAT OMITS THE FIELD FAILS, rather than defaulting: defaulting to false would make every new
    gate silently universal, which is the assumption that caused the occurrence. Defaulting to true would
    label every gate local and the label would stop meaning anything.
    """
    errors: list[str] = []
    gates = (atlas().get("verification_policy") or {}).get("done_set") or []
    if not gates:
        return ["verification_policy/done_set declares no gate, so this rule checks nothing"]
    for gate in gates:
        name = (gate or {}).get("id") or "<unnamed>"
        for spec in unpinned_uvx((gate or {}).get("argv") or []):
            errors.append(
                f"done_set/{name} runs uvx with unpinned {spec!r} — a new release changes the verdict "
                f"without changing the evidence key, so an old PASS would be REUSED for a tool that never ran"
            )
        declared_env = (gate or {}).get("env", [])
        if not isinstance(declared_env, list) or not all(
            isinstance(v, str) and re.fullmatch(r"[A-Z][A-Z0-9_]*", v) for v in declared_env
        ):
            errors.append(
                f"done_set/{name} env must list variable names, got {declared_env!r} — a bad entry "
                f"reads as unset, so the evidence key would never see that variable change"
            )
        errors.extend(gate_timeout_errors(gate or {}))
        errors.extend(gate_shard_errors(gate or {}))
        if "machine_dependent" not in (gate or {}):
            errors.append(
                f"done_set/{name} does not declare machine_dependent — a gate whose verdict can "
                f"depend on an absent toolchain must say so, and a gate that cannot must say that "
                f"too, or the label stops meaning anything"
            )
            continue
        if gate.get("machine_dependent") and not str(gate.get("why_machine_dependent") or "").strip():
            errors.append(
                f"done_set/{name} is machine_dependent and states no why_machine_dependent — a "
                f"local-only verdict without its reason is a caveat nobody can act on"
            )
        if not gate.get("machine_dependent") and str(gate.get("why_machine_dependent") or "").strip():
            errors.append(
                f"done_set/{name} states why_machine_dependent while declaring it is NOT "
                f"machine dependent — one of the two is stale"
            )
    return errors


# Hook steps that refuse nothing, so verify has no verdict of theirs to repeat. Each says what it does.
HOOK_NON_GATES = {
    "scripts/mergegen.py": "defines the generated-text merge drivers and regenerates inside a merge; exit 1 only when it cannot"
}


def hook_agreement_errors() -> list[str]:
    """What the commit hook enforces, verify and CI must enforce too — a hook-only gate is a local habit."""
    hook = text_of(ROOT / ".githooks" / "pre-commit") if (ROOT / ".githooks" / "pre-commit").is_file() else ""
    done = [
        " ".join(g["argv"]).replace("python ", "", 1)
        for g in (atlas().get("verification_policy") or {}).get("done_set") or []
    ]
    ran = re.findall(r"scripts/[\w]+\.py(?: check)?|ruff check \.", hook)
    return [
        f".githooks/pre-commit runs `{r}`, which verification_policy/done_set does not — the hook and verify disagree"
        for r in ran
        if r not in HOOK_NON_GATES and not any(r in d or d in r for d in done)
    ]


def input_declaration_errors() -> list[str]:
    """Every environment input a script reads is declared, and every declared input is read (3.26.0).

    HARVESTED, not invented: a sibling build's own guard caught its author an hour after he wrote it — a
    variable the code read and no list named. That shape is green on the machine that happens to have the
    value and BLANK on a fresh clone, which is not an error, it is a wrong answer. Both directions matter:
    an undeclared read is a hidden requirement, and a declared name nothing reads is a list that has
    stopped describing the tree. Names only — a value never enters this repository.
    """
    from atlascore import tracked  # noqa: PLC0415

    declared = atlas().get("declared_inputs") or {}
    if not declared:
        return [
            "atlas.yaml declares no declared_inputs: a variable the code reads and nothing names is "
            "blank on a fresh clone, which reads as an answer rather than a missing requirement"
        ]
    read: dict[str, set[str]] = {}
    for path in tracked():
        if path.suffix != ".py":
            continue
        for found in re.finditer(r'os\.environ(?:\.get)?\(?\s*\[?["\']([A-Z][A-Z0-9_]{2,})["\']', text_of(path)):
            read.setdefault(found.group(1), set()).add(path.name)
    errors = [
        f"{', '.join(sorted(where))} reads {name}, which atlas.yaml/declared_inputs does not name — "
        "declare what supplies it and what an absent value means"
        for name, where in sorted(read.items())
        if name not in declared and name != "PATH"
    ]
    errors += [
        f"declared_inputs/{name} declares no {f}"
        for name, row in declared.items()
        for f in ("why", "set_by", "absent")
        if not str((row or {}).get(f) or "").strip()
    ]
    errors += [
        f"declared_inputs names {name}, which no script reads — a list that stopped describing the tree"
        for name in sorted(set(declared) - set(read))
    ]
    return errors


def delegation_errors() -> list[str]:
    """Every field a handoff must carry is declared with its reason, and what comes back is never trusted."""
    spec = atlas().get("delegation_contract") or {}
    required = spec.get("required") or {}
    if not required:
        return [
            "atlas.yaml declares no delegation_contract: an under-specified brief is the largest measured "
            "cause of multi-agent failure, and nothing here would refuse one"
        ]
    errors = [
        f"delegation_contract/{name} declares no {f}"
        for name, row in required.items()
        for f in ("ask", "why")
        if not str((row or {}).get(f) or "").strip()
    ]
    missing = {"goal", "scope", "acceptance", "returns", "forbidden", "read_only"} - set(required)
    errors += [
        f"delegation_contract omits {f}: a brief without it is the shape that wastes the run" for f in sorted(missing)
    ]
    if not any("hypothesis" in str(line).lower() for line in spec.get("on_return") or []):
        errors.append(
            "delegation_contract/on_return does not say a returned result is a hypothesis until an "
            "instrument confirms it — a delegate's answer taken on its own authority"
        )
    return errors


def prompt_order_errors() -> list[str]:
    """Every prompt headron builds for a model ends with its ask (REPORTED, Anthropic's prompting guide: the
    static prefix caches, a query after its context answers better). Probed on the built text, never the source."""
    import importlib

    import abtest
    import delegate
    import workflowbench

    # RELOADED: an in-process check (the planted suite) otherwise probes the module imported before the
    # plant, and a task-first prompt on disk passes against the clean copy in memory.
    abtest, delegate, workflowbench = (importlib.reload(m) for m in (abtest, delegate, workflowbench))
    # The probe needs a prompt SHAPE, never ground truth: questions() is empty whenever no gate resolves,
    # and an IndexError there killed `check` on exactly the trees whose gates were under test.
    route = sorted(abtest.route_targets())[0]
    row, probe = (
        {"task": route, "target": f"languages/{route}/README.md", "route": route, "truth": ""},
        "<probe-task>",
    )
    built = {"delegate": (delegate.render(delegate.brief(probe)), f"<task>{probe}</task>")}
    built |= {
        f"abtest/{k}/{arm}": (text, "No prose.") if k == "route" else (text, "no backticks.")
        for k in ("runner", "route")
        for arm, text in abtest._prompts_for(row, k).items()
    }
    built |= {
        f"workflowbench/{arm}": (workflowbench._handoff_prompt(arm, probe), "no code fence.")
        for arm in ("blind", "schema", "headron")
    }
    return [
        f"the {name} prompt does not END with its ask: a task stated before its context is a cache miss "
        "and the weaker-answered order"
        for name, (text, tail) in built.items()
        if not text.rstrip().endswith(tail)
    ]


def cadence_errors() -> list[str]:
    """The time box adds up, reserves its verification, and refuses to lower the bar when the clock runs out."""
    spec = atlas().get("cadence") or {}
    if not spec:
        return ["atlas.yaml declares no cadence: a timed session with no declared phases is prose in a prompt file"]
    phases = spec.get("phases") or []
    errors = [
        f"cadence/{p.get('id')} declares no {f}"
        for p in phases
        for f in ("does", "exits")
        if not str(p.get(f) or "").strip()
    ]
    weights, box = sum(float(p.get("weight") or 0) for p in phases), float(spec.get("box_minutes") or 0)
    if weights != box:
        errors.append(
            f"cadence phase weights sum to {weights:g} against a box of {box:g} minutes — the clock does not add up"
        )
    reserves = [p["id"] for p in phases if p.get("reserve")]
    if len(reserves) != 1:
        errors.append(
            f"cadence declares {len(reserves)} reserve phases, not one — a verification budget taken from "
            "what is left at the end is the budget that gets dropped"
        )
    if not any("verify" in str(d) for d in spec.get("definition_of_done") or []):
        errors.append("cadence/definition_of_done does not name verify — a done that the agent judges for itself")
    if int(spec.get("wip") or 0) != 1:
        errors.append(
            f"cadence/wip is {spec.get('wip')}: a solo agent's only lever on cycle time is one change in flight"
        )
    marks = [float(c) for c in spec.get("checkpoints") or []]
    if not marks or marks != sorted(marks) or not all(0 < c < 1 for c in marks):
        errors.append("cadence/checkpoints must be an ascending list strictly inside the box")
    errors += (
        [] if spec.get("never_under_pressure") else ["cadence declares nothing that is never done under time pressure"]
    )
    return errors


def process_return_errors() -> list[str]:
    """Every process says what it hands back and to whom — an agent must know where its work returns."""
    return [
        f"processes/{p} names no returns: an agent finishing it would not know what to hand back"
        for p, spec in (atlas().get("processes") or {}).items()
        if not str((spec or {}).get("returns") or "").strip()
    ]


# A FIXED NAME JOINED TO THE SHARED TEMP DIR. Built from parts so this line does not match itself.
SHARED_TEMP = re.compile("gettempdir" + r"\(\)\)?\s*/\s*f?[\"']|Path\([\"']/tmp[\"']\)\s*/")


def shared_temp_errors(paths: list[Path] | None = None) -> list[str]:
    """No tracked script writes a FIXED name in the shared temp dir (3.53.0).

    SIGHTED on a Linux host run by a non-root user: the planted suite died on PermissionError because
    another account already owned that one name in the world-writable temp dir. A per-run name
    (mkstemp, TemporaryDirectory) cannot be taken by anyone else.
    """
    from atlascore import tracked  # noqa: PLC0415

    errors = []
    for path in paths or [p for p in tracked() if p.suffix == ".py"]:
        for number, line in enumerate(text_of(path, errors="replace").splitlines(), 1):
            if SHARED_TEMP.search(line):
                errors.append(
                    f"{path.name}:{number}: a fixed name in the shared temp dir — another user's file there "
                    "blocks every run; take a per-run one from tempfile.mkstemp or TemporaryDirectory"
                )
    return errors


def declaration_errors() -> list[str]:
    return (
        shared_temp_errors()
        + machine_dependence_errors()
        + input_declaration_errors()
        + delegation_errors()
        + prompt_order_errors()
        + cadence_errors()
        + role_errors()
        + task_profile_errors()
        + process_return_errors()
        + guide_reference_errors()
        + executed_path_errors()
        + number_drift_errors()
        + decision_evidence_errors()
        + hook_agreement_errors()
        + (
            issue_route_errors()
            + model_route_errors()
            + front_end_errors()
            + drift_review_errors()
            + prose_reference_errors()
            + landed_state_errors()
        )
    )


def mechanism_errors() -> list[str]:
    """language_mechanisms: every row names a real pack, resolves what it claims, and states a verdict.

    THE LIST'S WHOLE RISK IS THAT IT BECOMES A WISHLIST. A mechanism listed as someday-work is an
    aspiration, and an unshipped arm reads as covered — so `harvested` and `refused` are the only
    statuses, a harvest must RESOLVE to a callable, an atlas key or a path, and a refusal must carry
    its reason. A no with no reason is silence wearing a word.
    """
    from atlascore import atlas, route_targets  # noqa: PLC0415

    errors: list[str] = []
    packs = set(route_targets())
    for name, row in (atlas().get("language_mechanisms") or {}).items():
        row = row or {}
        if str(row.get("from")) not in packs:
            errors.append(
                f"language_mechanisms/{name} is harvested from '{row.get('from')}', which is not a route in this atlas"
            )
        if not str(row.get("proves") or "").strip():
            errors.append(
                f"language_mechanisms/{name} does not say what the mechanism PROVES, so "
                "there is nothing to have taken or refused"
            )
        status = str(row.get("status") or "")
        if status not in ("harvested", "refused"):
            errors.append(
                f"language_mechanisms/{name} has status '{status}' — only 'harvested' and "
                "'refused' exist, because a third one would be an aspiration and an "
                "unshipped arm reads as covered"
            )
            continue
        if status == "refused":
            if not str(row.get("because") or "").strip():
                errors.append(
                    f"language_mechanisms/{name} is refused and names no reason — a no "
                    "with no reason is re-proposed by the next reader"
                )
            continue
        target = str(row.get("as") or "")
        if not _harvest_resolves(target):
            errors.append(
                f"language_mechanisms/{name} claims to be harvested as '{target}', which "
                "resolves to nothing in this tree — a harvest nobody can point at is a claim"
            )
    return errors


def _harvest_resolves(target: str) -> bool:
    """Does a harvest point at something real: an atlas key, a path, or a callable?

    THREE FORMS, THREE EARLY RETURNS, on purpose. The first version was one chained ternary and it
    read correctly while computing the PREFIX instead of the key — `atlas.yaml` is not a key of the
    atlas, `verification_policy` is — so two true harvests were reported as claims. A condition a
    reader has to unstack is a condition nobody checks.
    """
    from agentpolicy import _resolves  # noqa: PLC0415
    from atlascore import ROOT, atlas  # noqa: PLC0415

    if target.startswith("atlas.yaml/"):
        return target.split("/", 1)[1].split("/", 1)[0] in atlas()
    if "/" in target:
        return (ROOT / target).exists()
    return _resolves(target)


def mechanism_block() -> str:
    """The harvest, rendered. Generated so a row cannot be added to the atlas and missed here."""
    from atlascore import atlas  # noqa: PLC0415

    rows = ["| mechanism | from | status | where it lives, or why not |", "|---|---|---|---|"]
    for name, row in (atlas().get("language_mechanisms") or {}).items():
        row = row or {}
        where = f"`{row.get('as')}`" if row.get("status") == "harvested" else str(row.get("because") or "")
        rows.append(f"| `{name}` | `{row.get('from')}` | {row.get('status')} | {where} |")
    return "\n".join(rows)


def enforced_reference_errors() -> list[str]:
    """A row whose `enforced_by` NAMES a function must carry that name as a bare reference too.

    WHY BOTH FIELDS. `enforced_by` in `parser_discipline` and `branch_policy` is a sentence that
    begins with a reference — "atlascore.read_jsonc, which tracks string state and consumes escapes
    whole". The sentence is worth keeping and the reference is worth resolving, and pulling the
    second out of the first with a regexp is branching on a RENDERING: re-word the sentence and the
    graph silently loses an edge. So the reference is declared once as `enforced_by_ref`, and this
    keeps the two from drifting apart — the prose may be rewritten freely, the identity may not.
    """
    import re

    from agentpolicy import _resolves  # noqa: PLC0415
    from atlascore import atlas  # noqa: PLC0415

    leading = re.compile(r"^([A-Za-z_][A-Za-z0-9_]*\.[A-Za-z_][A-Za-z0-9_]*)(?:,|\s|$)")
    errors: list[str] = []
    for section in ("parser_discipline", "branch_policy"):
        for name, row in (atlas().get(section) or {}).items():
            if not isinstance(row, dict):
                continue
            declared = str(row.get("enforced_by_ref") or "")
            match = leading.match(str(row.get("enforced_by") or "").strip())
            if match and not declared:
                errors.append(
                    f"{section}/{name} names '{match.group(1)}' in its enforced_by "
                    "sentence and declares no enforced_by_ref — a reference only a regexp "
                    "over prose could find is an edge the graph loses on a re-wording"
                )
            elif match and declared != match.group(1):
                errors.append(
                    f"{section}/{name} declares enforced_by_ref '{declared}' and its "
                    f"sentence names '{match.group(1)}' — two answers to one question"
                )
            if declared and not _resolves(declared):
                errors.append(
                    f"{section}/{name}/enforced_by_ref '{declared}' does not resolve to a callable in this tree"
                )
    return errors


def return_label_errors() -> list[str]:
    """Every return label says what it MEANS and what the caller OWES it.

    A label with no stated obligation is a word a reader supplies their own meaning for, and the
    two failure modes are symmetrical: re-verifying a REPORTED claim spends exactly what delegating
    it saved, and landing an INFERRED one records reasoning as measurement.
    """
    from atlascore import atlas  # noqa: PLC0415

    labels = (atlas().get("delegation_contract") or {}).get("return_labels") or {}
    errors: list[str] = []
    if not labels:
        errors.append(
            "delegation_contract declares no return_labels — every claim a delegate "
            "returns then weighs the same, so the caller re-runs all of it or trusts all of it"
        )
    for name, row in labels.items():
        for field in ("means", "caller_owes"):
            if not str((row or {}).get(field) or "").strip():
                errors.append(
                    f"delegation_contract/return_labels/{name} leaves '{field}' empty — a "
                    "label with no stated obligation is a word each reader defines alone"
                )
    return errors
