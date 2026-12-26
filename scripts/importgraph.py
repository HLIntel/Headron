#!/usr/bin/env python3
"""One reading of what a Python module imports, and the module map drawn from that reading.

Eight instruments each wrote the same two-branch loop over `ast.Import` and `ast.ImportFrom`, and they
disagreed by accident about relative imports. They read one statement through `statement_imports` now,
and a caller that counts a relative import says so where it asks.

proves: the names one statement imports, the sibling modules each module under scripts/ imports, and a
  map of them generated into docs/MODULES.md and docs/MODULES-LEAVES.md, so the map cannot disagree with the code
does_not_prove: reach that is not an import statement: a script started as a subprocess, a string handed
  to importlib, or an entry point declared in pyproject.toml. orphans.py reads those for its own question
closed_by: importgraph_test.py, which plants imports in a scratch tree and asserts the edges; the generated
  block check, which refuses a map page that no longer matches the source
"""

from __future__ import annotations

import ast
import json
from collections.abc import Iterable
from functools import lru_cache
from itertools import pairwise
from pathlib import Path

from atlascore import ROOT, atlas, parsed_python, rel, text_of, tracked, walked
from dirscope import layer_label, layer_of
from syntaxfacts import facts, imported

HUB_IMPORTERS = 8  # a module this many others import is drawn in the diagram
SHARED_IMPORTERS = 2  # below this a module is a leaf: docs/MODULES-LEAVES.md, so neither page outgrows the note cap
PURPOSE_CHARS = 95
TESTS_SHOWN = 2
UNIVERSAL = "atlascore"  # nearly every module imports it, so a row or an arrow for it says nothing
NETWORK_IMPORTS = (
    "urllib.request",
    "http.client",
    "socket",
    "ssl",
    "requests",
    "httpx",
    "aiohttp",
    "urllib3",
    "ftplib",
    "smtplib",
)


def statement_imports(node: ast.AST, *, relative: bool = False) -> list[str]:
    """The dotted names one statement imports, empty for any other node.

    A `from .x import y` counts only when the caller asks: a relative name is not an installed package and
    is not a sibling under scripts/, unless the caller is looking for exactly that.
    """
    if isinstance(node, ast.Import):
        return [alias.name for alias in node.names]
    if isinstance(node, ast.ImportFrom) and node.module and (relative or not node.level):
        return [node.module]
    return []


@lru_cache(maxsize=4096)
def import_nodes(tree: ast.AST) -> tuple[ast.Import | ast.ImportFrom, ...]:
    """The import statements under `tree`, lazy ones included, found once per shared tree. Keyed by identity,
    and parsed_python hands out one tree per content, so a planted edit is a new key. MEASURED: asking every
    node of every module was 1.46 million statement_imports calls in one contract run."""
    return tuple(node for node in walked(tree) if isinstance(node, ast.Import | ast.ImportFrom))


def imported_names(tree: ast.AST, *, relative: bool = False) -> set[str]:
    """Every dotted name imported anywhere under `tree`, lazy imports inside a function included."""
    return {name for node in import_nodes(tree) for name in statement_imports(node, relative=relative)}


def network_among(names: Iterable[str]) -> tuple[str, ...]:
    """Those of these dotted names that are a network library, or inside one. Asked with relative names included, it
    errs toward reporting."""
    return tuple(sorted(n for n in names if any(n == m or n.startswith(m + ".") for m in NETWORK_IMPORTS)))


def sibling_graph(root: Path = ROOT) -> dict[str, set[str]]:
    """Each module under scripts/ mapped to the sibling modules it imports. A file that does not parse has
    no edges here; parse_errors refuses that file before anything reads this map."""
    sources = sorted((root / "scripts").glob("*.py"))
    stems = {path.stem for path in sources}
    graph: dict[str, set[str]] = {}
    for path in sources:
        graph[path.stem] = ({name.split(".")[0] for name in imported(text_of(path))} & stems) - {path.stem}
    return graph


def _is_test(name: str) -> bool:
    return name.endswith("_test")


