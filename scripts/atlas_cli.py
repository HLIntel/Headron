#!/usr/bin/env python3
"""Resolve WHICH atlas, then run the contract's CLI against it.

A SEPARATE MODULE (2.11.0) because `atlascore` fixes the root at IMPORT time: this resolves it first,
exports it, then imports the harness. IT PRINTS THE RULE THAT DECIDED THE ROOT: a flag and a lucky
fall-through give one answer, trusted unequally. A CONSUMER PINS A REF, NEVER
`main`, in `.atlas.yaml`: its own diff reviews the pin.
WITH NO ROOT AND NO CHECKOUT (3.53.0) it fetches its own version's release, sha256-checked; else refuses.
THAT TREE IS LOCKED (3.54.0): read-only, re-hashed on every run; an edit refuses.
"""

from __future__ import annotations

import contextlib
import hashlib
import importlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import zlib
from collections.abc import Iterator
from pathlib import Path
from typing import IO, Any

import yaml

CONSUMER_CONFIG = ".atlas.yaml"
FLAG = "--atlas-root"
RELEASES = "https://github.com/HLIntel/Headron/releases/download"
INSTALLED_FROM = "the checkout this entry point was installed from"
MARKER = ".headron-release.sha256"  # written last: an unmarked cache is never used
MAX_DOWNLOAD = 64 * 1024 * 1024  # a release is about 2 MB
# REFUSE RATHER THAN INVENT (3.47.0): a key not known by name is refused at its file:line.
SECTIONS, PIN = ("atlas", "stack_tiers", "markdown_policy"), ("ref", "root", "task", "change_class", "process")


class ConfigError(ValueError):
    """A root flag or consumer config this entry point refuses to guess about."""


def _keys(path: Path, node: yaml.Node, what: str, allowed: tuple[str, ...] = ()) -> dict:
    if not isinstance(node, yaml.MappingNode):
        raise ConfigError(f"{path}:{node.start_mark.line + 1}: {what} must be a mapping")
    out = {}
    for key, value in node.value:
        name, line = key.value, key.start_mark.line + 1
        if not isinstance(name, str) or name in out or allowed and name not in allowed:
            raise ConfigError(f"{path}:{line}: bad or repeated key {name!r} in {what}; allowed: {allowed}")
        out[name] = value
    return out


