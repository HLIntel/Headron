#!/usr/bin/env python3
"""One shape for the syntax of every language here: the parts a file declares, what each is called and what it asks for.

WHY. Search read Python and Markdown by their structure and everything else as one lump, and left Go and `.headron` out
altogether. Each reader here answers in the same shape, a tuple of Part, so whoever asks (the search index, a map of the
repository) never asks which language a file is in.

THE READERS NEED NOTHING INSTALLED, so the same bytes read the same on every machine. Python ships its parser and it is
used. A Go file, a YAML mapping and a `.headron` program are read by the rule that says where a declaration starts:
in Go, a keyword outside every bracket where a statement begins; in YAML, a key in the first column; in `.headron`, the
`task` line. The parser each language ships is then the judge in the test. A language whose declarations cannot be found
without a full parser (TypeScript, JavaScript: a `/` may open a pattern) is one part, whole: true, and coarse.

proves: every line range is a boundary its language declares, and an unreadable file is one whole part, never dropped
does_not_prove: types, or which declaration a used name resolves to
closed_by: syntaxtree_test.py, which holds the Go reader to `go/ast` and the YAML reader to the YAML parser
"""

from __future__ import annotations

import ast
import re
from collections.abc import Callable
from itertools import pairwise
from pathlib import PurePosixPath
from typing import NamedTuple

from atlasparse import parsed_python, walked

PREAMBLE = "<module preamble>"  # a file's imports, settings and other lines that belong to no definition
WHOLE = "whole_file"


class Part(NamedTuple):
    """One declared piece of a file. `shape` says what it is and uses, in the same words for every language:
    `ast_<node>`, `sig_<trait of its declaration>`, `call_<name it runs or requires>` and `from_<module it imports>`."""

    first: int
    last: int
    name: str
    shape: tuple[str, ...] = ()


def shape_of(tree: ast.AST) -> tuple[str, ...]:
    """The shape of one piece of Python."""
    tokens: list[str] = []
    for node in walked(tree):
        tokens.append(f"ast_{type(node).__name__.lower()}")
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            tokens.append(f"sig_args_{len(node.args.args)}")
            if node.returns:
                tokens.append("sig_typed")
            if isinstance(node, ast.AsyncFunctionDef):
                tokens.append("sig_async")
        elif isinstance(node, ast.Call):
            called = getattr(node.func, "attr", getattr(node.func, "id", None))
            if called:
                tokens.append(f"call_{called.lower()}")
        elif isinstance(node, (ast.Import, ast.ImportFrom)):
            names = [node.module or ""] if isinstance(node, ast.ImportFrom) else [alias.name for alias in node.names]
            tokens += [f"from_{name.rpartition('.')[2].lower()}" for name in names]
    return tuple(tokens)


def _python(text: str) -> list[Part]:
    """Each top-level definition from its first decorator, and one part for each stretch between them that says
    anything: "where is this configured" is most of what anyone asks a codebase. No line is in two parts."""
    if (tree := parsed_python(text, "<part>")) is None:
        return []
    lines = text.splitlines()
    parts: list[Part] = []
    loose: list[str] = []
    at = 1  # the first line no part holds yet

    def between(last: int) -> None:
        said = [line for line in range(at, last + 1) if lines[line - 1].strip()]
        if said:
            parts.append(Part(said[0], said[-1], PREAMBLE, tuple(loose)))

    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            first = min([node.lineno, *(decorator.lineno for decorator in node.decorator_list)])
            between(first - 1)
            parts.append(Part(first, node.end_lineno or node.lineno, node.name, shape_of(node)))
            at, loose = parts[-1].last + 1, []
        else:
            loose += shape_of(node)
    between(len(lines))
    return parts


def _markdown(text: str) -> list[Part]:
    """One part per heading, which IS the declared boundary of a document's unit of thought. A `#` in a code block is
    that code's comment."""
    lines = text.splitlines()
    starts, code = [], False
    for at, line in enumerate(lines, 1):
        code ^= line.lstrip().startswith(("```", "~~~"))
        if line.startswith("#") and not code:
            starts.append(at)
    return [
        Part(at, following - 1, lines[at - 1].lstrip("# ").strip())
        for at, following in pairwise([*starts, len(lines) + 1])
    ]


KEY = re.compile(r"""(?:"([^"]+)"|'([^']+)'|([^\s#\-'"\[{&*!|>%@`].*?)):(?=\s|$)""")


def _yaml(text: str) -> list[Part]:
    """One part per top-level key, with the comment above it. What a key holds is indented, so the first column is its."""
    lines = text.splitlines()
    parts: list[Part] = []
    noted = None  # the first line of the comment that leads the next key
    for at, line in enumerate(lines, 1):
        if found := KEY.match(line):
            first = noted or at
            if parts:
                parts[-1] = parts[-1]._replace(last=first - 1)
            parts.append(Part(first, len(lines), next(filter(None, found.groups())).strip(), ("ast_mapping",)))
        noted = (noted or at) if line.startswith("#") else None
    return parts


