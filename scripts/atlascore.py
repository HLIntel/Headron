#!/usr/bin/env python3
"""Atlas primitives: the declared lists, the file readers and the router.

WHY THIS IS SEPARATE (1.3.0). scripts/atlas.py crossed its own MAX_CODE_LINES cap while gaining
machine-readable output, and the answer to a file hitting its cap is to split it by concern, not
to raise the cap on the guard that caught it. The file readers and parsers are atlasparse.py and the git
readers atlasgit.py, both re-exported here. The arrows point one way: this module reads atlas.yaml and
the tree and knows nothing about the contract; atlasgen.py generates documents from it; atlas.py enforces the contract and owns the CLI.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import os
import re
import subprocess
import sys
from functools import lru_cache
from pathlib import Path
from typing import Any, NoReturn

import yaml


def refuse_below_floor(missing: str) -> NoReturn:
    """Below pyproject's requires-python floor the primitives are NOT RUN (exit 2), never a crash read as a broken
    contract: agents ran these scripts as a bare `python3` resolving to a 3.9 system interpreter, and the traceback
    named a missing module (tomllib, 3.11), not the interpreter (an_interpreter_below_the_declared_floor)."""
    print(
        f"NOT RUN: Headron needs Python >=3.11 (pyproject.toml requires-python); {sys.version.split()[0]} at "
        f"{sys.executable} has no {missing}. Run `uv run --frozen --extra crosscheck python {sys.argv[0] or 'scripts/atlas.py'}` or the launcher.",
        file=sys.stderr,
    )
    raise SystemExit(2)


try:
    import tomllib  # noqa: E402, F401 — asked here, after the refusal it needs, so a 3.9 interpreter is named, not crashed
except ModuleNotFoundError:
    refuse_below_floor("tomllib")


# THE TWO PARTS BELOW THE CONTRACT, each named once here so all the modules that read them through atlascore keep one
# import. A part imports nothing from this module, so the arrow cannot turn into a cycle.
import atlasgit  # noqa: E402
import atlasparse  # noqa: E402
from atlasgit import changed_paths as changed_paths  # noqa: E402
from atlasgit import diff_names as diff_names  # noqa: E402
from atlasgit import git_run as git_run  # noqa: E402
from atlasgit import worktree as worktree  # noqa: E402
from atlasparse import StrictLoader as StrictLoader  # noqa: E402
from atlasparse import nodes_of as nodes_of  # noqa: E402
from atlasparse import parse_jsonc as parse_jsonc  # noqa: E402
from atlasparse import parsed_python as parsed_python  # noqa: E402
from atlasparse import portable_yaml as portable_yaml  # noqa: E402
from atlasparse import python_refusal as python_refusal  # noqa: E402
from atlasparse import settled_after as settled_after  # noqa: E402
from atlasparse import strict_yaml as strict_yaml  # noqa: E402
from atlasparse import text_of as text_of  # noqa: E402
from atlasparse import walked as walked  # noqa: E402


# ROOT, resolved for the four ways this code runs.
#
# Normally it is the repository above this file. Three other cases are real and all were found by trying: a FROZEN build
# (ClusterFuzzLite compiles the fuzz target with PyInstaller, where __file__ points into a temporary extraction
# directory and the data files travel in the bundle), a VENDORED copy where the caller says where the tree is, and a
# WORKTREE or second checkout where this file itself lives in a different tree than a global HEADRON_ROOT names.
# The fourth case is why the env override does not win unconditionally: a global export (a shell profile set once)
# hijacked every worktree's check, and a clean checkout was judged against another tree's bytes — update drift by
# environment. So when THIS file's own tree holds atlas.yaml, that tree is the atlas; the override answers only
# when the code runs from outside a checkout (installed copy, vendored copy, frozen build).
def _root() -> Path:
    here = Path(__file__).resolve().parents[1]
    if (here / "atlas.yaml").is_file():
        return here
    for name in ("HEADRON_ROOT", "CODE_DEVELOPMENT_ROOT"):  # the old name: deprecated, still read
        candidate = os.environ.get(name)
        if candidate and (Path(candidate) / "atlas.yaml").is_file():
            return Path(candidate)
    frozen: str | None = getattr(sys, "_MEIPASS", None)
    return Path(frozen) if frozen else here


ROOT = _root()


def headron_home() -> Path:
    """Headron's own state on this machine: HEADRON_HOME, else ~/.headron. Every store lives under it, so a test that
    moves it moves them all, and no companion app's folder is a headron path."""
    return Path(os.environ.get("HEADRON_HOME") or Path.home() / ".headron")