def _largest_cycle(graph: dict[str, set[str]]) -> set[str]:
    """The largest set of modules that all reach each other (Tarjan), lazy imports included."""
    index: dict[str, int] = {}
    low: dict[str, int] = {}
    stack: list[str] = []
    best: set[str] = set()

    def visit(name: str) -> None:
        nonlocal best
        index[name] = low[name] = len(index)
        stack.append(name)
        for target in sorted(graph.get(name, set())):
            if target not in index:
                visit(target)
                low[name] = min(low[name], low[target])
            elif target in stack:
                low[name] = min(low[name], index[target])
        if low[name] == index[name]:
            group = set(stack[stack.index(name) :])
            del stack[stack.index(name) :]
            best = group if len(group) > len(best) else best

    for name in sorted(graph):
        if name not in index:
            visit(name)
    return best if len(best) > 1 else set()


def import_shape(root: Path = ROOT) -> dict[str, int]:
    """The import shape of the non-test modules under scripts/, the numbers code_shape pins as ceilings.

    import_cycle_modules counts lazy edges, so moving an import into a function cannot break a cycle on
    paper; lazy_imports counts those moves, so the two together cannot be traded against each other.
    core_names counts the distinct atlascore names other modules borrow, imported by name or read as an
    attribute of the module: a name only one module uses belongs in that module, so moving it lowers this.
    """
    graph = {
        name: {t for t in edges if not _is_test(t)} for name, edges in sibling_graph(root).items() if not _is_test(name)
    }
    lazy = 0
    borrowed: set[str] = set()
    for name in graph:
        tree = parsed_python(text_of(root / "scripts" / f"{name}.py"), name)
        if name != UNIVERSAL:
            borrowed |= _core_names(tree)
        functions = [n for n in walked(tree) if isinstance(n, ast.FunctionDef | ast.AsyncFunctionDef)] if tree else []
        nested = {id(n): n for f in functions for n in import_nodes(f)}
        lazy += sum(1 for n in nested.values() if {s.split(".")[0] for s in statement_imports(n)} & set(graph))
    return {
        "import_cycle_modules": len(_largest_cycle(graph)),
        "lazy_imports": lazy,
        "core_imports": len(graph.get(UNIVERSAL, set())),
        "core_names": len(borrowed),
    }


def _core_names(tree: ast.Module | None) -> set[str]:
    """The atlascore names one module reads, imported by name or reached as an attribute of the module."""
    names: set[str] = set()
    for node in walked(tree) if tree else ():
        if isinstance(node, ast.ImportFrom) and node.module == UNIVERSAL and not node.level:
            names |= {alias.name for alias in node.names}
        elif isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and node.value.id == UNIVERSAL:
            names.add(node.attr)
    return names


def import_shape_errors(caps: dict, measured: dict[str, int]) -> list[str]:
    """Each pin held EXACTLY: a rise is refused, and so is slack under the pin, so a fall is written down."""
    errors = []
    for key, have in measured.items():
        if key in ONLY_FALLS:
            continue
        if key not in caps:
            errors.append(f"code_shape/{key} is not declared; pin it at the measured {have}")
        elif have > int(caps[key]):
            errors.append(f"{key} rose to {have} over its ceiling {caps[key]}: remove the import, never raise the pin")
        elif have < int(caps[key]):
            errors.append(f"{key} fell to {have} under its pin {caps[key]}: lower code_shape/{key} to {have}")
    return errors


def layer_errors(layers: dict, debt: list[str], files: Iterable[str], graph: dict[str, set[str]]) -> list[str]:
    """Every file in one layer, and no import from a lower layer to a higher one outside the declared debt.

    A layer's rank is its place in atlas.yaml/layers, so the order is declared once. Lazy imports count: an import
    moved into a function still couples the two modules."""
    rank = {name: place for place, (name, row) in enumerate(layers.items()) if row.get("modules")}
    claimed = [(module, name) for name in rank for module in layers[name]["modules"]]
    home = dict(claimed)
    shipped = {name for name in graph if not _is_test(name)}
    errors = [f"scripts/{module}.py is in more than one layer" for module, name in claimed if home[module] != name]
    errors += [
        f"layers/{name} is out of order at {after}: keep one sorted module a line, so two branches rarely meet"
        for name in rank
        for before, after in pairwise(layers[name]["modules"])
        if before >= after
    ]
    errors += [f"layers/{home[module]} names {module}, which is not a module" for module in sorted(set(home) - shipped)]
    for name in sorted(shipped - set(home)):
        floor = max((rank[home[target]] for target in graph[name] if target in home), default=0)
        errors.append(f"scripts/{name}.py is in no layer; its imports put it in `{list(layers)[floor]}` or above")
    errors += [
        f"{path} is in no layer" for path in files if not path.startswith("scripts/") and layer_of(path) == "none"
    ]
    upward = {
        f"{name}>{target}"
        for name in shipped & set(home)
        for target in graph[name] & set(home)
        if rank[home[target]] > rank[home[name]]
    }
    errors += [f"{edge}: a lower layer imports a higher one; move the shared part down" for edge in upward - set(debt)]
    errors += [f"layer_debt names {edge}, which is gone; delete the row" for edge in set(debt) - upward]
    return sorted(errors)


