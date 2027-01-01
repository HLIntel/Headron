#!/usr/bin/env python3
"""Dead harness code: a top-level function or class that nothing in the tree names but its own definition.

WHY (3.14.0). The contract refused dead files, dead links and unowned instruments, and was blind to a dead
SYMBOL: a function every caller of which was deleted still reads as a capability to the next agent that
greps for it — the refuted-implementation trap, one level down. A name that appears once in the whole
tracked tree (its `def`) has no caller, no test, no doc and no dispatch. It is deleted, or its reason for
living is declared in atlas.yaml/orphan_exemptions — never silently kept.

A test is not a caller. A function only its own test calls passes the word count and ships nothing, and a
module nothing imports or runs is the same thing at file size. Both are found here from the parsed code, so a
name in a comment or a doc keeps nothing alive. A method is not judged here: a class is used or it is not.
A string that is only a name or holds a `x.py` path counts as a reach, because that is how a table dispatches,
so a module named only that way passes: the guard errs toward keeping, never toward a false refusal.

The reverse edge is here too: a name in backticks that no code defines is a stale pointer. `stale_names` reads
comments, docstrings and docs, and a paths twin of it already runs in `generated_errors`.

WHAT IT DOES NOT SEE: a name built at run time (getattr on an f-string) is invisible to a text search, so
such a name is an exemption WITH its reason, which is the point: the indirection is written down.

  python scripts/orphans.py               the dead symbols
  python scripts/orphans.py --run-rest    run every test no other step starts
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
import time
from collections import Counter
from collections.abc import Iterable, Iterator
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from pathlib import Path

from atlascore import ROOT, atlas, text_of, tracked
from localtools import find_tool
from slot import pool_size
from syntaxfacts import SCRIPT_PATH, WORD, facts, files_spelled, imported

TEXT = (".py", ".yaml", ".yml", ".md", ".json", ".toml", ".txt", ".sh")


RUNS_CODE = (
    "atlas.yaml",
    "pyproject.toml",
    "action.yml",
    "install.sh",
    "Makefile",
    "config/",
    "hooks/",
    ".github/",
    ".githooks/",
    ".claude/",
    "models/",
)
TEST_SIDE = {"edges", "conftest"}
COLLECTED = re.compile(r"^\s*def test_", re.M)
RUN_REST = "--run-rest"
REST_TIMEOUT_S = 240  # one file; the slowest took 71 s alone on six cores
NO_VERDICT = 124  # as `timeout` exits; pytest exits 2 when a file cannot be imported, and that is a failure
CI_JOBS = "cipipeline"  # the module that lists every CI step
STARTERS = {CI_JOBS, "testgroups"}  # testgroups lists the groups the planted suite runs
EXEMPTIONS = re.compile(r"^orphan_exemptions:.*?(?=^\S)", re.M | re.S)
SPAN = re.compile(r"`([^`\n]+)`")
DOTTED_SPAN = re.compile(r"([a-z_][a-z0-9_]*)\.([A-Za-z_][A-Za-z0-9_]*)(?:\(.*\))?")
SNAKE_SPAN = re.compile(r"([a-z][a-z0-9]*(?:_[a-z0-9]+)+)(?:\(.*\))?")
FILE_KINDS = {"py", "sh", "yaml", "yml", "md", "json", "toml", "txt"}
# Each of these speaks another tool's words: a language's own API, a system's own terms, a host's own tools.
NAMES_OF_OTHERS = ("languages/", "docs/systems/", "skills/system/")
FILE_NAME = re.compile(r"(?<![\w.-])([A-Za-z_]\w*\.(?:py|md))\b(?![-(])")


@lru_cache(maxsize=4096)
def _words(python: bool, text: str) -> dict[str, int]:
    """The names a file USES, and how often. A comment or docstring that mentions a name is not a caller (3.50.0:
    an argument_report in agentpolicy lived on an atlas.yaml comment claiming it ran), so Python is read by its
    syntax and a `#` line elsewhere is dropped. A string literal still counts: dispatch by name."""
    if python and (said := facts(text))["refusal"] is None:
        return said["words"]
    return Counter(WORD.findall(text if python else _uncommented(text)))


def _uncommented(text: str) -> str:
    return "\n".join(line for line in text.splitlines() if not line.lstrip().startswith("#"))


def orphans(sources: dict[str, str] | None = None) -> list[str]:
    """`module.name` for each top-level def/class named exactly once across the tree (its definition)."""
    if sources is None:
        sources = {
            str(p.relative_to(ROOT)): text_of(p, errors="ignore") for p in tracked() if p.suffix in TEXT and p.is_file()
        }
    counts: Counter[str] = Counter()
    for rel, text in sources.items():
        counts.update(_words(rel.endswith(".py"), text))
    found = []
    for rel, text in sorted(sources.items()):
        if not (rel.startswith("scripts/") and rel.endswith(".py")):
            continue
        # A file that does not parse defines nothing here: that is atlascheck.parse_errors' finding, never a crash.
        found += [
            f"{rel[len('scripts/') : -3]}.{name}"
            for name, *_ in facts(text).get("defines", ())
            if name != "main" and not name.startswith("__") and counts.get(name, 0) <= 1
        ]
    return found


def _is_test_side(rel: str) -> bool:
    stem = Path(rel).stem
    return stem.endswith("_test") or stem in TEST_SIDE


def _runs_code(rel: str) -> bool:
    """A file that starts code by name. A guide that names a script starts nothing."""
    return rel.startswith(RUNS_CODE) and not rel.endswith(".md")


def _shipped_modules(sources: dict[str, str]) -> Iterator[tuple[str, dict]]:
    """Each module that ships and parses, with what its syntax says."""
    for rel, text in sorted(sources.items()):
        if rel.startswith("scripts/") and rel.endswith(".py") and not _is_test_side(rel):
            said = facts(text)
            if said["refusal"] is None:
                yield rel, said


def tested_only(sources: dict[str, str]) -> list[str]:
    """`module.name` for each shipped top-level def or class that no shipped code uses. A definition does not
    use itself, and a decorated one is registered by its decorator."""
    modules = list(_shipped_modules(sources))
    used = {name for _, said in modules for name in said["reads"]}
    used.update(word for rel, text in sources.items() if _runs_code(rel) for word in _words(rel.endswith(".py"), text))
    return [
        f"{rel[len('scripts/') : -3]}.{name}"
        for rel, said in modules
        for name, _, _, decorated in said["defines"]
        if name != "main" and not name.startswith("__") and not decorated and name not in used
    ]


def _reaches(text: str, prose: bool = True) -> set[str]:
    """The modules one module imports, or names as a path in a string it could run.

    `prose=False` leaves docstrings out: a sentence that names a test runs nothing."""
    said = facts(text)
    found = {name.split(".")[0] for name in imported(text, relative=True)}
    return found.union(said.get("runs", ()), said.get("says", ()) if prose else ())


def unreached(sources: dict[str, str], declared: Iterable[str] = ()) -> list[str]:
    """Each shipped module no path reaches from what starts code: a declared instrument, or a file that runs one."""
    graph = {Path(rel).stem: _reaches(sources[rel]) for rel, _ in _shipped_modules(sources)}
    stack = [Path(script).stem for script in declared]
    for rel, text in sources.items():
        if _runs_code(rel) and rel != "atlas.yaml":
            stack += SCRIPT_PATH.findall(text)
    seen: set[str] = set()
    while stack:
        stem = stack.pop()
        if stem not in seen:
            seen.add(stem)
            stack += graph.get(stem, ())
    return sorted(set(graph) - seen)


def unrun_tests(sources: dict[str, str]) -> list[str]:
    """Each `scripts/*_test.py` that nothing CI starts reaches: a test nobody runs reads as a proof.

    A path starts at the job list or a file that runs code. Only STARTERS or another test starts a test: a
    shipped module that names one (a table, a message) does not run it. A gate row in atlas.yaml is not CI."""
    graph: dict[str, set[str]] = {}
    for rel, text in sources.items():
        if rel.startswith("scripts/") and rel.endswith(".py") and facts(text)["refusal"] is None:
            graph[Path(rel).stem] = _reaches(text, prose=False)
    tests = {stem for stem in graph if stem.endswith("_test")}
    stack = [CI_JOBS]
    for rel, text in sources.items():
        if _runs_code(rel) and rel != "atlas.yaml":
            stack += SCRIPT_PATH.findall(text)
    seen: set[str] = set()
    while stack:
        stem = stack.pop()
        if stem not in seen:
            seen.add(stem)
            starts = stem in STARTERS or stem in tests
            stack += [name for name in graph.get(stem, ()) if starts or name not in tests]
    return sorted(tests - seen)


def _tree_sources() -> dict[str, str]:
    """The tree's text, less the list of exemptions: naming a symbol there must not read as using it."""
    sources = {
        str(p.relative_to(ROOT)): text_of(p, errors="ignore")
        for p in tracked()
        if p.is_file() and (p.suffix in TEXT or str(p.relative_to(ROOT)).startswith(RUNS_CODE))
    }
    if "atlas.yaml" in sources:
        sources["atlas.yaml"] = EXEMPTIONS.sub("", sources["atlas.yaml"])
    return sources


