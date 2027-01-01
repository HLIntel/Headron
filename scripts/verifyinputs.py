"""Content identities for verification evidence."""

from __future__ import annotations

import functools
import hashlib
import json
import os
import re
import subprocess
from pathlib import Path
from typing import IO

import atomicfile
from atlascore import ROOT, atlas, ls_files, resolved_once
from contentcache import FileState, Snapshot


@functools.cache
def verifier_identity() -> str:
    """The release and code that grade a gate. Another repository's tree holds neither, so an upgrade re-measures it."""
    here = Path(__file__).resolve().parent
    code = ("verify.py", "verifyinputs.py", "gaterunner.py", "contentcache.py")
    graders = (here.parent / "VERSION", *(here / name for name in code))
    return hashlib.sha256(b"\0".join(path.read_bytes() for path in graders)).hexdigest()


def _input_names(root: Path) -> list[bytes]:
    names = ls_files(root, flags=("--cached", "--others", "--exclude-standard"))
    return sorted(name.encode("utf-8", "surrogateescape") for name in names)


def _digest(root: Path, names: list[bytes], seen: Snapshot | None = None) -> str:
    """`seen` shares one read between several questions about the SAME moment; one of another tree is not asked."""
    now = seen if seen is not None and seen.root == root else Snapshot(root)
    return now.digest(map(os.fsdecode, names))


_LOOKS: dict[str, dict[str, FileState]] = {}  # what each digest this process took was made of


def input_digest(root: Path = ROOT) -> str:
    """Bind each path, file kind, mode and bytes with unambiguous lengths."""
    names, seen = _input_names(root), Snapshot(root)
    digest = _digest(root, names, seen)
    _LOOKS[digest] = {name: seen.state(name) for name in map(os.fsdecode, names)}
    return digest


def unstable_row(before: str, after: str) -> dict | None:
    """The FAIL for inputs that changed while the gates ran, naming them; None when they held still.

    A build tool writes a lock it did not find (`cargo test` and Cargo.lock), and a refusal that named no file left
    the reader to look for it. The new file is still a refusal: no gate that ran before it was measured with it."""
    if before == after:
        return None
    then, now = _LOOKS.get(before, {}), _LOOKS.get(after, {})
    moved = sorted(name for name in then.keys() | now.keys() if then.get(name) != now.get(name))
    why = "repository inputs changed during verification"
    if moved:
        why += f": {', '.join(moved[:3])}{f' +{len(moved) - 3} more' if len(moved) > 3 else ''}"
    if moved and not then.keys() & set(moved):
        why += "; created during the run, so commit or ignore it and verify again"
    return {"id": "input_stability", "verdict": "FAIL", "why": why}


def undecided_exit(tool: str, code: int) -> str:
    """The declared reason this exit code means the tool DECIDED NOTHING, or "" when it decided."""
    spec = (atlas().get("enforcement") or {}).get("undecided_exits") or {}
    codes = spec.get(tool.rsplit("/", 1)[-1]) or []
    reason = " ".join(str(spec.get("reason") or "could not decide").split()).split(". ")[0]  # the rule, not its history
    return reason if code in [int(c) for c in codes] else ""


class SummaryScan:
    """Reads a gate's output as it is written and says whether any test ran, however long the output is.

    A summary is judged in whole lines with the lines before it, since one runner's verdict spans three. A runner that
    names each program it starts is also counted: one that printed no summary has its own harness, and its exit decides.
    unittest counts each skipped subtest, so its skips can pass its tests: only fewer skips than tests shows one ran."""

    LINE = 65536  # of one unfinished line: no runner's summary is longer

    def __init__(self) -> None:
        spec = (atlas().get("enforcement") or {}).get("skipped_only") or {}
        rules = (spec.get("runners") or {}).values()
        self._reason = str(spec.get("reason") or "")
        self._patterns = {
            kind: [re.compile(rule[kind], re.MULTILINE) for rule in rules if kind in rule]
            for kind in ("ran", "ran_quiet", "verbose", "skipped")
        }
        self._counted = [
            (re.compile(r["started"], re.M), re.compile(r["ended"], re.M)) for r in rules if "started" in r
        ]
        self._fewer = [re.compile(rule["fewer"], re.MULTILINE) for rule in rules if "fewer" in rule]
        self._open = [0] * len(self._counted)
        self._seen: set[str] = set()
        self._before, self._line = "", b""

    def feed(self, chunk: bytes) -> None:
        if "ran" in self._seen:
            return
        whole, newline, rest = chunk.rpartition(b"\n")
        if newline:
            self._judge(self._line + whole)
            self._line = b""
        self._line += rest[: max(0, self.LINE - len(self._line))]

    def read(self, *streams: IO[bytes]) -> None:
        """Feed each finished stream from its start; a line never runs on from one into the next."""
        for stream in streams:
            stream.seek(0)
            while chunk := stream.read(65536):
                self.feed(chunk)
            self.feed(b"\n")

    def _judge(self, lines: bytes) -> None:
        new = re.sub(r"\x1b\[[0-9;]*m", "", lines.decode(errors="replace")) + "\n"
        for at, (started, ended) in enumerate(self._counted):  # only the new lines: `_before` was counted already
            self._open[at] += len(started.findall(new)) - len(ended.findall(new))
        text = self._before + new
        for kind, patterns in self._patterns.items():
            if kind not in self._seen and any(pattern.search(text) for pattern in patterns):
                self._seen.add(kind)
        if any(int(skips) < int(tests) for pattern in self._fewer for tests, skips in pattern.findall(text)):
            self._seen.add("ran")
        self._before = "\n".join(text.rsplit("\n", 4)[-4:])

    def untested(self) -> str:
        """The declared reason this output proves nothing, or "" when a test ran or no runner's summary is there."""
        if self._line:
            self.feed(b"\n")
        ran = "ran" in self._seen or ("ran_quiet" in self._seen and "verbose" not in self._seen)
        ran = ran or any(count > 0 for count in self._open)
        return self._reason if "skipped" in self._seen and not ran else ""


