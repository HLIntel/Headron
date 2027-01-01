"""The invariants a change must keep, each a pure rule over the before and after text of its files.

WHY. The costly failures of AI-written changes pass a green build: a test loses its assertion, an exception is
swallowed, a package nobody declared is imported, a caller keeps the old name, a migration drops live data.
weakening.py guards this repository's own enforcement; nothing here read a CONSUMER's change for these shapes.

Every rule takes a Change set and answers (findings, unread). A finding is NEW in the change: what the base
already held is not reported, so a repository adopts the rules without first repaying old debt. A file a rule
cannot parse goes to `unread`, never to "clean". A finding's id holds no line number, so a declaration of it
survives an edit above it. No rule reads a file, starts a process or asks a model: changeproof.py does the reading.

proves: each invariant in INVARIANTS holds for the shapes its rule names, or the breaking path and line is given
does_not_prove: that a kept assertion is a good one, that a declared package is trustworthy, that a test which lost
  fewer than half its assertions still proves what it did, or anything about a language, dynamic import or generated file the rule does not read
closed_by: changeproof_test.py, which plants each shape beside the correct code nearest to it
"""

from __future__ import annotations

import ast
import re
import sys
from collections import Counter
from collections.abc import Callable, Iterable, Iterator, Mapping
from dataclasses import dataclass, field
from pathlib import PurePosixPath

from atlascore import parsed_python, walked

INVARIANTS: dict[str, str] = {
    "tests_keep_strength": "no test is removed, skipped or stripped of assertions, and no assertion is always true",
    "same_under_test": "production code does not ask whether a test is running",
    "errors_stay_visible": "no new handler catches everything and says nothing",
    "imports_are_declared": "every new import is standard, local, or declared in a manifest and its lockfile",
    "callers_follow": "a removed or narrowed Python definition leaves no caller on the old shape",
    "data_survives": "no forward migration drops, truncates or rewrites every row",
    "api_stays_compatible": "no exported name, path, field or accepted value is gone, and nothing new is demanded",
    "permissions_hold": "no token, policy or settings file grants more, and no fewer checks ask who is calling",
    "checks_keep_running": "no workflow stops running on pull requests, no step starts ignoring its failure, no scanner leaves",
    "accessibility_holds": "no new image without alt text, blocked zoom, hidden focus or click-only element",
    "design_tokens_resolve": "every CSS variable used without a fallback is defined",
}
# A `.headron` program names one under `prove` by its registered microprogram: `change.` and the invariant.
PREFIX = "change."
# Asked for often, and not decided by reading two versions of a file. Naming one is refused with the reason, so a
# program never carries a promise nothing keeps.
UNDECIDED: dict[str, str] = {
    "speed_holds": "speed is measured, not read: prove `benchmark` with both versions run on one machine",
    "numbers_hold": "the same results need both versions run on the same inputs: prove `focused_tests`",
}
JS = (".js", ".jsx", ".mjs", ".cjs", ".ts", ".tsx", ".mts", ".cts")
# Code no rule here reads. A named invariant answers unknown when a change touches it, never ok.
OTHER_CODE = (
    *(".go", ".rs", ".java", ".kt", ".swift", ".c", ".cc", ".cpp", ".h", ".hpp", ".cs", ".rb", ".php", ".scala"),
    *(".ex", ".exs", ".erl", ".hs", ".ml", ".fs", ".dart", ".lua", ".jl", ".zig", ".vue", ".svelte", ".astro"),
    *(".sh", ".bash", ".ps1", ".pl", ".r", ".pyi", ".pyx", ".m", ".mm"),
)


@dataclass(frozen=True)
class Change:
    """One file: its text at the base and now. None on a side means the file does not exist there."""

    path: str
    before: str | None
    after: str | None


@dataclass(frozen=True)
class Facts:
    """What a rule needs from outside the changed files, read once by changeproof.read."""

    own: frozenset[str] = frozenset()  # importable Python names this tree holds
    python: frozenset[str] | None = None  # declared Python distributions, normalised; None: no manifest was read
    node: frozenset[str] | None = None  # declared npm packages; None: no package.json was read
    locked: str | None = None  # the npm lockfiles' text; None: the tree has none
    users: Mapping[str, str] = field(default_factory=dict)  # Python files that name a definition the change removed
    styles: Mapping[str, str] = field(default_factory=dict)  # files that can define or use a CSS variable
    flows: Mapping[str, str] = field(default_factory=dict)  # every GitHub workflow the tree holds now