def layer_findings() -> list[str]:
    """layer_errors over this checkout."""
    declared = atlas()
    gates = {gate["id"] for gate in declared["verification_policy"]["done_set"]}
    unknown = [
        f"layers/{name} names the gate {gate}, which the done set does not run"
        for name, row in declared["layers"].items()
        for gate in row.get("gates") or ()
        if gate not in gates
    ]
    return unknown + layer_errors(declared["layers"], declared["layer_debt"], map(rel, tracked()), sibling_graph())


def _purpose(path: Path, limit: int = PURPOSE_CHARS) -> str:
    """The first sentence of a module's docstring, cut to fit one table cell."""
    doc = facts(text_of(path)).get("doc", "")
    first = " ".join(doc.split("\n\n")[0].split()).split(". ")[0].rstrip(".")
    if len(first) > limit:
        first = first[:limit].rsplit(" ", 1)[0] + "…"
    return first.replace("|", "\\|")


MODULE_MAP = ".agent/modules.json"
ONLY_FALLS = ("lazy_imports",)  # surface.py holds these against the merge-base, so two branches share no literal


def module_map(root: Path = ROOT) -> str:
    """.agent/modules.json: every module on one line, `<layer symbol> <imports> | <tests>`, so a reader goes from a file
    to its code and its tests without parsing the tree. `atlascore`, which nearly every module imports, is left out."""
    graph = sibling_graph(root)
    rows = {}
    for name in sorted(name for name in graph if not _is_test(name)):
        uses = sorted(target for target in graph[name] if not _is_test(target) and target != UNIVERSAL)
        tests = sorted(test for test, targets in graph.items() if _is_test(test) and name in targets)
        rows[name] = f"{layer_label(layer_of(f'scripts/{name}.py'))[0]} {' '.join(uses)} | {' '.join(tests)}"
    symbols = {row["symbol"]: name for name, row in atlas()["layers"].items() if row.get("modules")}
    falls = {key: import_shape(root)[key] for key in ONLY_FALLS}
    return (
        json.dumps({"schema": 1, "layers": symbols, "only_falls": falls, "modules": rows}, indent=1, ensure_ascii=False)
        + "\n"
    )


def reach(name: str) -> dict[str, list[str]] | None:
    """A module's neighbours from the module map: what it imports, what imports it, and the tests that import it."""
    path = ROOT / MODULE_MAP
    rows = json.loads(text_of(path))["modules"] if path.is_file() else {}
    if name not in rows:
        return None
    parts = {module: [side.split() for side in row[1:].split("|")] for module, row in rows.items()}
    used = [module for module, (imports, _) in parts.items() if name in imports]
    return {"imports": parts[name][0], "used_by": used, "tests": parts[name][1]}


def _mermaid_id(name: str) -> str:
    return "m_" + name


def _diagram(users: dict[str, set[str]], graph: dict[str, set[str]]) -> str:
    """The hubs and the imports between them: the part of the graph a reader can hold in their head."""
    hubs = sorted(name for name, who in users.items() if len(who) >= HUB_IMPORTERS and name != UNIVERSAL)
    lines = ["```mermaid", "flowchart LR"]
    lines += [f'  {_mermaid_id(name)}["{name} ({len(users[name])})"]' for name in hubs]
    lines += [
        f"  {_mermaid_id(name)} --> {_mermaid_id(target)}"
        for name in hubs
        for target in sorted(graph[name] & set(hubs))
    ]
    return "\n".join([*lines, "```"])


