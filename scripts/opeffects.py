#!/usr/bin/env python3
"""What each operation does besides read: run its samples, record every write, process and connection, and hold
the result to the permissions its capability declares in tools/operations.json.

    opeffects.py            exit 1 when a sample did something its capability does not declare
    opeffects.py --table    print what each sample did, declared or not

A write is sorted by where it lands. Under Headron's own state (HEADRON_HOME, its release cache, the GitHub App's
queue, the repository's .agent/index) it is `state`. At a path the caller named in the arguments, or a temporary
file beside one, it is `output`. Anywhere else it is `write`. A started process is `spawn` and names its
executable; a git process also names its subcommand, so a capability that declares no `write` may start only
the read-only ones in READ_GIT. A connection is `net`.

Each sample runs in its own process with HEADRON_HOME and the cache and state homes moved into a scratch
directory, so no sample touches this machine's real state, and the audit hook records events on the thread that
runs the operation.

proves: on each sample, the operation did nothing its capability does not declare, and every capability that
  declares permissions has a sample for each of its operations
does_not_prove: an option or input no sample reaches, or work in a thread or process the operation starts (a
  started process is seen once, as its own start)
closed_by: opeffects_test.py, which plants an undeclared write, an output, a state write, a writing git and an
  unsampled declaration
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

import atlas
import effects
from atlascore import ROOT
from atlasgit import READ_GIT, git_reads
from capability_catalog import BINDINGS, UNDECLARED, capability_of, permissions_record
from contentcache import STORE

PROBE_TIMEOUT_S = 300
# One or more argv per operation, each run as `headron <argv>`. A sample names files under a scratch directory
# as {out}; the probe replaces it, so an output never lands in the tree.
SAMPLES: dict[str, list[list[str]]] = {
    "delegate": [["delegate", "--task", "implementation", "--json"]],
    "doctor": [["doctor", "--json"]],
    "find": [["find", "receipt", "--limit", "3", "--json"]],
    "handoff": [["handoff", "scripts/effects.py", "--task", "implementation", "--json"]],
    "index-search": [["index-search", "receipt", "--limit", "3"]],
    "intake": [["intake", "fix the failing receipt test", "--json"]],
    "learn": [["learn", "python"]],
    "links": [["links", "--json"]],
    "map": [["map", "scripts/effects.py", "--json"]],
    "mind.classify": [["mind", "--classify", "scripts/effects.py", "--json"]],
    "mind.health": [["mind", "--health", "--json"]],
    "mind.route": [["mind", "--route", "scripts/effects.py", "--json"]],
    "mind.search": [["mind", "--search", "receipt", "--json"]],
    "polyglot": [["polyglot", ".", "--json"]],
    "port": [["port", "scripts/effects.py", "--json"], ["port", "scripts/effects.py", "--sweep", "--json"]],
    "process": [["process", "investigation", "--json"]],
    "cadence": [["cadence", "--minutes", "30", "--json"]],
    "resume": [["resume", "--json"]],
    "role": [["role", "reviewer", "--json"]],
    "route": [["route", "scripts/effects.py", "--json"]],
    "slice": [["slice", "scripts/effects.py", "declared_of", "--json"]],
    "sweep": [["sweep", "scripts", "--json"]],
    "why": [["why", "write_read"]],
}


def state_roots(home: Path, cache: Path, state: Path, root: Path) -> list[Path]:
    return [home, cache / "headron", state / "headron-github-app", root / STORE]


def sort_write(path: str, roots: list[Path], named: list[Path]) -> str:
    """state, output or write, for one written path (a file opened for writing, made, moved or removed)."""
    target = Path(os.path.abspath(path))
    if any(target == r or r in target.parents for r in roots):
        return "state"
    for given in named:
        if target == given or (target.parent == given.parent and target.name.startswith(".atomic-")):
            return "output"
    return "write"


def judge(permissions: object, observed: list[dict]) -> list[str]:
    """Each observed effect its capability's permissions do not cover; empty when the sample stayed inside."""
    if not isinstance(permissions, dict):
        return [f"permissions are {permissions!r}, so nothing it does is declared"] if observed else []
    effects, executables = set(permissions["effects"]), set(permissions["executables"])
    found = []
    for event in observed:
        kind = event["effect"]
        if kind not in effects:
            found.append(f"undeclared {kind}: {event['detail']}")
        elif kind == "spawn" and event["exe"] not in executables:
            found.append(f"starts {event['exe']}, which its permissions do not name")
        elif kind == "spawn" and event["exe"] == "git" and "write" not in effects and event["git"] not in READ_GIT:
            found.append(f"runs git {event['git']}, which may write, under permissions that declare no write")
    return found