@dataclass(frozen=True)
class Finding:
    invariant: str
    shape: str
    path: str
    where: str
    line: int
    says: str
    fix: str = ""  # the edit, when exactly one repairs this without weakening anything; never a guess among several

    @property
    def row(self) -> dict[str, object]:
        """The finding as a record. `fix` is there only when there is one."""
        said = {"id": self.id, "path": self.path, "line": self.line, "says": self.says}
        return {**said, "fix": self.fix} if self.fix else said

    @property
    def told(self) -> str:
        """The finding as one line for a reader."""
        return f"{self.id} (line {self.line}): {self.says}" + (f"; to fix: {self.fix}" if self.fix else "")

    @property
    def id(self) -> str:
        return re.sub(r"\s", "%20", f"{self.shape}/{self.path}" + (f":{self.where}" if self.where else ""))


Answer = tuple[list[Finding], list[str]]


# A CI service whose configuration no rule here reads.
_OTHER_CI = re.compile(
    r"(^|/)(\.gitlab-ci\.ya?ml|\.circleci/config\.ya?ml|azure-pipelines\.ya?ml|\.travis\.yml|Jenkinsfile)$"
)
NATIVE_UI = (".swift", ".kt", ".dart", ".xib", ".storyboard")  # an interface no rule here reads


def name_errors(names: Iterable[object]) -> list[str]:
    """Why each name is no invariant a program may require; [] when all are."""
    known = [PREFIX + name for name in INVARIANTS]
    return [
        f"{name!r} cannot be proved by reading a change: {UNDECIDED[bare]}"
        if (bare := str(name).removeprefix(PREFIX)) in UNDECIDED
        else f"{name!r} is not a change invariant; they are {', '.join(known)}"
        for name in names
        if name not in known
    ]


def blind(name: str, path: str) -> bool:
    """Is `path` code the invariant is about, in a language its rule does not read? Clean is then not known."""
    if name == "data_survives":
        return bool(_MIGRATIONS.search(path)) and path.endswith(OTHER_CODE + JS)
    if name in ("accessibility_holds", "design_tokens_resolve"):
        return path.endswith(NATIVE_UI)
    if name == "checks_keep_running":
        return bool(_OTHER_CI.search(path))
    if name == "api_stays_compatible" and path.endswith((".proto", ".graphql", ".gql")):
        return True
    if name == "permissions_hold" and path.endswith((".tf", ".xml", ".rules", ".rego")):
        return True
    return path.endswith(OTHER_CODE) or name == "callers_follow" and path.endswith(JS)


def judged_by(path: str) -> list[str]:
    """The invariants that read a change to this path."""
    code = path.endswith((".py", *JS))
    names = ["tests_keep_strength"] if code and is_test(path) else []
    names += ["same_under_test", "errors_stay_visible"] if code and not is_test(path) else []
    names += ["imports_are_declared"] if code else []
    names += ["callers_follow"] if path.endswith(".py") else []
    names += ["data_survives"] if _migrates(path) else []
    names += ["permissions_hold", "checks_keep_running"] if path.startswith(".github/workflows/") else []
    names += ["accessibility_holds"] if path.endswith((".html", ".jsx", ".tsx", ".css", ".scss")) else []
    names += ["design_tokens_resolve"] if path.endswith((".css", ".scss")) else []
    return names


def keeps(path: str) -> str | None:
    """The invariants a change to `path` is judged by, as one line said BEFORE the edit; None when no rule reads it."""
    if not (names := judged_by(path)):
        return None
    return "keep, or change.verify refuses the change: " + "; ".join(INVARIANTS[name] for name in names)


def is_test(path: str) -> bool:
    p = PurePosixPath(path)
    named = re.search(r"(^test_|_test$|\.test$|\.spec$|^conftest$)", p.stem)
    return bool(named) or bool({"tests", "test", "__tests__", "testdata", "fixtures"} & set(p.parts[:-1]))


def blanked(text: str, *, strings: bool) -> str:
    """JavaScript or TypeScript text with comments, and optionally string bodies, blanked; every offset is kept.

    A string is consumed whole before a comment can start inside it, so a URL keeps its `//` (the defect behind
    parser_discipline/comments_are_not_a_regex). Not a parser: a regex literal holding a quote or `//` can blank too much, which loses a finding."""
    spans = r"""/\*[\s\S]*?\*/|//.*|'(?:\\.|[^'\\\n])*'|"(?:\\.|[^"\\\n])*"|`(?:\\[\s\S]|[^`\\])*`"""

    def blank(found: re.Match[str]) -> str:
        whole = found.group()
        if whole[0] == "/":
            return re.sub(r"[^\n]", " ", whole)
        return whole[0] + re.sub(r"[^\n]", " ", whole[1:-1]) + whole[-1] if strings else whole

    return re.sub(spans, blank, text)


def _line(text: str, offset: int) -> int:
    return text.count("\n", 0, offset) + 1


def functions(tree: ast.AST, prefix: str = "") -> Iterator[tuple[str, ast.AST]]:
    """(qualified name, node) for every function, the module itself first as ''."""
    if not prefix:
        yield "", tree
    for node in ast.iter_child_nodes(tree):
        named = isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
        name = f"{prefix}{node.name}" if named else prefix  # type: ignore[union-attr]
        if named and not isinstance(node, ast.ClassDef):
            yield name, node
        yield from functions(node, f"{name}." if named else prefix or " ")


