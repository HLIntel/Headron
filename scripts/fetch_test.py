#!/usr/bin/env python3
"""Regression cases for a bare index install: it fetches its own release atlas, sha256-checked, or refuses.

urlopen is replaced, never reached: each case serves planted bytes, and a missing URL is a network error.
"""

from __future__ import annotations

import contextlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Callable
from pathlib import Path
from types import ModuleType
from typing import IO


def _release(version: str, shipped: str | bytes | None = None, extra: str | None = None) -> bytes:
    """A release tarball shaped like `git archive --prefix=headron-software-v<version>/`, built in memory."""
    import tarfile

    top = f"headron-software-v{version}/"
    said = shipped if isinstance(shipped, bytes) else f"{shipped or version}\n".encode()
    files = {top + "VERSION": said, top + "atlas.yaml": b"version: planted\n"}
    if extra:
        files[extra] = b"planted\n"
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        for name, blob in files.items():
            info = tarfile.TarInfo(name)
            info.size = len(blob)
            tar.addfile(info, io.BytesIO(blob))
    return buf.getvalue()


def _fetch_problems() -> list[str]:
    """A bare index install fetches exactly its own release, verified; every other shape is refused."""
    import hashlib
    import tarfile
    from unittest import mock

    import atlas_cli

    version, name = "9.9.9", "headron-v9.9.9.tar.gz"
    url = f"{atlas_cli.RELEASES}/v{version}/{name}"
    calls: list[str] = []

    def served(blob: bytes, digest: str | None = None) -> dict[str, bytes]:
        return {url: blob, url + ".sha256": f"{digest or hashlib.sha256(blob).hexdigest()}  {name}\n".encode()}

    def outcome(files: dict[str, bytes] | None, env: dict[str, str] | None = None) -> str:
        """'ok <dir>' or 'refused <message>', from a fresh cache with urlopen answering only `files`."""

        def urlopen(target: str, timeout: float | None = None):
            calls.append(target)
            if files is None or target not in files:
                raise OSError("network is unreachable (planted)")
            return contextlib.nullcontext(io.BytesIO(files[target]))

        with (
            tempfile.TemporaryDirectory() as cache,
            mock.patch.dict(os.environ, {"XDG_CACHE_HOME": cache, **(env or {})}),
            mock.patch("urllib" + ".request.urlopen", urlopen),  # assembled: this harness imports no network
        ):
            try:
                got = atlas_cli.fetch_atlas(version)
            except atlas_cli.FetchError as exc:
                left = list(Path(cache).rglob("atlas.yaml"))
                return f"refused {exc}" + (f" BUT LEFT {left}" if left else "")
            again = len(calls)
            atlas_cli.fetch_atlas(version)  # the second call must be served by the marked cache
            cached = "" if len(calls) == again else " BUT DOWNLOADED TWICE"
            return f"ok {got.relative_to(cache)}{cached}" if (got / atlas_cli.MARKER).is_file() else f"UNMARKED {got}"

    good = _release(version)
    problems = []
    planted = {  # case -> (served files, what the verdict must contain)
        "the verified release": (served(good), "ok headron/atlas-9.9.9"),
        "a planted bad checksum": (served(good, "0" * 64), "refused headron-v9.9.9.tar.gz: sha256 is not"),
        "no network": (None, "refused cannot download"),
        "a sha256 file naming another file": (
            {url: good, url + ".sha256": b"%s  other.tar.gz\n" % b"a" * 64},
            "refused headron-v9.9.9.tar.gz: sha256 is not",
        ),
        "a sha256 file naming it twice": (
            {url: good, url + ".sha256": served(good)[url + ".sha256"] + f"{'b' * 64}  {name}\n".encode()},
            "refused headron-v9.9.9.tar.gz: sha256 is not",
        ),
        "another version inside the tarball": (
            served(_release(version, shipped="9.9.8")),
            "not one tree of contract 9.9.9",
        ),
        "a path that climbs out": (
            served(_release(version, extra="headron-software-v9.9.9/../../evil")),
            "could not be unpacked",
        ),
    }
    for label, (files, want) in planted.items():
        said = outcome(files)
        if want not in said or "BUT" in said:
            problems.append(f"{label}: {said[:200]}")
    empty = io.BytesIO()
    with tarfile.open(fileobj=empty, mode="w:gz"):
        pass
    mangled = bytearray(good)
    mangled[len(good) // 2] ^= 0xFF
    for label, blob in {
        "an empty archive": empty.getvalue(),
        "an archive cut short": good[: len(good) // 2],
        "an archive with a damaged stream": bytes(mangled),
        "a VERSION that is not text": _release(version, shipped=b"\xff\xfe"),
    }.items():
        try:
            said = outcome(served(blob))
        except Exception as exc:  # noqa: BLE001 - whatever escapes is the defect this plants
            said = f"escaped as {type(exc).__name__}"
        if not said.startswith("refused headron-v9.9.9.tar.gz") or "BUT" in said:
            problems.append(f"{label}: {said[:200]}")
    problems += _live_run_problems(atlas_cli)
    problems += _lock_problems(atlas_cli, version, served(good), calls)
    problems += _install_problems(atlas_cli, version, served(good))
    with (
        tempfile.TemporaryDirectory() as away,
        contextlib.chdir(away),
        mock.patch.object(atlas_cli, "__file__", str(Path(away, "lib", "site", "atlas_cli.py"))),
        mock.patch.dict(os.environ, {"HEADRON_NO_FETCH": "1"}),
        contextlib.redirect_stderr(io.StringIO()),
    ):
        for var in ("HEADRON_ROOT", "CODE_DEVELOPMENT_ROOT"):
            os.environ.pop(var, None)
        before = len(calls)
        root, rule = atlas_cli._resolved(["doctor"])
        if len(calls) != before or "HEADRON_NO_FETCH" not in (rule or ""):
            problems.append(f"HEADRON_NO_FETCH=1 still fetched or was not named: {rule}")
    return problems


def _install_problems(atlas_cli: ModuleType, version: str, files: dict[str, bytes]) -> list[str]:
    """Two runs installing one release leave the first one's tree in place; pruning spares what is in use."""
    from unittest import mock

    import atomicfile

    problems: list[str] = []
    real_rename, opened = Path.rename, []
    with tempfile.TemporaryDirectory() as home, mock.patch.dict(os.environ, {"XDG_CACHE_HOME": home}):
        cache = Path(home, "headron")
        dest, first = cache / f"atlas-{version}", []

        def urlopen(url: str, timeout: float | None = None) -> io.BytesIO:
            if url.endswith(".tar.gz") and not first:  # a second run starts and ends while this one downloads
                first.append(0)
                first[0] = atlas_cli.fetch_atlas(version).stat().st_ino
            opened.append(io.BytesIO(files[url]))
            return contextlib.nullcontext(opened[-1])  # pyright: ignore[reportReturnType]

        def rename(path: Path, target: Path) -> Path:
            try:
                with atomicfile.locked(cache / ".install.lock", timeout=0):
                    problems.append(f"{path.name} moved with the cache unlocked")
            except TimeoutError:
                pass
            return real_rename(path, target)

        with mock.patch("urllib" + ".request.urlopen", urlopen), mock.patch.object(Path, "rename", rename):
            atlas_cli.fetch_atlas(version)
            if dest.stat().st_ino != first[0]:
                problems.append("a second run replaced the tree the first one was already running from")
            os.utime(dest / atlas_cli.MARKER, (0, 0))
            atlas_cli.fetch_atlas(version)  # used again, so no longer the oldest
            for age, name in enumerate(("atlas-1", "atlas-2", "atlas-3"), start=100):
                (cache / name).mkdir()
                (cache / name / atlas_cli.MARKER).write_text("planted\n")
                os.utime(cache / name / atlas_cli.MARKER, (age, age))
            (cache / "new").mkdir()
            (cache / "new" / atlas_cli.MARKER).write_text("planted\n")
            (cache / "atlas-4").mkdir()  # an interrupted unpack: no marker
            (cache / "work").mkdir()
            atlas_cli._publish(cache / "new", cache / "atlas-4", cache / "work", "4")
        kept = sorted(p.parent.name for p in cache.glob(f"atlas-*/{atlas_cli.MARKER}"))
        if kept != ["atlas-3", "atlas-4", dest.name]:
            problems.append(f"pruning kept {kept}, not the three most recently used")
        shutil.rmtree(dest)
        opened.clear()
        with mock.patch("urllib" + ".request.urlopen", urlopen), mock.patch.object(atlas_cli, "MAX_DOWNLOAD", 8):
            try:
                atlas_cli.fetch_atlas(version)
                problems.append("an oversized answer was used")
            except atlas_cli.FetchError as exc:
                if "more than 8 bytes" not in str(exc) or any(stream.tell() > 9 for stream in opened):
                    problems.append(f"an oversized answer was read past its limit: {exc}")
    return problems


def _live_run_problems(atlas_cli: ModuleType) -> list[str]:
    """A run started from the oldest release still imports from it after others are installed; ended, it is pruned."""
    if os.name != "posix":
        return []
    code = (
        "import sys, atlas_cli; tree = atlas_cli.fetch_atlas('1'); sys.path.insert(0, str(tree)); "
        "print('up', flush=True); input(); import late; print(late.SAID, flush=True); input()"
    )
    with tempfile.TemporaryDirectory() as home:
        cache = Path(home, "headron")

        def install(version: str, age: int) -> None:
            tree, work = cache / "new", cache / "work"
            tree.mkdir(parents=True)
            work.mkdir()
            (tree / "late.py").write_text("SAID = 'imported'\n")
            (tree / atlas_cli.MARKER).write_text("".join(f"{x}\n" for x in ["planted", *atlas_cli._manifest(tree)]))
            atlas_cli._publish(tree, cache / f"atlas-{version}", work, version)
            shutil.rmtree(work)
            os.utime(cache / f"atlas-{version}" / atlas_cli.MARKER, (age, age))

        install("1", 1)
        env = {**os.environ, "XDG_CACHE_HOME": home, "PYTHONPATH": str(Path(__file__).resolve().parent)}
        run = subprocess.Popen(
            [sys.executable, "-B", "-c", code],
            env=env,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
        )
        try:
            assert run.stdin and run.stdout
            if (first := run.stdout.readline().strip()) != "up":
                return [f"the planted run never started: {first[:200]}"]
            os.utime(cache / "atlas-1" / atlas_cli.MARKER, (1, 1))  # starting it made it recent; age it again
            for age, version in enumerate(("2", "3", "4"), start=2):
                install(version, age)
            run.stdin.write("\n")
            run.stdin.flush()
            if (said := run.stdout.readline().strip()) != "imported":
                return [f"pruning took the tree a live run imports from: {said[:200]}"]
        finally:
            run.kill()
            run.communicate(timeout=30)
        install("5", 5)
        left = sorted(p.parent.name for p in cache.glob(f"atlas-*/{atlas_cli.MARKER}"))
        if left != ["atlas-3", "atlas-4", "atlas-5"]:
            return [f"an ended run still holds its release: {left}"]
        import fcntl
        from unittest import mock

        real, lock, calls = fcntl.flock, cache / "atlas-6.lock", []

        def pruned_first(held: IO[str], how: int) -> None:
            real(held, how)
            calls.append(how)
            if len(calls) == 1:
                lock.unlink()  # a prune finished between this run's open and its lock

        with mock.patch.object(fcntl, "flock", pruned_first):
            claimed = atlas_cli._claimed(cache / "atlas-6", alone=False)
        guarded = claimed and lock.exists() and not atlas_cli._claimed(cache / "atlas-6", alone=True)
        if claimed:
            atlas_cli._IN_USE.pop().close()
        if not guarded:
            return ["a run locked a file a prune had deleted, so nothing guards its release"]
        return _other_lock_problems(atlas_cli, cache)


def _other_lock_problems(atlas_cli: ModuleType, cache: Path) -> list[str]:
    """Without fcntl the install lock is msvcrt's, held for the whole move; with neither, no tree moves (3.69.0)."""
    import fcntl
    from types import SimpleNamespace
    from unittest import mock

    def free() -> bool:
        with (cache / ".install.lock").open("a") as other:
            try:
                fcntl.flock(other, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError:
                return False
            return True

    windows = SimpleNamespace(
        LK_LOCK=fcntl.LOCK_EX, LK_UNLCK=fcntl.LOCK_UN, locking=lambda fd, how, size: fcntl.flock(fd, how)
    )
    with mock.patch.dict(sys.modules, {"fcntl": None, "msvcrt": windows}):
        with atlas_cli._cache_lock(cache):
            if free():
                return ["a system whose lock is msvcrt's moves a tree with no lock held"]
        if not free():
            return ["the msvcrt lock outlives the move it guards"]
    tree, dest = cache / "unguarded", cache / "atlas-9"
    tree.mkdir()
    with mock.patch.dict(sys.modules, {"fcntl": None, "msvcrt": None}):
        try:
            atlas_cli._publish(tree, dest, cache, "9")
        except ImportError:
            return ["a refused install still moved its tree"] if dest.exists() else []
    return ["a system with no file lock moved a tree into the shared cache"]


def _lock_problems(atlas_cli: ModuleType, version: str, files: dict[str, bytes], calls: list[str]) -> list[str]:
    """A fetched tree is read-only, and an edited, added or removed file refuses the next run; bytecode lands outside."""
    import stat
    from unittest import mock

    def tampered(how: Callable[[Path], object]) -> str:
        with (
            tempfile.TemporaryDirectory() as cache,
            mock.patch.dict(os.environ, {"XDG_CACHE_HOME": cache}),
            mock.patch("urllib" + ".request.urlopen", lambda u, timeout=None: io.BytesIO(files[u])),
        ):
            tree = atlas_cli.fetch_atlas(version)
            how(tree)
            try:
                atlas_cli.fetch_atlas(version)
            except atlas_cli.FetchError as exc:
                return str(exc)
            return "served"

    def edit(tree: Path) -> None:
        (tree / "atlas.yaml").chmod(0o644)
        (tree / "atlas.yaml").write_text("version: edited\n")

    def swap(tree: Path) -> None:
        (tree / "atlas.yaml").rename(tree.parent / "elsewhere.yaml")
        (tree / "atlas.yaml").symlink_to(tree.parent / "elsewhere.yaml")

    def search(tree: Path) -> None:
        """The index build `headron find` runs, against the fetched tree."""
        import atlasindex

        held = {"_RECORDS_CACHE": None, "_IDF_CACHE": None, "_VECTORS_CACHE": None, "ROOT": tree}
        with (
            mock.patch.multiple(atlasindex, **held),
            mock.patch.object(atlasindex, "tracked", lambda: [tree / "atlas.yaml"]),
        ):
            (tree.parent / "atlas-0.0.1.index").mkdir()  # its release was pruned
            atlasindex.build()
            if not atlasindex.load() or not tree.with_name(f"{tree.name}.index").is_dir():
                problems.append("a search in a fetched release kept no index beside it")
            if (tree.parent / "atlas-0.0.1.index").exists():
                problems.append("a search kept the index of a release that was pruned")

    problems = []
    cases = {
        "a searched tree": (search, "served"),
        "an untouched tree": (lambda tree: None, "served"),
        "an edited file": (edit, "atlas.yaml changed after download"),
        "an added file": (lambda t: (t / "planted.py").write_text("x\n"), "planted.py changed after download"),
        "a removed file": (lambda t: (t / "VERSION").unlink(), "VERSION changed after download"),
        "a file swapped for a link to equal bytes": (swap, "atlas.yaml changed after download"),
        "a linked directory": (lambda t: (t / "planted").symlink_to(t.parent), "planted changed after download"),
        "a writable file": (
            lambda t: problems.extend(
                f"{p.name} is writable" for p in t.rglob("*") if p.is_file() and p.stat().st_mode & stat.S_IWUSR
            ),
            "served",
        ),
    }
    for label, (how, want) in cases.items():
        said = tampered(how)
        if want not in said:
            problems.append(f"{label}: {said[:200]}")
    with (
        tempfile.TemporaryDirectory() as cache,
        mock.patch.dict(os.environ, {"XDG_CACHE_HOME": cache, "PYTHONPYCACHEPREFIX": ""}),
        mock.patch.object(atlas_cli, "resolve_root", lambda argv, cwd: (Path(cache, "none"), atlas_cli.INSTALLED_FROM)),
        mock.patch("importlib.metadata.version", lambda name: version),
        mock.patch("urllib" + ".request.urlopen", lambda u, timeout=None: io.BytesIO(files[u])),
        mock.patch.object(atlas_cli.sys, "pycache_prefix", None),
    ):
        os.environ.pop("HEADRON_NO_FETCH", None)
        root, _ = atlas_cli._resolved(["doctor"])
        prefix = Path(os.environ["PYTHONPYCACHEPREFIX"] or root)
        if root is None or root in [prefix, *prefix.parents] or atlas_cli.sys.pycache_prefix != str(prefix):
            problems.append(f"bytecode for the fetched tree is written inside it: {prefix}")
    return problems


def _handshake_problems() -> list[str]:
    """`headron-mcp` with a HEADRON_ROOT holding no atlas: exit 2 AND one JSON-RPC error reply to initialize."""
    with tempfile.TemporaryDirectory() as empty:
        env = {**os.environ, "HEADRON_ROOT": empty, "HEADRON_NO_FETCH": "1"}
        ask = json.dumps({"jsonrpc": "2.0", "id": 7, "method": "initialize", "params": {}}) + "\n"
        code = "import sys; sys.path.insert(0, 'scripts'); import atlas_cli; sys.exit(atlas_cli.mcp_main())"
        root = Path(__file__).resolve().parents[1]
        run = subprocess.run(
            [sys.executable, "-c", code],
            cwd=root,
            env=env,
            input=ask,
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )
        try:
            reply = json.loads(run.stdout)
        except ValueError:
            return [f"no JSON-RPC reply to initialize: rc={run.returncode} stdout={run.stdout[:160]!r}"]
        message, problems = str((reply.get("error") or {}).get("message", "")), []
        if run.returncode != 2 or reply.get("id") != 7 or "result" in reply:
            problems.append(f"want rc=2 and an error for id 7: rc={run.returncode} reply={reply!r}"[:240])
        if str(Path(empty).resolve()) not in message or "HEADRON_ROOT" not in message:
            problems.append(f"the error does not name the root and the fix: {message[:200]!r}")
        if "no atlas with scripts/headron_mcp.py" not in run.stderr:
            problems.append("the refusal no longer reaches stderr")
        return problems


def _client_pin_problems() -> list[str]:
    """`headron-mcp` started at `/` reads the pin in HEADRON_CLIENT_DIR's project, never the launch directory's (3.63.0)."""
    with tempfile.TemporaryDirectory() as tmp:
        project = Path(tmp, "project")
        (project / "elsewhere").mkdir(parents=True)  # a pinned root with no atlas: refused BY NAME if the pin is read
        (project / ".atlas.yaml").write_text("atlas:\n  root: elsewhere\n", encoding="utf-8")
        env = {k: v for k, v in os.environ.items() if k not in ("HEADRON_ROOT", "CODE_DEVELOPMENT_ROOT")}
        env |= {"HEADRON_CLIENT_DIR": str(project), "HEADRON_NO_FETCH": "1"}
        scripts = str(Path(__file__).resolve().parent)
        code = f"import sys; sys.path.insert(0, {scripts!r}); import atlas_cli; sys.exit(atlas_cli.mcp_main())"
        ask = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}}) + "\n"
        run = subprocess.run(
            [sys.executable, "-c", code],
            cwd="/",
            env=env,
            input=ask,
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )
    if run.returncode != 2 or "root declared in .atlas.yaml" not in run.stdout:
        return [f"started at / it skipped the project's pin: rc={run.returncode} stdout={run.stdout[-200:]!r}"]
    return []


