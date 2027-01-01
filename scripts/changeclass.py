"""The change classes a file carries, read off what it declares: a manifest's name or a module's imports.

One reader for the plan (`mind`), the gate program and `verify`, so a change is classed the same way by all three.

proves: a manifest or a declared import names its class, by atlas `class_signals`
does_not_prove: a class a file implies by behaviour alone, or by an import outside Python
closed_by: mind_test.py, which plants an import, a manifest and a mixed pair
"""

from __future__ import annotations

import ast
from pathlib import Path

import dirscope
from atlascore import atlas, parsed_python, text_of
from importgraph import import_nodes, statement_imports

SIGNAL_READ_BYTES = 1_000_000  # a source file larger than this is not parsed for imports; the floor still applies


def _imports(path: str) -> set[str]:
    """Every module a Python file imports, dotted names and their parents, or none when it cannot be parsed."""
    file = Path(path)
    try:
        if file.suffix != ".py" or file.stat().st_size > SIGNAL_READ_BYTES:
            return set()
        tree = parsed_python(text_of(file, errors="replace"), path)
    except OSError:
        return set()
    names: set[str] = set()
    for node in import_nodes(tree) if tree is not None else ():
        names.update(statement_imports(node))
        if isinstance(node, ast.ImportFrom) and node.module and not node.level:
            names.update(f"{node.module}.{a.name}" for a in node.names)
    return {".".join(n.split(".")[: i + 1]) for n in names for i in range(n.count(".") + 1)}


def infer_classes(files: list[str] | tuple[str, ...]) -> tuple[str, ...]:
    """The change classes the files carry, read off atlas `class_signals` and the consumer's own pin.

    proves: a manifest or a declared import names its class; a code file matching none takes source_change
    does_not_prove: anything about non-Python imports (no parser yet) or a class a file implies by behaviour alone
    closed_by: mind_test.py, which plants an http.server import, a manifest and a mixed pair
    """

    signals = (atlas().get("verification_policy") or {}).get("class_signals") or {}
    found: list[str] = []
    code = False
    for f in files:
        imports = _imports(f)
        code = code or dirscope.tier_of(f) != "none"
        for cls, spec in signals.items():
            spec = spec or {}
            if Path(f).name in (spec.get("manifests") or []) or imports & set(spec.get("imports") or []):
                found.append(cls)
    pin = dirscope.consumer_pin() if files else None
    if pin and pin != "source_change":
        found.append(pin)
    if not found and (code or pin):
        found.append("source_change")
    return tuple(dict.fromkeys(found))
