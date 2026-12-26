#!/usr/bin/env python3
"""What one source file says, read off its syntax tree once and kept by content, so no check parses it again.

WHY. One contract run asked every Python tree a dozen separate questions, each with its own walk, and a new process
asked them all again about files nobody had touched. Here one walk answers every question about one text, as plain
values: what it defines, imports, calls, names and runs. The answers are kept by the text and by the code that made
them (contentcache.ByText), so an edited file is read afresh and an edited rule rereads everything.

These are facts, never findings: which facts are allowed is each check's own rule, and stays with it.

proves: a fact is about exactly this text, and an unchanged file is not parsed for it twice
does_not_prove: that a fact is permitted, or anything about a name built at run time
closed_by: syntaxfacts_test.py, which holds each fact to a planted source and the kept answer to a fresh one
"""

from __future__ import annotations

import ast
import re
from collections.abc import Iterable

from atlascore import ROOT
from atlasparse import parsed_python, python_refusal, walked
from contentcache import STORE, ByText, code_identity, store_dir

WORD = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
DISPATCHED = re.compile(r"[A-Za-z_][A-Za-z0-9_]*(?:[.:][A-Za-z_][A-Za-z0-9_]*)*")
IMPORTED_NAME = re.compile(r"[a-z_][a-z0-9_]*")
SCRIPT_PATH = re.compile(r"([A-Za-z_][A-Za-z0-9_]*)\.py\b")
FILE_SUFFIX = re.compile(r"(?<=\W)(?:py|md)\b")
WORD_BEFORE = re.compile(r"([A-Za-z_]\w*)\W+$")
DEFINITIONS = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)
NAMING_FIELDS = ("id", "attr", "name", "asname", "arg")
ABSENCE_PREDICATES = {"exists", "is_file", "is_dir"}


def _caught(node: ast.Try) -> set[str]:
    kinds = [h.type for h in node.handlers if h.type is not None]
    return {getattr(t, "id", "") for kind in kinds for t in getattr(kind, "elts", [kind])}


def _tests_absence(test: ast.expr) -> bool:
    """`not <path>.exists()` (or is_file / is_dir): the branch taken when the input is not there."""
    return (
        isinstance(test, ast.UnaryOp)
        and isinstance(test.op, ast.Not)
        and isinstance(test.operand, ast.Call)
        and isinstance(test.operand.func, ast.Attribute)
        and test.operand.func.attr in ABSENCE_PREDICATES
    )


def _reports_nothing(stmt: ast.stmt) -> bool:
    """`continue`, or a return of nothing: None, 0, False, an empty string or an empty container."""
    if isinstance(stmt, ast.Continue):
        return True
    if not isinstance(stmt, ast.Return):
        return False
    value = stmt.value
    if value is None or (isinstance(value, ast.Constant) and value.value in (None, 0, "", False)):
        return True
    return (
        isinstance(value, (ast.List, ast.Tuple, ast.Set))
        and not value.elts
        or isinstance(value, ast.Dict)
        and not value.keys
    )


def _used(node: ast.AST) -> str | None:
    """The name this node reads: a load, an attribute, a string that is only a name (how a dispatch table holds a
    function), or the original of a renamed import. `from m import x as x` only re-exports, so it reads nothing."""
    if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load):
        return node.id
    if isinstance(node, ast.Attribute):
        return node.attr
    if isinstance(node, ast.Constant) and isinstance(node.value, str) and DISPATCHED.fullmatch(node.value):
        return re.split(r"[.:]", node.value)[-1]
    if isinstance(node, ast.alias) and node.asname and node.asname != node.name:
        return node.name
    return None


def _stem(value: str) -> str:
    """The module a string could name: a script path, a path under a checkout, or a bare stem. Empty when none."""
    name = value.strip()
    if "/" in name or " " in name:
        name = name.rsplit("/", 1)[-1]
    stem = name.rsplit(".", 1)[0] if name.endswith((".py", ".mjs")) else name
    return "" if " " in stem else stem


def files_spelled(text: str) -> set[str]:
    """`x.py` and `x.md` as this text spells them, a path built from parts included. The suffix is found first: asking
    every word what follows it cost a contract run two seconds."""
    return {
        f"{before[1]}.{found[0]}"
        for found in FILE_SUFFIX.finditer(text)
        if (before := WORD_BEFORE.search(text, max(0, found.start() - 120), found.start()))
    }


def _call(node: ast.Call) -> list:
    on = isinstance(node.func, ast.Attribute)
    receiver = node.func.value if isinstance(node.func, ast.Attribute) else None
    return [
        node.lineno,
        receiver.id if isinstance(receiver, ast.Name) else "" if on else None,
        getattr(node.func, "attr", getattr(node.func, "id", "")),
        len(node.args),
        [k.arg for k in node.keywords],
    ]


