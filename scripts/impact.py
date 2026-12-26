#!/usr/bin/env python3
"""The runtime test-impact map: which repository files each planted group ACTUALLY loads, keyed on content hashes.

WHY. `verify --changed` ran no test at all, and the static import graph cannot scope one: MEASURED, a
median change reaches 32 of 37 test modules through lazy imports. So the map is RECORDED, not derived:
while a group runs, every repository file whose code executes (sys.monitoring), every file it opens
(the `open` audit event) and every repository script it spawns (plus that script's local imports) is a
dependency. A group that passed is stored with the sha256 of each dependency's bytes.

SELECTION. A group runs when any dependency's bytes differ from the passing record, or when it has no
record. Keyed on bytes, never on a diff, so a record from any worktree of this clone is valid for the
same bytes: the map lives in the COMMON git dir, and a fresh branch inherits it. No map is NOT RUN.

LIMIT. A value read through a cache filled before the group began, or a child process's dynamic import,
is not seen. The fast loop is the quick answer; the full planted suite in the done set stays the verdict.

    python scripts/impact.py run <group>...   # run named planted groups under the suite locks, refresh their record
    python scripts/impact.py select           # print the groups the current bytes select, and why
"""

from __future__ import annotations

import base64
import binascii
import json
import math
import os
import subprocess
import sys
import zlib
from collections.abc import Callable
from pathlib import Path, PurePosixPath
from types import CodeType, ModuleType
from typing import Any

import atomicfile
from contentcache import Snapshot

ROOT = Path(__file__).resolve().parent.parent
STORE = "headron-impact.json"
SCHEMA = 1
COMPRESSED_SCHEMA = 3  # 2 repeated every group's digests: a map is a cache, the next recorded run rewrites it
# Bounded storage: keep only groups that still exist in PLANTED_GROUPS; drop stale entries on save.
# The store is small (one hash per dependency per group), but stale groups accumulate over time.
MAX_STORE_BYTES = 256 * 1024  # holds the 474 KB map of 40 groups as 41 KB; with no table, zlib took 254 KB
_PREFIX = str(ROOT) + os.sep
_STACK: list[set[str]] = []  # one dependency set per open group; a nested group's set merges into its parent
_RECORDS: dict[str, dict | None] = {}  # top-level group -> {"deps": [...], "secs": n}, or None when it failed
_ON: list[bool] = []
# sys.monitoring arrived in 3.12; on 3.11 this is None and start() records nothing. Typed Any so the
# floor's checker reads the guarded uses below without a version branch at each one.
_MON: Any = getattr(sys, "monitoring", None)


def store_path() -> Path:
    """The map, in the clone's COMMON git dir: hash-keyed, so every worktree may read and refresh it."""
    return common_path(STORE)


def common_path(name: str, cwd: Path = ROOT) -> Path:
    """`name` in the clone's COMMON git dir, which every worktree of it shares (verify's shard trees too)."""
    where = subprocess.run(
        ["git", "rev-parse", "--path-format=absolute", "--git-common-dir"],
        cwd=cwd,
        capture_output=True,
        text=True,
        check=False,
        timeout=600,
    ).stdout.strip()
    return Path(where) / name


def _note(path: str) -> None:
    if _STACK and path.startswith(_PREFIX):
        _STACK[-1].add(path[len(_PREFIX) :])


def _on_start(code: CodeType, _offset: int):
    _note(code.co_filename)
    return _MON.DISABLE  # one event per code object per group: restart_events re-arms it


def _audit(event: str, args: tuple) -> None:
    if not _STACK:
        return
    if event == "open" and isinstance(args[0], (str, bytes, os.PathLike)):
        _note(os.path.abspath(os.fsdecode(args[0])))
    elif event == "subprocess.Popen" and len(args) > 1 and isinstance(args[1], (list, tuple)):
        cwd = os.fsdecode(args[2]) if len(args) > 2 and args[2] else os.getcwd()
        for arg in args[1]:
            arg = os.fsdecode(arg) if isinstance(arg, (str, bytes)) else ""
            if arg.endswith(".py"):
                for dep in closure(Path(os.path.join(cwd, arg)).resolve()):
                    _note(str(dep))


