"""Gate adoption regression cases."""

import os
import sys
import tempfile
from collections.abc import Callable
from contextlib import AbstractContextManager
from pathlib import Path


def gate_adoption_cases(CASES: list) -> None:
    """A formatter runs only where the repository adopted it; a tool never reads a dialect it cannot parse.
    MEASURED AT 3.62.0 on 8 public repositories: 31 of 58 FAIL rows were an unadopted formatter, and `jq` on
    a commented devcontainer.json and hadolint on `RUN <<EOF` failed files that were correct."""
    from atlas_landing_test import _placed

    fmt = {
        "no config: prettier proves nothing": ({"a.ts": "x\n"}, "a.ts", ["prettier", "--check"], "prettier"),
        "config in a subfolder adopts it there": (
            {"web/.prettierrc": "{}", "web/a.ts": ""},
            "web/a.ts",
            ["prettier", "--check"],
            None,
        ),
        "package.json naming it adopts it": (
            {"package.json": '{"devDependencies": {"prettier": "3"}}', "a.ts": ""},
            "a.ts",
            ["prettier", "--check"],
            None,
        ),
        "a dependency that only contains the name is not it": (
            {"package.json": '{"x": "eslint-config-prettier"}', "a.ts": ""},
            "a.ts",
            ["prettier", "--check"],
            "prettier",
        ),
        ".editorconfig alone is no adoption": (
            {".editorconfig": "[*.sh]\nindent_size = 2\n", "a.sh": ""},
            "a.sh",
            ["shfmt", "-d"],
            "shfmt",
        ),
        "an .editorconfig key only shfmt reads adopts shfmt": (
            {".editorconfig": "[*.sh]\nswitch_case_indent = true\n", "a.sh": ""},
            "a.sh",
            ["shfmt", "-d"],
            None,
        ),
        "a shfmt key adopts no other formatter": (
            {".editorconfig": "[*.sh]\nswitch_case_indent = true\n", "a.ts": ""},
            "a.ts",
            ["prettier", "--check"],
            "prettier",
        ),
        "a workflow naming it adopts it": (
            {".github/workflows/ci.yml": "run: shfmt -d .\n", "a.sh": ""},
            "a.sh",
            ["shfmt", "-d"],
            None,
        ),
        "[tool.ruff] adopts ruff format": (
            {"pyproject.toml": "[tool.ruff]\nline-length = 99\n", "a.py": ""},
            "a.py",
            ["ruff", "format", "--check"],
            None,
        ),
        "a toolchain's own formatter always runs": ({"a.rs": ""}, "a.rs", ["rustfmt", "--check"], None),
    }
    for name, (files, target, argv, why) in fmt.items():
        placed = _placed(files, target, "formatter", argv)
        if (why is None) != ("why" not in placed) or why and why not in placed["why"]:
            raise SystemExit(f"FAIL formatter adoption, {name}: {placed}")
    if "no repository" not in _placed({"a.ts": ""}, "a.ts", "formatter", ["prettier", "--check"], repo=False).get(
        "why", ""
    ):
        raise SystemExit("FAIL a file in no repository was handed to a repository's chosen formatter")
    import gateplace  # noqa: PLC0415

    here = Path.cwd()
    with tempfile.TemporaryDirectory() as outside:  # `headron check` from an install: no repository at the cwd
        os.chdir(outside)
        try:
            off_tree = gateplace.placement("scripts/doctor.py", "formatter", ["ruff", "format", "--check"])
        finally:
            os.chdir(here)
    if "why" in off_tree:
        raise SystemExit(f"FAIL a tree-relative path read from outside the tree lost its repository: {off_tree}")
    dialects = {
        "a commented JSON file is JSONC": ("x.json", '{\n  // note\n  "a": 1,\n}\n', ["jq", "empty"], "JSONC"),
        "strict JSON still runs jq": ("x.json", '{"a": 1}\n', ["jq", "empty"], None),
        "JSON broken in every reader still runs jq": ("x.json", '{"a": \n', ["jq", "empty"], None),
        "a RUN heredoc is not for hadolint": (
            "Dockerfile",
            "FROM alpine\nRUN <<EOF\necho hi\nEOF\n",
            ["hadolint", "--failure-threshold", "error"],
            "heredoc",
        ),
        "a here-string is no heredoc": (
            "Dockerfile",
            "FROM alpine\nRUN cat <<<'hi'\n",
            ["hadolint", "--failure-threshold", "error"],
            None,
        ),
    }
    suites = {
        "vitest cannot read a node:test file": ('import { test } from "node:test";\n', True),
        "nor one that requires it": ("const test = require('node:test');\n", True),
        "a vitest suite still runs": ('import { test } from "vitest";\n', False),
        "a comment naming node:test changes nothing": ('// from "node:test"\ntest("a", () => {});\n', False),
    }
    vitest = ["vitest", "run"]
    for name, (body, unread) in suites.items():
        placed = _placed({"package.json": "{}", "a.test.ts": body}, "a.test.ts", "unit_tests", vitest)
        if unread != ("node:test" in placed.get("why", "")):
            raise SystemExit(f"FAIL dialect, {name}: {placed}")
    own = {"package.json": '{"scripts": {"test": "node --test"}}', "a.test.ts": 'import "node:test";\n'}
    if _placed(own, "a.test.ts", "unit_tests", vitest).get("argv") != ["npm", "run", "test"]:
        raise SystemExit("FAIL a node:test project lost its own declared test script")
    entry = '{ // a Worker\n "main": "dist/entry.py" }\n'
    dry_run = ["wrangler", "deploy", "--dry-run", "--config"]
    workers = {
        "an ignored entry nobody built is no verdict": ({".gitignore": "dist/\n"}, True),
        "a missing entry git does not ignore still runs": ({}, False),
        "a built entry still runs": ({".gitignore": "dist/\n", "w/dist/entry.py": ""}, False),
    }
    for name, (files, unread) in workers.items():
        tree = {"w/wrangler.jsonc": entry, **files}
        placed = _placed(tree, "w/wrangler.jsonc", "compiler_or_typechecker", dry_run)
        if unread != ("not built here" in placed.get("why", "")):
            raise SystemExit(f"FAIL unbuilt entry, {name}: {placed}")
    needs = '{"devDependencies": {"@types/node": "22"}}'
    projects = {
        "declared packages nobody installed are no verdict": ({"p/package.json": needs}, True),
        "an installed project still runs": ({"p/package.json": needs, "p/node_modules/x/a": ""}, False),
        "a workspace installs above the project": ({"p/package.json": needs, "node_modules/x/a": ""}, False),
        "a manifest that declares no package still runs": ({"p/package.json": "{}"}, False),
        "a project with no manifest still runs": ({}, False),
        "a manifest that is not JSON still runs": ({"p/package.json": "{"}, False),
    }
    for name, (files, unread) in projects.items():
        tree = {"p/tsconfig.json": "{}", "p/a.ts": "", **files}
        placed = _placed(tree, "p/a.ts", "compiler_or_typechecker", ["tsc", "--noEmit"])
        if unread != ("not installed here" in placed.get("why", "")):
            raise SystemExit(f"FAIL uninstalled project, {name}: {placed}")
    for name, (target, body, argv, why) in dialects.items():
        placed = _placed({target: body}, target, "compiler_or_typechecker", argv)
        if (why is None) != ("why" not in placed) or why and why not in placed["why"]:
            raise SystemExit(f"FAIL dialect, {name}: {placed}")
    CASES.append(
        (
            f"a formatter runs only where the repository adopts it ({len(fmt) + 1} trees)",
            "prettier, shfmt, taplo or ruff reporting FAIL on a repository that never chose that style",
        )
    )
    CASES.append(
        (
            f"jq skips only JSONC and hadolint only a heredoc; a file broken everywhere still runs ({len(dialects)} files)",
            "a gate reporting FAIL on a dialect its tool cannot read, or a broken file hidden as unreadable",
        )
    )
    print("  ok    a formatter runs only where adopted, and a tool never reads a dialect it cannot parse")


