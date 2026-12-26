#!/usr/bin/env python3
"""The one reader of this repository's text: a file, YAML, JSON with comments, and Python syntax trees.

Split from atlascore, which re-exports every name here, so a caller imports either. Each answer is cached by the
content it was made from, or by a file's stat once that stat has settled, so an edit is a new key and nothing here
needs a reset. It reads no declaration and knows no root.

proves: a duplicate key, a split flow value and a document nested past MAX_YAML_DEPTH are refused, never resolved.
does_not_prove: that a parsed document means what its schema says; packmanifest.py and schemainv.py ask that.
closed_by: atlas_test.py and edge_cases_test.py, which plant each refused shape and a write inside the settling window
"""

from __future__ import annotations

import ast
import contextlib
import copy
import hashlib
import json
import os
import re
import time
from collections.abc import Hashable
from pathlib import Path
from typing import Any

import yaml

_TEXTS: dict[tuple[str, str], tuple[tuple[int, int, int, int], str]] = {}
_TEXT_BYTES = [0]
_TEXT_CAP_BYTES = 64 * 1024 * 1024
_SETTLED_NS = 2_000_000_000  # a whole-second stamp: the filesystem's clock may be that coarse
_SETTLED_FINE_NS = 50_000_000  # a sub-second stamp: 5x a 100 Hz kernel tick, the coarsest fine clock


def settled_after(seen: os.stat_result) -> int:
    """How long a file must sit unwritten before a stat stamp can stand for its bytes.

    A stamp with sub-second digits came from a clock no coarser than a kernel tick (Linux stamps from
    the jiffy clock, APFS in nanoseconds), so a later write lands on a later stamp once one tick has
    passed. Only a whole-second stamp (FAT, HFS+, some network mounts) needs the full two seconds.
    """
    fine = seen.st_mtime_ns % 1_000_000_000 or seen.st_ctime_ns % 1_000_000_000
    return _SETTLED_FINE_NS if fine else _SETTLED_NS


def text_of(path: Path, errors: str = "strict") -> str:
    """A file's UTF-8 text, off the disk only when the file moved.

    MEASURED: one contract run opened files 13,313 times to read 1,213 of them, each instrument reading
    the tree for itself. The answer is keyed on the stat rather than held by name, so a plant is a new key.

    A FILE WRITTEN TOO RECENTLY IS NOT HELD. A coarse clock gives two same-size writes one mtime, and a
    held answer would then outlive the second write: git calls this the racy index, and the cure is the
    same. ctime counts too because `os.utime` can set an mtime back and cannot set a ctime.

    THE WINDOW FOLLOWS THE CLOCK (MEASURED, 3.65): a flat two seconds left every plant and restore of
    atlas.yaml un-held for two seconds, and in that window every atlas() call re-read 300 KB and
    re-hashed it as the parse key: 123,961 calls, 15.5 s of one core shard. See `settled_after`.
    """
    seen = path.stat()
    stamp = (seen.st_mtime_ns, seen.st_ctime_ns, seen.st_size, seen.st_ino)
    key = (str(path), errors)
    hit = _TEXTS.get(key)
    if hit and hit[0] == stamp:
        return hit[1]
    text = path.read_text(encoding="utf-8", errors=errors)
    if time.time_ns() - max(seen.st_mtime_ns, seen.st_ctime_ns) > settled_after(seen):
        if _TEXT_BYTES[0] + len(text) > _TEXT_CAP_BYTES:
            _TEXTS.clear()
            _TEXT_BYTES[0] = 0
        _TEXTS[key] = (stamp, text)
        _TEXT_BYTES[0] += len(text)
    return text


# THE C SCANNER WHERE libyaml IS PRESENT, the pure-Python one where it is not. Only the scanner and
# parser change: the refusal below lives in construct_mapping, which is Python under both, so the
# duplicate-key guarantee is identical. MEASURED at 2.27.0 — YAML parsing was 73% of a check().
_SAFE_BASE: Any = getattr(yaml, "CSafeLoader", yaml.SafeLoader)  # libyaml when this machine has it