def _pin(path: Path) -> dict[str, str]:
    """The `atlas:` mapping of one config file, every key checked by name."""
    try:
        doc = yaml.compose(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        mark = getattr(exc, "problem_mark", None)
        raise ConfigError(f"{path}:{mark.line + 1 if mark else 1}: not parseable YAML") from None
    sections = _keys(path, doc, CONSUMER_CONFIG, SECTIONS) if doc else {}
    pins = {name: _keys(path, node, name) for name, node in sections.items()}.get("atlas", {})
    for name, value in pins.items():
        if name not in PIN or value.tag != "tag:yaml.org,2002:str" or not value.value.strip():
            raise ConfigError(f"{path}:{value.start_mark.line + 1}: atlas.{name}: want a string in {PIN}")
    return {name: value.value for name, value in pins.items()}


def _config(start: Path) -> tuple[dict, Path | None]:
    """The pin of the nearest .atlas.yaml at or above `start`; ConfigError on any doubt."""
    for path in (d / CONSUMER_CONFIG for d in [start, *start.parents]):
        if path.exists():
            return _pin(path), path
    return {}, None


def root_flag(argv: list[str]) -> tuple[str | None, int, int]:
    """(value, index, width) of the root flag, or (None, -1, 0); refused with no value (3.47.0)."""
    hits = [i for i, arg in enumerate(argv) if arg == FLAG or arg.startswith(FLAG + "=")]
    if not hits:
        return None, -1, 0
    i, eq = hits[0], argv[hits[0]] != FLAG
    value = argv[i].partition("=")[2] if eq else (argv[i + 1 :] or [""])[0]
    if len(hits) > 1 or not value.strip() or value.startswith("-") and not eq:
        raise ConfigError(f"{FLAG} needs one directory, given once; got {value!r}")
    return value, i, 1 if eq else 2


CALLER_ENV = dict(os.environ)


def _untrusted(base: Path, ref: str | None, home: Path) -> str:
    """Why a pinned root is refused, else "": it must top its own git checkout, not its pinner's, at `ref` (3.64.0)."""
    env = {k: v for k, v in os.environ.items() if k[:4] != "GIT_"}  # a hook's GIT_DIR would answer instead
    asks = (
        (base, "--show-toplevel"),
        (base, "HEAD"),
        (base, "-q", "--verify", f"{ref}^{{commit}}"),
        (home, "--show-toplevel"),
    )
    try:
        top, head, want, own = (
            subprocess.run(
                ["git", "-C", d, "rev-parse", *a], capture_output=True, text=True, env=env, timeout=30
            ).stdout.strip()
            for d, *a in asks
        )
    except (OSError, subprocess.SubprocessError) as exc:  # no git: refuse in the reply, never crash before it
        return f"verifiable; git could not answer ({exc})"
    if not top or Path(top).resolve() != base:
        return "the top of its own git checkout; a tree copied into a project never runs"
    if own and Path(own).resolve() == base:
        return "a checkout apart from the project that pins it"
    if not ref:
        return ""
    return _edited(base, env) if want == head else f"checked out at its pinned ref {ref}"


def _edited(base: Path, env: dict[str, str]) -> str:
    """HEAD names the pinned commit, not the files that run: an edited or untracked one refuses.

    Judged through an index read fresh from HEAD, so a file git was told not to compare is compared (3.69.0).
    An ignored file may stay unless Python could import it."""
    keep = ("core.fsmonitor=false", "core.sparseCheckout=false", "core.splitIndex=false")
    git = ["git", "-C", base, "--no-optional-locks", *(part for value in keep for part in ("-c", value))]
    look = [*git, "status", "--porcelain", "-z", "--untracked-files=all", "--ignore-submodules=none"]
    asks = ([*git, "read-tree", "HEAD"], look, [*look, "--ignored", "--", "scripts"])
    try:
        with tempfile.TemporaryDirectory() as held:
            own = {**env, "GIT_INDEX_FILE": str(Path(held, "index"))}
            _, said, left = (
                subprocess.run(a, capture_output=True, check=True, env=own, timeout=30).stdout for a in asks
            )
    except (OSError, subprocess.SubprocessError) as exc:
        return f"verifiable; git could not answer ({exc})"
    path = os.fsdecode(said.split(b"\0")[0][3:])
    if path:
        return f"the commit its ref pins: {path} is changed or untracked there"
    for name in (line[3:] for line in os.fsdecode(left).split("\0")[:-1]):
        if _importable(base / name, name):
            return f"the commit its ref pins: {name} is ignored there, yet Python would import it"
    return ""


def _importable(path: Path, name: str) -> bool:
    """Whether an import could load this. `__pycache__` is never read (`_bytecode_in`), nor a dotted directory.

    Git names a directory, with a trailing slash, only for a nested repository it will not look inside."""
    hidden = any(part == "__pycache__" or part[:1] == "." for part in name.split("/"))
    return not hidden and (name[-1:] == "/" or path.is_symlink() or path.suffix in (".py", ".pyc", ".so", ".pyd"))


def resolve_root(argv: list[str], cwd: Path) -> tuple[Path, str]:
    """The atlas this invocation runs against, and the rule that decided it. In declared order."""
    value = root_flag(argv)[0]
    if value is not None:
        return Path(value).expanduser().resolve(), f"explicit {FLAG}"
    for var in ("HEADRON_ROOT", "CODE_DEVELOPMENT_ROOT"):  # second: pre-3.0
        if os.environ.get(var):
            return Path(os.environ[var]).resolve(), f"{var} in the environment"
    config, where = _config(cwd)
    if where and config.get("root"):
        base, rule = (where.parent / config["root"]).resolve(), f"root declared in {where.name}"
        if why := _untrusted(base, config.get("ref"), where.parent):
            raise ConfigError(f"{base} ({rule} at {where.parent}) is not {why}")
        return base, f"{rule} (ref {config.get('ref', 'unpinned')})"
    return Path(__file__).resolve().parents[1], INSTALLED_FROM


class FetchError(RuntimeError):
    """A release atlas refused: unreachable, unverified, or another version."""


def _get(url: str) -> bytes:
    import urllib.request  # noqa: PLC0415

    try:
        with urllib.request.urlopen(url, timeout=60) as r:  # noqa: S310 — a fixed https base
            blob = r.read(MAX_DOWNLOAD + 1)
    except (OSError, ValueError) as exc:
        raise FetchError(f"cannot download {url}: {exc}") from None
    if len(blob) > MAX_DOWNLOAD:
        raise FetchError(f"{url} answered more than {MAX_DOWNLOAD} bytes")
    return blob


def _manifest(tree: Path) -> list[str]:
    """`sha256sum -c` lines for every file under `tree` but the marker; a link is a comment naming its target."""

    def line(path: Path) -> str:
        name = path.relative_to(tree).as_posix()
        if path.is_symlink():
            return f"# link to {os.readlink(path)}  {name}"
        with path.open("rb") as f:
            return f"{hashlib.file_digest(f, 'sha256').hexdigest()}  {name}"

    return [line(p) for p in sorted(tree.rglob("*")) if (p.is_symlink() or p.is_file()) and p != tree / MARKER]


KEPT_RELEASES = 3  # the most recently used; a pruned release re-fetches


@contextlib.contextmanager
def _cache_lock(cache: Path) -> Iterator[None]:
    """One run at a time moves trees in or out. Not atomicfile's lock: a bare install ships this module alone."""
    with (cache / ".install.lock").open("a") as held:
        try:
            import fcntl  # noqa: PLC0415
        except ImportError:  # Windows; a system with neither lock refuses here, never moves a tree unguarded (3.69.0)
            msvcrt: Any = importlib.import_module("msvcrt")
            held.seek(0)
            msvcrt.locking(held.fileno(), msvcrt.LK_LOCK, 1)
            try:
                yield
            finally:
                held.seek(0)
                msvcrt.locking(held.fileno(), msvcrt.LK_UNLCK, 1)
            return
        fcntl.flock(held, fcntl.LOCK_EX)
        yield


_IN_USE: list[IO[str]] = []  # open until this process exits: closing one would release its lock


def _claimed(dest: Path, *, alone: bool) -> bool:
    """Lock `dest` for this process: shared by the runs using it, `alone` to prune it, which never waits.

    The lock file sits beside the tree: inside, it would read as a file added after download. An owner who cannot
    write the cache, or a system with no such lock, claims nothing, so it runs unguarded and prunes nothing."""
    try:
        import fcntl  # noqa: PLC0415

        lock = dest.with_name(f"{dest.name}.lock")
        while True:
            held = lock.open("a")
            try:
                fcntl.flock(held, fcntl.LOCK_EX | fcntl.LOCK_NB if alone else fcntl.LOCK_SH)
            except OSError:
                held.close()
                return False
            with contextlib.suppress(FileNotFoundError):
                if os.path.samestat(os.fstat(held.fileno()), lock.stat()):
                    _IN_USE.append(held)
                    return True
            held.close()  # a prune deleted this file before the lock was ours: it guards nothing, so take the new one
    except (ImportError, OSError):
        return False


def _kept(dest: Path, version: str) -> bool:
    """Whether `dest` holds release v<version>; one changed since its download is a FetchError."""
    if not (dest / MARKER).is_file():
        return False
    changed = set((dest / MARKER).read_text(errors="replace").splitlines()[1:]) ^ set(_manifest(dest))
    if changed:
        path = min(changed).partition("  ")[2]
        raise FetchError(f"{dest}: {path} changed after download; remove {dest} to fetch v{version} again")
    with contextlib.suppress(OSError):  # a cache another user owns still serves
        os.utime(dest / MARKER)  # pruning keeps what is in use
    return True


def _publish(tree: Path, dest: Path, work: Path, version: str) -> None:
    """Move `tree` to `dest`, unless another run did first: something may be running from that one."""
    with _cache_lock(dest.parent):
        if _kept(dest, version):
            return
        if dest.exists():
            dest.rename(work / "interrupted")  # unmarked; the caller removes `work`
        tree.rename(dest)
        for mark in sorted(dest.parent.glob(f"atlas-*/{MARKER}"), key=os.path.getmtime)[:-KEPT_RELEASES]:
            if _claimed(mark.parent, alone=True):  # else a live run still imports from it
                mark.parent.rename(work / f"pruned-{mark.parent.name}")
                mark.parent.with_name(f"{mark.parent.name}.lock").unlink()
                _IN_USE.pop().close()
    shutil.rmtree(dest.parent / "pycache", ignore_errors=True)  # bytecode: rebuilt on import


def release_cache() -> Path:
    return Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache", "headron")


def fetch_atlas(version: str) -> Path:
    """Release v<version>'s tree, cached or downloaded and sha256-checked; else FetchError."""
    dest = release_cache() / f"atlas-{version}"
    with contextlib.suppress(OSError):  # a cache that cannot be written may still serve
        dest.parent.mkdir(parents=True, exist_ok=True)
    _claimed(dest, alone=False)  # before the look: a tree found is then never pruned from under this run
    if _kept(dest, version):
        return dest
    name = f"headron-v{version}.tar.gz"
    url = f"{RELEASES}/v{version}/{name}"
    want = re.findall(
        rf"^([0-9a-f]{{64}}) [ *]{re.escape(name)}$", _get(url + ".sha256").decode(errors="replace"), re.M
    )
    blob = _get(url)
    if len(want) != 1 or hashlib.sha256(blob).hexdigest() != want[0]:
        raise FetchError(f"{name}: sha256 is not its release's one digest {want}")
    dest.parent.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(dir=dest.parent))
    try:
        with tarfile.open(fileobj=io.BytesIO(blob)) as tar:
            tops = {m.name.split("/")[0] for m in tar}
            tar.extractall(work, filter="data")  # refuses absolute, climbing and escaping links
        tree = work / min(tops, default="")
        if len(tops) != 1 or (tree / "VERSION").read_text(errors="replace").strip() != version:
            raise FetchError(f"{name} is not one tree of contract {version}")
        (tree / MARKER).write_text("".join(f"{line}\n" for line in [f"{want[0]}  {name}", *_manifest(tree)]))
        for path in tree.rglob("*"):
            if path.is_file():
                path.chmod(path.stat().st_mode & ~0o222)  # read-only, marker too: an edit fails on the spot
        _publish(tree, dest, work, version)
    except (
        tarfile.TarError,
        zlib.error,
        EOFError,
        OSError,
        ImportError,
        TypeError,
    ) as exc:  # TypeError: no filter before 3.11.4
        raise FetchError(f"{name} could not be unpacked: {exc}") from None
    finally:
        shutil.rmtree(work, ignore_errors=True)
    return dest


