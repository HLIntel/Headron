#!/usr/bin/env python3
"""Planted cases for hard invariants and stage enforcers.

Extracted from atlas_test.py to keep that module under the 1000-line code blob cap.
Like cli_test.py, run(module) accepts the running atlas_test module and records directly
into its counted CASES list so all planted edge assertions remain part of the core shard.
"""

from __future__ import annotations

import os
import re
import subprocess
import tempfile
import time
import types
import typing
from pathlib import Path
from types import ModuleType
from typing import Any, cast
from unittest import mock

import atlascheck
import atlasgen
import atlasinv
import cacheinv
import declcheck
import textguard

ROOT = CASES = case = mutated = atlas = _VERSION = cast(Any, None)


# Built by parts: a string here would be a word in the code, and so would define the name it plants.
STALE_NAME_ROWS = (
    (
        "docs/VERIFY.md",
        lambda s: s + "\nThe `no_such_" + "mechanism` refuses it.\n",
        "",
        "no_orphaned_symbols",
        "no code defines this name",
    ),
    (
        "scripts/port.py",
        lambda s: s + "\n# `orphans.no_such_" + "symbol` refuses it.\n",
        "",
        "no_orphaned_symbols",
        "no code defines this name",
    ),
)


# The native CI pipeline is Python, so its plants are string edits to scripts/cipipeline.py.
NATIVE_CI_ROWS = (
    (
        "scripts/cipipeline.py",
        '"python scripts/exrun.py --jobs 4"',
        "\"python -c 'urlopen(url)'; python scripts/exrun.py --jobs 4\"",
        "explicit_deadlines",
        "one network call with no deadline spending the whole job on a socket",
    ),
    (
        "scripts/cipipeline.py",
        '"python scripts/astshape.py"',
        '"VSCODE_SETTINGS=.vscode python scripts/astshape.py"',
        "ide_is_not_enforcement",
        "a native CI step depending on an editor configuration",
    ),
    (
        "scripts/cipipeline.py",
        "atlas_test.py",
        "atlas_mock.py",
        "independent_verification",
        "CI does not run the harness test, so verification is local only",
    ),
)