def _facts(text: str) -> dict:
    """Every fact about one Python source. A new fact goes here, so it costs no second walk."""
    tree = parsed_python(text, "<facts>")
    if tree is None:
        return {"refusal": python_refusal(text, "<facts>") or "unreadable"}
    prose: set[int] = set()  # a string standing as a statement: a docstring, or a sentence that runs nothing
    docs: set[int] = set()  # the first of a definition's body: the docstring alone
    guarded: set[int] = set()  # inside a try that catches ImportError
    words: dict[str, int] = {}
    reads: set[str] = set()
    names, runs, says, stems, files = set(), set(), set(), set(), set()
    imports, calls, argv, skips = [], [], [], []
    everything = walked(tree)
    for node in everything:  # breadth first, so an owner is met before what it owns
        if isinstance(node, (ast.Module, *DEFINITIONS)) and node.body:
            first = node.body[0]
            if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant):
                docs.add(id(first.value))
        if isinstance(node, ast.Expr):
            prose.add(id(node.value))
        elif isinstance(node, ast.Try) and _caught(node) & {"ImportError", "ModuleNotFoundError"}:
            guarded.update(id(inner) for stmt in node.body for inner in walked(stmt))
        elif isinstance(node, ast.FunctionDef):
            skips += [
                [node.name, inner.lineno]
                for inner in walked(node)
                if isinstance(inner, ast.If)
                and _tests_absence(inner.test)
                and len(inner.body) == 1
                and _reports_nothing(inner.body[0])
            ]
    for node in everything:
        if isinstance(node, ast.Constant):
            if not isinstance(node.value, str):
                continue
            value = node.value
            if id(node) not in docs:
                for word in WORD.findall(value):
                    words[word] = words.get(word, 0) + 1
                files |= files_spelled(value)
            found = set(SCRIPT_PATH.findall(value)) | ({value} if IMPORTED_NAME.fullmatch(value) else set())
            (says if id(node) in prose else runs).update(found)
            stems.add(_stem(value))
            continue
        for field in NAMING_FIELDS:
            if isinstance(word := getattr(node, field, None), str):
                words[word] = words.get(word, 0) + 1
        if isinstance(node, ast.Call):
            calls.append(_call(node))
        if isinstance(node, (ast.Call, ast.List)):
            parts = node.args if isinstance(node, ast.Call) else node.elts
            given = [p.value for p in parts if isinstance(p, ast.Constant) and isinstance(p.value, str)]
            if any(word.startswith("--") for word in given):
                argv.append([node.lineno, given])
        elif isinstance(node, ast.Import):
            imports.append([node.lineno, [a.name for a in node.names], 0, id(node) in guarded])
        elif isinstance(node, ast.ImportFrom) and node.module:
            imports.append([node.lineno, [node.module], node.level, id(node) in guarded])
    defines = []
    for node in tree.body:
        own = getattr(node, "name", "")
        reads.update(word for inner in walked(node) if (word := _used(inner)) is not None and word != own)
        names.update({own} if own else (getattr(t, "id", "") for t in getattr(node, "targets", [])))
        if isinstance(node, DEFINITIONS):
            defines.append([own, node.lineno, node.end_lineno, bool(node.decorator_list)])
    return {
        "refusal": None,
        "doc": ast.get_docstring(tree) or "",
        "defines": defines,  # [name, first line, last line, decorated] for each top-level function and class
        "binds": sorted(names - {""}),  # every top-level name, plain assignments included
        "words": words,  # each name the code spells, docstrings and comments left out, and how often
        "reads": sorted(reads),  # each name the code uses; a definition does not use itself
        "runs": sorted(runs),  # modules a string could start, by file name or bare name
        "says": sorted(says),  # the same, in strings that are only sentences
        "stems": sorted(stems - {""}),
        "files": sorted(files),  # `x.py` and `x.md` as strings spell them
        "imports": imports,  # [line, names, level, inside a try that catches ImportError]
        "calls": calls,  # [line, receiver name ("" for another expression, null for a bare call), name, positionals, keywords]
        "argv": argv,  # [line, strings] for each call or list that holds a `--flag`
        "skips": skips,  # [function, line] for each guard that answers a missing path with nothing
    }


_KEPT = ByText(store_dir(ROOT), "syntax", _facts, code_identity(_facts, parsed_python))
facts, save = _KEPT.of, _KEPT.save


def imported(text: str, *, relative: bool = False) -> set[str]:
    """Every dotted name a source imports, lazy imports inside a function included."""
    return {name for _, names, level, _ in facts(text).get("imports", ()) for name in names if relative or not level}


def store_errors(tracked_names: Iterable[str]) -> list[str]:
    """A kept answer is this machine's own work. One that arrives in a commit is a claim somebody else wrote."""
    return [
        f"{name} is tracked: a derived store is never committed, since a check would believe it — git rm --cached it"
        for name in tracked_names
        if name.startswith(STORE + "/")
    ]