def closure(script: Path) -> set[Path]:
    """A spawned script and the sibling modules it imports, transitively: the child is not traced, so its
    static reach stands in for it. Over-inclusion only selects more; it never hides a dependency."""
    seen: set[Path] = set()
    todo = [script]
    while todo:
        path = todo.pop()
        if path in seen or not path.is_file() or not str(path).startswith(_PREFIX):
            continue
        seen.add(path)
        from atlascore import parsed_python, text_of  # noqa: PLC0415 — the shared, content-keyed trees
        from importgraph import imported_names  # noqa: PLC0415 — loads after the recorder starts

        try:
            tree = parsed_python(text_of(path), str(path))
        except UnicodeDecodeError:
            continue
        names = imported_names(tree) if tree else ()
        todo += [path.parent / f"{n.split('.')[0]}.py" for n in names]
    return seen


def start() -> bool:
    """Arm the recorder once per process. False (records nothing) before Python 3.12, which has no
    sys.monitoring: the map is then not refreshed, and selection reads whatever record exists."""
    if _ON:
        return _ON[0]
    mon = _MON
    tool = next((t for t in (5, 4, 3, 2) if mon and mon.get_tool(t) is None), None)
    _ON.append(tool is not None)
    if mon and tool is not None:
        mon.use_tool_id(tool, "headron-impact")
        mon.register_callback(tool, mon.events.PY_START, _on_start)
        mon.set_events(tool, mon.events.PY_START)
        sys.addaudithook(_audit)
    return _ON[0]


def _clear_caches() -> None:
    """A value cached before the group began is read without an `open`: clear this repository's lru caches
    at each top-level group, so the group re-reads what it uses and the read is recorded."""
    import functools  # noqa: PLC0415
    import gc  # noqa: PLC0415

    for obj in gc.get_objects():
        if isinstance(obj, functools._lru_cache_wrapper):  # noqa: SLF001 — the one type every lru_cache is
            home = getattr(sys.modules.get(getattr(obj, "__module__", "")), "__file__", None) or ""
            if home.startswith(_PREFIX):
                obj.cache_clear()


def enter() -> None:
    if _ON and _ON[0]:
        if not _STACK:
            _clear_caches()
        _STACK.append(set())
        _MON.restart_events()


def leave(name: str, ok: bool, secs: float) -> None:
    if not (_ON and _ON[0] and _STACK):
        return
    deps = _STACK.pop()
    if _STACK:
        _STACK[-1] |= deps  # a nested group's reach is its parent's too; only the top level is selectable
        return
    _RECORDS[name] = {"deps": sorted(deps), "secs": round(secs, 2)} if ok else None


def digest(rel: str) -> str | None:
    """One file's bytes as they are now. A caller asking about many files takes one Snapshot and asks that."""
    return Snapshot(ROOT).content(rel)


def load(store: Path | None = None) -> dict | None:
    path = store or store_path()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, dict) and data.get("schema") == COMPRESSED_SCHEMA:
            compressed = base64.b64decode(data["payload"], validate=True)
            decoder = zlib.decompressobj()
            raw = decoder.decompress(compressed, MAX_STORE_BYTES * 32)
            if not decoder.eof or decoder.unused_data:
                return None
            data = _expand(json.loads(raw))
    except (OSError, ValueError, KeyError, TypeError, IndexError, AttributeError, binascii.Error, zlib.error):
        return None
    return (
        data
        if isinstance(data, dict) and data.get("schema") == SCHEMA and isinstance(data.get("groups"), dict)
        else None
    )


def _intern(data: dict) -> dict:
    """One table of (path, digest), since groups repeat them farther apart than zlib's 32 KB window reaches.
    Not lzma, which reaches them too: a Python built without liblzma cannot import it, and every importer of this died."""
    named = sorted(data["groups"].items())
    table = list(dict.fromkeys(pair for _, rec in named for pair in rec["deps"].items()))
    index = {pair: at for at, pair in enumerate(table)}
    groups = {name: {**rec, "deps": sorted(index[pair] for pair in rec["deps"].items())} for name, rec in named}
    return {**data, "table": table, "groups": groups}