# A string is one token before a comment can open inside it, so a URL keeps its `//`.
GO_TOKEN = re.compile(
    r"""(?P<space>[ \t\r]+)|(?P<line>\n)|(?P<text>`[^`]*`|"(?:\\.|[^"\\\n])*"|'(?:\\.|[^'\\\n])*')"""
    r"""|(?P<note>//.*|/\*[\s\S]*?\*/)|(?P<name>[^\W\d]\w*)|(?P<number>\d[\w.]*)|(?P<mark>.)"""
)
GO_DECLARES = {"func": "ast_functiondef", "type": "ast_classdef", "var": "ast_assign", "const": "ast_assign"}
GO_WORDS = frozenset(
    "case chan const default defer else for func go goto if import interface map package range select struct switch "
    "type var".split()
)


class GoWord(NamedTuple):
    word: str
    line: int
    last: int


def _go_statements(text: str) -> list[tuple[int, list[GoWord]]]:
    """Each statement outside every bracket, with the first line of the comment touching it.

    Go ends a statement at a line break only after a name, a value or a closing bracket, so `var f =` runs on."""
    statements: list[tuple[int, list[GoWord]]] = []
    depth, line, noted, fresh, can_end = 0, 1, 0, True, False
    for found in GO_TOKEN.finditer(text):
        kind, word, at = found.lastgroup, found.group(), line
        line += word.count("\n")
        if kind == "line":
            fresh = fresh or (depth == 0 and can_end)
            if text.startswith("\n", found.end()):
                noted = 0  # a blank line: the comment above it is not about what is below
        elif kind == "note":
            noted = noted or at
        elif kind != "space":
            if fresh:
                statements.append((noted or at, []))
            fresh, noted = word == ";" and depth == 0, 0
            statements[-1][1].append(GoWord(word, at, line))
            can_end = kind in ("text", "number") or word in (")", "]", "}") or (kind == "name" and word not in GO_WORDS)
            depth += (word in ("(", "[", "{")) - (word in (")", "]", "}"))
    return statements


def _go(text: str) -> list[Part]:
    """Each function, method, type, variable and constant declaration, and one part for the package line and imports."""
    parts: list[Part] = []
    preamble = 0
    for first, tokens in _go_statements(text):
        words = [token.word for token in tokens]
        if words[0] not in GO_DECLARES:
            preamble = tokens[-1].last
            continue
        at = 1
        if words[1:2] == ["("]:  # a method's receiver, which is skipped, or a group, named after its first member
            at = words.index(")") + 1 if words[0] == "func" else 2
        calls = [
            f"call_{word.lower()}"
            for word, following in pairwise(words[at + 1 :])
            if following == "(" and word.isidentifier() and word not in GO_WORDS and words[0] in ("func", "var")
        ]
        name = words[at] if at < len(words) and words[at].isidentifier() else words[0]
        parts.append(Part(first, tokens[-1].last, name, (GO_DECLARES[words[0]], *calls)))
    return [Part(1, preamble, PREAMBLE), *parts] if preamble else parts


TASK = re.compile(r"^\s*task\s+(\S+)\s*\{")
BLOCK = re.compile(r"^\s*(\w+)\s*\{")
WORD_LINE = re.compile(r"^\s*(?:allow\s+)?([\w.:-]+)\s*(?:#.*)?$")
ASKS = {
    "prove",
    "effects",
    "commands",
    "uses",
    "skills",
    "accept",
    "domain",
}  # the blocks whose words name something run


def _headron(text: str) -> list[Part]:
    """One part per task: a scope without its budget is half a promise. The blocks it has and the names it asks for are
    its shape, so a search for one of them finds the programs that hand work down or owe a gate."""
    lines = text.splitlines()
    parts: list[Part] = []
    block = ""
    for at, line in enumerate(lines, 1):
        if found := TASK.match(line):
            parts.append(Part(at, len(lines), found[1], ("ast_task",)))
        elif found := BLOCK.match(line):
            block = found[1]
            if parts:
                parts[-1] = parts[-1]._replace(shape=(*parts[-1].shape, f"sig_{block}"))
        elif parts and block in ASKS and (found := WORD_LINE.match(line)):
            asked = re.sub(r"\W", "_", found[1].lower())
            parts[-1] = parts[-1]._replace(shape=(*parts[-1].shape, f"call_{asked}"))
    if parts:
        parts[0] = parts[0]._replace(first=1)  # the comment above a task says what it is for
    return parts


# suffix -> (the boundary rule a citation names, its reader). A suffix with no reader is one whole part: half a function
# is not a truthful unit, and a length never decides where one ends.
READERS: dict[str, tuple[str, Callable[[str], list[Part]]]] = {
    ".py": ("ast_boundaries/python", _python),
    ".go": ("ast_boundaries/go", _go),
    ".headron": ("ast_boundaries/headron_tasks", _headron),
    ".md": ("ast_boundaries/markdown_headings", _markdown),
    ".yaml": ("ast_boundaries/yaml_keys", _yaml),
    ".yml": ("ast_boundaries/yaml_keys", _yaml),
}


def parts_of(path: str, text: str) -> tuple[list[Part], str]:
    """The declared parts of one file, and WHICH rule found them."""
    name = PurePosixPath(path)
    rule, read = READERS.get(name.suffix.lower(), (WHOLE, None))
    if read and (parts := read(text)):
        return parts, rule
    lines = len(text.splitlines())
    return ([Part(1, lines, name.name)] if lines else []), WHOLE
