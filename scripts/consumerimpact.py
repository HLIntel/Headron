"""Conservative Python and JavaScript/TypeScript import impact from a consumer's base commit.

Static imports find candidates, not all consumers: computed imports, aliases, data files and other
languages remain unresolved. A candidate only adds checks; it never closes a deletion obligation, so
JavaScript is scanned as text: an import written in a comment or a string costs an extra check, no more.
"""

import ast
import io
import json
import posixpath
import re
import subprocess
import tokenize
from pathlib import Path, PurePosixPath

from atlascore import atlas, parsed_python, walked


def _git(tree: Path, *args: str) -> bytes:
    return subprocess.run(["git", *args], cwd=tree, capture_output=True, check=True, timeout=30).stdout


def _names(path: str) -> set[str]:
    parts = list(PurePosixPath(path).with_suffix("").parts)
    if parts[-1] == "__init__":
        parts.pop()
    return {".".join(parts[i:]) for i in range(len(parts))}


def _imports(source: bytes) -> set[str] | None:
    found: set[str] = set()
    try:
        encoding, _ = tokenize.detect_encoding(io.BytesIO(source).readline)
        parsed = parsed_python(source.decode(encoding), "base file")
        if parsed is None:
            return None
        nodes = walked(parsed)
        for node in nodes:
            if isinstance(node, ast.Import):
                found.update(alias.name for alias in node.names)
            elif isinstance(node, ast.ImportFrom):
                module = node.module or ""
                if module:
                    found.add(module)
                found.update(".".join(filter(None, (module, alias.name))) for alias in node.names)
    except (SyntaxError, ValueError, UnicodeError):
        return None
    return found


def _base(tree: Path, base: str | None) -> tuple[str, list[str]] | None:
    """The merge-base commit and every path it holds, or None when there is no base to read."""
    default = (atlas().get("branch_policy") or {}).get("default_base") or "main"
    refs = (base,) if base else ("origin/HEAD", f"origin/{default}")
    commit = None
    for ref in refs:
        try:
            commit = _git(tree, "merge-base", str(ref), "HEAD").decode().strip()
            break
        except (subprocess.SubprocessError, OSError):
            continue
    if not commit:
        return None
    try:
        listed = _git(tree, "ls-tree", "-rz", "--name-only", commit)
    except (subprocess.SubprocessError, OSError):
        return None
    return commit, [p.decode("utf-8", "surrogateescape") for p in listed.split(b"\0") if p]


def python_dependents(tree: Path, deleted: list[str], base: str | None) -> tuple[list[str], bool]:
    """Return surviving candidates and whether every base Python file was inspected."""
    if not any(path.endswith(".py") for path in deleted):
        return [], True
    read = _base(tree, base)
    if not read:
        return [], False
    commit, listed = read
    try:
        paths = [p for p in listed if p.endswith(".py")]
        imports = {p: _imports(_git(tree, "show", f"{commit}:{p}")) for p in paths}
    except (subprocess.SubprocessError, OSError):
        return [], False
    complete = all(uses is not None for uses in imports.values())
    affected = set(deleted)
    while True:
        names = set().union(*(_names(path) for path in affected if path.endswith(".py")))
        added = {path for path, uses in imports.items() if path not in affected and uses is not None and uses & names}
        if not added:
            break
        affected.update(added)
    return sorted(path for path in affected - set(deleted) if (tree / path).is_file()), complete


_JS = (".js", ".jsx", ".mjs", ".cjs", ".ts", ".tsx", ".mts", ".cts", ".vue", ".svelte", ".astro")
_TYPED = {".js": (".ts", ".tsx"), ".jsx": (".tsx",), ".mjs": (".mts",), ".cjs": (".cts",)}
_GAP = r"(?:\s|/\*.*?\*/)*"
_STATIC = re.compile(rf"""\b(?:from|import){_GAP}(["'])([^"'\n]+)\1""", re.S)
_CALL = re.compile(rf"""(?<![.\w$])(?:import|require){_GAP}\({_GAP}(?:(["'`])([^"'`\n$]+)\1{_GAP}[,)])?""", re.S)
_ALIAS = ("#", "@/", "~/", "/")


def _specifiers(source: bytes) -> tuple[set[str], bool]:
    """Literal import specifiers, and False when a call names its module any other way."""
    text = source.decode("utf-8", "replace")
    found = {m.group(2) for m in _STATIC.finditer(text)}
    complete = True
    for call in _CALL.finditer(text):
        if call.group(2):
            found.add(call.group(2))
        else:
            complete = False
    return found, complete


def _targets(importer: str, specifier: str) -> set[str]:
    """Every file a relative specifier could name; resolution order is not guessed."""
    path = posixpath.normpath(posixpath.join(posixpath.dirname(importer), specifier.split("?")[0]))
    stem, suffix = posixpath.splitext(path)
    found = {path, *(path + ext for ext in _JS), *(stem + ext for ext in _TYPED.get(suffix, ()))}
    index = "index" if path == "." else f"{path}/index"
    return found | {index + ext for ext in _JS}


def javascript_dependents(tree: Path, deleted: list[str], base: str | None) -> tuple[list[str], bool]:
    """Return surviving candidates and whether every base JavaScript or TypeScript import was read."""
    if not any(path.endswith(_JS) for path in deleted):
        return [], True
    read = _base(tree, base)
    if not read:
        return [], False
    commit, listed = read
    try:
        sources = {p: _git(tree, "show", f"{commit}:{p}") for p in listed if p.endswith(_JS)}
        configs = [p for p in listed if PurePosixPath(p).name.startswith(("tsconfig", "jsconfig"))]
        aliased = any(re.search(rb'"(?:paths|baseUrl)"', _git(tree, "show", f"{commit}:{p}")) for p in configs)
        own = set()
        for p in listed:
            if PurePosixPath(p).name == "package.json":
                manifest = json.loads(_git(tree, "show", f"{commit}:{p}"))
                name = manifest.get("name") if isinstance(manifest, dict) else None
                if not isinstance(name, str | None):
                    return [], False  # a name of another type hides which imports are the package's own
                own.add(name)
    except (subprocess.SubprocessError, OSError, ValueError, RecursionError):
        return [], False
    complete = not aliased
    uses: dict[str, set[str]] = {}
    for path, source in sources.items():
        specifiers, read_all = _specifiers(source)
        uses[path] = set()
        complete = complete and read_all
        for specifier in specifiers:
            if specifier in (".", "..") or specifier.startswith(("./", "../")):
                uses[path] |= _targets(path, specifier)
            elif specifier.startswith(_ALIAS) or any(
                name and (specifier == name or specifier.startswith(f"{name}/")) for name in own
            ):
                complete = False
    affected = set(deleted)
    while True:
        added = {path for path, targets in uses.items() if path not in affected and targets & affected}
        if not added:
            break
        affected.update(added)
    return sorted(path for path in affected - set(deleted) if (tree / path).is_file()), complete


def dependents(tree: Path, deleted: list[str], base: str | None) -> tuple[list[str], bool]:
    """Candidates from every language read here; complete only when each reader was."""
    python, python_read = python_dependents(tree, deleted, base)
    script, script_read = javascript_dependents(tree, deleted, base)
    return sorted({*python, *script}), python_read and script_read
