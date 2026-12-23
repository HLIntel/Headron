"""Content identities for verification evidence."""

from __future__ import annotations

import functools
import hashlib
import json
import os
import stat
import subprocess
from pathlib import Path

import atomicfile
from atlascore import ROOT, atlas, ls_files, resolved_once

CHUNK_BYTES = 65536


@functools.cache
def verifier_identity() -> str:
    """The release and code that grade a gate. Another repository's tree holds neither, so an upgrade re-measures it."""
    here = Path(__file__).resolve().parent
    graders = (here.parent / "VERSION", here / "verify.py", here / "verifyinputs.py")
    return hashlib.sha256(b"\0".join(path.read_bytes() for path in graders)).hexdigest()


def _input_names(root: Path) -> list[bytes]:
    names = ls_files(root, flags=("--cached", "--others", "--exclude-standard"))
    return sorted(name.encode("utf-8", "surrogateescape") for name in names)


def _update_field(digest: hashlib._Hash, field: bytes) -> None:
    digest.update(len(field).to_bytes(8, "big"))
    digest.update(field)


def _update_streamed_content(digest: hashlib._Hash, prefix: bytes, path: Path, expected_size: int) -> None:
    digest.update((len(prefix) + expected_size).to_bytes(8, "big"))
    if prefix:
        digest.update(prefix)
    read_bytes = 0
    with path.open("rb") as handle:
        while chunk := handle.read(CHUNK_BYTES):
            read_bytes += len(chunk)
            if read_bytes > expected_size:
                raise OSError(f"verification input grew while reading: {path}")
            digest.update(chunk)
    if read_bytes != expected_size:
        raise OSError(f"verification input shrank while reading: {path}")


def _digest(root: Path, names: list[bytes]) -> str:
    digest = hashlib.sha256(b"headron-verification-inputs-v2\0")
    for raw in names:
        path = root / os.fsdecode(raw)
        streamed: tuple[bytes, int] | None = None
        try:
            info = path.lstat()
        except FileNotFoundError:
            kind, mode, content = b"missing", 0, b""
        else:
            mode = stat.S_IMODE(info.st_mode)
            if stat.S_ISLNK(info.st_mode):
                kind = b"symlink"
                target = os.fsencode(os.readlink(path))
                if path.is_file():
                    target_stat = path.stat()
                    mode = stat.S_IMODE(target_stat.st_mode)
                    streamed = (len(target).to_bytes(8, "big") + target, target_stat.st_size)
                    content = b""
                elif not path.exists():
                    content = len(target).to_bytes(8, "big") + target
                else:
                    raise ValueError(f"unsupported verification symlink target: {path}")
            elif stat.S_ISREG(info.st_mode):
                kind, streamed, content = b"file", (b"", info.st_size), b""
            else:
                raise ValueError(f"unsupported verification input: {path}")
        for field in (raw, kind, str(mode).encode()):
            _update_field(digest, field)
        if streamed is not None:
            _update_streamed_content(digest, streamed[0], path, streamed[1])
        else:
            _update_field(digest, content)
    return digest.hexdigest()


def input_digest(root: Path = ROOT) -> str:
    """Bind each path, file kind, mode and bytes with unambiguous lengths."""
    return _digest(root, _input_names(root))


def undecided_exit(tool: str, code: int) -> str:
    """The declared reason this exit code means the tool DECIDED NOTHING, or "" when it decided."""
    spec = (atlas().get("enforcement") or {}).get("undecided_exits") or {}
    codes = spec.get(tool.rsplit("/", 1)[-1]) or []
    reason = " ".join(str(spec.get("reason") or "could not decide").split()).split(". ")[0]  # the rule, not its history
    return reason if code in [int(c) for c in codes] else ""


def target_tree() -> Path:
    """The repository `verify` proves: the caller's, found from the working directory; ROOT outside any repository.

    SIGHTED (3.51.0): `headron verify` in a consumer ran THIS atlas's done set over ROOT and wrote its marker
    into the atlas's git dir, so the consumer's dashboard never got a verdict. An atlas checkout (a lane of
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