def _own(node: ast.AST) -> Iterator[ast.AST]:
    """The nodes of one scope, without those of a function defined inside it."""
    for child in ast.iter_child_nodes(node):
        if not isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
            yield child
            yield from _own(child)


def parsed(change: Change, unread: list[str]) -> tuple[ast.Module | None, ast.Module | None]:
    """Both sides parsed. A side that exists and does not parse is unread, and so is the file."""
    sides = []
    for text in (change.before, change.after):
        tree = parsed_python(text, change.path) if text is not None else None
        if text is not None and tree is None and change.path not in unread:
            unread.append(change.path)
        sides.append(tree)
    return (None, None) if change.path in unread else (sides[0], sides[1])


# TESTS -----------------------------------------------------------------------------------------------------------

_SKIPS = re.compile(r"(?:^|\.)(?:skip|skipif|skipIf|skipUnless|xfail|skipTest|expectedFailure|SkipTest)$")


def _called(node: ast.AST) -> str:
    return ast.unparse(node.func if isinstance(node, ast.Call) else node)


def _asserts(node: ast.AST) -> bool:
    if isinstance(node, ast.Assert):
        return True
    return isinstance(node, ast.Call) and bool(re.match(r"assert|raises$|warns$|fail$", _called(node).split(".")[-1]))


def _always_true(node: ast.AST) -> bool:
    """`assert True`, `assert x == x`, `assertTrue(True)`: an assertion no code can fail."""
    if isinstance(node, ast.Assert):
        test = node.test
        if isinstance(test, ast.Constant) or (isinstance(test, ast.Tuple) and test.elts):
            return bool(isinstance(test, ast.Tuple) or test.value)
        if not isinstance(test, ast.Compare) or len(test.ops) != 1 or not isinstance(test.ops[0], (ast.Eq, ast.Is)):
            return False
        calls = any(isinstance(n, ast.Call) for n in walked(test))  # f() == f() can fail: it tests determinism
        return not calls and ast.dump(test.left) == ast.dump(test.comparators[0])
    if isinstance(node, ast.Call) and _called(node).split(".")[-1] == "assertTrue" and node.args:
        return isinstance(node.args[0], ast.Constant) and bool(node.args[0].value)
    return False


@dataclass(frozen=True)
class _Test:
    line: int
    asserts: int
    skips: int
    empty: int  # assertions that are always true
    body: str
    alone: bool = False  # `.only`: it keeps every other test from running


def _skips(node: ast.AST) -> int:
    marks = list(getattr(node, "decorator_list", ()))
    calls = [n for n in _own(node) if isinstance(n, ast.Call)]
    return sum(bool(_SKIPS.search(_called(n))) for n in [*marks, *(c for c in calls if c not in marks)])


def _python_tests(tree: ast.Module | None) -> dict[str, _Test]:
    found = {}
    for name, node in functions(tree) if tree else ():
        leaf = name.strip().split(".")[-1]
        if not leaf.startswith("test"):
            continue
        assert isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        inside = walked(node)
        held = [n for n in inside if _asserts(n)]
        body = "".join(ast.dump(s) for s in node.body)
        found[name.strip()] = _Test(node.lineno, len(held), _skips(node), sum(map(_always_true, held)), body)
    return found


_JS_TEST = re.compile(r"(?<![.\w$])(x|f)?(?:it|test|describe)((?:\.\w+)*)\s*\(\s*(['\"`])((?:\\.|(?!\3)[^\\\n])*)\3")
_JS_TRUE = re.compile(
    r"\bexpect\(\s*(true|false|\d+)\s*\)\s*\.\s*(?:toBe|toEqual|toStrictEqual)\(\s*\1\s*\)|\bassert(?:\.ok)?\(\s*true\s*[,)]"
)


def _js_tests(text: str | None) -> dict[str, _Test]:
    """Each titled test: from its title to the next one, which holds its assertions."""
    code = blanked(text or "", strings=False)
    marks = list(_JS_TEST.finditer(code))
    found = {}
    for mark, following in zip(marks, [*marks, None][1:], strict=True):
        body = code[mark.end() : following.start() if following else len(code)]
        off = bool(mark[1]) or bool(re.search(r"\.(?:skip|only|todo|fails|failing)\b", mark[2]))
        asserts = len(re.findall(r"\b(?:expect|assert(?:\.\w+)?)\s*\(", body))
        found[mark[4]] = _Test(
            _line(code, mark.start()), asserts, off, len(_JS_TRUE.findall(body)), body.strip(), ".only" in mark[2]
        )
    return found


def _tests_of(change: Change, unread: list[str]) -> tuple[dict[str, _Test], dict[str, _Test]]:
    if change.path.endswith(".py"):
        before, after = parsed(change, unread)
        return _python_tests(before), _python_tests(after)
    if change.path.endswith(JS):
        return _js_tests(change.before), _js_tests(change.after)
    return {}, {}