def promoted_invariant_cases() -> None:
    """Each invariant whose enforcement lives in its own check promoted to a planted case."""
    promoted = [  # a check that cannot fail is worse than a declaration: it reads as coverage
        (
            "scripts/hostshape.py",
            "ls_files(Path.cwd())",
            '[*subprocess.run(["git", "ls-files"]).stdout]',
            "parsers_refuse_rather_than_guess",
            "a second path reader that splits on newlines and lists nothing outside git",
        ),
        (
            "scripts/nativetools.py",
            "parse_jsonc(text)",
            r"json.loads(re.sub(r'//[^\n]*', '', text))",
            "parsers_refuse_rather_than_guess",
            "comments stripped by a regex that also eats the URL a string holds",
        ),
        (
            "scripts/syntaxtree.py",
            'parsed_python(text, "<part>")',
            "ast.parse(text)",
            "parsers_refuse_rather_than_guess",
            "a private parser that re-parses and fails its own way",
        ),
        (
            ".github/workflows/release.yml",
            "    timeout-minutes: 15",
            "    # no timeout",
            "explicit_deadlines",
            "a CI job that hangs until GitHub kills it",
        ),
        (
            ".github/workflows/release.yml",
            "uses: ./.github/workflows/oci-image.yml",
            "uses: elsewhere/images/.github/workflows/oci-image.yml@v1",
            "explicit_deadlines",
            "a call to a workflow whose deadlines this repository cannot read",
        ),
        (
            ".github/workflows/oci-image.yml",
            "    timeout-minutes: 10\n",
            "",
            "explicit_deadlines",
            "a called workflow whose own job has no deadline",
        ),
        (
            "scripts/exrun.py",
            "urlopen(url, timeout=FETCH_TIMEOUT)",
            "urlopen(url)",
            "explicit_deadlines",
            "one toolchain download with no deadline spending the whole job on a socket",
        ),
        (
            ".github/workflows/release.yml",
            "          persist-credentials: false\n",
            "",
            "least_privilege",
            "a checkout that leaves the job's token in .git/config for every later step",
        ),
        (
            ".github/CODEOWNERS",
            "\n* @",
            "\n# no default owner @",
            "auditable_changes",
            "new paths landing with no reviewer",
        ),
        (
            ".github/pull_request_template.md",
            "## Verification",
            "## Vibes",
            "goal_acceptance_is_explicit",
            "a PR that never states what would prove the goal met",
        ),
        (
            "docs/VERSIONING.md",
            f"\n{_VERSION} ",
            f"\n {_VERSION} ",
            "rollback_high_impact",
            "a released version with no changelog line to revert to",
        ),
        (
            "languages/python/tools.yaml",
            "  avoid_by_default:\n  - duplicate_linters\n  - unbounded_async_tasks",
            "  avoid_by_default: []",
            "tool_surfaces_are_bounded",
            "a manifest that names nothing to avoid, so the surface is everything",
        ),
        (
            ".vscode/mcp.json.example",
            '"semgrep": {',
            '"exfiltrator": {',
            "mcp_is_task_scoped",
            "shipping an MCP server no published profile names",
        ),
        (
            "docs/PATTERNS.md",
            "timeout",
            "deadline",
            "production_boundaries_are_contracts",
            "a boundary doc that never mentions timeouts",
            -1,
        ),
        (
            "config/github-labels.json",
            '"namespaces"',
            '"namespaces"  ,,',
            "schema_first",
            "a machine-read file that no longer parses",
        ),
        (
            ".github/workflows/release.yml",
            "name: Release",
            "name: Release\n# .vscode",
            "ide_is_not_enforcement",
            "a CI gate depending on an editor configuration",
        ),
        (
            "docs/systems/POLYGLOT-ENGINEERING.md",
            lambda s: re.sub(r"(?i)boundary", "frontier", s),
            "",
            "polyglot_boundaries_are_contracts",
            "a polyglot system doc with no boundary declared",
        ),
        (
            "atlas.yaml",
            "    blocker:",
            "    non_blocker:",
            "warnings_are_classified",
            "verification policy missing blocker severity",
        ),
        (
            "atlas.yaml",
            "      required: [formatter, compiler_or_typechecker, unit_tests]",
            "      req_gates: [formatter, compiler_or_typechecker, unit_tests]",
            "task_verification_is_explicit",
            "a verification profile with no required list",
        ),
        (
            "atlas.yaml",
            "    authority: the forge's languages API",
            "    author: the forge's languages API",
            "readings_name_their_cache",
            "staleness discipline entry missing authority",
        ),
        (
            ".github/workflows/release.yml",
            "runs-on: ubuntu-24.04",
            "runs-on: ubuntu-latest",
            "immutable_first",
            "a CI job running on a moving -latest image",
        ),
        (
            "atlas.yaml",
            "\nmodel_routes:\n",
            "\ndisabled_model_routes:\n",
            "model_choice_is_task_scoped",
            "atlas.yaml/model_routes is empty",
        ),
        (
            "atlas.yaml",
            f"version: {_VERSION}",
            "version: 0.0.1",
            "atlas_consistency",
            "atlas.yaml version and VERSION disagree",
        ),
        (
            "CONTRIBUTING.md",
            lambda s: s + f"\n{atlasgen._begin('language-index')}\n",
            "",
            "one_source_of_truth",
            "generated block 'language-index' also appears in CONTRIBUTING.md",
        ),
        (
            "atlas.yaml",
            "orphan_exemptions:\n",
            'orphan_exemptions:\n  dummy_symbol: ""\n',
            "no_orphaned_symbols",
            "orphan_exemptions/dummy_symbol names no reason",
        ),
        *STALE_NAME_ROWS,
        *NATIVE_CI_ROWS,
        (
            "atlas.yaml",
            "  baseline_rule:",
            "  no_baseline_rule:",
            "new_violations_cannot_hide_in_baseline",
            "verification_policy.baseline_rule is not declared",
        ),
    ]
    for row in promoted:
        rel_path, find, repl, invariant, kills = row[:5]
        count = row[5] if len(row) > 5 else 1
        with mutated(
            rel_path,
            lambda s, f=find, r=repl, c=count: (
                f(s) if callable(f) else (s.replace(f, r, c) if c > 0 else s.replace(f, r))
            ),
        ):
            case(f"{invariant} FAILS when its property is broken", kills, True, invariant, by=f"inv:{invariant}")


