#!/usr/bin/env python3
"""repomap: what calls what is read from a planted repository, and the map keeps to its budget.

proves: a call reaches the part it names and not a namesake, an edit moves the map, and a map never costs more than asked
does_not_prove: that the ranking suits a given task
closed_by: this file, which atlas_guards_test.py imports
"""

from __future__ import annotations

import contextlib
import hashlib
import io
import os
import sys
import tempfile
from collections.abc import Iterator
from pathlib import Path
from types import ModuleType
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import atlasindex  # noqa: E402
import repomap  # noqa: E402
from contextcost import tokens  # noqa: E402
from testgroups import judged, scratch_git  # noqa: E402

FILES = {
    "store.py": "import log\n\n\ndef append(row):\n    return log.note(row)\n\n\ndef load(path):\n    return path\n",
    "log.py": "def note(row):\n    return row\n",
    "app.py": "import store\n\n\ndef main(rows):\n    rows.append(1)\n    return store.load(rows)\n\n\ndef quiet():\n    return 1\n",
    "other.py": "def lonely(rows):\n    rows.append(1)\n    rows.load()\n",
    "tests/app_test.py": "from app import main\n\n\ndef test_main():\n    main([])\n",
    "go/a.go": "package a\n\nfunc One() int { return two() }\n",
    "go/b.go": "package a\n\n// two is two.\nfunc two() int { return 2 }\n",
    "notes.md": "# Reload\n\nHow a saved table is brought back after a crash.\n",
}


@contextlib.contextmanager
def planted(files: dict[str, str]) -> Iterator[Path]:
    """A repository of its own, read from inside it, with its index kept in a home of its own."""
    with tempfile.TemporaryDirectory() as tmp:
        root, home = Path(tmp).resolve() / "repo", Path(tmp).resolve() / "home"
        for name, text in files.items():
            (root / name).parent.mkdir(parents=True, exist_ok=True)
            (root / name).write_text(text, encoding="utf-8")
        scratch_git(root, "init", "-q")
        scratch_git(root, "add", "-A")
        with mock.patch.dict(os.environ, {"HEADRON_HOME": str(home)}), contextlib.chdir(root):
            yield root


def _named(record: dict, role: str) -> list[str]:
    return [f"{part['path']}:{part['name']}" for part in record["parts"] if part["role"] == role]


def _parsed(root: Path) -> list[str]:
    """The files `tests_calling` reads apart once the repository's index is kept."""
    seen: list[str] = []
    chunk = atlasindex._chunk
    with mock.patch.object(atlasindex, "_chunk", lambda path, name: seen.append(name) or chunk(path, name)):
        assert repomap.tests_calling(root, ["app.py"]) == {"app.py": ["tests/app_test.py"]}
    return seen


def links() -> list[tuple]:
    with planted(FILES) as root:
        app = repomap.repository_map(root, ["app.py"])
        two = repomap.repository_map(root, ["go/b.go"])
        rows = [
            ("its own parts, in order", _named(app, "here"), ["app.py:main", "app.py:quiet"]),
            ("what it calls through an import", "store.py:load" in _named(app, "calls"), True),
            ("the test that calls it", _named(app, "called by"), ["tests/app_test.py:test_main"]),
            ("a namesake it never imports", _named(repomap.repository_map(root, ["other.py"]), "calls"), []),
            ("a Go package is one reach", _named(two, "called by"), ["go/a.go:One"]),
            ("a Go part is shown by its declaration", two["parts"][0]["declares"], "func two() int { return 2 }"),
            ("the goal's words", _named(repomap.repository_map(root, goal="crash table"), "goal"), ["notes.md:Reload"]),
            ("a plan parses no file the index already holds", _parsed(root), []),
            ("nothing is written in the tree", (root / ".agent").exists(), False),
        ]
        whole = repomap.repository_map(root)
        rows += [("the whole repository", {part["role"] for part in whole["parts"]}, {"most used"})]
        rows += [("no part nobody calls", "app.py:quiet" in _named(whole, "most used"), False)]
        return rows


def follows_edits() -> list[tuple]:
    with planted(FILES) as root:
        before = repomap.repository_map(root, ["log.py"])
        (root / "app.py").write_text("import log\n\n\ndef main(rows):\n    return log.note(rows)\n", encoding="utf-8")
        after = repomap.repository_map(root, ["log.py"])
        digest = hashlib.sha256((root / "log.py").read_bytes()).hexdigest()
        return [
            ("before", _named(before, "called by"), ["store.py:append"]),
            ("after", _named(after, "called by"), ["app.py:main", "store.py:append"]),
            ("asked twice", repomap.repository_map(root, ["log.py"]), after),
            ("each part names its bytes", after["parts"][0]["sha256"], digest),
        ]


