#!/usr/bin/env python3
"""syntaxtree: each reader finds the declarations its language's own parser finds, on planted and tracked files alike.

proves: the Go reader agrees with `go/ast` and the YAML reader with the YAML parser, name for name and line for line
does_not_prove: files outside this repository; the planted sources hold the shapes that would mislead a reader
closed_by: this file, which atlas_guards_test.py imports
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from types import ModuleType

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import headronlang  # noqa: E402
import yaml  # noqa: E402
from atlascore import rel, text_of, tracked  # noqa: E402
from syntaxtree import PREAMBLE, READERS, WHOLE, parts_of  # noqa: E402
from testgroups import host_skipped, judged  # noqa: E402

GO_TIMEOUT = 120
GO = """// Package p says func inPackageDoc() {}
package p

import (
  "fmt"
  alias "strings"
)

// not about what follows

// Doc of Pair.
type Pair[K comparable, V any] struct {
  Key K
  Val V
}

/* a block
   comment */ // and a tail
func (p *Pair[K, V]) Show(sep string) string {
  raw := `}
func hidden() {`
  brace := '{'
  quote := "\\"}"
  // func commented() {
  return fmt.Sprint(p.Key, sep, alias.ToUpper(raw+quote), brace)
}

var handler =
  func(n int) int { return n }

const (
  first = iota
  second
)

type (
  A int
  B = string
)

var x, y = 1, []string{
  "a",
}

func one() { fmt.Println("x") }; func two() {}
func external(n int) int
"""
# The judge: each declaration as Go's own parser sees it, and the lines from its comment to its end.
GO_JUDGE = """package main

import ("encoding/json"; "go/ast"; "go/parser"; "go/token"; "os")

func main() {
  out := [][]any{}
  for _, file := range os.Args[1:] {
    set := token.NewFileSet()
    tree, err := parser.ParseFile(set, file, nil, parser.ParseComments)
    if err != nil { panic(err) }
    found := []any{}
    for _, one := range tree.Decls {
      name, doc := "", (*ast.CommentGroup)(nil)
      switch d := one.(type) {
      case *ast.FuncDecl:
        name, doc = d.Name.Name, d.Doc
      case *ast.GenDecl:
        if d.Tok == token.IMPORT { continue }
        doc = d.Doc
        switch s := d.Specs[0].(type) {
        case *ast.TypeSpec: name = s.Name.Name
        case *ast.ValueSpec: name = s.Names[0].Name
        }
      }
      first := one.Pos()
      if doc != nil { first = doc.Pos() }
      found = append(found, []any{set.Position(first).Line, set.Position(one.End()-1).Line, name})
    }
    out = append(out, found)
  }
  json.NewEncoder(os.Stdout).Encode(out)
}
"""
YAML = """# about one
one: 1
"two words": {a: b}

# not touching

# about three
three: |
  four: not a key
  # nor a comment
'five':
- item: x
http://six: 6
"""
HEADRON = """# why this exists
task small-change {
  objective "a brace { in # words"
  scope {
    allow docs
  }
  effects {
    network denied
    delegate   # hands work down
  }
  prove {
    unit_tests
    change.keeps_api
  }
}
"""


def _spans(path: str, text: str) -> list[list]:
    return [[part.first, part.last, part.name] for part in parts_of(path, text)[0]]


def _files(*suffixes: str) -> list[Path]:
    return [path for path in tracked() if path.suffix in suffixes and path.is_file()]


def _defined(path: str, text: str) -> list[list]:
    return [span for span in _spans(path, text) if span[2] != PREAMBLE]


def go_agrees() -> list[tuple]:
    with tempfile.TemporaryDirectory() as tmp:
        judge, planted = Path(tmp) / "main.go", Path(tmp) / "planted.txt"
        judge.write_text(GO_JUDGE, encoding="utf-8")
        planted.write_text(GO, encoding="utf-8")
        paths = [planted, *_files(".go")]
        # The planted file comes first: `go run` compiles every .go name up to the first that is not one.
        ran = subprocess.run(
            ["go", "run", str(judge), *map(str, paths)], capture_output=True, text=True, timeout=GO_TIMEOUT, cwd=tmp
        )
        if ran.returncode:
            raise SystemExit(f"FAIL the Go judge did not run: {ran.stderr[:400]}")
        return [
            (path.name, _defined("x.go", path.read_text(encoding="utf-8")), spans)
            for path, spans in zip(paths, json.loads(ran.stdout), strict=True)
        ]


def go_reads() -> list[tuple]:
    parts, rule = parts_of("a/b.go", GO)
    shape = {part.name: part.shape for part in parts}
    return [
        ("the rule is named", rule, "ast_boundaries/go"),
        ("package and imports are one part", _spans("x.go", GO)[0], [1, 7, PREAMBLE]),
        ("a method calls what it calls", shape["Show"], ("ast_functiondef", "call_sprint", "call_toupper")),
        ("nothing in a string or a comment", {"hidden", "commented", "inPackageDoc"} & set(shape), set()),
        (
            "text that is no Go is still found, whole",
            parts_of("x.go", "{{ template }}\n")[1] in READERS[".go"][0],
            True,
        ),
        ("an empty file has no part", parts_of("x.go", ""), ([], WHOLE)),
    ]


def yaml_agrees() -> list[tuple]:
    rows: list[tuple] = [
        ("planted", _spans("x.yaml", YAML), [[1, 2, "one"], [3, 6, "two words"], [7, 10, "three"], [11, 12, "five"], [13, 13, "http://six"]]),
        ("a list is one whole part", parts_of("x.yml", "- a: 1\n- b: 2\n"), ([(1, 2, "x.yml", ())], WHOLE)),
    ]  # fmt: skip
    for path in _files(".yaml", ".yml"):
        tree = yaml.compose(text := text_of(path))
        keys = [key.value for key, _ in tree.value] if isinstance(tree, yaml.MappingNode) else [path.name]
        rows.append((rel(path), [span[2] for span in _spans(rel(path), text)], keys))
    return rows


def headron_agrees() -> list[tuple]:
    (task,), rule = parts_of("x.headron", HEADRON)
    rows: list[tuple] = [
        ("one task, its comment with it", (task.first, task.last, task.name), (1, 15, "small-change")),
        ("rule", rule, "ast_boundaries/headron_tasks"),
        ("its blocks and what they ask for", task.shape,
         ("ast_task", "sig_scope", "sig_effects", "call_delegate", "sig_prove", "call_unit_tests", "call_change_keeps_api")),
    ]  # fmt: skip
    for path in _files(".headron"):
        contract = headronlang.compile_path(path)
        found = parts_of(rel(path), text_of(path))[0]
        asked = {f"call_{word}" for word in [*contract["required_gates"], *contract["effects"]]}
        rows.append((rel(path), [part.name for part in found], [contract["task_id"]]))
        rows.append((f"{rel(path)} asks for", asked - set(found[0].shape), set()))
    return rows


PYTHON = """\
# what this is
import os