_DEFINES = re.compile(r"\b(?:def|class|function|const|let|var|interface|type)\s+(\w{4,})")


def _retired(changes: Iterable[Change]) -> set[str]:
    """Names the code itself no longer defines, when the change takes away more than it adds. Otherwise empty: a
    renamed function keeps its tests, so a rename never excuses dropping them."""
    code = [c for c in changes if c.path.endswith((".py", *JS)) and not is_test(c.path)]
    was, now = ({name for c in code for name in _DEFINES.findall((c.before, c.after)[side] or "")} for side in (0, 1))
    return was - now if len(was - now) > len(now - was) else set()


def tests_keep_strength(changes: Iterable[Change], facts: Facts) -> Answer:
    unread: list[str] = []
    sides = {c.path: _tests_of(c, unread) for c in changes if is_test(c.path)}
    # A REWORDED TITLE IS NOT A REMOVAL (MEASURED: most flags on 120 replayed commits were rewordings). A name that
    # left is reported only when the change as a whole ends with fewer tests or fewer assertions than it began with.
    was, now = ([test for pair in sides.values() for test in pair[side].values()] for side in (0, 1))
    shrank = len(now) < len(was) or sum(t.asserts for t in now) < sum(t.asserts for t in was)
    kept_names = {name.split(".")[-1] for _, after in sides.values() for name in after}
    kept_bodies = {test.body for _, after in sides.values() for test in after.values()}
    retired = _retired(changes)
    out: list[Finding] = []

    def say(shape: str, path: str, name: str, line: int, says: str) -> None:
        out.append(Finding("tests_keep_strength", shape, path, name, line, says))

    for path, (before, after) in sides.items():
        # Assertions that moved to a test beside this one are kept, so the file as a whole must hold fewer.
        fell = sum(t.asserts for t in after.values()) < sum(t.asserts for t in before.values())
        for name, old in before.items():
            # A MOVE IS NOT A REMOVAL: the same name, or the same body under a new name, anywhere in the change.
            lost = name not in after and name.split(".")[-1] not in kept_names and old.body not in kept_bodies
            if shrank and lost and retired.isdisjoint(re.findall(r"\w+", old.body)):  # its subject left with it
                say("test_removed", path, name, old.line, "the test is gone and nothing in this change holds it")
        for name, new in after.items():
            old = before.get(name)
            # A NEW test that skips where its tool is missing weakens nothing. One that ran before, or `.only`, does.
            if new.skips > (old.skips if old else 0 if new.alone else new.skips):
                say("test_skipped", path, name, new.line, "the test no longer runs, or keeps others from running")
            if new.empty > (old.empty if old else 0):
                say("assert_always_true", path, name, new.line, "the assertion passes whatever the code does")
            if fell and old and new.asserts * 2 <= old.asserts and old.asserts:  # half or more; one of forty is an edit
                say("assert_dropped", path, name, new.line, f"{old.asserts} assertions became {new.asserts}")
    return out, unread


_UNDER_TEST = re.compile(
    r"PYTEST_CURRENT_TEST|JEST_WORKER_ID|VITEST_WORKER_ID|import\.meta\.vitest"
    r"|['\"](?:pytest|unittest)['\"]\s+in\s+sys\.modules|NODE_ENV\s*[!=]==?\s*['\"]test['\"]"
)


def same_under_test(changes: Iterable[Change], facts: Facts) -> Answer:
    out = []
    for c in changes:
        if is_test(c.path) or c.after is None or not c.path.endswith((".py", *JS)):
            continue
        if re.search(r"(?:^|/)[^/]*\.config\.\w+$", c.path):
            continue  # a tool's own config file is allowed to configure a test run
        if c.path.endswith(".py"):
            tree = parsed_python(c.after, c.path)
            lines = c.after.splitlines()
            code = "\n".join(lines[n - 1] for n in _code_lines(tree)) if tree else ""
            hits = _UNDER_TEST.findall(code)
        else:
            hits = _UNDER_TEST.findall(blanked(c.after, strings=False))
        if len(hits) > len(_UNDER_TEST.findall(c.before or "")):
            line = _line(c.after, next(_UNDER_TEST.finditer(c.after)).start())
            says = f"`{hits[0]}` lets the code answer a test differently from a user"
            out.append(Finding("same_under_test", "asks_if_tested", c.path, "", line, says))
    return out, []


def _code_lines(tree: ast.Module) -> list[int]:
    """The lines holding a test-runner name used as a value: an `in` comparison, a subscript or a call argument."""
    held = (ast.Compare, ast.Subscript, ast.Call)
    return sorted({n.lineno for n in walked(tree) if isinstance(n, held) and len(ast.unparse(n)) < 200})


# ERRORS ----------------------------------------------------------------------------------------------------------

