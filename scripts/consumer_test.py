#!/usr/bin/env python3
"""Regression cases for the atlas run FROM a consumer: its CI diff, its verify, and an ignored directory."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from types import ModuleType
from unittest.mock import patch

from testgroups import scratch_git as _git


def _env(module: ModuleType, **extra: str) -> dict:
    env = {k: v for k, v in os.environ.items() if k not in ("ATLAS_PATHS", "GITHUB_BASE_REF", "HEADRON_READ_ONLY")}
    return env | {"HEADRON_ROOT": str(module.ROOT), "PYTHONPATH": str(module.ROOT / "scripts")} | extra


def _pr_checkout(top: Path, depth: bool) -> Path:
    """A pull-request checkout as actions/checkout leaves it: HEAD detached on the PR, no local `main`."""
    origin, work, ci = top / "origin.git", top / "work", top / "ci"
    _git(top, "init", "-q", "--bare", "-b", "main", str(origin))
    _git(top, "clone", "-q", str(origin), str(work))
    (work / "README.md").write_text("# r\n")
    _git(work, "add", ".")
    _git(work, "commit", "-qm", "base")
    _git(work, "push", "-q", "origin", "HEAD:main")
    _git(work, "checkout", "-qb", "pr")
    (work / "a.py").write_text("x = 1\n")
    _git(work, "add", ".")
    _git(work, "commit", "-qm", "pr")
    _git(work, "push", "-q", "origin", "pr")
    _git(top, "init", "-q", str(ci))
    _git(ci, "remote", "add", "origin", f"file://{origin}")
    _git(ci, "fetch", "-q", *(["--depth", "1"] if depth else []), "origin", "+refs/heads/pr:refs/remotes/origin/pr")
    _git(ci, "checkout", "-q", "--detach", "origin/pr")
    return ci


def ci_base_case(module: ModuleType) -> None:
    """SIGHTED: GITHUB_BASE_REF=main diffed `main...HEAD` in a checkout holding only origin/main; the failure
    read as zero files and a consumer PR with two unroutable files passed."""
    script = str(module.ROOT / "scripts" / "atlasci.py")
    with tempfile.TemporaryDirectory() as top:
        ci = _pr_checkout(Path(top), depth=True)
        run = [sys.executable, script]
        seen = subprocess.run(
            run,
            cwd=ci,
            env=_env(module, GITHUB_BASE_REF="main"),
            capture_output=True,
            text=True,
            timeout=600,
            check=False,
        )
        if seen.returncode != 0 or "1 file(s)" not in seen.stdout or "origin/main" not in seen.stdout:
            raise SystemExit(
                f"FAIL atlasci on a PR checkout without local main: rc={seen.returncode} {seen.stdout[-300:]!r}"
            )
        blind = subprocess.run(
            run,
            cwd=ci,
            env=_env(module, GITHUB_BASE_REF="no-such-base"),
            capture_output=True,
            text=True,
            timeout=600,
            check=False,
        )
        if blind.returncode != 2 or "NOT RUN" not in blind.stdout:
            raise SystemExit(
                f"FAIL atlasci passed a PR it could not diff: rc={blind.returncode} {blind.stdout[-300:]!r}"
            )
    _moving_ref_refused(module)
    module.CASES.append(
        (
            "atlasci diffs a PR against origin/<base>, fetching it, and a diff it cannot take is NOT RUN; the "
            "reusable workflow refuses an atlas-ref that can move",
            "a reusable CI job exiting 0 over zero files because the base ref was a bare name",
        )
    )
    print("  ok    atlasci: PR base is origin/<base>, fetched when absent; a failed diff is NOT RUN")


def _moving_ref_refused(module: ModuleType) -> None:
    """The reusable workflow's own step, run by bash: a release tag or a full commit passes, all else refuses."""
    import yaml

    workflow = Path(__file__).resolve().parents[1] / ".github" / "workflows" / "atlas-reusable.yml"
    steps = yaml.safe_load(workflow.read_text())["jobs"]["resolve"]["steps"]
    names = [step["name"] for step in steps]
    check, pinned = names.index("Refuse an atlas-ref that can move"), names.index("Check out the pinned atlas")
    refs = {
        "v3.68.0": 0,
        "a" * 40: 0,
        "main": 1,
        "v3": 1,
        "v3.68.0-next": 1,
        "": 1,
        "a" * 39: 1,
        "refs/heads/v3.68.0": 1,
        "main\nv3.68.0": 1,
    }
    for ref, want in refs.items():
        ran = subprocess.run(
            ["bash", "-e", "-c", steps[check]["run"]],
            env=_env(module, ATLAS_REF=ref),
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )
        if check > pinned or ran.returncode != want or ("::error::" in ran.stdout) != bool(want):
            raise SystemExit(f"FAIL atlas-ref {ref!r}: rc={ran.returncode}, before its checkout={check < pinned}")