def skipped_only(output: str) -> str:
    """The declared reason a passing run tested nothing, or "" when a test ran or no runner's summary is there.

    A runner that skips every test exits 0. One test that ran, under any runner, is evidence, and its exit decides."""
    scan = SummaryScan()
    scan.feed(output.encode(errors="replace"))
    return scan.untested()


def target_tree() -> Path:
    """The repository `verify` proves: the caller's, found from the working directory; ROOT outside any repository.

    SIGHTED (3.51.0): `headron verify` in a consumer ran THIS atlas's done set over ROOT and wrote its marker
    into the atlas's git dir, so the consumer's dashboard never got a verdict. An atlas checkout (a branch of
    this repository included) keeps the done set; any other repository gets the gates routed for its change.
    """
    done = subprocess.run(
        ["git", "rev-parse", "--show-toplevel"],
        cwd=Path.cwd(),
        capture_output=True,
        text=True,
        check=False,
        timeout=600,
    )
    return Path(done.stdout.strip()).resolve() if done.returncode == 0 else resolved_once(ROOT)


def caller_tree() -> Path:
    """`target_tree` for a person's command: outside any repository it refuses, unless the caller stands in ROOT.

    SIGHTED: run from a plain directory, `headron verify` proved the installed policy tree without saying so, and
    `headron resume` reported that tree's branch as the caller's own."""
    tree, here = target_tree(), Path.cwd().resolve()
    if tree == resolved_once(ROOT) and not here.is_relative_to(tree):
        # git's own reason: a mount can hold a repository git refuses, or a worktree whose main repository is absent
        asked = subprocess.run(["git", "rev-parse"], cwd=here, capture_output=True, text=True, timeout=30, check=False)
        why = next(iter(asked.stderr.strip().splitlines()), "git names no working tree")
        raise ValueError(
            f"REFUSED: {here} is not inside a git repository this process can read, so there is no work here to "
            f"report on or verify ({why})"
        )
    return tree


def is_atlas_checkout(tree: Path) -> bool:
    return (tree / "atlas.yaml").is_file() and (tree / "scripts" / "verify.py").is_file()


def gate_dependencies(gates: list[dict]) -> dict[str, tuple[str, ...]]:
    """Validate the declared gate DAG and return each gate's prerequisite IDs."""
    ids = [str(gate.get("id") or "") for gate in gates]
    if not all(ids) or len(ids) != len(set(ids)):
        raise ValueError("done_set gate ids must be non-empty and unique")
    known = set(ids)
    dependencies: dict[str, tuple[str, ...]] = {}
    for gate in gates:
        gate_id = str(gate["id"])
        raw = gate.get("depends_on") or []
        if not isinstance(raw, list) or not all(isinstance(dep, str) and dep for dep in raw):
            raise ValueError(f"gate {gate_id!r} depends_on must be a list of non-empty gate ids")
        if len(raw) != len(set(raw)):
            raise ValueError(f"gate {gate_id!r} names a prerequisite more than once")
        absent = set(raw) - known
        if absent:
            raise ValueError(f"gate {gate_id!r} depends on undeclared gate {sorted(absent)[0]!r}")
        if gate_id in raw:
            raise ValueError(f"gate {gate_id!r} depends on itself")
        dependencies[gate_id] = tuple(raw)
    pending = {gate_id: set(deps) for gate_id, deps in dependencies.items()}
    while pending:
        ready = {gate_id for gate_id, deps in pending.items() if not deps}
        if not ready:
            raise ValueError(f"done_set gate dependency cycle: {', '.join(sorted(pending))}")
        for gate_id in ready:
            pending.pop(gate_id)
        for deps in pending.values():
            deps.difference_update(ready)
    return dependencies


def merge_evidence(target: Path, rows: dict, attempted: set[str] | None, schema: object) -> None:
    """Replace a full snapshot or update only attempted gates, invalidating missing passes."""
    with atomicfile.optional(target), atomicfile.locked(target.with_suffix(".lock")):
        try:
            old = json.loads(target.read_bytes())
        except (OSError, ValueError):
            old = {}
        if (
            attempted is not None
            and isinstance(old, dict)
            and old.get("schema") == schema
            and isinstance(old.get("rows"), dict)
        ):
            updated = attempted | {r.get("id") for r in rows.values()}
            rows = {k: r for k, r in old["rows"].items() if isinstance(r, dict) and r.get("id") not in updated} | rows
        atomicfile.write_text(target, json.dumps({"schema": schema, "rows": rows}, indent=1) + "\n")