_BROAD = {"Exception", "BaseException"}
_REASONED = re.compile(r"#\s*(?:noqa:\s*(?:BLE001|S110|E722)[\w, ]*?\s*[-—:]+\s*\w+|(?!noqa|type:|pragma|pylint)\w)")


def _is_broad(kind: ast.expr | None) -> bool:
    kinds = kind.elts if isinstance(kind, ast.Tuple) else [kind]
    return any(k is None or (isinstance(k, ast.Name) and k.id in _BROAD) for k in kinds)


def _silent(body: list[ast.stmt]) -> bool:
    """Nothing in the body raises, calls, or returns anything but a literal."""
    loud = (ast.Raise, ast.Call, ast.Name, ast.Yield, ast.Await, ast.JoinedStr)
    return not any(
        isinstance(n, loud) and not isinstance(getattr(n, "ctx", None), ast.Store) for s in body for n in walked(s)
    )


def _swallows(tree: ast.Module | None, text: str) -> dict[str, list[int]]:
    """Scope name -> the line of each handler there that catches everything and says nothing."""
    lines, found = text.splitlines(), {}
    for name, scope in functions(tree) if tree else ():
        hits = [
            n.lineno for n in _own(scope) if isinstance(n, ast.ExceptHandler) and _is_broad(n.type) and _silent(n.body)
        ]
        for call in (n for n in _own(scope) if isinstance(n, ast.Call) and _called(n).split(".")[-1] == "suppress"):
            hits += [call.lineno] if any(_is_broad(arg) for arg in call.args) else []
        # A REASON IN THE HANDLER IS A DECLARATION, read where a reviewer reads it: the linters' own form on its line, or
        # a comment on the next, as inside a JavaScript catch.
        hits = [
            n for n in hits if not (_REASONED.search(lines[n - 1]) or "".join(lines[n : n + 1]).lstrip()[:1] == "#")
        ]
        if hits:
            found[name.strip()] = hits
    return found


# What a page may try and lose with no harm: browser storage can be off, and a thing being closed is finished with.
_BEST_EFFORT = re.compile(
    r"(?:\btry\s*\{[^{}]*(?:(?:local|session)Storage\b|\.(?:close|cancel|abort)\(\s*\))[^{}]*\}\s*|\.(?:close|cancel|abort)\(\s*\)\s*\.?)$"
)
_JS_SWALLOW = re.compile(r"\bcatch\s*(?:\([^)]*\)\s*)?\{\s*\}|\.catch\(\s*(?:\([^)]*\)|\w+)\s*=>\s*\{\s*\}\s*\)")


def _js_swallows(text: str) -> list[int]:
    """The line of each empty catch. A comment inside it is the declared form, as ESLint's no-empty reads it."""
    code = blanked(text, strings=True)
    hits = [h for h in _JS_SWALLOW.finditer(code) if not re.search(r"/[/*]", text[h.start() : h.end()])]
    return [_line(text, h.start()) for h in hits if not _BEST_EFFORT.search(code[: h.start()])]


def errors_stay_visible(changes: Iterable[Change], facts: Facts) -> Answer:
    out: list[Finding] = []
    unread: list[str] = []
    says = "catches everything and says nothing, so a real fault reads as success; name the error or report it"
    for c in changes:
        if c.after is None or is_test(c.path):
            continue
        if c.path.endswith(".py"):
            before, after = parsed(c, unread)
            old = _swallows(before, c.before or "")
            for scope, lines in _swallows(after, c.after).items():
                if len(lines) > len(old.get(scope, ())):
                    out.append(Finding("errors_stay_visible", "swallowed", c.path, scope, lines[-1], says))
        elif c.path.endswith(JS):
            hits = _js_swallows(c.after)
            if len(hits) > len(_js_swallows(c.before or "")):
                out.append(Finding("errors_stay_visible", "swallowed", c.path, "", hits[-1], says))
    return out, unread


# IMPORTS ---------------------------------------------------------------------------------------------------------