def gate_root_cases(CASES: list) -> None:
    """A landing gate runs against the clean checkout it was given, never an inherited HEADRON_ROOT."""
    import branchstate

    probe = [sys.executable, "-c", "import os; print(os.environ.get('HEADRON_ROOT', ''))"]
    with tempfile.TemporaryDirectory() as clean, tempfile.TemporaryDirectory() as elsewhere:
        old = os.environ.get("HEADRON_ROOT")
        os.environ["HEADRON_ROOT"] = elsewhere
        try:
            code, out = branchstate.run_gate(probe, Path(clean))
        finally:
            if old is None:
                os.environ.pop("HEADRON_ROOT", None)
            else:
                os.environ["HEADRON_ROOT"] = old
        if code != 0 or out.strip() != str(Path(clean)):
            raise SystemExit(f"FAIL a landing gate saw HEADRON_ROOT={out.strip()!r}, expected its clean checkout")
    CASES.append(
        (
            "a landing gate runs with HEADRON_ROOT pinned to its clean checkout",
            "an inherited HEADRON_ROOT pointed the gate at another tree",
        )
    )
    print("  ok    a landing gate runs with HEADRON_ROOT pinned to its clean checkout")


def own_test_cases(CASES: list, mutated: Callable[[str, Callable[[str], str]], AbstractContextManager[object]]) -> None:
    """A per-file runner gets the changed file's OWN test, never the whole suite and never a stranger's."""
    import importlib  # noqa: PLC0415

    import gateplace  # noqa: PLC0415
    from atlas_landing_test import _placed

    def runs(files: dict[str, str], target: str) -> list[str]:
        return _placed(files, target, "unit_tests", ["pytest"]).get("argv") or []

    def wrong() -> str | None:
        importlib.reload(gateplace)
        cases = {
            "a source with a sibling runs it": ({"a.py": "", "a_test.py": ""}, "a.py", "a_test.py"),
            "the other naming is read too": ({"b.py": "", "test_b.py": ""}, "b.py", "test_b.py"),
            "a test runs itself": ({"c_test.py": ""}, "c_test.py", "c_test.py"),
            "no sibling keeps the whole suite": ({"d.py": "", "e_test.py": ""}, "d.py", None),
        }
        for name, (files, target, test) in cases.items():
            argv = runs(files, target)
            if (test is None and argv != ["pytest"]) or (test and Path(argv[-1]).name != test):
                return f"{name}: {argv}"
            if test and "no:cacheprovider" not in argv:
                return f"{name}: a check must not write a .pytest_cache: {argv}"
            if test and "-v" not in argv:
                return f"{name}: only -v says which tests skipped every subtest: {argv}"
        return None

    if problem := wrong():
        raise SystemExit(f"FAIL {problem}")
    with mutated(
        "scripts/gateplace.py",
        lambda s: s.replace("if per_file and (target := own_test(", "if False and (target := own_test(", 1),
    ):
        if wrong() is None:
            raise SystemExit("FAIL the own-test case passed with the narrowing removed")
    importlib.reload(gateplace)
    CASES.append(
        (
            "a changed file's unit gate runs its own test, so the fast loop proves a small edit in seconds",
            "bare pytest for one edited file: the whole suite, so the fast loop dropped the row and ran no test",
        )
    )
    print("  ok    a changed file's unit gate runs its own test, so the fast loop proves a small edit in seconds")