def _table(
    names: Iterable[str], users: dict[str, set[str]], graph: dict[str, set[str]], root: Path, limit: int = PURPOSE_CHARS
) -> list[str]:
    """One row per module, most used first; `tested by` comes from what the test modules really import."""
    rows = ["| module | what it is | used by | imports | tested by |", "|---|---|---:|---|---|"]
    for name in sorted(names, key=lambda name: (-len(users[name]), name)):
        uses = sorted(target for target in graph[name] if not _is_test(target) and target != UNIVERSAL)
        tests = sorted(test for test, targets in graph.items() if _is_test(test) and name in targets)
        tested = ", ".join(f"[{test}](../scripts/{test}.py)" for test in tests[:TESTS_SHOWN])
        tested += f" +{len(tests) - TESTS_SHOWN}" if len(tests) > TESTS_SHOWN else ""
        rows.append(
            f"| {layer_label(layer_of(f'scripts/{name}.py'))[0]} [{name}](../scripts/{name}.py) | {_purpose(root / 'scripts' / f'{name}.py', limit)} "
            f"| {len(users[name])} | {', '.join(uses)} | {tested} |"
        )
    return rows


def _measured(root: Path) -> tuple[dict[str, set[str]], dict[str, set[str]], list[str], list[str]]:
    """The graph, who uses each module, and the shipped modules split into shared and leaves."""
    graph = sibling_graph(root)
    users: dict[str, set[str]] = {name: set() for name in graph}
    for name, targets in graph.items():
        for target in targets:
            if not _is_test(name):
                users[target].add(name)
    shipped = [name for name in graph if not _is_test(name)]
    shared = [name for name in shipped if len(users[name]) >= SHARED_IMPORTERS]
    return graph, users, shared, [name for name in shipped if name not in shared]


def map_block(root: Path = ROOT) -> str:
    """docs/MODULES.md: one row per shared module, derived from the imports. The diagram moved to its own
    page (3.64.x): this note sat at its byte cap with none to spare, and every new tester of a shared
    module grows a row here — the cap's own remedy, split into linked files, keeps the map navigable."""
    graph, users, shared, leaves = _measured(root)
    edges = sum(len(graph[name]) for name in (*shared, *leaves))
    return "\n".join(
        [
            f"{len(shared) + len(leaves)} modules and {edges} imports between them, read from the source; "
            f"{len(graph) - len(shared) - len(leaves)} test modules are left out of the rows. "
            f"`{UNIVERSAL}` is left out of the imports column, because {len(users[UNIVERSAL])} modules use it. "
            f"The import diagram is [MODULES-DIAGRAM.md](MODULES-DIAGRAM.md). These {len(shared)} rows are the "
            f"modules at least {SHARED_IMPORTERS} others use; the other {len(leaves)}, entry points and "
            f"single-use helpers, are in [MODULES-LEAVES.md](MODULES-LEAVES.md). The mark is the layer, low to high: "
            f"{' '.join(layer_label(name) for name, row in atlas()['layers'].items() if row.get('modules'))}.",
            "",
            *_table(shared, users, graph, root, limit=45),
        ]
    )


def diagram_block(root: Path = ROOT) -> str:
    """docs/MODULES-DIAGRAM.md: the hub diagram, split out of MODULES.md at its byte cap."""
    graph, users, shared, _leaves = _measured(root)
    return "\n".join(
        [
            f"`{UNIVERSAL}` is left out of the diagram, because {len(users[UNIVERSAL])} modules use it. "
            f"An arrow is an import and the number is how many modules use that hub. The shared-module rows "
            f"are in [MODULES.md](MODULES.md).",
            "",
            _diagram(users, graph),
        ]
    )


def leaves_block(root: Path = ROOT) -> str:
    """docs/MODULES-LEAVES.md: the modules fewer than SHARED_IMPORTERS others use, entry points first."""
    graph, users, _shared, leaves = _measured(root)
    return "\n".join(
        [
            f"{len(leaves)} modules that at most one other module imports: {sum(not users[n] for n in leaves)} "
            f"entry points that nothing imports, and single-use helpers. The shared ones are in "
            f"[MODULES.md](MODULES.md); the import diagram is in [MODULES-DIAGRAM.md](MODULES-DIAGRAM.md).",
            "",
            *_table(leaves, users, graph, root),
        ]
    )


# The pages atlasgen writes from the imports. The diagram was SPLIT OUT of MODULES.md at its byte cap: it
# has no row budget to respect, so it gets the page of its own the cap prescribes, linked both ways.
# atlasgen BLOCKS entries; the renderer is looked up by name at call time, so a patched one is what renders.
DOC_BLOCKS = {
    name: ((path,), lambda function=function: globals()[function]())
    for name, (path, function) in {
        "module-map": ("docs/MODULES.md", "map_block"),
        "module-leaves": ("docs/MODULES-LEAVES.md", "leaves_block"),
        "module-diagram": ("docs/MODULES-DIAGRAM.md", "diagram_block"),
    }.items()
}