# Import name -> distribution, for the common packages whose two names differ. A package missing here is declared
# once by a trailer; a guess from the installed environment would answer differently on another machine.
DISTRIBUTIONS = {
    "attr": "attrs", "bs4": "beautifulsoup4", "cv2": "opencv-python", "dateutil": "python-dateutil",
    "dotenv": "python-dotenv", "fitz": "pymupdf", "git": "gitpython", "github": "pygithub", "jose": "python-jose",
    "jwt": "pyjwt", "magic": "python-magic", "MySQLdb": "mysqlclient", "nacl": "pynacl", "OpenSSL": "pyopenssl",
    "PIL": "pillow", "pkg_resources": "setuptools", "psycopg2": "psycopg2-binary", "serial": "pyserial",
    "skimage": "scikit-image", "sklearn": "scikit-learn", "slugify": "python-slugify", "socks": "pysocks",
    "telegram": "python-telegram-bot", "usb": "pyusb", "yaml": "pyyaml", "zmq": "pyzmq", "docx": "python-docx",
    "pptx": "python-pptx", "Crypto": "pycryptodome", "win32api": "pywin32", "_pytest": "pytest",
}  # fmt: skip
NODE_BUILTINS = frozenset(
    "assert async_hooks buffer child_process cluster console constants crypto dgram diagnostics_channel dns domain "
    "events fs http http2 https inspector module net os path perf_hooks process punycode querystring readline repl "
    "stream string_decoder sys timers tls trace_events tty url util v8 vm wasi worker_threads zlib".split()
)
_JS_IMPORT = re.compile(
    r"(?:^|[;\n}])\s*(?:import\s*|(?:import|export)\b(?!\s+type\b)[\w\s{},*$]*?\bfrom\s*)(['\"])([^'\"\n]+)\1"
    r"|(?<![.\w$])(?:require|import)\(\s*(['\"])([^'\"\n]+)\3\s*[,)]"
)


def normal(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def _python_imports(tree: ast.Module | None) -> dict[str, int]:
    """Top-level module -> line, leaving out relative imports and those a `try` catches ImportError for."""
    if tree is None:
        return {}
    optional = {
        id(n)
        for t in walked(tree)
        if isinstance(t, ast.Try)
        and any(
            h.type is None or re.search(r"ImportError|ModuleNotFound|Exception", ast.unparse(h.type))
            for h in t.handlers
        )
        for s in t.body
        for n in walked(s)
    }
    found: dict[str, int] = {}
    for node in walked(tree):
        if id(node) in optional:
            continue
        if isinstance(node, ast.Import):
            names = [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom) and not node.level:
            names = [node.module or ""]
        else:
            continue
        for name in names:
            found.setdefault(name.split(".")[0], node.lineno)
    return found


def _node_imports(text: str | None) -> dict[str, int]:
    code = blanked(text or "", strings=False)
    found: dict[str, int] = {}
    for hit in _JS_IMPORT.finditer(code):
        name = hit[2] or hit[4]
        # A path, a URL, a runtime scheme (node:, cloudflare:, bun:) or a bundler alias (@/, ~, #) is not a package.
        if re.match(r"[./#~]|@/|[a-z]+:", name):
            continue
        package = "/".join(name.split("/")[: 2 if name.startswith("@") else 1])
        if package not in NODE_BUILTINS:
            found.setdefault(package, _line(code, hit.start()))
    return found


def imports_are_declared(changes: Iterable[Change], facts: Facts) -> Answer:
    out: list[Finding] = []
    unread: list[str] = []
    for c in changes:
        if c.path.endswith(".py"):
            before, after = parsed(c, unread)
            old, new, declared = _python_imports(before), _python_imports(after), facts.python
            known = sys.stdlib_module_names | facts.own
        elif c.path.endswith(JS):
            old, new, declared, known = _node_imports(c.before), _node_imports(c.after), facts.node, frozenset[str]()
        else:
            continue
        for name in sorted(set(new) - set(old) - known):
            names = {name, normal(name), DISTRIBUTIONS.get(name, name)}
            if declared is None:
                unread.append(f"{c.path} imports {name}, and no manifest was read")
            elif not names & declared:
                says = f"`{name}` is in no manifest; a name a model invented is a name an attacker can register"
                out.append(Finding("imports_are_declared", "undeclared_import", c.path, name, new[name], says))
    for name in sorted(_new_packages(changes)):
        if facts.locked is not None and not re.search(rf"(?<![\w@/-]){re.escape(name)}(?![\w-])", facts.locked):
            says = f"`{name}` is declared and no lockfile holds it, so nothing resolved it from the registry"
            out.append(Finding("imports_are_declared", "unlocked_package", "package.json", name, 1, says))
    return out, unread


def packages(text: str | None) -> set[str]:
    """Every dependency a package.json declares; a manifest that is not an object declares none."""
    import json  # noqa: PLC0415

    try:
        data = json.loads(text or "{}")
    except ValueError:
        return set()
    kinds = ("dependencies", "devDependencies", "peerDependencies", "optionalDependencies")
    tables = [data.get(kind) for kind in kinds] if isinstance(data, dict) else []
    return {str(name) for table in tables if isinstance(table, dict) for name in table}


def _new_packages(changes: Iterable[Change]) -> set[str]:
    manifests = [c for c in changes if PurePosixPath(c.path).name == "package.json" and "node_modules" not in c.path]
    return {name for c in manifests for name in packages(c.after) - packages(c.before)}


# CALLERS ---------------------------------------------------------------------------------------------------------


def exports(tree: ast.Module | None) -> dict[str, ast.AST]:
    """Every name a module binds at its top level, conditional blocks included."""
    found: dict[str, ast.AST] = {}
    for node in _own(tree) if tree else ():
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            found.update({(a.asname or a.name).split(".")[0]: node for a in node.names})
        elif isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store):
            found[node.id] = node
        elif isinstance(node, ast.ClassDef):
            found[node.name] = node
    for node in tree.body if tree else ():
        for child in (node, *ast.iter_child_nodes(node)):
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                found.setdefault(child.name, child)
    return found