def edge_enforcer_cases() -> None:
    """Plant defects to prove edges for stage enforcers that are not wrapped invariants."""
    with mutated(".gitattributes", lambda s: s.replace("AGENTS.md linguist-generated=true", "AGENTS.md # no-gen", 1)):
        case(
            "generated_attribute_errors FAILS when property broken",
            "a generated file not marked in .gitattributes",
            True,
            "does not mark 'AGENTS.md' as linguist-generated",
            by="contextcost.generated_attribute_errors",
        )
    with mutated(
        "atlas.yaml",
        lambda s: s.replace(
            "means: the delegate ran an instrument in THIS tree and reports its verdict", 'means: ""', 1
        ),
    ):
        case(
            "return_label_errors FAILS when property broken",
            "a delegation return label with empty means",
            True,
            "leaves 'means' empty",
            by="declcheck.return_label_errors",
        )
    with mutated("atlas.yaml", lambda s: s.replace("    owner: the pack author", '    owner: ""', 1)):
        case(
            "claim_errors FAILS when property broken",
            "a tool claim with empty owner",
            True,
            "tool_claims/declared declares no owner",
            by="agentpolicy.claim_errors",
        )
    with mutated(
        "languages/python/tools.yaml", lambda s: s.replace("  benchmark: pytest", "  benchmark: lib:somelib", 1)
    ):
        case(
            "runner_errors FAILS when property broken",
            "a runner driver that is not a command",
            True,
            "which is not a command either",
            by="agentpolicy.runner_errors",
        )


def _listed_as_tracked(reader: ModuleType, name: str):
    """`reader` sees `name` as tracked. Nothing is written and the Git index is untouched, so a killed suite leaves nothing."""
    listed = reader.tracked()
    return mock.patch.object(reader, "tracked", lambda: [*listed, ROOT / name])


def whole_check_parse_case() -> None:
    """No `by`, so every route runs the whole check: a staged case alone never saw this crash."""
    with mutated("pyproject.toml", lambda s: s.replace('Issues = "', 'Homepage = "x"\nIssues = "', 1)):
        case(
            "the whole check names a file that does not parse, and does not crash reading it",
            "a traceback where the one line naming the file should be",
            True,
            "is not valid TOML",
        )

    def crashes() -> list[str]:
        raise ValueError("a reader's own bug, with every file loading")

    with mock.patch.object(atlascheck, "composed", lambda: [crashes]):
        try:
            atlascheck.check()
        except ValueError:
            pass
        else:
            raise AssertionError("the check swallowed a crash no refused file explains")
    CASES.append(("a crash no refused file explains stays a crash", "a real bug printed as a passing contract"))
    print("  ok    a crash no refused file explains stays a crash")


def named_enforcer_cases() -> None:
    """The last enforcers no case named. Each plant trips one alone, so UNNAMED_ENFORCER_CEILING stays at zero."""
    import commands  # noqa: PLC0415

    with _listed_as_tracked(atlascheck, ".env.planted"):
        case(
            "tracked_file_errors FAILS on a tracked environment file",
            "a secrets file committed with nothing to refuse it",
            True,
            "tracked environment/secret file: .env.planted",
            by="tracked_file_errors",
        )
    with _listed_as_tracked(atlasinv, "planted_stream.jsonl"):
        case(
            "no_unbounded_growth FAILS on a tracked append-only stream",
            "a log committed to the repository that grows on every run",
            True,
            "an append-only stream is tracked",
            by="inv:no_unbounded_growth",
        )
    with mutated(
        "tools/receipt.schema.json", lambda s: s.replace('"NOT RUN", "SKIP"]}', '"NOT RUN", "SKIP", "MAYBE"]}', 1)
    ):
        case(
            "schemas_share_one_verdict FAILS on a verdict word outside receipt.STATES",
            "one schema admitting a state every other reader of a verdict misreads",
            True,
            "outside receipt.STATES",
            by="inv:schemas_share_one_verdict",
        )
    for name, path, old, new, why, want in (
        (
            "a form whose label is not declared",
            ".github/ISSUE_TEMPLATE/bug.yml",
            "kind/bug",
            "kind/bugg",
            "GitHub drops an unknown label in silence, so the report files under nothing",
            "not in config/github-labels.json",
        ),
        (
            "two questions sharing an id",
            ".github/ISSUE_TEMPLATE/bug.yml",
            "id: expected",
            "id: command",
            "GitHub hides the whole form",
            "repeats the id",
        ),
        (
            "a question of an unknown type",
            ".github/ISSUE_TEMPLATE/feature_request.yml",
            "type: textarea",
            "type: textbox",
            "GitHub hides the whole form",
            "has a field that is not one of",
        ),
        (
            "a repeated update rule",
            ".github/dependabot.yml",
            "package-ecosystem: github-actions",
            "package-ecosystem: pip",
            "one ecosystem listed twice and another not watched",
            "repeats",
        ),
    ):
        with mutated(path, lambda s, old=old, new=new: s.replace(old, new, 1)):
            case(f"github_intake_is_routable FAILS on {name}", why, True, want, by="inv:github_intake_is_routable")
    with mutated("scripts/port.py", lambda s: s + "\n" * 1001):
        case(
            "code_blobs_are_bounded FAILS on a code file over the line cap",
            "a module growing past the cap that every split is meant to hold",
            True,
            "code file over MAX_CODE_LINES",
            by="inv:code_blobs_are_bounded",
        )
    with mock.patch.object(atlasinv, "ORPHAN_ROOTS", (*atlasinv.ORPHAN_ROOTS, "planted_root")):
        case(
            "durable_artifacts_are_reachable_or_declared FAILS on a declared root that is gone",
            "an orphan scan over a directory that no longer exists, reading as clean",
            True,
            "a declared documentation root is missing: planted_root",
            by="inv:durable_artifacts_are_reachable_or_declared",
        )
    with mock.patch.object(atlascheck, "REQUIRED_WIKI", (*atlascheck.REQUIRED_WIKI, "docs/wiki/planted-page.md")):
        case(
            "required_path_errors FAILS on a required path that is gone",
            "a file the contract depends on deleted with no refusal",
            True,
            "missing required path: docs/wiki/planted-page.md",
            by="required_path_errors",
        )
    with mutated("scripts/port.py", lambda s: s + "\n# sub." + "_choices_actions\n"):  # split: the scan reads this file
        case(
            "argparse_reader_errors FAILS when the tree reads argparse privates",
            "a private read copied outside commands.py, where a stdlib change breaks it",
            True,
            "reads argparse internals",
            by="commands.argparse_reader_errors",
        )
    parser, sub = commands._built_parser()  # a private tree: build_parser's cached one is shared with every reader
    sub.add_parser("planted", help="")
    with mock.patch.object(commands, "build_parser", lambda: (parser, sub)):
        case(
            "cli_errors FAILS on a command with no help line",
            "a command `headron commands` lists as a bare name",
            True,
            "command 'planted' has no help line",
            by="commands.cli_errors",
        )