def _javascript_impact(impact: ModuleType) -> None:
    """Every static spelling reaches its consumers; every unreadable one says the scan is incomplete."""
    consumers = {
        "a.ts": 'export { x } from "./lib/target";\n',
        "b.ts": 'export * from "./lib/target.js";\n',
        "c.ts": 'import type { T } from "./lib/target.ts";\n',
        "d.js": 'import "./lib/target";\n',
        "e.jsx": 'import {\n  one,\n  two,\n} from "./lib/target";\n',
        "f.cjs": 'const t = require("./lib/target");\n',
        "g.mjs": 'const t = await import(/* chunk */ "./lib/target");\n',
        "h.ts": 'import x from "./a";\n',
        "deep/i.ts": 'import y from "../lib/target?raw";\n',
        "j.ts": 'import p from "./pkg";\n',
        "pkg/k.ts": 'import q from ".";\n',
    }
    deleted = ["lib/target.ts", "pkg/index.ts", "removed.py"]
    files = {
        **consumers,
        "other.ts": 'import z from "react";\nimport "./lib/kept";\napi.require(name);\n',
        "lib/kept.ts": "",
        "lib/target.ts": "",
        "pkg/index.ts": "",
        "package.json": '{"name": "mine"}',
        "removed.py": "",
        "uses.py": "import removed\n",
    }
    with tempfile.TemporaryDirectory() as repo:
        tree = Path(repo)
        _git(tree, "init", "-q")
        for name, text in files.items():
            (tree / name).parent.mkdir(parents=True, exist_ok=True)
            (tree / name).write_text(text)
        _git(tree, "add", ".")
        _git(tree, "commit", "-qm", "base")
        for name in deleted:
            (tree / name).unlink()
        found = impact.javascript_dependents(tree, deleted, "HEAD")
        if found != (sorted(consumers), True):
            raise SystemExit(f"FAIL static JavaScript and TypeScript impact: {found!r}")
        both = impact.dependents(tree, deleted, "HEAD")
        if both != (sorted([*consumers, "uses.py"]), True) or impact.python_dependents(tree, deleted, "HEAD") != (
            ["uses.py"],
            True,
        ):
            raise SystemExit(f"FAIL a mixed deletion moved the Python answer: {both!r}")
        if impact.javascript_dependents(tree, deleted, "missing-base") != ([], False):
            raise SystemExit("FAIL JavaScript impact without a base answered as if it had inspected one")
        unread = {
            "probe.ts": [
                "import(name)",
                'require("./x/" + name)',
                "require(`./x/${name}`)",
                'import "#inner/a"',
                'import "@/a"',
                'import "mine/a"',
            ],
            "tsconfig.json": ['{"compilerOptions": {"paths": {}}}'],
        }
        for name, texts in unread.items():
            for text in texts:
                (tree / name).write_text(text + "\n")
                _git(tree, "add", name)
                _git(tree, "commit", "-qm", "unreadable")
                partial, complete = impact.javascript_dependents(tree, deleted, "HEAD")
                if complete or partial != sorted(consumers):
                    raise SystemExit(f"FAIL {text!r} read as a complete scan: {partial!r}")
                _git(tree, "rm", "-q", name)
                _git(tree, "commit", "-qm", "readable again")
        for text in (
            '{"name": ["mine"]}',
            '{"name": {"a": 1}}',
            '{"name": 5}',
            "{bad",
            "[" * 200_000,
            "[]",
            '"mine"',
            "null",
            "5",
        ):
            (tree / "package.json").write_text(text)
            _git(tree, "commit", "-qam", "malformed manifest")
            try:
                answer = impact.javascript_dependents(tree, deleted, "HEAD")
            except (TypeError, RecursionError) as exc:
                raise SystemExit(f"FAIL package.json {text[:20]!r} crashed the scan: {type(exc).__name__}") from exc
            if answer[1]:
                raise SystemExit(f"FAIL package.json {text[:20]!r} read as a complete scan: {answer!r}")


