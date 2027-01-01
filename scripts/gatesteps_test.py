"""Planted cases for gatesteps.py: a file's gates, the tests that call a file, and an optional part that is absent."""

from __future__ import annotations

import contextlib
import os
import tempfile
from collections.abc import Iterator
from pathlib import Path
from types import ModuleType
from typing import Any
from unittest import mock

import extension
from gatesteps import steps
from testgroups import judged, scratch_git

WANTED = ["unit_tests", "compiler_or_typechecker", "focused_tests"]


@contextlib.contextmanager
def _scratch() -> Iterator[Path]:
    before = Path.cwd()
    with tempfile.TemporaryDirectory() as folder:
        scratch_git(folder, "init", "--quiet")
        os.chdir(folder)
        try:
            yield Path(folder)
        finally:
            os.chdir(before)


def _tests_run(built: dict[str, Any]) -> list[str]:
    named = next(name for name, labels in built["covers"].items() if any(x.startswith("unit_tests") for x in labels))
    return next(node["in"]["argv"] for node in built["nodes"] if node["id"] == named)


def _steps() -> list[tuple[str, object, object]]:
    with _scratch() as folder:
        (folder / "test_kit.py").write_text("def test_a():\n    assert True\n", encoding="utf-8")
        built = steps(["test_kit.py"], WANTED)
        unknown = steps(["test_kit.py"], ["no_such_gate"])
        (folder / "test_kit.py").write_text("def test_a():\n    assert 1\n", encoding="utf-8")
        edited = steps(["test_kit.py"], WANTED)
    of = {label.split(":")[0]: name for name, labels in built["covers"].items() for label in labels}
    needs = {node["id"]: node["needs"] for node in built["nodes"]}
    return [
        ("tests wait for the parse", needs[of["unit_tests"]], [of["compiler_or_typechecker"]]),
        ("one command that answers two gates is one step", of["unit_tests"] == of["focused_tests"], True),
        ("an edit changes the steps", built["nodes"] == edited["nodes"], False),
        ("a gate nothing answers is named", (unknown["nodes"], len(unknown["owed"] + unknown["not_run"])), ([], 1)),
    ]


def _callers() -> list[tuple[str, object, object]]:
    with _scratch() as folder:
        (folder / "tests").mkdir()
        (folder / "area.py").write_text("def made():\n    return 1\n", encoding="utf-8")
        (folder / "lone.py").write_text("def lonely():\n    return 1\n", encoding="utf-8")
        (folder / "tests" / "test_all.py").write_text(
            "from area import made\n\n\ndef test_it():\n    made()\n", encoding="utf-8"
        )
        (folder / "helper_test.py").write_text("import area\n\narea.made()\n", encoding="utf-8")
        scratch_git(folder, "add", "-A")
        os.chdir(folder / "tests")
        with mock.patch.dict(os.environ, {"HEADRON_HOME": str(folder / "home")}):
            called = _tests_run(steps(["../area.py"], WANTED))
            alone = _tests_run(steps(["../lone.py"], WANTED))
    return [
        (
            "a file is tested by the tests that call it",
            called,
            ["pytest", "-v", "-p", "no:cacheprovider", "test_all.py"],
        ),
        ("a file no test calls runs them all", alone, ["pytest"]),
    ]


def _parts() -> list[tuple[str, object, object]]:
    with mock.patch.object(extension, "atlas", return_value={}):
        absent = extension.load("goals")
    with mock.patch.object(extension, "atlas", return_value={"extensions": {"goals": "json"}}):
        held = extension.load("goals").__name__
    return [("a role nothing fills is None", absent, None), ("a declared one is its module", held, "json")]


RULES = (
    (
        _steps,
        "a file's gates build once each, the parse first",
        "tests run on a file that does not parse, or one suite run once per gate name",
    ),
    (
        _callers,
        "a changed file is tested by the tests that call it",
        "the whole suite run for one file, or a file whose callers were never run",
    ),
    (_parts, "a tree without an optional part is whole", "a missing part that crashes every command"),
)


def run(module: ModuleType) -> None:
    judged(module, "gatesteps", RULES)