class _RefusesDuplicates(yaml.constructor.SafeConstructor):
    """A YAML loader that REFUSES a duplicate key instead of keeping the last one.

    THE COLLISION THIS PREVENTS, MEASURED: adding `'.fs': forth` beneath `'.fs': fsharp` moved
    every F# file to the Forth pack. PyYAML keeps the LAST duplicate key, reports nothing, and the
    diff reads as an addition — so the router answered confidently with the wrong pack and no
    instrument could see it. The defect is not in the router; it is in a parser that PICKS A WINNER
    where the document is ambiguous. A parser that refuses cannot be fooled, and it protects every
    mapping in the file — routes, instruments, runners, labels, task profiles — not the one place a
    collision happened to be noticed.
    """

    def construct_mapping(self, node: yaml.MappingNode, deep: bool = False) -> dict[Hashable, Any]:
        seen: set[object] = set()
        for key_node, value_node in node.value:
            key = self.construct_object(key_node, deep=deep)
            # A FLOW VALUE SPLIT ON A COMMA (3.3.0): in `{k: a, b}` the comma ends the value and `b`
            # becomes a key with nothing after it. Six declarations lost half their text that way.
            if node.flow_style and value_node.tag.endswith(":null") and value_node.value == "":
                raise ValueError(
                    f"{key!r} has no value at line {key_node.start_mark.line + 1} — a flow "
                    "value split on a comma; quote the value that holds it"
                )
            if key in seen:
                mark = key_node.start_mark
                raise ValueError(
                    f"{key!r} is declared more than once at line {mark.line + 1} — "
                    "YAML would keep the last one silently, so the earlier value is "
                    "gone with no error and no warning"
                )
            seen.add(key)
        return super().construct_mapping(node, deep)


class StrictLoader(_RefusesDuplicates, _SAFE_BASE):
    """The strict loader on libyaml when installed: what every read in this repository uses."""


class PortableLoader(_RefusesDuplicates, yaml.SafeLoader):
    """The same refusals on the PURE-Python parser, which a machine without libyaml falls back to."""


def portable_yaml(text: str, where: str) -> object:
    """Parse `text` the way a machine WITHOUT libyaml would (3.50.0): the two parsers disagree on some plain
    scalars, so a value a writer emits must read back under both. Uncached: only short values come here."""
    try:
        return yaml.load(text, Loader=PortableLoader)  # noqa: S506 — a SafeLoader subclass
    except ValueError as exc:
        raise ValueError(f"{where}: {exc}") from None


def parse_jsonc(text: str) -> object:
    """JSON with // and /* */ comments, parsed with STRING STATE respected.

    WHY IT IS NOT A REGEX, measured the moment it was needed: `re.sub(r"//.*$", "", line)` deletes
    the rest of any line containing `//` — including the one inside "https://example". A host task
    config with a URL in it then fails to parse, which is the FRIENDLY outcome; the unfriendly one
    is a config that still parses after a comment-strip silently truncated a value.

    Editor configuration is JSONC by convention, so everything in this tree that reads a host's
    config reads it through here rather than writing that regex again.
    """
    with contextlib.suppress(json.JSONDecodeError):  # plain JSON is JSONC, and the C reader answers most files
        return json.loads(text, object_pairs_hook=_unique_keys)
    # A TRAILING COMMA IS LEGAL IN JSONC AND NOT IN JSON, and editors write them. It is dropped IN THIS
    # SCAN, never by a regex over the finished text — FOUND BY THE FUZZ TARGET ON ITS FIRST RUN: a
    # `re.sub(r",(\s*[}\]])", ...)` also rewrote `"[1, 2,]"` INSIDE a string literal. At a closing
    # bracket outside any string, comments are already gone and strings were emitted whole, so a comma
    # that is the last non-blank character emitted is a real trailing comma (#27: one scanner, not two).
    out: list[str] = []
    in_string = False
    index = 0
    while index < len(text):
        char = text[index]
        if in_string:
            out.append(char)
            if char == "\\" and index + 1 < len(text):
                out.append(text[index + 1])  # an escaped char is consumed whole, quote included
                index += 2
                continue
            if char == '"':
                in_string = False
            index += 1
            continue
        if text[index : index + 2] == "//":
            index = text.find("\n", index)
            if index < 0:
                break
            continue
        if text[index : index + 2] == "/*":
            end = text.find("*/", index + 2)
            index = len(text) if end < 0 else end + 2
            continue
        if char in "}]":
            back = len(out) - 1
            while back >= 0 and out[back] in " \t\r\n":
                back -= 1
            if back >= 0 and out[back] == ",":
                del out[back]
        in_string = char == '"'
        out.append(char)
        index += 1
    return json.loads("".join(out), object_pairs_hook=_unique_keys)