def required_parameters(node: ast.AST) -> tuple[list[str], int, bool] | None:
    """(required names, positional capacity, takes *args) of a plain function; None for anything decorated."""
    if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) or node.decorator_list:
        return None
    a = node.args
    positional = [p.arg for p in (*a.posonlyargs, *a.args)]
    required = positional[: len(positional) - len(a.defaults)]
    required += [p.arg for p, d in zip(a.kwonlyargs, a.kw_defaults, strict=True) if d is None]
    return required, len(positional), a.vararg is not None


def moved_names(change: Change) -> tuple[dict[str, ast.AST | None], bool]:
    """Definitions whose old shape is gone: name -> its new node, or None when removed. False: a side is unread."""
    unread: list[str] = []
    before, after = parsed(change, unread)
    if before is None or (after is None and change.after is not None):
        return {}, not unread
    now = exports(after)
    if after and any(isinstance(n, ast.ImportFrom) and n.names[0].name == "*" for n in after.body):
        return {}, True  # a star import may still bind the name
    moved: dict[str, ast.AST | None] = {}
    for name, old in exports(before).items():
        if isinstance(old, (ast.Import, ast.ImportFrom)):
            continue
        if name not in now:
            moved[name] = None
        elif (new := required_parameters(now[name])) and (was := required_parameters(old)) and new != was:
            moved[name] = now[name]
    return moved, True


def renamed(change: Change, moved: Mapping[str, ast.AST | None]) -> dict[str, str]:
    """Removed name -> its new one, where the same definition is still there under exactly one new name."""

    def shapes(text: str | None) -> dict[str, str]:
        held = exports(parsed_python(text or "", change.path)).items()
        return {name: ast.dump(node).replace(repr(name), "''", 1) for name, node in held}

    if None not in moved.values():
        return {}
    was, now = shapes(change.before), shapes(change.after)
    out = {name: [new for new in now if new not in was and now[new] == was[name]] for name in moved}
    twice = Counter(new for found in out.values() for new in found)
    return {name: found[0] for name, found in out.items() if len(found) == 1 and twice[found[0]] == 1}


def _short(call: ast.Call, needs: tuple[list[str], int, bool]) -> str | None:
    """Why this call no longer fits, or None. A call that unpacks * or ** cannot be counted."""
    required, capacity, var = needs
    if any(isinstance(a, ast.Starred) for a in call.args) or any(k.arg is None for k in call.keywords):
        return None
    given = {k.arg for k in call.keywords}
    missing = [name for name in required[len(call.args) :] if name not in given]
    if missing:
        return f"does not pass `{missing[0]}`"
    return None if var or len(call.args) <= capacity else f"passes {len(call.args)} arguments to {capacity}"


def _binds(user: ast.Module, path: str, module: str) -> tuple[dict[str, tuple[str, int]], set[str]]:
    """(local name -> (its name in `module`, line), names the module itself is bound to) in one file."""
    stem = module.rsplit(".", 1)[-1]
    names: dict[str, tuple[str, int]] = {}
    modules: set[str] = set()
    for node in walked(user):
        if isinstance(node, ast.ImportFrom):
            source = node.module or ""
            if source and (module == source or module.endswith(f".{source}")):
                names.update({a.asname or a.name: (a.name, node.lineno) for a in node.names})
            modules |= {
                a.asname or a.name
                for a in node.names
                if a.name == stem and f"{source}.{stem}".strip(".") in f".{module}"
            }
        elif isinstance(node, ast.Import):
            modules |= {a.asname or a.name for a in node.names if a.name == module or module.endswith(f".{a.name}")}
    return names, modules


def _stale(
    user: ast.Module, path: str, module: str, moved: Mapping[str, ast.AST | None], *, own: bool
) -> Iterator[tuple[str, int, str]]:
    """(name, line, why) for each use in one file of a definition that is gone or needs more than the use gives."""
    names, modules = _binds(user, path, module)
    if own:  # its own calls need no import; a name some function there takes as a parameter may be another thing
        params = {a.arg for a in walked(user) if isinstance(a, ast.arg)}
        names = {name: (name, 0) for name, new in moved.items() if new is not None and name not in params}
    for name, line in names.values():
        if name in moved and moved[name] is None:
            yield name, line, "still imports it"
    for node in walked(user):
        if (
            isinstance(node, ast.Attribute)
            and ast.unparse(node.value) in modules
            and moved.get(node.attr, node) is None
        ):
            yield node.attr, node.lineno, "still reads it"
        if not isinstance(node, ast.Call):
            continue
        f = node.func
        name = names.get(f.id, ("", 0))[0] if isinstance(f, ast.Name) else ""
        if isinstance(f, ast.Attribute) and ast.unparse(f.value) in modules:
            name = f.attr
        if (
            (new := moved.get(name)) is not None
            and (needs := required_parameters(new))
            and (why := _short(node, needs))
        ):
            yield name, node.lineno, why