def consumer_verify_case(module: ModuleType) -> None:
    """SIGHTED: `headron verify` in a consumer ran the atlas's own done set and wrote its marker into the atlas."""
    with tempfile.TemporaryDirectory() as repo:
        tree = Path(repo).resolve()
        _git(tree, "init", "-q")
        (tree / "bad.py").write_text("def broken(:\n")
        done = subprocess.run(
            [sys.executable, str(module.ROOT / "scripts" / "atlas.py"), "verify"],
            cwd=tree,
            env=_env(module),
            capture_output=True,
            text=True,
            timeout=600,
            check=False,
        )
        marker = tree / ".git" / "headron-last-verify.json"
        if done.returncode != 1 or "bad.py" not in done.stdout or "contract" in done.stdout or not marker.is_file():
            raise SystemExit(
                f"FAIL verify in a consumer: rc={done.returncode} marker={marker.is_file()} {done.stdout[-300:]!r}"
            )
    import branchstate  # noqa: PLC0415
    import consumergates  # noqa: PLC0415
    import consumerimpact  # noqa: PLC0415
    import verify  # noqa: PLC0415

    with tempfile.TemporaryDirectory() as repo:
        tree = Path(repo)
        _git(tree, "init", "-q")
        (tree / "removed.py").write_text("value = 1\n")
        (tree / "middle.py").write_text("import removed\n")
        (tree / "test_use.py").write_text("from middle import value\n")
        _git(tree, "add", ".")
        _git(tree, "commit", "-qm", "base")
        (tree / "removed.py").unlink()
        found, complete = consumerimpact.python_dependents(tree, ["removed.py"], "HEAD")
        if not complete or found != ["middle.py", "test_use.py"]:
            raise SystemExit(f"FAIL deleted Python dependency impact: {found!r}")
        if consumerimpact.python_dependents(tree, ["removed.py"], "missing-base") != ([], False):
            raise SystemExit("FAIL impact without a base answered as if it had inspected one")
        blind = consumergates.consumer_records(tree, ["removed.py"], "source_change", "missing-base")
        if [r["why"] for r in blind] != [
            "deleted or missing file: base or imports unresolved, dependents not fully inspected"
        ]:
            raise SystemExit(f"FAIL an uninspected deletion read as inspected: {blind!r}")
        seen = consumergates.consumer_records(tree, ["removed.py"], "source_change", "HEAD")
        if not any(r["path"] == "removed.py" and r["why"].endswith("dependent gates unresolved") for r in seen):
            raise SystemExit(f"FAIL an inspected deletion lost its own note: {seen!r}")
        good = '[{"gate":"unit_tests","state":"runnable","argv":["true"]}]'
        with patch.object(consumergates.subprocess, "run", return_value=subprocess.CompletedProcess([], 0, good, "")):
            with patch.object(consumerimpact, "python_dependents", return_value=(found, True)):
                records = consumergates.consumer_records(tree, ["removed.py"], "source_change", "HEAD")
        if not any(r["path"] == "removed.py" and r["state"] == "no_record" for r in records):
            raise SystemExit("FAIL deletion impact closed an incomplete obligation")
        if {r["path"] for r in records if r["state"] == "runnable"} != set(found):
            raise SystemExit("FAIL deletion impact did not route surviving dependents")

        (tree / "broken.py").write_text("import removed\ninvalid syntax !\n")
        _git(tree, "add", "broken.py")
        _git(tree, "commit", "-qm", "unparseable base")
        partial, complete = consumerimpact.python_dependents(tree, ["removed.py"], "HEAD")
        if complete or partial != found:
            raise SystemExit("FAIL unparseable base did not retain known dependents and mark the scan incomplete")
        with patch.object(consumergates.subprocess, "run", return_value=subprocess.CompletedProcess([], 0, good, "")):
            with patch.object(consumerimpact, "python_dependents", return_value=(partial, complete)):
                unknown = consumergates.consumer_records(tree, ["removed.py"], "source_change", "HEAD")
        if not any(r["state"] == "no_record" and "not fully inspected" in r["why"] for r in unknown):
            raise SystemExit(f"FAIL unparseable base did not retain an unknown obligation: {unknown!r}")
        if {r["path"] for r in unknown if r["state"] == "runnable"} != set(found):
            raise SystemExit("FAIL incomplete impact did not route known dependents")

    _javascript_impact(consumerimpact)

    with tempfile.TemporaryDirectory() as repo:
        tree = Path(repo)
        (tree / "a.py").touch()
        (tree / "b.py").touch()
        good = '[{"gate":"unit_tests","state":"runnable","argv":["true"]}]'
        for rc, output in ((0, ""), (0, "[]"), (0, "[null]"), (1, good)):
            results = [subprocess.CompletedProcess([], 0, good, ""), subprocess.CompletedProcess([], rc, output, "")]
            with patch.object(consumergates.subprocess, "run", side_effect=results):
                records = consumergates.consumer_records(tree, ["a.py", "b.py"], "source_change")
            if not any(r["path"] == "b.py" and r["state"] == "no_record" for r in records):
                raise SystemExit(f"FAIL missing discovery record: rc={rc} output={output!r}")
        for argv in ([], "true", [""], [None]):
            mixed = json.dumps(
                [
                    {"gate": "good", "state": "runnable", "argv": ["true"]},
                    {"gate": "bad", "state": "runnable", "argv": argv},
                ]
            )
            with patch.object(
                consumergates.subprocess, "run", return_value=subprocess.CompletedProcess([], 0, mixed, "")
            ):
                records = consumergates.consumer_records(tree, ["a.py"], "source_change")
            if not any(r["state"] == "no_record" and r["gate"] == "bad" for r in records):
                raise SystemExit(f"FAIL invalid runnable gate was overlooked: {argv!r}")
        _git(tree, "init", "-q")
        _git(tree, "add", "a.py")
        _git(tree, "commit", "-qm", "base")
        (tree / "a.py").unlink()
        (tree / "new").mkdir()
        (tree / "new" / "c.py").touch()
        files, reason = verify.consumer_files(tree, "HEAD")
        if (
            reason
            or "a.py" not in files
            or "new/c.py" not in files
            or not any(
                r["path"] == "a.py" and r["state"] == "no_record"
                for r in consumergates.consumer_records(tree, files, "source_change")
            )
        ):
            raise SystemExit("FAIL a deleted consumer file vanished from gate discovery")
    with (
        patch.object(branchstate, "_git", side_effect=["abc"]),
        patch.object(branchstate, "diff_names", return_value=["missing.xyz"]),
        patch.object(branchstate, "_is_atlas", return_value=False),
        patch.object(branchstate, "consumer_gates", return_value=([], ["missing.xyz: no gate"])),
        patch.object(branchstate, "_passed", return_value=True),
        patch.object(branchstate.subprocess, "run"),
    ):
        if "NOT RUN" not in (branchstate.clean_checkout_errors(head="abc") or ""):
            raise SystemExit("FAIL a cached consumer landing passed unresolved gates")
    with (
        patch.object(branchstate, "_git", side_effect=["abc"]),
        patch.object(branchstate, "diff_names", return_value=["missing.xyz"]),
        patch.object(branchstate, "_is_atlas", return_value=False),
        patch.object(branchstate, "consumer_gates", return_value=([], [])),
        patch.object(branchstate, "_passed", return_value=True),
        patch.object(branchstate.subprocess, "run"),
    ):
        if "NOT RUN" not in (branchstate.clean_checkout_errors(head="abc") or ""):
            raise SystemExit("FAIL a consumer landing passed with no runnable gate")
    module.CASES.append(
        (
            "verify in a consumer runs the gates routed for ITS change and records the verdict in ITS git dir",
            "a consumer verified by the atlas's own contract, its dashboard never given a verdict",
        )
    )
    print("  ok    verify in a consumer proves the consumer's change and writes its marker there")