def toolchain() -> dict[str, str]:
    """The declared toolchain pins — one home in atlas.yaml/toolchain, read by every gate that enforces one.

    A version typed beside its own gate drifts the day the declaration moves (measured: three files
    carried 0.12.21 and one carried the older pin, and only the gate that ran noticed)."""
    pins = atlas().get("toolchain") or {}
    if (
        not isinstance(pins, dict)
        or not pins
        or not all(isinstance(v, str) and re.fullmatch(r"\d+(\.\d+)*", v) for v in pins.values())
    ):
        raise SystemExit("atlas.yaml/toolchain is missing or malformed; the pins are declared there once")
    return pins


def read(path: str) -> str:
    return text_of(ROOT / path)


def read_jsonc(path: str) -> Any:
    """JSONC from a file. The parsing lives in `parse_jsonc` so it can be FUZZED without a file."""
    return parse_jsonc(text_of(ROOT / path))


# What an agent asks at every step: these answer from the kept parse. A command that judges a tree parses it.
ANSWERS = frozenset(
    ("-V", "--version", "port", "route", "gate", "find", "plan", "failures", "successes", "shell", "intake")
)


def _slot(argv: list[str]) -> Path | None:
    """Where this process keeps its parsed contract, or None: only the CLI, and only for a command that answers.

    Read from the process's own argv, so a test, a hook script or a child of a judging command never has one."""
    if Path(argv[0]).stem not in ("headron", "atlas_cli", "atlas") or argv[1:2] == [] or argv[1] not in ANSWERS:
        return None
    one_of_16 = hashlib.sha256(os.fsencode(ROOT)).hexdigest()[0]  # so worktrees never pile up
    return Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache", "headron", f"policy-{one_of_16}.json")


def _kept_parse(source: str, slot: Path) -> Any:
    """atlas.yaml as strict_yaml parses it, kept as JSON in `slot`. MEASURED: 25 ms of YAML against 1 ms of JSON,
    in every call an agent's hook makes. The seal covers the TEXT, the parser file, PyYAML's version and the answer, so a
    changed policy or parser, or half a write, is parsed again; only a parse JSON gives back exactly is kept, and a
    slot that cannot be used costs a parse. No new trust: whoever can write `slot` can write the bytecode beside it."""
    made_from = b"\0".join((yaml.__version__.encode(), Path(atlasparse.__file__).read_bytes(), source.encode()))

    def seal(body: bytes) -> bytes:
        return hashlib.sha256(made_from + b"\0" + body).hexdigest().encode()

    with contextlib.suppress(OSError):
        kept = slot.read_bytes()
        if kept[:64] == seal(kept[64:]):
            return json.loads(kept[64:])
    data = strict_yaml(source, "atlas.yaml")
    with contextlib.suppress(OSError, TypeError, ValueError):  # TypeError: a value JSON has no word for, a date
        body = json.dumps(data).encode()
        if repr(json.loads(body)) == repr(data):
            slot.parent.mkdir(parents=True, exist_ok=True)
            slot.write_bytes(seal(body) + body)
    return data