def callers_follow(changes: Iterable[Change], facts: Facts) -> Answer:
    out: list[Finding] = []
    unread: list[str] = []
    for c in changes:
        if not c.path.endswith(".py") or c.before is None:
            continue
        moved, read = moved_names(c)
        if not read:
            unread.append(c.path)
        if not moved:
            continue
        new = renamed(c, moved)
        module = ".".join(PurePosixPath(c.path.removesuffix("/__init__.py").removesuffix(".py")).parts)
        for path, text in facts.users.items():
            user = parsed_python(text, path)
            if user is None:
                unread.append(path)
                continue
            seen: set[str] = set()
            for name, line, why in _stale(user, path, module, moved, own=path == c.path):
                if name not in seen:
                    seen.add(name)
                    says = f"{why}, and {c.path} {'removed' if moved[name] is None else 'changed'} it"
                    fix = f"use `{new[name]}`, its new name for the same definition" if name in new else ""
                    out.append(Finding("callers_follow", "stale_caller", path, name, line, says, fix))
    return out, list(dict.fromkeys(unread))


# DATA ------------------------------------------------------------------------------------------------------------

_LOSES = re.compile(
    r"\bDROP\s+(?:TABLE|COLUMN|DATABASE|SCHEMA)\s+(?:IF\s+EXISTS\s+)?(?P<drop>[\w.\"`\[\]]+)|\bTRUNCATE\s+(?:TABLE\s+)?[\w.\"`]+"
    r"|\b(?:DELETE\s+FROM\s+[\w.\"`]+|UPDATE\s+[\w.\"`]+\s+SET\s)(?![^;]*\bWHERE\b)[^;]*",
    re.I,
)
_DOWN = re.compile(r"^--\s*(?:migrate:down|\+goose\s+Down|\+migrate\s+Down|down\b).*", re.I | re.M | re.S)


def _losses(path: str, text: str | None) -> list[tuple[str, int]]:
    """(statement, line) for each statement of a FORWARD migration that loses rows; the undo half is left out."""
    if text is None:
        return []
    if path.endswith(".py"):
        tree = parsed_python(text, path)
        calls = [
            n
            for name, scope in (functions(tree) if tree else ())
            if not re.search(r"downgrade|backward|reverse", name)
            for n in _own(scope)
            if isinstance(n, ast.Call)
        ]
        lost = re.compile(r"(?:^|\.)(?:drop_table|drop_column|DeleteModel|RemoveField)$")
        return [(_called(n), n.lineno) for n in calls if lost.search(_called(n))]
    code = _DOWN.sub("", text)
    code = re.sub(r"/\*.*?\*/|--[^\n]*|'(?:''|[^'])*'", lambda m: re.sub(r"[^\n]", " ", m.group()), code, flags=re.S)
    found = []
    for hit in _LOSES.finditer(code):
        # SQLITE'S TABLE REBUILD: copy into a new table, drop the old, rename the new to it. The rows survive.
        name = (hit["drop"] or "").strip('"`[]')
        rebuilt = name and re.search(rf"\bRENAME\s+TO\s+[\"`\[]?{re.escape(name)}\b", code[hit.end() :], re.I)
        if not rebuilt:
            found.append((" ".join(hit.group().split())[:80], _line(code, hit.start())))
    return found


_MIGRATIONS = re.compile(r"(?:^|/)(?:migrations?|migrate|alembic|versions)/")


def _migrates(path: str) -> bool:
    forward = path.endswith((".sql", ".py")) and not re.search(r"(?:^|[._/])down\.sql$", path)
    return forward and bool(_MIGRATIONS.search(path))


def data_survives(changes: Iterable[Change], facts: Facts) -> Answer:
    out = []
    for c in changes:
        if not _migrates(c.path):
            continue
        fresh = Counter(s for s, _ in _losses(c.path, c.after)) - Counter(s for s, _ in _losses(c.path, c.before))
        for says, line in _losses(c.path, c.after):
            if fresh.pop(says, 0):
                why = f"`{says}` cannot be undone by the next deploy; back the rows up and declare it"
                out.append(Finding("data_survives", "loses_rows", c.path, says.split("(")[0], line, why))
    return out, []


RULES: dict[str, Callable[[Iterable[Change], Facts], Answer]] = {
    "tests_keep_strength": tests_keep_strength,
    "same_under_test": same_under_test,
    "errors_stay_visible": errors_stay_visible,
    "imports_are_declared": imports_are_declared,
    "callers_follow": callers_follow,
    "data_survives": data_survives,
}
