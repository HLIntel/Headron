"""Cross-session execution cache and task DAG incremental recomputation.

proves: a gate whose contract, inputs, code, command binary and interpreter are unchanged between sessions
  or task checkpoints reuses validated results without re-executing; an invalidated input, a modified
  contract, a moved, swapped or rebuilt command binary (argv[0]) or its shebang interpreter, a changed lockfile,
  another interpreter or platform, or a changed environment variable re-runs; a version-manager shim caches nothing; the cross-session cache lives in
  the target repository's untracked git metadata — linked worktree and bare clone included — and never
  enters the repository tree; concurrent writers serialize on a sidecar lock rather than lose entries
does_not_prove: that an external network resource has not changed when a gate does not declare it;
  that the tool behind a wrapper (`uv run`, `npx`, `python -m`) is unchanged — argv[0] and one shebang level
  are identified, not what they load; that a gate ignores the few shell variables VOLATILE names;
  that writers on separate machines coordinate — the lock is per host
closed_by: crosscache_test.py
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import os
import platform
import shlex
import shutil
import sys
from collections.abc import Iterator, Sequence
from pathlib import Path
from typing import Any

import atomicfile
from atlascore import ROOT, resolved_once, text_of
from localtools import dependency_digest, program_identity
from safeedit import _git_path

SCHEMA = 2
LOCK_WAIT_SECONDS = 10.0
# Set by the shell or terminal for each command or window, so a key holding them would never repeat.
VOLATILE = frozenset({"_", "SHLVL", "PWD", "OLDPWD", "TERM_SESSION_ID", "ITERM_SESSION_ID", "COLUMNS", "LINES"})


def _git_dir_for(repo: Path) -> Path:
    """The git metadata directory of a repository: a `.git` directory, a worktree pointer, or a bare clone.

    A linked worktree's `.git` is a FILE naming its gitdir, so a literal `.git` join lands beside a
    pointer instead of inside any metadata directory. A path without git metadata is refused here
    rather than handed an invented location.
    """
    dotgit = repo / ".git"
    if dotgit.is_dir():
        return dotgit
    if dotgit.is_file():
        for line in text_of(dotgit).splitlines():
            if line.startswith("gitdir:"):
                target = Path(line.removeprefix("gitdir:").strip())
                return target if target.is_absolute() else (repo / target).resolve()
    if (repo / "HEAD").is_file() and (repo / "objects").is_dir():
        return repo
    raise FileNotFoundError(f"no git metadata under {repo}")


def cache_path(repo: Path = ROOT) -> Path:
    """The cache lives inside the repository's git metadata, so it survives sessions and is never tracked."""
    target_repo = Path(repo).resolve()
    if target_repo == resolved_once(ROOT):
        return _git_path("headron-execution-cache.json")
    return _git_dir_for(target_repo) / "headron-execution-cache.json"


def environment_digest() -> str:
    """Digest of the interpreter and platform this process runs on: a receipt names where it was minted."""
    raw = "|".join([sys.platform, platform.system(), platform.machine(), platform.python_version(), sys.executable])
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def variables_digest() -> str:
    """Digest of the variables a gate inherits. Only the digest is kept: a value may be a secret."""
    held = sorted((name, value) for name, value in os.environ.items() if name not in VOLATILE)
    return hashlib.sha256(json.dumps(held).encode("utf-8")).hexdigest()


def toolchain_identity(command: Sequence[str] | None) -> str | None:
    """Digest of the toolchain a gate would run: the resolved program's identity, then the exact argv.

    An unresolved command is hashed as itself rather than folded into one literal: two different
    missing tools are two different facts, and installing either must invalidate what its absence minted.
    None for a shim (localtools.program_identity): what it runs is chosen at run time, so nothing is cached.
    """
    if not command:
        return "undeclared"
    exe = shutil.which(str(command[0]))
    probe = program_identity(exe) if exe is not None else "unresolved"
    if probe is None:
        return None
    return hashlib.sha256(f"{probe}:{shlex.join(command)}".encode("utf-8")).hexdigest()


def compute_node_key(
    contract_hash: str,
    gate: str,
    tree: str,
    inputs_digest: str | None = None,
    command: Sequence[str] | None = None,
    repo: Path = ROOT,
) -> str | None:
    """A deterministic key for a task node: contract, gate, tree or inputs scope, toolchain, lockfiles, environment.

    The toolchain and environment are PART OF THE IDENTITY, not a post-hoc check: a result minted
    under another binary or interpreter is not the same fact, and a key that ignores them reuses it anyway.
    None when the toolchain has no identity: such a node is never read from or written to the cache.
    """
    toolchain = toolchain_identity(command)
    if toolchain is None:
        return None
    scope = inputs_digest or tree
    host = f"{environment_digest()}:{variables_digest()}"
    raw = f"{contract_hash}:{gate}:{scope}:{toolchain}:{dependency_digest(repo)}:{host}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _read_cache(repo: Path = ROOT) -> dict[str, Any]:
    path = cache_path(repo)
    if not path.is_file():
        return {"schema": SCHEMA, "entries": {}}
    try:
        data = json.loads(text_of(path))
        if not isinstance(data, dict) or data.get("schema") != SCHEMA or not isinstance(data.get("entries"), dict):
            return {"schema": SCHEMA, "entries": {}}
        return data
    except (OSError, ValueError):
        # ValueError covers a malformed document and bytes that are not UTF-8: neither is a cache.
        return {"schema": SCHEMA, "entries": {}}