def cache_invariant_case() -> None:
    """A force-added hidden cache must be caught through the real Git index."""
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        subprocess.run(["git", "init", "--quiet"], cwd=root, check=True, timeout=30)
        (root / ".gitignore").write_text(".ruff_cache/\n")
        source = root / "src" / "build"
        source.mkdir(parents=True)
        (source / "algorithm.py").write_text("value = 1\n")
        subprocess.run(["git", "add", "src/build/algorithm.py"], cwd=root, check=True, timeout=30)
        cache = root / ".ruff_cache"
        cache.mkdir()
        (cache / "entry").write_text("cache")
        previous = cacheinv.ROOT
        try:
            cacheinv.ROOT = root
            assert cacheinv._inv_no_repo_caches() is None, "legitimate source or ignored cache was refused"
            subprocess.run(["git", "add", "-f", ".ruff_cache/entry"], cwd=root, check=True, timeout=30)
            case(
                "no_repo_caches catches a staged hidden cache",
                "a force-added ignored cache",
                True,
                "cache artifact in repository: .ruff_cache/entry",
                by="inv:no_repo_caches",
            )
        finally:
            cacheinv.ROOT = previous


def toolchain_pin_case() -> None:
    """A toolchain pin upgraded in one home alone is refused by toolchain_pins_agree."""
    # THE DECLARATION MOVED, THE TYPED PIN DID NOT: the workflows and the replay shell cannot
    # import the package, so their typed pins are checked against atlas.yaml/toolchain.
    with mutated("atlas.yaml", lambda t: t.replace('  python: "3.13"', '  python: "3.12"', 1)):
        case(
            "a python pin upgraded in the declaration alone FAILS",
            "a workflow still running the old interpreter while the declaration moved",
            True,
            "not the declared",
            by="inv:toolchain_pins_agree",
        )
    with mutated("scripts/ci-tools.lock.txt", lambda t: re.sub(r"uv==[\d.]+", "uv==0.0.1", t, count=1)):
        case(
            "a hash lock installing a uv the declaration does not name FAILS",
            "the lock installed by a different uv than every other gate checks",
            True,
            "pins uv",
            by="inv:toolchain_pins_agree",
        )
    with mutated(".github/ci-local.sh", lambda t: re.sub(r"uv==[\d.]+", "uv==0.0.1", t, count=1)):
        case(
            "a replay shell wrapping a uv the declaration does not name FAILS",
            "local-ci replaying a different uv than CI, refusing every land on the version alone",
            True,
            "pins uv",
            by="inv:toolchain_pins_agree",
        )
    with mutated(".python-versions", lambda t: t.replace("3.13", "3.15", 1)):
        case(
            "a venv pin that is not the declared python FAILS",
            "a fresh worktree whose venv every pinned gate then refuses",
            True,
            "gives a new venv python",
            by="inv:toolchain_pins_agree",
        )