def _expand(packed: dict) -> dict:
    table = packed.pop("table")
    if not isinstance(table, list) or any(
        not isinstance(at, int) or isinstance(at, bool) or not 0 <= at < len(table)
        for rec in packed["groups"].values()
        for at in rec["deps"]
    ):
        raise ValueError("invalid dependency table index")
    groups = {name: {**rec, "deps": dict(table[at] for at in rec["deps"])} for name, rec in packed["groups"].items()}
    return {**packed, "groups": groups}


def _payload(data: dict) -> bytes:
    """Keep the on-disk cap: one table for repeated paths and hashes, then compression."""
    raw = json.dumps(_intern(data), sort_keys=True, separators=(",", ":")).encode("utf-8")
    packed = base64.b64encode(zlib.compress(raw)).decode("ascii")
    return json.dumps({"schema": COMPRESSED_SCHEMA, "payload": packed}, separators=(",", ":")).encode("utf-8")


def save(store: Path | None = None) -> int:
    """Merge this process's records into the map: a passing group's bytes recorded, a failed group's dropped.
    Hashed at save, after every plant is restored. Written whole and renamed, so a reader never sees half.
    Bounded: drop stale groups (no longer in PLANTED_GROUPS) and prune if the store exceeds its byte cap."""
    if not _RECORDS:
        return 0
    path = store or store_path()
    # LOCKED: the map is in the COMMON git dir, and verify runs a gate's shards at once, each worktree saving.
    with atomicfile.locked(path.with_name(path.name + ".lock"), timeout=120):
        data = load(path) or {"schema": SCHEMA, "groups": {}}
        from atlascore import ls_files  # noqa: PLC0415

        known = set(ls_files(ROOT, flags=("-co", "--exclude-standard")))  # tracked or addable: never .git or bytecode
        live = set(groups())  # only keep groups that still exist in PLANTED_GROUPS
        now = Snapshot(ROOT)  # the groups share most of their files, so each is hashed once, not once per group
        for name, rec in _RECORDS.items():
            if rec is None:
                data["groups"].pop(name, None)
            else:
                deps = {p: now.content(p) for p in rec["deps"] if p in known}
                data["groups"][name] = {"deps": deps, "secs": rec["secs"]}
        # A damaged record cannot be packed or justify skipping a future run.
        for name, rec in list(data["groups"].items()):
            if name not in live or not valid_record(rec):
                data["groups"].pop(name, None)
        # Bounded storage: if over cap, drop the cheapest groups to re-run (by secs, ascending) until under
        payload = _payload(data)
        if len(payload) > MAX_STORE_BYTES:
            ordered = sorted(data["groups"].items(), key=lambda item: item[1].get("secs", 0))
            while len(payload) > MAX_STORE_BYTES and ordered:
                cheapest, _ = ordered.pop(0)
                data["groups"].pop(cheapest, None)
                payload = _payload(data)
        atomicfile.write_bytes(path, payload)
    count = len(_RECORDS)
    _RECORDS.clear()
    return count


def _suite() -> ModuleType:
    import testgroups  # noqa: PLC0415 — it imports this module

    return testgroups


def groups() -> tuple[str, ...]:
    """The one planted-group list the full suite runs."""
    return _suite().PLANTED_GROUPS


def select(names: tuple[str, ...], data: dict) -> dict[str, list[str]]:
    """Each selected group -> why: the dependencies whose bytes moved, or ["no passing record"]."""
    chosen: dict[str, list[str]] = {}
    now = Snapshot(ROOT)
    for name in names:
        rec = (data.get("groups") or {}).get(name)
        if rec is None:
            chosen[name] = ["no passing record"]
            continue
        if not valid_record(rec):
            chosen[name] = ["invalid passing record"]
            continue
        moved = [p for p, h in rec["deps"].items() if now.content(p) != h]
        if moved:
            chosen[name] = moved
    return chosen