def _probe(argv: list[str], scratch: Path) -> list[dict]:
    """The effects of `headron <argv>` run in this process; argv values naming {out} land in scratch."""
    named = [Path(os.path.abspath(a)) for a in argv if a.startswith(str(scratch))]
    roots = state_roots(
        Path(os.environ["HEADRON_HOME"]), Path(os.environ["XDG_CACHE_HOME"]), Path(os.environ["XDG_STATE_HOME"]), ROOT
    )
    observed: list[dict] = []
    active = [True]

    def hook(event: str, args: tuple) -> None:
        if not active[0]:
            return
        found = effects.classify(event, args)
        if found is None:
            return
        kind, exe, detail = found
        record = {"effect": kind, "exe": exe, "detail": detail, "git": ""}
        if kind == "write":
            record["effect"] = sort_write(str(args[0]) if args else "", roots, named)
        if kind == "spawn" and exe == "git" and event == "subprocess.Popen" and not isinstance(args[1], (str, bytes)):
            record["git"] = git_reads([os.fsdecode(a) for a in args[1]])
        observed.append(record)

    sys.addaudithook(hook)
    try:
        atlas._run(argv)
    except SystemExit:
        pass
    finally:
        active[0] = False
    return observed


def measure(operation: str, argv: list[str]) -> dict:
    """One sample, in its own process with scratch state homes: {operation, argv, exit, observed}."""
    with tempfile.TemporaryDirectory(prefix="headron-opeffects-") as scratch:
        given = [a.replace("{out}", scratch) for a in argv]
        env = os.environ | {
            "HEADRON_HOME": f"{scratch}/home",
            "XDG_CACHE_HOME": f"{scratch}/cache",
            "XDG_STATE_HOME": f"{scratch}/state",
        }
        script = Path(__file__).resolve()
        done = subprocess.run(  # noqa: S603
            [sys.executable, str(script), "--probe", scratch, json.dumps(given)],
            capture_output=True,
            text=True,
            timeout=PROBE_TIMEOUT_S,
            env=env,
            cwd=ROOT,
            check=False,
        )
    lines = done.stdout.strip().splitlines()
    observed = json.loads(lines[-1]) if done.returncode == 0 and lines else None
    return {"operation": operation, "argv": argv, "observed": observed, "stderr": done.stderr[-400:]}


def errors(rows: list[dict] | None = None) -> list[str]:
    """Each sample that did more than its capability declares, and each declaration with no sample behind it."""
    found = []
    sampled = set(SAMPLES)
    for cid, bound in sorted(BINDINGS.items()):
        if bound.permissions != UNDECLARED:
            found += [
                f"capability {cid}: {op} declares permissions with no sample"
                for op in bound.operations
                if op not in sampled
            ]
    for row in rows if rows is not None else [measure(op, a) for op, many in SAMPLES.items() for a in many]:
        cid = capability_of(row["operation"])
        if row["observed"] is None:
            found.append(f"{' '.join(row['argv'])}: the probe did not answer ({row['stderr'].strip()[-160:]})")
            continue
        perms = permissions_record(BINDINGS[cid]) if cid is not None else UNDECLARED
        if perms == UNDECLARED:
            continue  # sampled ahead of its declaration: measured, judged once declared
        found += [f"{' '.join(row['argv'])}: {why}" for why in judge(perms, row["observed"])]
    return found


def main(argv: list[str]) -> int:
    if argv[:1] == ["--probe"]:
        print(json.dumps(_probe(json.loads(argv[2]), Path(argv[1]))))
        return 0
    if argv == ["--table"]:
        for op, many in SAMPLES.items():
            for a in many:
                row = measure(op, a)
                seen = sorted({(e["effect"], e["exe"] or e["detail"][:60], e["git"]) for e in row["observed"] or []})
                print(
                    f"{' '.join(a)}\n    {seen if row['observed'] is not None else 'NO ANSWER: ' + row['stderr'][-200:]}"
                )
        return 0
    if argv:
        raise SystemExit("usage: python scripts/opeffects.py [--table]")
    found = errors()
    print("\n".join(found) or "every sampled operation stayed inside its declared permissions")
    return 1 if found else 0


if __name__ == "__main__":
    if {"-h", "--help"} & set(sys.argv[1:]):
        print((__doc__ or "").strip())
        sys.exit(0)
    sys.exit(main(sys.argv[1:]))