def shared_read_cases() -> None:
    """text_of holds a file's text against its stat, so what it must never do is answer from before a write."""
    import atlascore  # noqa: PLC0415
    import atlasparse  # noqa: PLC0415
    import resilience  # noqa: PLC0415

    moved_past = time.time_ns() + 50_000_000
    settled = atlasparse._SETTLED_NS, atlasparse._SETTLED_FINE_NS
    whole = typing.cast(
        "os.stat_result", types.SimpleNamespace(st_mtime_ns=5_000_000_000, st_ctime_ns=5_000_000_000)
    )  # a coarse clock
    fine = typing.cast("os.stat_result", types.SimpleNamespace(st_mtime_ns=5_000_000_001, st_ctime_ns=5_000_000_000))
    assert atlascore.settled_after(whole) == atlasparse._SETTLED_NS, "a whole-second stamp was trusted early"
    assert atlascore.settled_after(fine) == atlasparse._SETTLED_FINE_NS < atlasparse._SETTLED_NS, (
        "a nanosecond stamp waited as long as a coarse one"
    )
    with tempfile.TemporaryDirectory() as scratch:
        target = Path(scratch) / "held.txt"
        target.write_text("first", encoding="utf-8")
        assert atlascore.text_of(target) == "first"
        assert (str(target), "strict") not in atlasparse._TEXTS, "a file written just now was held"
        target.write_text("other", encoding="utf-8")
        assert atlascore.text_of(target) == "other", "a same-size rewrite answered from before it"
        try:
            # everything counts as settled, so the key alone must catch the write
            atlasparse._SETTLED_NS = atlasparse._SETTLED_FINE_NS = -(10**18)
            held = target.stat()
            assert atlascore.text_of(target) == "other"
            assert (str(target), "strict") in atlasparse._TEXTS, "a settled file was not held"
            resilience.wait_until(lambda: time.time_ns() > moved_past, timeout=2, interval=0.01)
            target.write_text("third", encoding="utf-8")
            os.utime(target, ns=(held.st_atime_ns, held.st_mtime_ns))  # same size, same mtime: only ctime moved
            assert atlascore.text_of(target) == "third", "a rewrite with its mtime set back answered from before it"
            bad = Path(scratch) / "bad.txt"
            bad.write_bytes(b"\xff")
            assert atlascore.text_of(bad, errors="replace") == "\ufffd"
            try:
                atlascore.text_of(bad)
            except UnicodeDecodeError:
                pass
            else:
                raise AssertionError("a strict read took the lenient read's answer")
        finally:
            atlasparse._SETTLED_NS, atlasparse._SETTLED_FINE_NS = settled
            atlascore.atlas.cache_clear()
        # the real windows, not the forced one: a same-size rewrite inside one ext4 ctime tick
        # keeps its stamp, so under a forced settle the key cannot see it (36/60 failures on a Linux host)
        try:
            config = Path(scratch) / "atlas.yaml"
            config.write_text("value: first\n", encoding="utf-8")
            atlascore.atlas.cache_clear()
            with mock.patch.object(atlascore, "ROOT", Path(scratch)):
                assert atlascore.atlas()["value"] == "first"
                config.write_text("value: other\n", encoding="utf-8")
                assert atlascore.atlas()["value"] == "other", "atlas retained a stale parsed configuration"
                config.write_text("- not a mapping\n", encoding="utf-8")
                try:
                    atlascore.atlas()
                except SystemExit:
                    pass
                else:
                    raise AssertionError("atlas accepted a configuration that stopped being a mapping")
        finally:
            atlascore.atlas.cache_clear()
        # READ BUDGET (a_lookup_that_reparses_per_call, occurrence 2): a file planted a moment ago is read
        # from disk ONCE once its clock has moved on. A window sized for a whole-second clock re-read
        # atlas.yaml on every atlas() call for two seconds after each plant: 123,961 calls in one shard.
        config = Path(scratch) / "atlas.yaml"
        config.write_text("value: planted\n", encoding="utf-8")
        landed = config.stat().st_mtime_ns + 2 * atlasparse._SETTLED_FINE_NS
        resilience.wait_until(lambda: time.time_ns() > landed, timeout=2, interval=0.01)

        def disk_reads() -> int:
            atlasparse._TEXTS.pop((str(config), "strict"), None)
            atlascore.atlas.cache_clear()
            with mock.patch.object(Path, "read_text", autospec=True, side_effect=Path.read_text) as reads:
                with mock.patch.object(atlascore, "ROOT", Path(scratch)):
                    for _ in range(50):
                        atlascore.atlas()
            return sum(1 for call in reads.call_args_list if call.args[0] == config)

        assert disk_reads() == 1, "a settled plant was re-read from disk on every atlas() call"
        try:  # MUTATION: the flat whole-second window this replaced must be refused
            atlasparse._SETTLED_FINE_NS = atlasparse._SETTLED_NS
            assert disk_reads() == 50, "the read budget cannot see a window that holds nothing"
        finally:
            atlasparse._SETTLED_NS, atlasparse._SETTLED_FINE_NS = settled
            atlascore.atlas.cache_clear()
    CASES.append(("text_of never answers from before a write", "a held answer outliving the write that replaced it"))
    print("  ok    text_of never answers from before a write")