def _unique_keys(pairs: list[tuple[str, object]]) -> dict[str, object]:
    """A DUPLICATE KEY IS REFUSED, never resolved: `json` keeps the last one silently, so the
    earlier value is a setting somebody wrote and nothing reads (rule 4: refuse, never pick)."""
    seen: dict[str, object] = {}
    for key, value in pairs:
        if key in seen:
            raise ValueError(f"duplicate key {key!r}")
        seen[key] = value
    return seen


_PARSED: dict[bytes, object] = {}
_PARSED_BYTES = [0]
_PARSED_CAP_BYTES = 32 * 1024 * 1024


class UnreadableYaml(ValueError):
    """A document this repository refuses to parse: a repeated key, or nesting past MAX_YAML_DEPTH."""


MAX_YAML_DEPTH = 200  # libyaml's composer recurses in C, so a deeper document ended the process with a segfault
_MAYBE_DEEP = re.compile(rf"^[ \-?:]{{{MAX_YAML_DEPTH}}}", re.M)


def _refuse_deep_yaml(text: str) -> None:
    """Refuse a document nested past MAX_YAML_DEPTH. The event scan is iterative, and runs only when the text could be."""
    if text.count("[") + text.count("{") <= MAX_YAML_DEPTH and not _MAYBE_DEEP.search(text):
        return
    depth = 0
    for event in yaml.parse(text, Loader=getattr(yaml, "CSafeLoader", yaml.SafeLoader)):
        depth += isinstance(event, yaml.CollectionStartEvent) - isinstance(event, yaml.CollectionEndEvent)
        if depth > MAX_YAML_DEPTH:
            raise ValueError(f"nested more than {MAX_YAML_DEPTH} levels deep")


def strict_yaml(text: str, where: str) -> Any:
    """Parse YAML, refusing duplicate keys. Every YAML read in this repository goes through here.

    CACHED BY CONTENT, NEVER BY NAME. MEASURED at 2.27.0: one check() parsed ~37 files 671 times,
    and parsing was 73% of its wall clock. A name-keyed cache is the trap packmanifest.reset_caches
    records — a planted defect read against the cached bytes passes while changing nothing. A key
    derived from the TEXT cannot serve stale data: editing the file changes the key, so a mutation
    test sees its mutation and needs no reset discipline to stay honest.

    A deep copy is returned, so one caller editing its result cannot rewrite another's. The store
    is bounded in BYTES of source text, and cleared rather than rotated, because a cache only ever
    costs a re-parse when emptied.
    """
    key = hashlib.blake2b(text.encode("utf-8"), digest_size=16).digest()
    hit = _PARSED.get(key)
    if hit is None:
        try:
            _refuse_deep_yaml(text)
            hit = yaml.load(text, Loader=StrictLoader)
        except ValueError as exc:
            raise UnreadableYaml(f"{where}: {exc}") from None
        if _PARSED_BYTES[0] + len(text) > _PARSED_CAP_BYTES:
            _PARSED.clear()
            _PARSED_BYTES[0] = 0
        _PARSED[key] = hit
        _PARSED_BYTES[0] += len(text)
    return copy.deepcopy(hit)


_TREES: dict[bytes, ast.Module | None] = {}
_TREE_BYTES = [0]


