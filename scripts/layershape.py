#!/usr/bin/env python3
"""Another repository's own layers, enforced: no file outside them, no import from a lower layer to a higher one.

A repository declares them in its `.atlas.yaml`, lowest first, and `headron verify` adds one `layers` row:

    layers:
      core: {symbol: '▁', is: what everything else reads, paths: ['^src/core/']}
      app:  {symbol: '▅', is: what a person runs, paths: ['^src/app/']}
      docs: {suffixes: [.md], imports: false}
    layer_debt: ['src/core/a.py>src/app/b.py']

`layer_debt` holds the imports that already break the order and only shrinks: a new one fails, and so does a listed one
that is gone. `imports: false` leaves a layer out of the order. Headron's own layers are held by importgraph.py.

  python scripts/layershape.py [<repository>]     exit 0 kept, 1 broken, 2 nothing declared

proves: each tracked file is in a declared layer, and no Python or relative JavaScript/TypeScript import it can resolve
  to one tracked file goes up
does_not_prove: anything about a computed import, a path alias, a name two files share, or another language; the row
  counts the files it did not read
closed_by: consumer_test.py, which plants each defect in a scratch repository
"""

from __future__ import annotations

import ast
import posixpath
import re
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any

import consumerimpact
import dirscope
from atlascore import ls_files, parsed_python, text_of, walked


def _python_names(files: list[str]) -> dict[str, set[str]]:
    """Every dotted suffix a Python file can be imported by -> the files it could mean."""
    names: dict[str, set[str]] = defaultdict(set)
    for path in files:
        for name in consumerimpact._names(path):
            names[name].add(path)
    return names


def _python_targets(path: str, tree: ast.AST, names: dict[str, set[str]]) -> set[str]:
    """The tracked files this module imports. A name several files answer to resolves to none of them."""
    found: set[str] = set()
    package = path.split("/")[:-1]
    for node in walked(tree):
        wanted: list[tuple[str, ...]] = []  # each entry's names, the most specific first
        if isinstance(node, ast.Import):
            wanted = [(alias.name,) for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            base = package[: len(package) - node.level + 1] if node.level else []
            stem = ".".join([*base, *filter(None, [node.module])])
            wanted = [(f"{stem}.{alias.name}".strip("."), stem) for alias in node.names]
        for options in wanted:
            found |= next((names[name] for name in options if len(names.get(name, ())) == 1), set())
    return found - {path}


def imports(tree: Path, files: list[str]) -> tuple[dict[str, set[str]], int]:
    """{file: the tracked files it imports}, and how many files with a layer order no reader here covers."""
    tracked, unread = set(files), 0
    names = _python_names([path for path in files if path.endswith(".py")])
    edges: dict[str, set[str]] = {}
    for path in files:
        if path.endswith(".py"):
            parsed = parsed_python(text_of(tree / path, errors="replace"), path)
            if parsed is None:
                unread += 1
            else:
                edges[path] = _python_targets(path, parsed, names)
        elif path.endswith(consumerimpact._JS):
            specifiers, _ = consumerimpact._specifiers((tree / path).read_bytes())
            relative = [name for name in specifiers if name.startswith(".")]
            edges[path] = {hit for name in relative for hit in consumerimpact._targets(path, name) & tracked} - {path}
        elif posixpath.splitext(path)[1] in {
            ".go",
            ".rs",
            ".java",
            ".kt",
            ".cs",
            ".rb",
            ".php",
            ".swift",
            ".c",
            ".cpp",
        }:
            unread += 1
    return edges, unread


def declaration_errors(declared: Any, debt: Any) -> list[str]:
    """Why this declaration cannot be enforced; an unusable one is refused, never read as no layers."""
    if not isinstance(declared, dict) or not declared:
        return ["layers must map each layer name to its row, lowest first"]
    known = {"symbol", "is", "paths", "suffixes", "imports"}
    errors = []
    for name, row in declared.items():
        if not isinstance(row, dict) or set(row) - known or not (row.get("paths") or row.get("suffixes")):
            errors.append(f"layers/{name} needs paths or suffixes, and takes only {', '.join(sorted(known))}")
            continue
        for pattern in row.get("paths") or []:
            try:
                re.compile(pattern)
            except (re.error, TypeError) as error:
                errors.append(f"layers/{name} path {pattern!r} is not a regular expression: {error}")
    if not isinstance(debt, list) or not all(isinstance(edge, str) and edge.count(">") == 1 for edge in debt):
        errors.append("layer_debt must be a list of `importer>imported` paths")
    return errors


def errors(tree: Path) -> tuple[list[str], str]:
    """Every break of the layers `tree` declares, and one line saying what was read."""
    own = dirscope.own(tree)
    declared, debt = own.get("layers") or {}, own.get("layer_debt") or []
    if bad := declaration_errors(declared, debt):
        return bad, "nothing read"
    files = [path for path in ls_files(tree) if (tree / path).is_file()]
    home = {path: dirscope.layer_of(path, declared) for path in files}
    rank = {name: at for at, name in enumerate(declared) if declared[name].get("imports", True)}
    edges, unread = imports(tree, files)
    found = [f"{path} is in no layer" for path in files if home[path] == "none"]
    upward = {
        f"{path}>{target}"
        for path, targets in edges.items()
        for target in targets
        if home[path] in rank and home[target] in rank and rank[home[target]] > rank[home[path]]
    }
    found += [
        f"{edge}: {home[edge.split('>')[0]]} imports {home[edge.split('>')[1]]}, above it"
        for edge in upward - set(debt)
    ]
    found += [f"layer_debt names {edge}, which is gone; delete it" for edge in set(debt) - upward]
    read = f"{len(files)} files in {len(declared)} layers, imports read in {len(edges)}, not read in {unread}"
    return sorted(found), read


def row(tree: Path) -> dict[str, Any] | None:
    """The `layers` row of a consumer's verify, or None when the repository declares no layers."""
    if "layers" not in dirscope.own(tree):
        return None
    found, read = errors(tree)
    why = f"{len(found)} finding(s), first: {found[0]}" if found else read
    return {"id": "layers", "argv": [], "verdict": "FAIL" if found else "PASS", "why": why, "calls": 1}


def main(argv: list[str]) -> int:
    tree = Path(argv[0] if argv else ".").resolve()
    if "layers" not in dirscope.own(tree):
        print(f"layers: NOT RUN: {tree} declares none in .atlas.yaml")
        return 2
    found, read = errors(tree)
    for error in found:
        print(f"FAIL  {error}")
    print(f"layers: {len(found)} finding(s); {read}")
    return 1 if found else 0


if __name__ == "__main__":
    if {"-h", "--help"} & set(sys.argv[1:]):  # a script with no parser would RUN on --help
        print((__doc__ or "").strip())
        sys.exit(0)
    sys.exit(main(sys.argv[1:]))