# about keep
@deco(
    1
)
def keep():
    pass
LAST = keep()

class Box:
    pass


if LAST:
    os.sep
# the end
"""


def python_divides() -> list[tuple]:
    """Read by Python's own `ast`: no line in two parts, every line that says something in one."""
    rows: list[tuple] = [
        ("planted", _spans("x.py", PYTHON), [[1, 4, PREAMBLE], [5, 9, "keep"], [10, 10, PREAMBLE], [12, 13, "Box"], [16, 18, PREAMBLE]]),
        ("a setting keeps its own shape", [p.shape.count("call_keep") for p in parts_of("x.py", PYTHON)[0]], [0, 0, 1, 0, 0]),
    ]  # fmt: skip
    for path in _files(".py"):
        text = text_of(path)
        parts, rule = parts_of(rel(path), text)
        if rule == WHOLE:
            continue
        held = [line for part in parts for line in range(part.first, part.last + 1)]
        missed = {at for at, line in enumerate(text.splitlines(), 1) if line.strip()} - set(held)
        if len(held) != len(set(held)) or missed:
            rows.append((rel(path), (len(held) - len(set(held)), sorted(missed)[:3]), (0, [])))
    return rows


def documents() -> list[tuple]:
    text = "intro\n# One\n```sh\n# a comment\n```\n## Two\nend\n"
    return [
        ("a comment in a code block is no heading", _spans("x.md", text), [[2, 5, "One"], [6, 7, "Two"]]),
        ("no heading is one whole part", parts_of("x.md", "words\n"), ([(1, 1, "x.md", ())], WHOLE)),
        ("Python that does not parse is kept whole", parts_of("x.py", "def (\n"), ([(1, 1, "x.py", ())], WHOLE)),
        ("a language with no reader is whole", parts_of("x.ts", "let a = 1\n")[1], WHOLE),
    ]


RULES = (
    (go_reads, "Go is read by where a statement begins", "a declaration named in a string or a comment"),
    (yaml_agrees, "YAML parts are the YAML parser's top-level keys", "a settings file searched as one lump"),
    (headron_agrees, "a .headron part is the task the compiler reads", "a program search cannot see"),
    (python_divides, "every line of Python is in one part", "a function indexed twice, or a decorator cut off"),
    (documents, "what cannot be divided is one whole part", "a file dropped from the index, or cut by length"),
)
JUDGED_BY_GO = ((go_agrees, "every Go part is one go/ast declares", "a Go function cut short or missed"),)


def run(module: ModuleType) -> None:
    judged(module, "syntaxtree", RULES)
    if shutil.which("go"):
        judged(module, "syntaxtree", JUDGED_BY_GO)
    else:
        host_skipped(module, len(JUDGED_BY_GO), "go is not installed")


if __name__ == "__main__":
    alone = ModuleType("syntaxtree_cases")
    alone.__dict__["CASES"] = []
    run(alone)
