#!/usr/bin/env python3
"""Cut the smallest whole-statement slice of a Python file that answers for the named symbols.

proves: every top-level statement a named symbol reads in the same file — functions, classes,
  constants, the imports that bind them — is in the slice, closed transitively, in file order;
  a symbol the file does not define is named and the exit is 1, never a silently short slice
does_not_prove: anything across files (a callee in another module is only its import line),
  names reached through getattr or strings, or that the slice is enough for a question it was not cut for
closed_by: symslice_test.py

EARNED BY A RUN (3.64.1, benchmarks/freebench-paired-run1.json): the paired A/B's scoped arm was a
hand-cut slice, and on one task it ended before `verdict_of`, the function the question asked about,
so both arms failed and the defect carried the whole code-only difference. A slice cut by line window
fails that way silently; this one closes over names on whole AST nodes, so the callee comes with it.
"""

from __future__ import annotations

import ast
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from atlascore import ROOT, parsed_python, text_of, walked  # noqa: E402

SCHEMA = 1


def _binds(node: ast.AST) -> set[str]:
    """The top-level names a statement binds, in every block it opens: a `try` that imports with a fallback, an `if`
    that defines one of two functions. The slice then takes that whole statement, so each branch comes along."""
    if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef):
        return {node.name}
    if isinstance(node, ast.Import | ast.ImportFrom):
        return {(a.asname or a.name).split(".")[0] for a in node.names if a.name != "*"}
    if isinstance(node, ast.Lambda):
        return set()  # its own scope
    if isinstance(node, ast.Name):
        return {node.id} if isinstance(node.ctx, ast.Store) else set()
    names: set[str] = set()
    if isinstance(node, ast.MatchAs | ast.MatchStar | ast.MatchMapping):
        captured = node.rest if isinstance(node, ast.MatchMapping) else node.name
        names = {captured} if captured else set()
    if isinstance(node, ast.Assign | ast.AnnAssign | ast.AugAssign):  # `TABLE["k"] = 1` is part of what TABLE is
        targets = node.targets if isinstance(node, ast.Assign) else [node.target]
        names = {n.id for t in targets for n in walked(t) if isinstance(n, ast.Name)}
    for child in ast.iter_child_nodes(node):
        if not (isinstance(node, ast.comprehension) and child is node.target):  # a comprehension keeps its own names
            names |= _binds(child)
    return names


def _reads(node: ast.stmt) -> set[str]:
    """Every bare name a statement mentions, decorators, defaults and annotations included.

    A superset on purpose: a local that shadows a module name pulls the module statement in, and an
    extra statement costs a few characters where a missing one costs the answer."""
    return {n.id for n in walked(node) if isinstance(n, ast.Name)}


def closure(body: list[ast.stmt], wanted: set[str]) -> set[int]:
    """Indexes into `body` of every statement that binds a wanted name or one those statements read."""
    binders: dict[str, list[int]] = {}
    for i, node in enumerate(body):
        for name in _binds(node):
            binders.setdefault(name, []).append(i)
    keep: set[int] = set()
    todo = [i for name in sorted(wanted) for i in binders.get(name, [])]
    while todo:
        i = todo.pop()
        if i in keep:
            continue
        keep.add(i)
        todo.extend(j for name in _reads(body[i]) for j in binders.get(name, []) if j not in keep)
    return keep


def _span(node: ast.stmt) -> tuple[int, int]:
    first = min([node.lineno, *(d.lineno for d in getattr(node, "decorator_list", []))])
    return first, int(node.end_lineno or node.lineno)


def slice_text(text: str, symbols: list[str]) -> dict:
    """The slice record for `symbols` in Python source `text`; raises SyntaxError on unparsable source."""
    tree = parsed_python(text, "<slice>")
    if tree is None:
        raise SyntaxError("the source does not parse")
    body = tree.body
    defined = set().union(*(_binds(n) for n in body)) if body else set()
    keep = closure(body, set(symbols))
    lines = text.splitlines()
    spans = [_span(body[i]) for i in sorted(keep)]
    source = "\n\n".join("\n".join(lines[a - 1 : b]) for a, b in spans)
    return {
        "requested": list(symbols),
        "missing": [s for s in symbols if s not in defined],
        "included": sorted({n for i in keep for n in _binds(body[i])}),
        "spans": [list(s) for s in spans],
        "chars": len(source),
        "file_chars": len(text),
        "source": source,
    }


def _refuse(head: dict, why: str, as_json: bool) -> int:
    """Exit 2 with the reason: JSON on stdout for a machine, a line on stderr for a person."""
    if as_json:
        print(json.dumps({**head, "error": why}))
    else:
        print(f"slice: {why}", file=sys.stderr)
    return 2


def main(argv: list[str] | None = None) -> int:
    import argparse  # noqa: PLC0415

    parser = argparse.ArgumentParser(prog="headron slice", description=(__doc__ or "").split("\n", 1)[0])
    parser.add_argument("path", help="a Python file")
    parser.add_argument("symbols", nargs="+", help="top-level names the slice must answer for")
    parser.add_argument("--json", action="store_true", help="emit the slice record as JSON")
    args = parser.parse_args(argv)
    path = Path(args.path)
    target = path if path.is_absolute() or path.exists() else ROOT / path
    head = {"schema": SCHEMA, "command": "slice", "path": args.path}
    if target.suffix != ".py" or not target.is_file():
        return _refuse(
            head, f"no slicer for {target.suffix or 'this path'}: slices an existing .py file only", args.json
        )
    try:
        record = {**head, **slice_text(text_of(target), args.symbols)}
    except SyntaxError as exc:
        why = f"{target.name} does not parse ({exc.msg}): `python -m py_compile {args.path}` names the line"
        return _refuse(head, why, args.json)
    if args.json:
        print(json.dumps(record, indent=2))
    else:
        print(record["source"])
        print(
            f"# slice {args.path}: {len(record['included'])} names, {record['chars']} of {record['file_chars']} chars"
            + (f"; NOT DEFINED HERE: {', '.join(record['missing'])}" if record["missing"] else ""),
            file=sys.stderr,
        )
    return 1 if record["missing"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