def _pinned_root_problems() -> list[str]:
    """A `.atlas.yaml` root runs only as the top of its own git checkout, at its `ref` when one is pinned (3.64.0)."""
    from unittest import mock

    import atlas_cli

    def git(where: Path, *args: str) -> str:
        cmd = ["git", "-C", str(where), "-c", "user.name=t", "-c", "user.email=t@example.invalid"]
        cmd += ["-c", "commit.gpgsign=false", *args]
        return subprocess.run(cmd, capture_output=True, text=True, check=True, timeout=60).stdout.strip()

    def verdict(project: Path, pin: str, env: dict[str, str]) -> str:
        (project / ".atlas.yaml").write_text(f"atlas:\n{pin}", encoding="utf-8")
        with mock.patch.dict(os.environ, env):
            try:
                return "ran " + atlas_cli.resolve_root([], project)[0].name
            except atlas_cli.ConfigError as exc:
                return f"refused {exc}"

    problems = []
    with tempfile.TemporaryDirectory() as tmp:
        project, atlas = Path(tmp, "project"), Path(tmp, "atlas")
        for repo in (project, atlas):
            (repo / "scripts").mkdir(parents=True)
            git(repo, "init", "-q")
            git(repo, "commit", "-q", "--no-verify", "--allow-empty", "-m", "first")
        old = git(atlas, "rev-parse", "HEAD")
        (atlas / "scripts" / "run.py").write_text("pinned\n")
        (atlas / ".gitignore").write_text("ignored/\n*.pyc\n*.so\n*.log\nbuild/\nlinked\n__pycache__/\n.venv/\n")
        git(atlas, "add", "-A")
        git(atlas, "commit", "-q", "--no-verify", "--allow-empty", "-m", "second")
        (project / "vendor" / "headron").mkdir(parents=True)
        own, copied = "the top of its own git checkout", "  root: vendor/headron\n"

        def at(ref: str) -> str:  # quoted: a short sha of all digits is a YAML int, which the pin refuses
            return f'  root: ../atlas\n  ref: "{ref}"\n'

        cases = {  # label -> (pin, verdict must contain)
            "a tree copied into the project": (copied, own),
            "a directory outside any checkout": ("  root: ../nowhere\n", own),
            "its own checkout at another ref": (at(old[:7]), "at its pinned ref"),
            "a ref that names nothing": (at("v0.0.0-none"), "at its pinned ref"),
            "an all-digit ref, quoted": (at("1234567"), "at its pinned ref"),
            "an all-digit ref, unquoted": ("  root: ../atlas\n  ref: 1234567\n", "want a string"),
            "its own checkout at its ref": (at(git(atlas, "rev-parse", "HEAD")), "ran atlas"),
            "its own checkout, no ref": ("  root: ../atlas\n", "ran atlas"),
            "the pinning project itself": ("  root: .\n", "apart from the project that pins it"),
        }
        Path(tmp, "nowhere").mkdir()
        bare = {k: v for k, v in os.environ.items() if k not in ("HEADRON_ROOT", "CODE_DEVELOPMENT_ROOT")}
        with mock.patch.dict(os.environ, bare, clear=True):
            for hook in ({}, {"GIT_DIR": str(project / ".git"), "GIT_WORK_TREE": str(project)}):
                for label, (pin, want) in cases.items():
                    said = verdict(project, pin, hook)
                    if want not in said:
                        problems.append(f"{label}{' under a hook GIT_DIR' if hook else ''}: {said[:200]}")
            head = git(atlas, "rev-parse", "HEAD")
            planted = {  # label -> (file written into the checkout at its ref, verdict must contain)
                "an ignored file": ("ignored/cache.txt", "ran atlas"),
                "an untracked module": ("scripts/yaml.py", "scripts/yaml.py is changed or untracked"),
                "an edited file": ("scripts/run.py", "scripts/run.py is changed or untracked"),
                "an ignored log": ("scripts/run.log", "ran atlas"),
                "bytecode beside its source": ("scripts/__pycache__/run.cpython-313.pyc", "ran atlas"),
                "an ignored dotted directory": ("scripts/.venv/x.py", "ran atlas"),
                "an ignored sourceless module": ("scripts/yaml.pyc", "scripts/yaml.pyc is ignored there, yet"),
                "an ignored extension module": ("scripts/yaml.so", "scripts/yaml.so is ignored there, yet"),
                "an ignored package": ("scripts/build/__init__.py", "scripts/build/__init__.py is ignored there, yet"),
            }
            for label, (name, want) in planted.items():
                (atlas / name).parent.mkdir(exist_ok=True)
                (atlas / name).write_text("edited\n")
                if want not in (said := verdict(project, at(head), {})):
                    problems.append(f"{label} at the pinned ref: {said[:200]}")
                if "ran atlas" not in (said := verdict(project, "  root: ../atlas\n", {})):
                    problems.append(f"{label}, no ref: {said[:200]}")
                git(atlas, "checkout", "-q", "--", ".")
                git(atlas, "clean", "-qfdx")
            (atlas / "scripts" / "linked").symlink_to(project)
            if "scripts/linked is ignored there, yet" not in (said := verdict(project, at(head), {})):
                problems.append(f"an ignored link at the pinned ref: {said[:200]}")
            git(atlas, "clean", "-qfdx")
            (atlas / "scripts" / "build").mkdir()
            git(atlas / "scripts" / "build", "init", "-q")
            (atlas / "scripts" / "build" / "__init__.py").write_text("")
            if "scripts/build/ is ignored there, yet" not in (said := verdict(project, at(head), {})):
                problems.append(f"an ignored nested repository at the pinned ref: {said[:200]}")
            git(atlas, "clean", "-qffdx")
            for flag in ("assume-unchanged", "skip-worktree"):
                git(atlas, "update-index", f"--{flag}", "scripts/run.py")
                (atlas / "scripts" / "run.py").write_text("edited\n")
                index = (atlas / ".git" / "index").read_bytes()
                if "scripts/run.py is changed" not in (said := verdict(project, at(head), {})):
                    problems.append(f"an edit hidden by --{flag}: {said[:200]}")
                if (atlas / ".git" / "index").read_bytes() != index:
                    problems.append(f"judging a pinned checkout rewrote its index (--{flag})")
                git(atlas, "update-index", f"--no-{flag}", "scripts/run.py")
                git(atlas, "checkout", "-q", "--", ".")
            verdict(project, at(head), {})  # leaves the pin for the run below
            env = {
                "HEADRON_CLIENT_DIR": str(project),
                "XDG_CACHE_HOME": str(Path(tmp, "cache")),
                "PYTHONPYCACHEPREFIX": "",
            }
            with mock.patch.dict(os.environ, env), mock.patch.object(atlas_cli.sys, "pycache_prefix", None):
                atlas_cli._resolved([])
                want = str(Path(tmp, "cache", "headron", "pycache"))
                if (os.environ["PYTHONPYCACHEPREFIX"], atlas_cli.sys.pycache_prefix) != (want, want):
                    problems.append(
                        "bytecode planted in a pinned checkout's __pycache__ would run in its source's place"
                    )
            real = subprocess.run

            def no_status(argv: list, **kw: object) -> object:
                if "status" in argv:
                    raise subprocess.CalledProcessError(128, "git status")
                return real(argv, **kw)  # pyright: ignore[reportCallIssue, reportArgumentType]

            with mock.patch.object(atlas_cli.subprocess, "run", no_status):
                if "git could not answer" not in (said := verdict(project, at(head), {})):
                    problems.append(f"a status git could not give: {said[:200]}")
            with mock.patch.object(atlas_cli.subprocess, "run", side_effect=FileNotFoundError("git")):
                if "git could not answer" not in (said := verdict(project, "  root: ../atlas\n", {})):
                    problems.append(f"no git on PATH: {said[:200]}")
    return problems