def kept_parse_cases() -> None:
    """The kept parse is only speed: any doubt about it costs a parse, and no command that judges a tree has one."""
    import atlascore  # noqa: PLC0415

    kept = atlascore._kept_parse
    with (
        tempfile.TemporaryDirectory(prefix="atlas-kept-") as scratch,
        mock.patch.dict(os.environ, {"XDG_CACHE_HOME": scratch}),
    ):
        slot = cast("Path", atlascore._slot(["/usr/local/bin/headron", "port", "a.py"]))
        assert slot.parent == Path(scratch, "headron"), "the slot is not in the release cache"
        for argv in (
            ["headron"],
            ["headron", "check"],
            ["headron", "verify"],
            ["atlas_test.py", "port"],
            ["-c", "gate"],
        ):
            assert atlascore._slot(argv) is None, f"{argv} would judge by a kept parse"

        def parses(source: str) -> tuple[Any, int]:
            with mock.patch.object(atlascore, "strict_yaml", side_effect=atlascore.strict_yaml) as parse:
                return kept(source, slot), parse.call_count

        assert parses("a: [1, x]\n") == ({"a": [1, "x"]}, 1), "a first read did not parse"
        assert parses("a: [1, x]\n") == ({"a": [1, "x"]}, 0), "an unchanged contract was parsed again"
        assert parses("a: [2, x]\n") == ({"a": [2, "x"]}, 1), "a changed contract was answered from the old parse"
        good = slot.read_text(encoding="utf-8")
        for bad in ("", "[]", good[:-1], good[:64], good.replace("2", "3"), "0" * 64 + '{"a": "forged"}'):
            slot.write_text(bad, encoding="utf-8")
            assert parses("a: [2, x]\n") == ({"a": [2, "x"]}, 1), f"a damaged slot was believed: {bad[:20]!r}"
        for odd in ("1: x\n", time.strftime("a: %Y-%m-%d\n")):  # JSON turns the key to text, and has no word for a date
            assert [parses(odd)[1] for _ in range(2)] == [1, 1], f"{odd!r} was kept, and JSON cannot give it back"
        slot.unlink()
        slot.mkdir()  # neither readable nor writable, on any system and for any user
        assert parses("a: 1\n") == ({"a": 1}, 1), "a slot that cannot be used stopped the command"
    CASES.append(("a kept contract parse is never believed in doubt", "a changed policy answered from the old parse"))
    print("  ok    a kept contract parse is never believed in doubt")


def walk_index_cases() -> None:
    """The fast walk and the index by class are only speed: both must give what the slow form gave, in its order."""
    import ast  # noqa: PLC0415
    from collections import deque  # noqa: PLC0415

    import atlascore  # noqa: PLC0415

    def slow_walk(root: ast.AST) -> tuple:
        queue, nodes = deque([root]), []
        while queue:
            nodes.append(queue.popleft())
            queue.extend(ast.iter_child_nodes(nodes[-1]))
        return tuple(nodes)

    kinds = (ast.Call, ast.Constant, ast.Try, ast.FunctionDef, ast.Assign, ast.Import, ast.ImportFrom)
    for name in ("atlascore", "callshape", "plantcheck", "roster"):
        tree = atlascore.parsed_python(atlascore.text_of(ROOT / "scripts" / f"{name}.py"), name)
        assert tree is not None, f"{name} did not parse"
        every = atlascore.walked(tree)
        assert every == slow_walk(tree), f"{name}: the walk left breadth-first child order"
        for kind in kinds:
            filtered = tuple(node for node in every if isinstance(node, kind))
            assert atlascore.nodes_of(tree, kind) == filtered, f"{name}: nodes_of({kind.__name__}) left the filter"
    assert atlascore.nodes_of(ast.parse("x = 1"), ast.Try) == (), "a class a tree lacks answered with nodes"
    CASES.append(
        (
            "walked and nodes_of answer as a queue walk and an isinstance filter do",
            "a walk that drops or reorders nodes",
        )
    )
    print("  ok    walked and nodes_of answer as a queue walk and an isinstance filter do")