def _write_cache(data: dict[str, Any], repo: Path = ROOT) -> None:
    path = cache_path(repo)
    path.parent.mkdir(parents=True, exist_ok=True)
    atomicfile.write_text(path, json.dumps(data, indent=2, sort_keys=True) + "\n")


@contextlib.contextmanager
def _locked(repo: Path = ROOT) -> Iterator[None]:
    """Hold the cache's sidecar lock across one read-modify-write.

    `atomicfile` makes each write atomic, but two writers can still lose each other's entries between
    read and write. The lock serializes the whole sequence on one host and gives up loudly rather
    than hang a run some other writer is holding.
    """
    lock = cache_path(repo).with_name("headron-execution-cache.lock")
    try:
        with atomicfile.locked(lock, timeout=LOCK_WAIT_SECONDS):
            yield
    except TimeoutError as exc:
        raise TimeoutError(f"cache write lock is held elsewhere: {lock}") from exc


def _prune_to(entries: dict[str, Any], max_entries: int) -> int:
    """Drop the lowest keys past the cap and return how many fell: keys are digests, so this is a
    deterministic arbitrary eviction, not least-recently-used. A negative cap is refused, not read as
    "drop everything and report more than there was"."""
    if max_entries < 0:
        raise ValueError(f"max_entries must be >= 0, got {max_entries}")
    excess = len(entries) - max_entries
    if excess <= 0:
        return 0
    for key in sorted(entries)[:excess]:
        del entries[key]
    return excess


def get_cached_node(
    contract_hash: str,
    gate: str,
    tree: str,
    inputs_digest: str | None = None,
    repo: Path = ROOT,
    command: Sequence[str] | None = None,
) -> dict[str, Any] | None:
    """Retrieve validated gate execution from the cross-session cache if one exists."""
    key = compute_node_key(contract_hash, gate, tree, inputs_digest, command, repo)
    if key is None:
        return None
    entry = _read_cache(repo).get("entries", {}).get(key)
    # A hit is a row that RAN and passed under this gate: a row that never ran proves nothing.
    if (
        isinstance(entry, dict)
        and entry.get("exit_code") == 0
        and entry.get("ran") is True
        and entry.get("gate") == gate
    ):
        return entry
    return None


def put_cached_node(
    contract_hash: str,
    gate: str,
    tree: str,
    row: dict[str, Any],
    inputs_digest: str | None = None,
    repo: Path = ROOT,
    command: Sequence[str] | None = None,
) -> None:
    """Store a passing gate result in the cross-session cache, stamped with the identity it was minted under."""
    key = compute_node_key(contract_hash, gate, tree, inputs_digest, command, repo)
    if key is None or row.get("exit_code") != 0 or not row.get("ran"):
        return
    with _locked(repo):
        cache = _read_cache(repo)
        entries = cache.setdefault("entries", {})
        entries[key] = {
            "gate": gate,
            "exit_code": 0,
            "ran": True,
            "command": row.get("command"),
            "contract": contract_hash,
            "tree": tree,
            "toolchain": toolchain_identity(command),
            "environment": environment_digest(),
        }
        _prune_to(entries, 500)
        _write_cache(cache, repo)


def prune_cache(max_entries: int = 500, repo: Path = ROOT) -> int:
    """Cap cross-session cache size by pruning excess entries deterministically."""
    with _locked(repo):
        cache = _read_cache(repo)
        removed = _prune_to(cache.get("entries", {}), max_entries)
        if removed:
            _write_cache(cache, repo)
    return removed


def cache_stats(repo: Path = ROOT) -> dict[str, int]:
    """Report execution cache entry count and byte footprint."""
    path = cache_path(repo)
    cache = _read_cache(repo)
    try:
        size = path.stat().st_size
    except FileNotFoundError:
        # The file may be absent, or vanish between the read and the stat: either way it holds 0 bytes.
        size = 0
    return {"entries": len(cache.get("entries", {})), "bytes": size}


def dag_invalidation_set(
    contract: dict[str, Any], previous_state: dict[str, Any] | None, current_tree: str
) -> set[str]:
    """Identify which nodes in a task DAG are invalidated and require recomputation.

    Returns the set of gate names that must re-execute. If previous_state is absent,
    or the contract changed, every required gate is invalidated.
    """
    import agentpolicy  # noqa: PLC0415

    required = [str(g) for g in agentpolicy.required_gates(contract)]
    if not previous_state:
        return set(required)

    prev_hash = previous_state.get("contract")
    curr_hash = agentpolicy.contract_hash(contract)
    if prev_hash != curr_hash:
        return set(required)

    prev_tree = previous_state.get("tree")
    prev_nodes = previous_state.get("nodes") or {}

    invalidated: set[str] = set()
    for gate in required:
        node = prev_nodes.get(gate)
        if not node or node.get("state") != "PASS" or node.get("exit_code") != 0:
            invalidated.add(gate)
            continue
        if prev_tree != current_tree:
            invalidated.add(gate)

    return invalidated