def _bytecode_in(cache: Path) -> None:
    """Bytecode is read from and written to `cache`, here and in every child, never the tree that runs."""
    os.environ["PYTHONPYCACHEPREFIX"] = sys.pycache_prefix = str(cache / "pycache")


def _resolved(argv: list[str]) -> tuple:
    try:
        root, rule = resolve_root(argv, Path(os.getenv("HEADRON_CLIENT_DIR", "")).resolve())
        if rule.startswith("root declared"):  # a planted .pyc there would run in its source's place, unseen by git
            _bytecode_in(release_cache())
        if rule != INSTALLED_FROM or (root / "atlas.yaml").exists():
            return root, rule
        if os.environ.get("HEADRON_NO_FETCH") == "1":
            return root, rule + "; HEADRON_NO_FETCH=1"
        from importlib.metadata import version  # noqa: PLC0415

        root = fetch_atlas(version("headron-software"))
        _bytecode_in(root.parent)
        return root, "its own release, sha256-checked and locked"
    except (ConfigError, FetchError, ImportError) as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return None, None


def _enter(argv: list[str], script: str) -> tuple:
    """Resolve, export, put scripts/ first on the path; (None, None) if refused."""
    root, rule = _resolved(argv)
    if root is None:
        return None, None
    # THE HARNESS COMES FROM THE ATLAS, NEVER THE WHEEL (3.7.0): a bundled copy is a second implementation.
    if not (root / "atlas.yaml").exists() or not (root / "scripts" / script).exists():
        hint = f"point at a checkout with {FLAG}, HEADRON_ROOT, or `atlas: root:` in {CONSUMER_CONFIG}"
        print(f"no atlas with scripts/{script} at {root} (resolved by: {rule})\n{hint}", file=sys.stderr)
        return None, None
    os.environ["HEADRON_ROOT"] = os.environ["CODE_DEVELOPMENT_ROOT"] = str(root)
    sys.path.insert(0, str(root / "scripts"))
    return root, rule


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    root, rule = _enter(argv, "atlas.py")
    if root is None:
        return 2
    _, index, width = root_flag(argv)
    del argv[index : index + width]
    if "--where" in argv:
        print(f"atlas root: {root}\nresolved by: {rule}")
        # an agent handed only an install still finds where to start
        print(f"agent entry: {root / '.agent' / 'bootstrap.json'}  (then: headron gate <file>)")
        return 0
    import atlas  # noqa: PLC0415 — deliberate: the root must be exported before this import

    return atlas.main(argv or ["check"])


def mcp_main() -> int:
    """`headron-mcp`: the same root resolution, then serve the resolved atlas's MCP route on stdio."""
    argv = sys.argv[1:]
    if "--where" in argv:
        return main(argv)
    said = io.StringIO()
    with contextlib.redirect_stderr(said):
        root = _enter(argv, "headron_mcp.py")[0]
    sys.stderr.write(said.getvalue())
    if root is None:
        # REFUSE IN THE HANDSHAKE (3.63.0): exiting before `initialize` showed the client only "Connection closed".
        try:
            ask = {} if sys.stdin.isatty() else json.loads(sys.stdin.readline() or "{}")
        except ValueError:
            ask = {}
        if isinstance(ask, dict) and "id" in ask:
            why = {"code": -32000, "message": "headron-mcp refused: " + " ".join(said.getvalue().split())}
            print(json.dumps({"jsonrpc": "2.0", "id": ask["id"], "error": why}), flush=True)
        return 2
    import headron_mcp  # noqa: PLC0415 — as in main

    return headron_mcp.serve()


if __name__ == "__main__":
    sys.exit(main())