LAYERS = """layers:
  core: {paths: ['^core/', '^web/lib/']}
  app: {paths: ['^app/', '^web/app/', '^tool\\.go$']}
  docs: {suffixes: [.md, .yaml], imports: false}
"""


def own_layers_case(module: ModuleType) -> None:
    """A repository's own layers are held in its verify; a planted break of each kind is named (layershape.py)."""
    import layershape

    good = {
        ".atlas.yaml": LAYERS,
        "README.md": "x\n",
        "core/__init__.py": "",
        "core/base.py": "import os\n",
        "app/main.py": "from core import base\n",
        "web/lib/a.ts": "export const a = 1\n",
        "web/app/b.ts": "import { a } from '../lib/a'\n",
        "tool.go": "package main\n",
    }
    debt = LAYERS + "layer_debt: ['core/base.py>app/main.py']\n"
    plants = {
        "": {},
        "core/base.py>app/main.py: core imports app": {"core/base.py": "import app.main\n"},
        "web/lib/a.ts>web/app/b.ts: core imports app": {"web/lib/a.ts": "import '../app/b'\n"},
        "core/base.py>app/main.py: core": {"core/base.py": "def f():\n    from ..app import main\n"},
        "stray.py is in no layer": {"stray.py": ""},
        "layer_debt names core/base.py>app/main.py, which is gone": {".atlas.yaml": debt},
        "layers/core needs paths or suffixes": {".atlas.yaml": "layers:\n  core: {path: x}\n"},
        "is not a regular expression": {".atlas.yaml": "layers:\n  core: {paths: ['(']}\n"},
        "layer_debt must be a list": {".atlas.yaml": LAYERS + "layer_debt: x\n"},
    }
    for finding, changed in plants.items():
        with tempfile.TemporaryDirectory() as scratch:
            tree = Path(scratch).resolve()
            for name, text in {**good, **changed}.items():
                (tree / name).parent.mkdir(parents=True, exist_ok=True)
                (tree / name).write_text(text)
            _git(tree, "init", "-q")
            _git(tree, "add", ".")
            row = layershape.row(tree) or {}
            if row.get("verdict") != ("FAIL" if finding else "PASS") or finding not in row["why"]:
                raise SystemExit(f"FAIL own layers: wanted {finding or 'a pass'!r}, got {row}")
            if not finding and "not read in 1" not in row["why"]:
                raise SystemExit(f"FAIL own layers: the Go file it did not read is not said: {row}")
            (tree / ".atlas.yaml").write_text("atlas:\n  ref: v1\n")
            if layershape.row(tree) is not None:
                raise SystemExit("FAIL own layers: a repository that declares none got a row")
    module.CASES.append(
        (
            "another repository's own layers are held in its verify, each planted break named",
            "a layer order written down where nothing refuses the import that breaks it",
        )
    )
    print("  ok    a repository's own layers are enforced: upward import, stray file, stale debt, bad declaration")


