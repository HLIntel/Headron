#!/usr/bin/env python3
"""The published surface only grows: no change may drop or alter a field, a value or an option programs rely on.

    python scripts/surface.py [--base <ref>]     exit 0 kept, 1 broken, 2 not run

EARNED ON THIS REPOSITORY: Mind's route kept the name `shard` and changed every value under it, `find` lost
`--shard`, and all checks passed, because each one read only the new tree. This one reads both. The base is the
merge-base with origin/main, and what it compares is the declared surface, so a value must be declared (an `enum`)
to be held:
  tools/*.schema.json     what a command prints; INPUTS lists the schemas a person writes instead
  tools/operations.json   every command, option and choice
  tools/mcp-tools.json    every MCP tool and argument

  .agent/modules.json     the counts under `only_falls`, such as lazy imports, which no change may raise

A record may promise more and an input may ask for less. The reverse needs a higher major VERSION, or a commit
trailer that names it: `Breaks: <finding> - <reason>`.

proves: nothing the base's schemas, commands and MCP tools declare is gone or narrowed in this tree
does_not_prove: that an undeclared value is unchanged, or that a program prints what its schema says
closed_by: surface_test.py plants each break; cli_test.py validates real records against the schemas
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from atlascore import ROOT, text_of
from importgraph import MODULE_MAP
from weakening import NotRun, _git

INPUTS = {"tools/agent-task.schema.json", "tools/bridge-manifest.schema.json", "tools/tools.schema.json"}
OPERATIONS, MCP_TOOLS = "tools/operations.json", "tools/mcp-tools.json"
TRAILER = re.compile(r"^Breaks:\s*(\S+)\s+(?:[—-]+\s*)?((?=.*\w)\S.*)$", re.M)


def merge_base(root: Path, ref: str) -> str:
    try:
        return _git(root, "merge-base", ref, "HEAD").strip()
    except NotRun as error:
        raise NotRun(
            f"no merge-base with {ref}; run `git fetch origin main` (add --unshallow in a shallow clone)"
        ) from error


def _resolved(schema: Any, root: dict) -> dict:
    """The schema a `$ref` points at, its siblings laid over it; `true` and `{}` both mean anything."""
    if not isinstance(schema, dict):
        return {}
    if "$ref" not in schema:
        return schema
    target: Any = root
    for part in str(schema["$ref"]).removeprefix("#/").split("/"):
        target = target.get(part, {}) if isinstance(target, dict) else {}
    return {**_resolved(target, root), **{k: v for k, v in schema.items() if k != "$ref"}}


def _values(schema: dict) -> set[str] | None:
    """The closed set of values a schema allows, or None when it is open."""
    if "const" in schema:
        return {json.dumps(schema["const"])}
    return {json.dumps(v) for v in schema["enum"]} if "enum" in schema else None


def _types(schema: dict) -> set[str]:
    declared = schema.get("type", [])
    return {declared} if isinstance(declared, str) else set(declared)


def lost(
    old: Any, new: Any, roots: tuple[dict, dict], where: str, reads: bool, seen: frozenset = frozenset()
) -> Iterator[str]:
    """Every promise `old` makes that `new` does not. `reads` is a schema this repository reads (an input): there a
    caller's old value must still be accepted; everywhere else a reader's old expectation must still hold."""
    if isinstance(old, dict) and "$ref" in old:
        if old["$ref"] in seen:
            return
        seen = seen | {old["$ref"]}
    old, new = _resolved(old, roots[0]), _resolved(new, roots[1])
    before, after = _values(old), _values(new)
    if before is not None and (not reads or after is not None):
        yield from (f"{where}={value}" for value in sorted(before - (after or set())))
    elif reads and before is None and after is not None:
        yield f"{where}:closed"
    was, now = _types(old), _types(new)
    if was and now and not (was <= now if reads else now <= was):
        yield f"{where}:type"
    must, still = set(old.get("required") or ()), set(new.get("required") or ())
    yield from (f"{where}.{name}:required" for name in sorted(still - must if reads else must - still))
    fields, kept = old.get("properties") or {}, new.get("properties") or {}
    for name in sorted(fields):
        if name not in kept:
            yield f"{where}.{name}"
        else:
            yield from lost(fields[name], kept[name], roots, f"{where}.{name}", reads, seen)
    for key in ("items", "propertyNames", "additionalProperties"):
        if isinstance(old.get(key), dict) and isinstance(new.get(key), dict):
            yield from lost(old[key], new[key], roots, f"{where}[{key}]", reads, seen)


def _schema_losses(path: str, old: dict, new: dict) -> Iterator[str]:
    name, reads = Path(path).name.removesuffix(".schema.json"), path in INPUTS
    yield from lost(old, new, (old, new), name, reads)
    ours, theirs = old.get("$defs") or {}, new.get("$defs") or {}
    for key in sorted(ours):
        if key not in theirs:
            yield f"{name}/{key}"
        else:
            yield from lost(ours[key], theirs[key], (old, new), f"{name}/{key}", reads)


def _flags(row: dict) -> dict[str, str | None]:
    """Each input a command takes, with the flag that sets it; None for a positional."""
    inputs = [item for item in (row["cli"] or {}).get("inputs", ()) if isinstance(item, dict)]
    return {item["name"]: item.get("flag") for item in inputs}


def _operation_losses(old: dict, new: dict) -> Iterator[str]:
    now = {row["id"]: row for row in new["operations"]}
    for row in old["operations"]:
        where, kept = f"command/{row['id']}", now.get(row["id"])
        if kept is None:
            yield where
            continue
        yield from lost(
            row["input_schema"], kept["input_schema"], (row["input_schema"], kept["input_schema"]), where, True
        )
        flags = _flags(kept)
        yield from (f"{where}.{name}:flag" for name, flag in _flags(row).items() if flags.get(name, flag) != flag)


def _mcp_losses(old: dict, new: dict) -> Iterator[str]:
    for name, row in sorted(old["tools"].items()):
        kept = new["tools"].get(name)
        if kept is None:
            if new.get("renamed", {}).get(name) not in new["tools"]:
                yield f"mcp/{name}"
            continue
        yield from (f"mcp/{name}.{arg}" for arg in sorted(set(row["arguments"]) - set(kept["arguments"])))
        yield from (f"mcp/{name}.{arg}:required" for arg in sorted(set(kept["required"]) - set(row["required"])))


def _risen(root: Path, base: str) -> Iterator[str]:
    """Each count the module map says only falls (importgraph.ONLY_FALLS) that this change raised."""
    if not (root / MODULE_MAP).is_file() or not _git(root, "ls-tree", "--name-only", base, MODULE_MAP).strip():
        return
    old = json.loads(_git(root, "show", f"{base}:{MODULE_MAP}")).get("only_falls") or {}
    new = json.loads(text_of(root / MODULE_MAP)).get("only_falls") or {}
    yield from (f"only_falls/{key}:{was}->{new[key]}" for key, was in old.items() if new.get(key, was) > was)


def findings(root: Path, base: str) -> list[str]:
    """Every break between the base commit and the files on disk, committed or not."""
    listed = _git(root, "ls-tree", "--name-only", base, "tools/").split()
    out: list[str] = []
    for path in listed:
        if not path.endswith(".schema.json") and path not in (OPERATIONS, MCP_TOOLS):
            continue
        if not (root / path).is_file():
            out.append(f"deleted/{path}")
            continue
        try:
            old = json.loads(_git(root, "show", f"{base}:{path}"))
            new = json.loads(text_of(root / path))
        except ValueError as error:
            raise NotRun(f"{path} is not JSON: {str(error)[:160]}") from error
        if path == OPERATIONS:
            out += _operation_losses(old, new)
        elif path == MCP_TOOLS:
            out += _mcp_losses(old, new)
        else:
            out += _schema_losses(path, old, new)
    out += _risen(root, base)
    return list(dict.fromkeys(re.sub(r"\s", "%20", item) for item in out))


def _major(text: str) -> int:
    return int(text.strip().split(".")[0])


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--base", default="origin/main", help="compare with the merge-base of this ref and HEAD")
    parser.add_argument("--root", default=str(ROOT))
    args = parser.parse_args(argv)
    root = Path(args.root)
    try:
        base = merge_base(root, args.base)
        found = findings(root, base)
        reasons = dict(TRAILER.findall(_git(root, "log", "--format=%B", f"{base}..HEAD")))
        major = _major(text_of(root / "VERSION")) > _major(_git(root, "show", f"{base}:VERSION"))
    except NotRun as error:
        print(f"surface: NOT RUN: {error}")
        return 2
    broken = [] if major else [item for item in found if item not in reasons]
    for item in found:
        print(
            f"{'BREAKS' if item in broken else 'DECLARED'}  {item}"
            + (f"  ({reasons[item]})" if item in reasons else "")
        )
    print(f"surface: {len(found)} published promise(s) changed, {len(broken)} undeclared, since {base[:12]}")
    if broken:
        print(
            "  keep the old field, value or option and add the new one beside it under its own name; a deliberate\n"
            "  break needs a higher major VERSION or a commit trailer `Breaks: <finding> - <reason>`"
        )
    return 1 if broken else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