def valid_record(rec: object) -> bool:
    """A skip needs a nonempty set of well-formed, repository-relative content identities."""
    if not isinstance(rec, dict) or not isinstance(rec.get("deps"), dict) or not rec["deps"]:
        return False
    if "secs" in rec:
        secs = rec["secs"]
        if (
            isinstance(secs, bool)
            or not isinstance(secs, (float, int))
            or (isinstance(secs, float) and not math.isfinite(secs))
            or secs < 0
        ):
            return False
    for path, value in rec["deps"].items():
        if not isinstance(path, str) or not path or "\\" in path:
            return False
        parts = PurePosixPath(path)
        if parts.is_absolute() or ".." in parts.parts or str(parts) != path:
            return False
        if not isinstance(value, str) or not value:
            return False
    return True


def changed_row(run_gate: Callable[[dict], dict], store: Path | None = None) -> dict:
    """`verify --changed`: run only the planted groups whose recorded dependencies changed. No map is NOT RUN.

    verify passes its own run_gate in, so this module never imports verify.
    """
    row = {"id": "impact:groups", "argv": ["python", "scripts/impact.py", "run"], "mutates": True}
    data = load(store)
    if data is None:
        return row | {"verdict": "NOT RUN", "why": "no test-impact map: run the planted suite once in this clone"}
    names = groups()
    chosen = select(names, data)
    spared = sum((data["groups"].get(n) or {}).get("secs", 0) for n in names if n not in chosen)
    if not chosen:
        return row | {"verdict": "PASS", "calls": 0, "why": f"0 of {len(names)} planted groups load a changed file"}
    done = run_gate(row | {"argv": [*row["argv"], *chosen]})
    lead = f"{len(chosen)} of {len(names)} groups ran ({', '.join(list(chosen)[:4])}); {round(spared)}s spared"
    return done | {"why": f"{lead}; {done['why']}" if done.get("why") else lead}


def run(names: list[str]) -> int:
    """The selected groups, under the planted suite's own locks and restore discipline; refresh their record."""
    if os.environ.get("HEADRON_READ_ONLY"):
        raise SystemExit("HEADRON_READ_ONLY is set: planted groups PLANT defects in tracked files — refused")
    unknown = sorted(set(names) - set(groups()))
    if unknown:
        raise SystemExit(f"impact: not a planted group: {unknown}; the groups are testgroups.PLANTED_GROUPS")
    import signal  # noqa: PLC0415
    import time  # noqa: PLC0415

    import atlas_test  # noqa: PLC0415
    import safeedit  # noqa: PLC0415

    _locks = (atlas_test.host_lock(), atlas_test.suite_lock())  # noqa: F841 — held to exit, as the suite holds them
    os.environ["HEADRON_SUITE_PID"] = str(os.getpid())
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))
    for line in safeedit.restore_leftovers(ROOT):
        print(f"  restored a plant a killed run left behind: {line}")
    start()
    began = time.perf_counter()
    for name in names:
        _suite().run_group(atlas_test, name, __import__(name).run)
    save()
    failures = getattr(atlas_test, "SUITE_ERRORS", [])
    print("\n".join(f"FAIL {f}" for f in failures))
    print(f"impact: {len(names) - len(failures)}/{len(names)} groups pass in {time.perf_counter() - began:.1f}s")
    return 1 if failures else 0


def main(argv: list[str]) -> int:
    if argv[:1] == ["run"] and argv[1:]:
        return run(argv[1:])
    if argv == ["select"]:
        data = load()
        if data is None:
            print("no test-impact map: run the planted suite once in this clone")
            return 2
        for name, why in select(groups(), data).items():
            print(f"{name:<22}{', '.join(why[:4])}")
        return 0
    print("usage: impact.py run <group>... | impact.py select")
    return 2


if __name__ == "__main__":
    if {"-h", "--help"} & set(sys.argv[1:]):  # a script with no parser would RUN on --help
        print((__doc__ or sys.argv[0]).strip())
        sys.exit(0)
    sys.path.insert(0, str(ROOT / "scripts"))
    sys.exit(main(sys.argv[1:]))