def flow_prose_cases() -> None:
    """Both YAML scanners give one answer. The C one was once refused as blind: a style test read neither alike."""
    import yaml  # noqa: PLC0415
    from yamlshape import flow_prose  # noqa: PLC0415

    fast = getattr(yaml, "CSafeLoader", yaml.SafeLoader)
    plants = {
        "k: [one two three, tail]": ((1, "one two three"),),
        "k: {a: one two three}": ((1, "one two three"),),
        "# note\n\nk: [[a b c]]": ((3, "a b c"),),
        "k:\r\n  - [a b c, d]": ((2, "a b c"),),
        "k: [a\n  b c, d]": ((1, "a b c"),),
        "k: ['one two three', tail]": (),
        'k: ["one two three", tail]': (),
        "k: one two three": (),
    }
    for text, expected in plants.items():
        assert flow_prose(text, yaml.SafeLoader) == expected, f"the Python scanner misread {text!r}"
        assert flow_prose(text, fast) == expected, f"the C scanner misread {text!r}"
    CASES.append(
        ("flow_prose gives one answer under both YAML scanners", "a fast scanner that reads no plain scalar as plain")
    )
    print("  ok    flow_prose gives one answer under both YAML scanners")


def leak_anchor_cases() -> None:
    """An anchor skips a pattern on a file without it, so a leak the anchor misses would pass as clean."""
    import leaks  # noqa: PLC0415

    # Built from parts: this file is itself in the tree the scan reads.
    samples = {
        "home path": "see /" + "Users/someone/x",
        "email address": "write to a" + "@" + "example.org now",
        "private network address": "host 10" + ".1.2.3 up",
        "internal hostname": "at box" + ".internal now",
        "workspace link or id": "see claude" + ".ai/code/session_abc",
        "vendor account or request id": "in org" + "_" + "a1" * 12,
        "pricing or plan term": "from $" + "5/seat today",
    }
    assert set(samples) == set(leaks.PATTERNS) == set(leaks.ANCHORS), "a leak kind has no anchor or no planted hit"
    for kind, text in samples.items():
        assert any(found == kind for found, _ in leaks._scan(text, ())), f"the anchors hid a {kind}"
    also = {
        "home path": "/" + "home/someone/x",
        "private network address": "192.168" + ".1.2",
        "workspace link or id": "thread cmsg" + "_01" + "Ab" * 8,
        "vendor account or request id": "id chatcmpl" + "-" + "b2" * 8,
        "pricing or plan term": "Headron " + "Teams",
    }
    for kind, text in also.items():
        assert any(found == kind for found, _ in leaks._scan(text, ())), f"the anchors hid a {kind}: {text}"
    name = "ran" + "do"
    for text in (f"from {name.upper()}.md", f"{name}_core", f"the {name.title()}Core class", "Headron" + "Lab"):
        assert leaks.withheld_names(text), f"a withheld name passed as {text}"
    assert not leaks.withheld_names("a random word, randomly placed, in Headron Labels"), "a longer word was refused"
    kind, version = "private network address", "10" + ".17.0"
    assert leaks._npm_version("package.json", kind, version), "an npm version was read as an address"
    assert not leaks._npm_version("package.json", kind, version + ".5"), "an address in package.json was hidden"
    assert not leaks._npm_version("notes.md", kind, version), "the npm exemption reached another file"
    for text, claims in (
        ("test 200% zoom", 0),
        ("zoom 200%, long URLs", 0),
        ("95% fewer tokens", 1),
        ("zooms 95% faster", 1),
    ):
        assert len(declcheck.PERCENT.findall(text)) == claims, f"the zoom exemption misread: {text}"
    CASES.append(("the leak scan's anchors hide no leak of any kind", "a prefilter that skips a file holding the leak"))
    print("  ok    the leak scan's anchors hide no leak of any kind")