def run(module: ModuleType) -> None:
    found = _fetch_problems()
    if found:
        raise SystemExit("FAIL release fetch: " + "; ".join(found))
    module.CASES.append(
        (
            "a bare install fetches its own release, sha256-verified; a bad checksum, no network, another "
            "version, a misnamed or doubled digest, a climbing path and HEADRON_NO_FETCH each refuse; the tree is "
            "read-only, keeps bytecode outside, and an edited, added, removed or linked file refuses the next run; "
            "a second run never replaces the first one's tree, pruning spares a release a live run imports from, an "
            "oversized answer is cut at its limit, and an empty, cut or damaged archive refuses",
            "an index install that runs an unverified, different-version or since-edited atlas, or none at all",
        )
    )
    print("  ok    release fetch: the verified release is cached once; every planted defect refuses")
    if found := _handshake_problems():
        raise SystemExit("FAIL headron-mcp on a bad root does not answer initialize: " + "; ".join(found))
    module.CASES.append(
        (
            "headron-mcp on a root it cannot serve answers initialize with a JSON-RPC error naming the root",
            "a server that prints its refusal on stderr and exits, so the client shows only 'Connection closed'",
        )
    )
    print("  ok    headron-mcp on a bad root answers initialize with an error naming the root and the fix")
    if found := _client_pin_problems():
        raise SystemExit("FAIL headron-mcp resolves its atlas from the launch directory: " + "; ".join(found))
    module.CASES.append(
        (
            "headron-mcp started outside the project reads the pin in HEADRON_CLIENT_DIR's .atlas.yaml",
            "a server Cursor starts at / that skips the project's pin and silently serves the installed atlas",
        )
    )
    print("  ok    headron-mcp reads the client project's pin wherever it is started")
    if found := _pinned_root_problems():
        raise SystemExit("FAIL a pinned atlas root runs without being its own checkout at its ref: " + "; ".join(found))
    module.CASES.append(
        (
            "an .atlas.yaml root runs only as the top of its own git checkout, at its pinned ref, even under a "
            "hook's GIT_DIR; a copied tree, the project's own checkout, a non-checkout, another ref, a ref naming "
            "nothing, an edited, untracked, hidden or ignored-yet-importable file at the pinned ref and no git each refuse",
            "a cloned project whose .atlas.yaml points at a tree it ships, so the approved MCP entry runs its code",
        )
    )
    print("  ok    a pinned atlas root runs only as its own checkout at its pinned ref")