def stale_names(sources: dict[str, str]) -> list[str]:
    """`file:line span` for each name in backticks that no code defines: the reverse of an orphan, a pointer
    with nothing at its far end. Backticks claim a live name, so history that names a removed one is plain words.
    A code span in a string literal is that literal's own word, so a whole file can be read without parsing it."""
    code = {rel: _words(rel.endswith(".py"), text) for rel, text in sources.items() if not rel.endswith(".md")}
    modules = {Path(rel).stem: set(w) for rel, w in code.items() if rel.startswith("scripts/") and rel.endswith(".py")}
    known = {word for words in code.values() for word in words} | {Path(rel).stem for rel in sources}

    def dead(span: str) -> bool:
        if dotted := DOTTED_SPAN.fullmatch(span):
            return dotted[1] in modules and dotted[2] not in FILE_KINDS and dotted[2] not in modules[dotted[1]]
        snake = SNAKE_SPAN.fullmatch(span)
        return bool(snake) and snake[1] not in known

    return [
        f"{rel}:{text.count(chr(10), 0, m.start()) + 1} {m[1]}"
        for rel, text in sorted(sources.items())
        if rel.endswith((".py", ".md", ".yaml")) and not rel.startswith(NAMES_OF_OTHERS)
        for m in SPAN.finditer(text)
        if dead(m[1].strip())
    ]