def ignored_directory_case(module: ModuleType) -> None:
    """SIGHTED: a gitignored `build/` left by an install failed the contract for every consumer of the runtime."""
    import dirscope  # noqa: PLC0415

    ignored, fresh = module.ROOT / "build", module.ROOT / "headron_plant_unscoped"
    if ignored.exists() or fresh.exists():
        raise SystemExit(f"FAIL ignored-directory case cannot plant: {ignored} or {fresh} already exists")
    try:
        (ignored / "lib").mkdir(parents=True)
        (ignored / "lib" / "x").write_text("x")
        fresh.mkdir()
        (fresh / "x").write_text("x")
        found = dirscope.tree_directories()
    finally:
        shutil.rmtree(ignored, ignore_errors=True)
        shutil.rmtree(fresh, ignore_errors=True)
    if "build" in found or "headron_plant_unscoped" not in found:
        raise SystemExit(
            f"FAIL tree_directories: ignored build counted={'build' in found}, new directory missed={'headron_plant_unscoped' not in found}"
        )
    # ONE PLACE PER PATH, HOWEVER IT IS SPELLED: read off raw text, `./x` had no scope and a `..` that
    # lands in scripts/ answered with the first directory written.
    places = {
        "./scripts/atlas.py": "scripts",
        "scripts//atlas.py": "scripts",
        "scripts\\atlas.py": "scripts",
        "examples/../scripts/atlas.py": "scripts",
        "../scripts/atlas.py": "",
    }
    spelled = {path: dirscope.scope_for(path)[0] for path in places}
    if spelled != places:
        raise SystemExit(f"FAIL scope_for: one path, several places by spelling: {spelled}")
    module.CASES.append(
        (
            "a gitignored directory is not in the tree, a new unignored one still is, and a path finds one place however spelled",
            "an install leftover failing the contract for every consumer, or a scope read off `./` or `..` text",
        )
    )
    print("  ok    dirscope: a gitignored directory is not scoped; a new one still fails loudly; spellings agree")