def budget() -> list[tuple]:
    with planted(FILES) as root:
        rows: list[tuple] = []
        with mock.patch.object(repomap, "text_of", wraps=repomap.text_of) as read:
            whole = repomap.repository_map(root, ["app.py"], "crash table")
            assert read.call_count == len({call.args[0] for call in read.call_args_list})
        with mock.patch.object(repomap, "text_of", side_effect=AssertionError("read a declaration over budget")):
            assert not repomap.repository_map(root, ["app.py"], "crash table", 0)["parts"]
        for allowed in (0, 15, 30, 60, whole["tokens"]):
            record = repomap.repository_map(root, ["app.py"], "crash table", allowed)
            text = "".join(repomap.text_of_map(record).rpartition("\n")[:2])
            assert record["bytes"] == len(text.encode())
            cost = tokens(len(text.encode()))
            rows += [(f"{allowed} tokens hold", max(record["tokens"], cost) <= allowed, True)]
            total = len(record["parts"]) + record["left_out"]
            rows += [(f"{allowed} tokens say what is missing", total, len(whole["parts"]))]
        said, kept = io.StringIO(), io.StringIO()
        with contextlib.redirect_stderr(said), contextlib.redirect_stdout(kept):
            codes = [repomap.main(["gone.py"]), repomap.main([str(root.parent)]), repomap.main(["app.py"])]
        return [
            *rows,
            ("an unknown file and a path outside are refused", codes, [2, 2, 0]),
            ("each in one line", said.getvalue().count("REFUSED map: "), 2),
        ]


LOOSE = "import os\n\n@deco(\n    1)\ndef f():\n    pass\n\nEND = 1"


def after_a_change() -> list[tuple]:
    """What a finished task's record says: the parts that changed, who calls them, and where kept parts stand now."""
    with planted(FILES) as root:
        kept = repomap.repository_map(root, ["app.py"])["parts"]
        before = FILES["store.py"]
        now = (
            "import log\n\nSIZE = 1\n\n\ndef load(path):\n    return path or SIZE\n\n\ndef drop(row):\n    return row\n"
        )
        (root / "store.py").write_text(now, encoding="utf-8")
        said = repomap.touched(root, [("store.py", before, now), ("notes.md", FILES["notes.md"], FILES["notes.md"])])
        stands = {part["name"]: part["lines"] for part in repomap.standing(root, kept)}
        (root / "store.py").unlink()
        gone = {part["name"]: part["lines"] for part in repomap.standing(root, kept)}
        with mock.patch.object(repomap, "LISTED", 1):
            (root / "store.py").write_text(now, encoding="utf-8")
            cut = repomap.touched(root, [("store.py", before, now)])
        return [
            ("each part and how", [(row["how"], row["name"]) for row in said["changed"]],
             [("changed", repomap.PREAMBLE), ("changed", "load"), ("added", "drop"), ("removed", "append")]),
            ("the caller nobody touched", [(row["path"], row["name"]) for row in said["callers"]], [("app.py", "main")]),
            ("a setting removed beside one that stays",
             [(row["how"], row["lines"]) for row in repomap.touched(root, [("s.py", LOOSE, LOOSE.rpartition("\n\n")[0])])["changed"]],
             [("removed", [8, 8])]),
            ("a decorated part is shown by its declaration",
             repomap._first_line(LOOSE.splitlines(), atlasindex.Row("s.py", 3, 6, "f", "", 0, 0)), "def f():"),
            ("no change, no parts", repomap.touched(root, []), {"changed": [], "callers": [], "left_out": 0}),
            ("a cut record says so", (len(cut["changed"]), cut["left_out"]), (1, 3)),
            ("a part is found where it moved", stands["load"], [6, 7]),
            ("a part that did not move", stands["main"], [4, 6]),
            ("a part that is gone", gone["load"], None),
        ]  # fmt: skip


RULES = (
    (links, "a call reaches the part it names", "`rows.append` read as a function named append in another file"),
    (follows_edits, "the map follows an edit", "a map of the code as it used to be"),
    (after_a_change, "a change names its parts and their callers", "a kept line range that points at other code"),
    (budget, "a map costs no more than asked and says what it left out", "a cut map that reads as the whole one"),
)


def run(module: ModuleType) -> None:
    judged(module, "repomap", RULES)


if __name__ == "__main__":
    alone = ModuleType("repomap_cases")
    alone.__dict__["CASES"] = []
    run(alone)