@lru_cache(maxsize=4096)
def _file_mentions(text: str) -> tuple[tuple[int, str], ...]:
    """(line, name) for each file name in `text`. Content-keyed: the planted suite runs this once per case."""
    return tuple((text.count("\n", 0, m.start()) + 1, m[1]) for m in FILE_NAME.finditer(text))


@lru_cache(maxsize=4096)
def _files_in_code(python: bool, text: str) -> frozenset[str]:
    """`x.py` and `x.md` as the code of one file spells them."""
    if python and (said := facts(text))["refusal"] is None:
        return frozenset(said["files"])
    return frozenset(files_spelled(text if python else _uncommented(text)))


def absent_files(sources: dict[str, str], tracked_names: set[str]) -> list[str]:
    """`file:line name` for each `x.py` or `x.md` a Python, YAML or shell file mentions, in a comment or a
    docstring, that nothing tracks and no code string names. Unlike a dead span this needs no backticks: a file
    name is a pointer however it is written, and a Markdown page may name another tool's file or an absence."""
    named = set(tracked_names).union(
        *(_files_in_code(rel.endswith(".py"), text) for rel, text in sources.items() if not rel.endswith(".md"))
    )
    return [
        f"{rel}:{line} {name}"
        for rel, text in sorted(sources.items())
        if rel.endswith((".py", ".yaml", ".sh")) and not rel.startswith(NAMES_OF_OTHERS)
        for line, name in _file_mentions(text)
        if name not in named
    ]


def _declared_scripts() -> list[str]:
    """Each instrument's script, and each optional part atlas.yaml/extensions loads by its role."""
    parts = [f"scripts/{name}.py" for name in (atlas().get("extensions") or {}).values()]
    rows = (atlas().get("instruments") or {}).values()
    return parts + [row["script"] for row in rows if isinstance(row, dict) and row.get("script")]