class _AtlasLoader:
    @staticmethod
    @lru_cache(maxsize=1)
    def _parse(source: str) -> dict:
        slot = _slot(sys.argv)
        data = _kept_parse(source, slot) if slot else strict_yaml(source, "atlas.yaml")
        if not isinstance(data, dict):
            raise SystemExit("atlas.yaml did not parse to a mapping")
        return data

    def __call__(self) -> dict:
        return self._parse(read("atlas.yaml"))

    def cache_clear(self) -> None:
        self._parse.cache_clear()


atlas = _AtlasLoader()


def routes() -> dict[str, str]:
    table = atlas().get("artifact_routes")
    if not isinstance(table, dict) or not table:
        raise SystemExit("atlas.yaml/artifact_routes missing or empty")
    return {str(k).lower(): str(v) for k, v in table.items()}


def project_manifests() -> dict[str, str]:
    """Filenames that name their pack; their extensions are shared by every other tool's config."""
    return {str(k): str(v) for k, v in (atlas().get("project_manifests") or {}).items()}


def route_targets() -> list[str]:
    return sorted(set(routes().values()) | set(project_manifests().values()))


def interpreter_named(first_line: str) -> str:
    """The interpreter a first line NAMES — `#!/bin/zsh` and `#!/usr/bin/env -S zsh -f` are both "zsh" — or ""."""
    words = first_line[2:].split() if first_line.startswith("#!") else []
    if words and Path(words[0]).name == "env":
        words = [w for w in words[1:] if not w.startswith("-")]
    return Path(words[0]).name if words else ""


def shebang_dialect(path_value: str) -> tuple[str, dict]:
    """(interpreter, its atlas.yaml/routing_policy/shebang_dialects row), or ("", {}) when no row names it.

    A SUFFIX NAMES A FAMILY; THE SHEBANG NAMES WHO RUNS IT (3.43.0). The first fix taught only the
    enforcement step, so `headron gate` and the edit hook kept printing `bash -n` for a `.sh` under
    `#!/bin/zsh` — a gate that could never pass on correct zsh. One reader now serves the router, every
    gate record and the parse check, so no caller can read the suffix alone again.
    """
    path = Path(path_value)
    try:  # the grammar fuzzer found exists() raising on a name too long to stat, open() on a NUL byte
        if not path.is_absolute() and not path.exists():
            path = ROOT / path
        with path.open("rb") as handle:
            first = handle.read(256).split(b"\n", 1)[0].decode("utf-8", "replace")
    except (OSError, ValueError):
        return "", {}
    name = interpreter_named(first)
    row = ((atlas().get("routing_policy") or {}).get("shebang_dialects") or {}).get(name) if name else None
    return (name, row) if isinstance(row, dict) else ("", {})


def _inside(path: Path) -> bool:
    try:
        path.resolve().relative_to(resolved_once(ROOT))
    except ValueError:
        return False
    return True


def _pack_directory(path: Path) -> str | None:
    """The pack whose directory holds `path`, nested first, or None — only for paths in this repository."""
    if not _inside(path):
        return None
    parts = path.resolve().relative_to(resolved_once(ROOT)).parts
    if "languages" not in parts:
        return None
    i = parts.index("languages")
    for depth in (2, 1):
        candidate = "/".join(parts[i + 1 : i + 1 + depth])
        if candidate and (ROOT / "languages" / candidate / "README.md").exists():
            return candidate
    return None


# ONE PACK, ONE DOCUMENT. The operating card was a second file beside each guide; it is now the
# `## Operating card` section of the guide, so a pack is README.md + tools.yaml. The wire key stays
# `operating_card`; its value is the guide with this anchor.
OPERATING_CARD_HEADING = "## Operating card"


def operating_card(route: str) -> str | None:
    """The card section of a pack's guide, or None when the guide or the section is missing."""
    path = ROOT / "languages" / route / "README.md"
    if not path.is_file():
        return None
    m = re.search(rf"^{re.escape(OPERATING_CARD_HEADING)}\n(.*?)(?=^## |\Z)", text_of(path), re.S | re.M)
    return m.group(1) if m else None