def documented_install_cases(module: ModuleType) -> None:
    """SIGHTED: README advertised an index install the index did not carry, and nothing executed it."""
    plants = (
        (
            "docs/CONSUMING.md",
            "\nheadron --where\n",
            "\npipx install headron-software\nheadron --where\n",
            "an install line in a document that nothing executes",
        ),
        (
            "llms-install.md",
            "uvx --from headron headron-mcp",
            "uvx headron-software",
            "a pointer at the old package name, which still works and so is never reported",
        ),
        (
            "scripts/cipipeline.py",
            "python scripts/cli_test.py --install",
            "true",
            "a documented install with no CI job running it",
        ),
    )
    for rel, find, repl, kills in plants:
        with module.mutated(rel, lambda s, f=find, r=repl: s.replace(f, r, 1)):
            module.case(
                "documented_install_runs FAILS when its property is broken",
                kills,
                True,
                "documented_install_runs",
                by="inv:documented_install_runs",
            )


def _closure_verdict(has_git: bool, installed: set[str]) -> str | None:
    """The closure invariant's answer for a tree with or without .git and exactly these packages installed."""
    import importlib.metadata as md

    import closureinv

    declared = {"headron-software": ["pyyaml<7", 'jsonschema>=4; extra == "crosscheck"'], "jsonschema": ["rpds-py>=1"]}

    def requires(name: str) -> list[str]:
        if name not in installed:
            raise md.PackageNotFoundError(name)
        return declared.get(name, [])

    with tempfile.TemporaryDirectory() as tree:
        if has_git:
            (Path(tree) / ".git").mkdir()
        with (
            patch.object(md, "requires", requires),
            patch.object(md, "version", lambda name: str(requires(name))),
            patch.object(closureinv, "ROOT", Path(tree)),
        ):
            return closureinv._inv_dependency_count_is_the_closure()


def plain_install_case(module: ModuleType) -> None:
    """SIGHTED at 3.69.0: every clean install answered FAIL to `headron`, over an extra nobody had asked for."""
    plain = {"headron-software", "pyyaml"}
    passes = _closure_verdict(False, plain)
    fails = {
        "a git checkout": _closure_verdict(True, plain),
        "half an extra": _closure_verdict(False, plain | {"jsonschema"}),
        "a missing dependency": _closure_verdict(False, plain - {"pyyaml"}),
    }
    quiet = [name for name, why in fails.items() if "locked but not installed" not in str(why)]
    if passes is not None or quiet:
        raise SystemExit(f"FAIL the closure check: a plain install answered {passes!r}; passed wrongly: {quiet}")
    name = "a plain install passes the closure check; a checkout, half an extra or a missing dependency fails"
    module.CASES.append((name, "a clean install answering FAIL to its own first command"))
    print(f"  ok    {name}")


def run(module: ModuleType) -> None:
    from testgroups import run_group

    for group in (
        ci_base_case,
        consumer_verify_case,
        ignored_directory_case,
        own_layers_case,
        documented_install_cases,
        plain_install_case,
    ):
        run_group(module, group.__name__, group)