def parsed_python(text: str, where: str) -> ast.Module | None:
    """The syntax tree for `text`, or None when it does not parse. CACHED BY CONTENT, NEVER BY NAME.

    MEASURED at 3.34.0. Six instruments walk the same Python sources in one contract run — three
    forbidden_calls rows, the instrument reachability closure, the orphan sweep and the shape cap — and
    each parsed every file again. The profile put callshape alone at 0.89s of a 4.37s run, almost all of
    it re-parsing what the previous row had just parsed.

    Same contract as strict_yaml, for the same reason: a key derived from the TEXT cannot serve stale
    data to a mutation test, whereas a name-keyed cache silently would. Unlike strict_yaml this returns
    the SHARED tree rather than a copy — an ast.Module is large, deep-copying it would give back the cost
    the cache exists to remove, and every caller here only ever walks it. A caller that intends to MUTATE
    a tree must parse its own; nothing in this tree does.

    None on a SyntaxError, never a raise: a file that does not parse is the parse check's finding, which
    runs first and reports it once. An instrument that crashed on it would hide that finding behind its
    own traceback, which is `a_guard_that_crashes_on_another_guards_input` — four occurrences here.
    """
    # surrogatepass: text no codec can write is text that does not parse, which is None here and never a raise
    key = hashlib.blake2b(text.encode("utf-8", "surrogatepass"), digest_size=16).digest()
    if key in _TREES:
        return _TREES[key]
    try:
        tree = ast.parse(text, where)
    except (SyntaxError, ValueError):
        tree = None
    if _TREE_BYTES[0] + len(text) > _PARSED_CAP_BYTES:
        _TREES.clear()
        _WALKS.clear()
        _KINDS.clear()
        _TREE_BYTES[0] = 0
    _TREES[key] = tree
    _TREE_BYTES[0] += len(text)
    return tree


def python_refusal(text: str, where: str) -> str | None:
    """Why this text is not Python, naming the line. Only a file that fails pays a second parse."""
    if parsed_python(text, where) is not None:
        return None
    try:
        ast.parse(text, filename=where)
    except (SyntaxError, ValueError) as exc:
        return f"{exc.__class__.__name__} at line {getattr(exc, 'lineno', '?')}"
    return None


_WALKS: dict[int, tuple] = {}
_KINDS: dict[int, tuple] = {}


def _breadth_first(root: ast.AST) -> tuple:
    """ast.walk's nodes in ast.walk's order, by a list that grows as it is read. MEASURED at 3.62.0: 0.102 s
    against 0.18 s over the 365,033 nodes one check walks, identical order and identity across 174 trees."""
    nodes = [root]
    for node in nodes:
        for field in node._fields:
            value = getattr(node, field, None)
            if isinstance(value, list):
                nodes.extend([item for item in value if isinstance(item, ast.AST)])
            elif isinstance(value, ast.AST):
                nodes.append(value)
    return tuple(nodes)


def walked(node: ast.AST) -> tuple:
    """Every node under `node`, walked ONCE per shared tree (3.50.0).

    MEASURED: one contract run called ast.walk over a million times — seven instruments re-walking the
    trees parsed_python already shares, about a quarter of the run. Keyed by identity, which is safe only
    because the key's node is held in the value (an id is never reused while it lives) and the trees are
    the shared, content-keyed, never-mutated ones; cleared with them."""
    hit = _WALKS.get(id(node))
    if hit is None or hit[0] is not node:
        hit = _WALKS[id(node)] = (node, _breadth_first(node))
    return hit[1]


def nodes_of(node: ast.AST, kind: type) -> tuple:
    """Every node of exactly class `kind` under `node`, in walked's order: one sort per shared tree, where each
    instrument asked every node its class. Keyed and cleared as `walked` is. Exact, so name `ast.Try` and
    `ast.TryStar` apart; no class the parser builds subclasses another it builds."""
    hit = _KINDS.get(id(node))
    if hit is None or hit[0] is not node:
        kinds: dict[type, list] = {}
        for sub_node in walked(node):
            kinds.setdefault(type(sub_node), []).append(sub_node)
        hit = _KINDS[id(node)] = (node, {found: tuple(nodes) for found, nodes in kinds.items()})
    return hit[1].get(kind, ())