def route_with_evidence(path_value: str) -> tuple[str | None, str, str]:
    """(route, the precedence rule that decided it, the evidence for that decision).

    A router that answers only "python" makes an explicit match and a lucky guess look
    identical. The rule NAMES come from atlas.yaml/routing_policy/precedence, so a route
    cannot report a confidence this repository never declared.

    The directory rule applies only to paths INSIDE this repository: an unrelated
    /tmp/x/languages/go/y.txt used to route to go because a distant segment matched.
    """
    declared = [str(p) for p in (atlas().get("routing_policy") or {}).get("precedence") or []]

    def named(rule: str) -> str:
        return rule if rule in declared else f"{rule} (NOT declared in routing_policy.precedence)"

    interpreter, dialect = shebang_dialect(path_value)
    if dialect.get("route"):
        return (
            str(dialect["route"]),
            named("shebang_interpreter"),
            f"#!{interpreter} in atlas.yaml/routing_policy/shebang_dialects",
        )
    path = Path(path_value)
    # THE FILENAME BEFORE THE SUFFIX (3.54.0): once .toml and .json routed, a suffix-first lookup took
    # wrangler.toml from cloudflare. An exact filename is the narrower claim, so it decides first.
    manifest = project_manifests().get(path.name)
    if manifest:
        return manifest, named("project_manifest"), f"{path.name} in atlas.yaml/project_manifests"
    suffix = path.suffix.lower()
    language = routes().get(suffix)
    # A DOCUMENT IN A PACK IS THE PACK'S (3.54.0): once .md routed, languages/go/README.md answered
    # markdown and a pack stopped routing to itself. A route listed in routing_policy.document_routes
    # yields to the pack directory; a SOURCE suffix still wins over it, as declared.
    documents = (atlas().get("routing_policy") or {}).get("document_routes") or []
    if language and language not in documents:
        return language, named("artifact_extension"), f"{suffix} in atlas.yaml/artifact_routes"
    pack = _pack_directory(path)
    if pack:
        return pack, named("language_directory"), f"languages/{pack}/README.md exists"
    if language:
        return language, named("artifact_extension"), f"{suffix} in atlas.yaml/artifact_routes"
    return None, "none", f"no routed extension ({suffix or 'none'}) and no language pack in the path"


def route_for(path_value: str) -> str | None:
    return route_with_evidence(path_value)[0]


def label_for(language: str) -> str:
    return "lang/" + language.split("/")[-1]


def known_labels() -> set[str]:
    """A malformed catalog must be REPORTED, not raised: the contract's job is to
    name what is wrong, and a traceback names only where it gave up."""
    try:
        data = json.loads(read("config/github-labels.json"))
    except ValueError:
        return set()
    found: set[str] = set()

    def walk(node: object) -> None:
        if isinstance(node, str):
            found.add(node)
        elif isinstance(node, dict):
            for v in node.values():
                walk(v)
        elif isinstance(node, list):
            for v in node:
                walk(v)

    walk(data.get("namespaces", data))
    return found


@lru_cache(maxsize=1)
def _git_index() -> Path | None:
    try:
        out = subprocess.check_output(  # an installed copy has no repository, and None is that answer: git's
            ["git", "rev-parse", "--git-path", "index"], cwd=ROOT, timeout=600, stderr=subprocess.DEVNULL
        )  # "fatal: not a git repository" read as Headron failing
    except (subprocess.CalledProcessError, FileNotFoundError):
        return None
    found = Path(out.decode().strip())
    return found if found.is_absolute() else ROOT / found


def _subtree_prefixes(tree: Path) -> tuple[str, ...]:
    """The folders of THIS tree that hold another project under its own checks: atlas.yaml/subtrees, none when absent.
    Only ROOT has them; another tree's listing is never trimmed by this atlas. An atlas that cannot be read trims
    nothing, so the parse check still sees every file and reports the broken one."""
    if resolved_once(Path(tree)) != resolved_once(ROOT):
        return ()
    try:
        held = atlas().get("subtrees") or {}
    except SystemExit:
        return ()
    return tuple(f"{name.strip('/')}/" for name in held)