def orphan_errors() -> list[str]:
    sources = _tree_sources()
    exempt = atlas().get("orphan_exemptions") or {}
    words = orphans({rel: text for rel, text in sources.items() if rel.endswith(TEXT)})
    tests = [o for o in tested_only(sources) if o not in words]
    modules = [f"scripts/{stem}.py" for stem in unreached(sources, _declared_scripts())]
    found = {*words, *tests, *modules}
    errors = [
        f"{o} is defined and named nowhere else — delete it, or declare why it lives in orphan_exemptions"
        for o in words
        if o not in exempt
    ]
    errors += [
        f"{o} is called by its tests and by nothing that ships — delete both, or declare why in orphan_exemptions"
        for o in tests
        if o not in exempt
    ]
    errors += [
        f"{o} is reached by nothing that ships — delete it, or declare why in orphan_exemptions"
        for o in modules
        if o not in exempt
    ]
    errors += [
        f"scripts/{o}.py holds no test pytest collects — name each `test_`, or call it from a module a step runs"
        for o in unrun_tests(sources)
        if not COLLECTED.search(sources[f"scripts/{o}.py"])
    ]
    errors += [
        f"{o}: no code defines this name; correct it, or tell the history in plain words" for o in stale_names(sources)
    ]
    errors += [
        f"{o}: nothing tracks this file; correct the pointer, or tell the history without the extension"
        for o in absent_files(sources, {path.name for path in tracked()})
    ]
    errors += [f"orphan_exemptions/{k} names no reason" for k, why in exempt.items() if not str(why or "").strip()]
    errors += [f"orphan_exemptions/{k} is no longer dead — remove the exemption" for k in exempt if k not in found]
    return errors


def tests_left() -> list[str]:
    """This tree's unrun_tests: what `--run-rest` runs."""
    return unrun_tests(_tree_sources())


def _run_module(command: list[str]) -> tuple[int, float, str]:
    """One test file in its own process: exit code, seconds and output. A file that outlives its limit decided nothing."""
    started = time.monotonic()
    try:
        done = subprocess.run(  # noqa: S603
            command, cwd=ROOT, check=False, timeout=REST_TIMEOUT_S, capture_output=True, text=True, errors="replace"
        )
        code, said = done.returncode, done.stdout + done.stderr
    except subprocess.TimeoutExpired:
        code, said = NO_VERDICT, f"NOT RUN: no verdict within {REST_TIMEOUT_S}s"
    return code, time.monotonic() - started, said.strip()


def run_rest() -> int:
    """Run every test no other step starts, in the runner the artifacts_tests gate pins.

    Files run side by side: in one process they took 235 s on six cores, most of it idle, and passed the step's limit.
    Every file's result is printed. A failure exits 1; with none, a file that gave no verdict exits 2.
    """
    rest = [f"scripts/{name}.py" for name in tests_left()]
    gate = next(g for g in atlas()["verification_policy"]["done_set"] if g["id"] == "artifacts_tests")
    runner = [arg for arg in gate["argv"] if not arg.endswith("_test.py")]
    if (tool := find_tool(runner[0], ROOT)) is None:
        print(f"orphans: NOT RUN: {runner[0]} is not installed here")
        return 2
    if not rest:
        print("orphans: NOT RUN: no test module is left to this step")
        return 2
    size = pool_size(min(8, os.cpu_count() or 2), len(rest))
    print(f"orphans: {len(rest)} test module(s) no other step starts, {size} at a time", flush=True)
    with ThreadPoolExecutor(max_workers=size) as pool:
        results = pool.map(_run_module, ([tool, *runner[1:], path] for path in rest))
        codes = []
        for path, (code, seconds, said) in zip(rest, results, strict=True):
            codes.append(code)
            shown = said if code else (said.splitlines() or ["no output"])[-1]
            print(f"{'ok' if code == 0 else f'exit {code}'} {path} {seconds:.0f}s: {shown}", flush=True)
    return 0 if not any(codes) else 2 if set(codes) <= {0, NO_VERDICT} else 1


if __name__ == "__main__":
    if {"-h", "--help"} & set(sys.argv[1:]):  # a script with no parser would RUN on --help
        print((__doc__ or sys.argv[0]).strip())
        sys.exit(0)
    if sys.argv[1:] == [RUN_REST]:
        sys.exit(run_rest())
    found = orphans()
    print("\n".join(found) or "no orphaned harness symbol")
    print(f"orphans: {len(found)} symbol(s) named only by their own definition")
    sys.exit(1 if orphan_errors() else 0)
