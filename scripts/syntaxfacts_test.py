#!/usr/bin/env python3
"""syntaxfacts: each fact is read from a planted source, and a kept answer is the one a fresh read gives.

proves: every rule in syntaxfacts.py bites, a kept fact never outlives its text or its rule, and none can be committed
does_not_prove: that a check asks for the right fact; its own case holds that
closed_by: this file, which atlas_guards_test.py imports
"""

from __future__ import annotations

import ast
import os
import sys
import tempfile
from pathlib import Path
from types import ModuleType
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import contentcache  # noqa: E402
import syntaxfacts  # noqa: E402
from importgraph import import_nodes  # noqa: E402
from testgroups import judged  # noqa: E402

SOURCE = '''"""About word_in_doc and other_tool.py."""
import near
from .rel import thing
try:
    import maybe
except ImportError:
    maybe = None
TABLE = {"go": "worker.start"}

@near.register
def shown(path):
    """A sentence naming quiet.py."""
    if not path.exists():
        return []
    "loud.py"
    run(["git", "--name-only"], timeout=3)
    path.replace("x", "y")
    return [path / "scripts" / "built.py", shown]

class Kept:
    pass
'''


def facts_read() -> list[tuple]:
    said = syntaxfacts.facts(SOURCE)
    return [
        ("a clean source", said["refusal"], None),
        ("doc", said["doc"], "About word_in_doc and other_tool.py."),
        ("defines", said["defines"], [["shown", 11, 18, True], ["Kept", 20, 21, False]]),
        ("binds", said["binds"], ["Kept", "TABLE", "shown"]),
        ("a docstring's word is no use", "word_in_doc" in said["words"], False),
        ("a string's word is", said["words"]["worker"], 1),
        ("a definition does not use itself", "shown" in said["reads"], False),
        ("a dispatch string uses its last part", "start" in said["reads"], True),
        ("a path in code runs", "built" in said["runs"], True),
        ("a path in a sentence only says", ("quiet" in said["runs"], "loud" in said["runs"]), (False, False)),
        ("and it is kept as said", {"quiet", "loud", "other_tool"} <= set(said["says"]), True),
        ("files spelled in code", said["files"], ["built.py", "loud.py"]),
        (
            "imports",
            sorted(said["imports"]),
            [[2, ["near"], 0, False], [3, ["rel"], 1, False], [5, ["maybe"], 0, True]],
        ),
        ("a named receiver", [17, "path", "replace", 2, []] in said["calls"], True),
        ("a bare call", [16, None, "run", 1, ["timeout"]] in said["calls"], True),
        ("a flag's argv", said["argv"], [[16, ["git", "--name-only"]]]),
        ("a blind skip", said["skips"], [["shown", 13]]),
        ("a relative import only when asked", syntaxfacts.imported(SOURCE), {"near", "maybe"}),
        ("asked", syntaxfacts.imported(SOURCE, relative=True), {"near", "maybe", "rel"}),
    ]


def unreadable() -> list[tuple]:
    broken = syntaxfacts.facts("def half(:\n")
    return [
        ("the refusal names the line", broken["refusal"], "SyntaxError at line 1"),
        ("and nothing else is said", list(broken), ["refusal"]),
        ("a null byte", "refusal" in syntaxfacts.facts("a = 1\0"), True),
        ("text no codec writes", bool(syntaxfacts.facts("\udcff")["refusal"]), True),
        ("no import is read from it", syntaxfacts.imported("import x ("), set()),
    ]


def kept() -> list[tuple]:
    """One store, asked by processes that share it: only the text and the code decide."""
    with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ):
        os.environ.pop(contentcache.FRESH, None)  # `verify --fresh` sets it, and these cases ask what is kept
        folder, read = Path(tmp), []

        def derive(text: str) -> dict:
            read.append(text)
            return {"size": len(text), "pair": (1, 2)}

        def process(code: str = "one") -> contentcache.ByText:
            read.clear()
            return contentcache.ByText(folder, "t", derive, code)

        first = process()
        answers = [first.of("a"), first.of("bb"), first.of("a")]
        rows: list[tuple] = [("a text is derived once", list(read), ["a", "bb"])]
        first.save()
        second = process()
        rows += [("a kept answer is the same answer", [second.of("a"), second.of("bb"), second.of("a")], answers)]
        rows += [("and derives nothing", list(read), []), ("an edited text", second.of("ab")["size"], 2)]
        rows += [("is read afresh", list(read), ["ab"])]
        other = process("two")
        rows += [("another version of the code", (other.of("a"), list(read))[1], ["a"])]
        with mock.patch.dict(os.environ, {contentcache.FRESH: "1"}):
            fresh = process()
            rows += [("a fresh run reads no store", (fresh.of("a"), list(read))[1], ["a"])]
        only = process()
        only.of("a"), only.of("new")
        only.save()
        last = process()
        rows += [("a text nobody asked about is dropped", ([last.of("a"), last.of("bb")], list(read))[1], ["bb"])]
        path = last.store.path("one")
        path.write_bytes(path.read_bytes().replace(b'"size":1', b'"size":9'))
        rows += [("an edited store is a miss", (process().of("a")["size"], list(read)), (1, ["a"]))]
    return rows


def nothing_hidden() -> list[tuple]:
    """What the facts are made by is what their key names: a helper from a third module would go unseen."""
    nodes = import_nodes(ast.parse((HERE / "syntaxfacts.py").read_text(encoding="utf-8")))
    siblings = {p.stem for p in HERE.glob("*.py")}
    taken = {
        (node.module, alias.name)
        for node in nodes
        if isinstance(node, ast.ImportFrom) and node.module in siblings
        for alias in node.names
        if node.module != "contentcache"
    }
    parser = {(m, n) for m, n in taken if m == "atlasparse"}
    return [
        ("only the parser helps", taken - parser, {("atlascore", "ROOT")}),
        (
            "no plain import of a sibling",
            {n for node in nodes if isinstance(node, ast.Import) for a in node.names if (n := a.name) in siblings},
            set(),
        ),
        ("a committed store is refused", len(syntaxfacts.store_errors([".agent/index/syntax-0", "scripts/a.py"])), 1),
        ("a clean tree is not", syntaxfacts.store_errors([".agent/facts.json", "scripts/a.py"]), []),
    ]


RULES = (
    (facts_read, "each fact is read from the syntax, not the prose", "a check fed by a fact the source does not state"),
    (unreadable, "a source that does not parse says only why", "facts read from half a file"),
    (kept, "a kept fact answers for its exact text and rule", "an edited file judged by what it used to say"),
    (
        nothing_hidden,
        "the key names all the code, and the store stays untracked",
        "facts a change could forge or outlive",
    ),
)


def run(module: ModuleType) -> None:
    judged(module, "syntaxfacts", RULES)


if __name__ == "__main__":
    alone = ModuleType("syntaxfacts_cases")
    alone.__dict__["CASES"] = []
    run(alone)