def ls_files(
    tree: Path, *pathspec: str, flags: tuple[str, ...] = (), env: dict | None = None, timeout: float = 600
) -> list[str]:
    """atlasgit.ls_files without a subtree's files: no check of this contract reads another project's tree."""
    found = atlasgit.ls_files(tree, *pathspec, flags=flags, env=env, timeout=timeout)
    held = _subtree_prefixes(tree)
    return [name for name in found if not name.startswith(held)] if held else found


def files_under(root: Path) -> list[Path]:
    """atlasgit.files_under without a subtree's files, for the same reason."""
    found, held = atlasgit.files_under(root), _subtree_prefixes(root)
    return [path for path in found if not rel(path, root).startswith(held)] if held else found


_TRACKED: dict[tuple[int, int], list[Path]] = {}


def tracked() -> list[Path]:
    """Every tracked path. KEYED ON THE GIT INDEX'S mtime and size, the file that changes exactly
    when the tracked set can: `git ls-files` spawned 33 times per check() at 2.27.0. Editing a
    tracked file's CONTENT does not touch the index, and that is correct — the set is unchanged."""
    index = _git_index()
    try:
        stamp = index.stat() if index else None
    except OSError:
        stamp = None
    key = (stamp.st_mtime_ns, stamp.st_size) if stamp else None
    if key and key in _TRACKED:
        return list(_TRACKED[key])
    try:
        found = [ROOT / p for p in ls_files(ROOT)]
    except (SystemExit, FileNotFoundError):
        return files_under(ROOT)
    if key:
        _TRACKED.clear()
        _TRACKED[key] = found
    return list(found)


def resolved_once(root: Path) -> Path:
    """Resolve at use time because a symlink can change during a session."""
    return root.resolve()


def rel(path: Path, root: Path = ROOT) -> str:
    # String slice, not Path.relative_to: thousands of calls per check, and every planted case runs a check.
    real, base = os.path.realpath(path), str(resolved_once(root))
    if os.sep == "/" and real.startswith(base + os.sep):
        return real[len(base) + 1 :]
    return Path(real).relative_to(base).as_posix()


def within_root(path: Path, root: Path = ROOT) -> bool:
    """Is `path` inside `root`? The predicate `rel()` raises on — so a caller that would DROP a
    declaration on ValueError asks this first and reports the mismatch, rather than manufacturing a
    phantom 'resolves to no file' for every row a misdirected root hides."""
    try:
        path.resolve().relative_to(resolved_once(root))
        return True
    except ValueError:
        return False


def root_coherence_error() -> str | None:
    """The ONE error a misdirected ROOT earns, instead of one per declaration it hides.

    THE CASE: `HEADRON_ROOT` pointed at one checkout while the interpreter imported this
    module from ANOTHER, so every invariant's `__code__.co_filename` lay outside ROOT. `rel()` raised,
    the edge loop's `except ValueError: continue` swallowed it, and the check printed 132 'resolves to
    no file' findings for ONE environment mismatch. A guard that reads `__file__` must first prove the
    code it reads was loaded from the tree it checks — `a_check_proven_on_one_shape_of_input` at the
    root, and `a_guard_that_crashes_on_another_guards_input`'s sibling: a guard that is SILENT on a
    shape it does not own invents findings on the one it does. Here `atlascore.__file__` is the witness:
    if the atlas CORE was loaded from outside ROOT, nothing it resolves can be trusted."""
    if within_root(Path(__file__)):
        return None
    return (
        f"root incoherence: atlascore was loaded from {__file__}, which is outside ROOT "
        f"({ROOT}); the atlas read and the code run are different trees. Point HEADRON_ROOT at "
        "this checkout (or unset it to use the checkout above scripts/) — re-run, do not read the "
        "per-declaration findings this mismatch produces"
    )