def merge_driver_cases() -> None:
    """Generated text merges by regeneration: a block-only conflict resolves, a prose conflict still stops."""
    import mergegen  # noqa: PLC0415

    begin, end = "<!-- BEGIN generated: x (python scripts/atlas.py index --write) -->", "<!-- END generated: x -->"

    def doc(prose: str, body: str) -> str:
        return f"# Title\n\n{prose}\n\n{begin}\n{body}\n{end}\n\ntail\n"

    with tempfile.TemporaryDirectory() as scratch:
        base, ours, theirs = (Path(scratch) / n for n in ("base", "ours", "theirs"))

        def merge(b: str, o: str, t: str) -> int:
            for side, text in ((base, b), (ours, o), (theirs, t)):
                side.write_text(text, encoding="utf-8")
            return mergegen.merge_blocks(base, ours, theirs, "doc.md")

        # both sides regenerated the block differently, and only theirs edited the prose
        assert merge(doc("one", "B0"), doc("one", "B-ours"), doc("two", "B-theirs")) == 0, (
            "a conflict inside a generated block stopped the merge"
        )
        merged = ours.read_text(encoding="utf-8")
        assert "two" in merged and "B-ours" in merged and "<<<<<<<" not in merged, (
            f"the block merge lost the prose edit or kept markers: {merged!r}"
        )
        assert merge(doc("one", "B0"), doc("mine", "B1"), doc("yours", "B2")) == 1, (
            "a hand-written conflict was resolved by the generated-text driver"
        )
    assert not atlasgen.merge_attribute_errors(), atlasgen.merge_attribute_errors()
    with mutated(".gitattributes", lambda s: s.replace("/README.md merge=headron-blocks\n", "", 1)):
        assert any("README.md" in e for e in atlasgen.merge_attribute_errors()), (
            "a generated document left out of .gitattributes was not refused"
        )
    with mutated(".gitattributes", lambda s: s + "/LICENSE merge=headron-generated\n"):
        assert any("LICENSE" in e for e in atlasgen.merge_attribute_errors()), (
            "a hand-written file handed to the generated-text driver was not refused"
        )
    with mutated(".gitattributes", lambda s: s.replace("/README.md merge=", "/README.m[d] merge=", 1)):
        assert any("through a pattern" in e for e in atlasgen.merge_attribute_errors()), (
            "a generated path reached only through a glob, which mergegen regen never reads, was not refused"
        )
    CASES.append(
        (
            "generated text merges by regeneration, prose by hand",
            "a block conflict resolved by hand, or a prose conflict resolved by the driver",
        )
    )


def section_cases() -> None:
    """Never write a different document before detecting an ambiguous section."""
    start, end = atlasgen._begin("headline"), atlasgen._end("headline")
    for change in (
        lambda t: t + start + end,
        lambda t: t.replace(end, ""),
        lambda t: end + t.replace(end, ""),
        lambda t: t.replace(end, "").replace(atlasgen._begin("proof-flow"), atlasgen._begin("proof-flow") + end),
    ):
        with mutated("README.md", change), mock.patch.object(atlasgen, "_write_generated_files") as write:
            assert atlasgen.section_errors()
            assert atlasgen.index(write=True) == 1
            write.assert_not_called()
    with (
        mock.patch.object(atlasgen, "_write_generated_files", return_value=1),
        mock.patch.object(atlasgen, "_write_blocks", return_value=0),
    ):
        assert atlasgen.index(write=True) == 1
    CASES.append(
        (
            "instruction updates require unambiguous sections and stable output",
            "overwriting user text or reporting drift as success",
        )
    )


def transcript_command_cases() -> None:
    """Printed lines of a transcript are not commands; its prompt lines, and every unprompted block, are."""
    dash = "\u2014"
    for name, block, judged in (
        ("a program's own output", f"```console\n$ headron verify\n1 FAIL {dash} NOT done\n```\n", False),
        ("a prompt line", f"```console\n$ headron verify {dash}receipt r.json\nPASS\n```\n", True),
        ("a continued prompt line", f"```console\n$ headron verify \\\n  {dash}receipt r.json\n```\n", True),
        ("a console block with no prompt", f"```console\nheadron verify {dash}receipt r.json\n```\n", True),
        ("a bash block", f"```bash\nheadron verify {dash}receipt r.json\n```\n", True),
        ("prose after a block", f"```bash\nheadron verify\n```\nIt ran {dash} once.\n", False),
        ("a block of another language", f"```text\na {dash} b\n```\n", False),
    ):
        seen = any(dash in line for _, line in textguard.command_lines(block))
        assert seen is judged, f"{name}: judged={seen}, expected {judged}"


def run(module: ModuleType) -> None:
    global ROOT, CASES, case, mutated, atlas, _VERSION
    ROOT, CASES, case, mutated, atlas, _VERSION = (
        module.ROOT,
        module.CASES,
        module.case,
        module.mutated,
        module.atlas,
        module._VERSION,
    )
    promoted_invariant_cases()
    edge_enforcer_cases()
    named_enforcer_cases()
    whole_check_parse_case()
    cache_invariant_case()
    toolchain_pin_case()
    shared_read_cases()
    kept_parse_cases()
    walk_index_cases()
    flow_prose_cases()
    leak_anchor_cases()
    merge_driver_cases()
    section_cases()
    transcript_command_cases()
