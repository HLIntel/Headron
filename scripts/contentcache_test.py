#!/usr/bin/env python3
"""contentcache: a kept answer is returned for exactly the inputs it was made from, and for nothing else.

Each case plants one way a cache serves a stale or foreign answer. The last cases hold the callers to rule one: a
key names every input. `contentcache_mutants.tsv` weakens the module a line at a time and this file must notice.

proves: every rule in contentcache.py bites, and a compiled plan opens no file its key leaves out
does_not_prove: that a caller added later names its inputs; it needs its own case here
closed_by: this file
"""

from __future__ import annotations

import ast
import errno
import json
import os
import re
import sys
import tempfile
from pathlib import Path
from types import ModuleType
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import atlasindex  # noqa: E402
import contentcache  # noqa: E402
import decide  # noqa: E402
import headronlang  # noqa: E402
import mind  # noqa: E402
from atlascore import ROOT  # noqa: E402
from contentcache import FileState, Snapshot, Store, identity  # noqa: E402

PROGRAM = ROOT / "tools" / "agent-task.example.headron"


def test_parts_cannot_run_together():
    seen = [
        identity("d", "ab", "c"),
        identity("d", "a", "bc"),
        identity("d", "abc"),
        identity("d", "ab", "c", ""),
        identity("e", "ab", "c"),
    ]
    assert len(set(seen)) == len(seen), "two input lists share a key"
    assert identity("d", "é") == identity("d", "é".encode())


def test_every_kind_of_change_moves_the_digest():
    """Content, mode, kind, link target, linked bytes, name, and absence against emptiness."""
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        file, link = root / "a", root / "link"
        file.write_bytes(b"one")
        file.chmod(0o644)
        (root / "b").write_bytes(b"one")
        link.symlink_to("a")
        names = ["a", "link", "gone"]
        seen = [Snapshot(root).digest(names)]
        stamp = file.stat()
        file.write_bytes(b"two")
        os.utime(file, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
        seen.append(Snapshot(root).digest(names))  # same size, same mtime, other bytes: `a` and `link` both move
        seen.append(Snapshot(root).digest(["link"]))
        file.write_bytes(b"one")
        assert Snapshot(root).digest(names) == seen[0], "the same bytes are not the same identity"
        seen.append(Snapshot(root).digest(["link"]))
        file.chmod(0o755)
        seen.append(Snapshot(root).digest(names))
        file.chmod(0o644)
        link.unlink()
        link.symlink_to("b")
        seen.append(Snapshot(root).digest(names))
        link.unlink()
        link.write_bytes(b"one")
        link.chmod(0o644)
        seen.append(Snapshot(root).digest(names))
        (root / "gone").write_bytes(b"")
        seen.append(Snapshot(root).digest(names))
        assert len(set(seen)) == len(seen), "a change left the digest where it was"
        assert Snapshot(root).digest(reversed(names)) == seen[-1], "the order of asking is not an input"


def test_what_has_no_bytes_is_refused():
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root / "folder").mkdir()
        (root / "to-folder").symlink_to("folder")
        (root / "dangling").symlink_to("nowhere")
        for name in ("folder", "to-folder"):
            try:
                Snapshot(root).digest([name])
            except ValueError:
                assert Snapshot(root).content(name) is None
            else:
                raise AssertionError(f"{name} was digested as if it were a file")
        assert contentcache.file_state(root / "dangling") == FileState(
            "symlink", contentcache.file_state(root / "dangling").mode, b"nowhere", None
        )


def test_a_file_that_moves_under_the_read_is_refused():
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "a"
        path.write_bytes(b"12345")
        for expected, why in ((3, "grew"), (9, "shrank")):  # "grew" stops early, so a file written without end ends
            try:
                contentcache._streamed(path, expected)
            except OSError as refused:
                assert why in str(refused), refused
                continue
            raise AssertionError(f"5 bytes were read as {expected}")


def test_a_snapshot_reads_once_and_the_next_reads_again():
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root / "a").write_bytes(b"one")
        with mock.patch.object(contentcache, "file_state", wraps=contentcache.file_state) as read:
            now = Snapshot(root)
            first = now.content("a")
            now.digest(["a"])
            now.digest(["a", "b"])
            assert read.call_count == 2, f"two paths were read {read.call_count} times"
            (root / "a").write_bytes(b"two")
            assert now.content("a") == first, "one snapshot gave two answers about one file"
            assert Snapshot(root).content("a") != first, "a new snapshot answered from an old one"


def test_by_value_sees_an_edit_in_place():
    runs = []

    @contentcache.by_value
    def derive(rules: object) -> int:
        runs.append(rules)
        return len(runs)

    rules = {"a": {"risk": 1}}
    assert [derive(rules), derive(rules), derive({"a": {"risk": 1}})] == [1, 1, 1], "equal rules were compiled again"
    rules["a"]["risk"] = 2
    assert derive(rules) == 2, "an edited rule kept its old answer"
    assert derive({"a": {"risk": True}}) == 3 and derive({"a": {"risk": 1}}) == 4, "True passed for 1"
    assert derive({"x": object}) == 5 and derive({"x": object}) == 6, "a value with no bytes was held"


def test_a_doubtful_entry_is_a_miss():
    """Torn, edited, emptied, or renamed onto another key or kind."""
    with tempfile.TemporaryDirectory() as tmp:
        store = Store(Path(tmp) / "new", "kind")
        assert store.get("k") is None
        store.put("k", b"answer")
        assert store.get("k") == b"answer"
        whole = store.path("k").read_bytes()
        store.path("other").write_bytes(whole)
        assert store.get("other") is None, "an entry renamed onto another key was served"
        kin = Store(store.directory, "kin")
        kin.path("k").write_bytes(whole)
        assert kin.get("k") is None, "an entry of another kind was served"
        for bad in (whole[:-1], whole[:10], b"", whole.replace(b"answer", b"anSwer")):
            store.path("k").write_bytes(bad)
            assert store.get("k") is None, f"a damaged entry was served: {bad!r}"


def test_a_record_is_derived_once_and_repaired():
    with tempfile.TemporaryDirectory() as tmp:
        store, runs = Store(Path(tmp), "record"), []

        def derive() -> dict:
            runs.append(1)
            return {"rows": (1, 2)}

        first = store.record("k", derive)
        assert first == store.record("k", derive) == {"rows": [1, 2]} and len(runs) == 1, (first, runs)
        store.path("k").write_bytes(b"torn")
        assert store.record("k", derive) == first and len(runs) == 2
        assert store.record("k", derive) == first and len(runs) == 2, "a damaged entry was never repaired"

        def fails() -> dict:
            raise RuntimeError("refused")

        for _ in range(2):
            try:
                store.record("bad", fails)
            except RuntimeError:
                continue
            raise AssertionError("a refusal was kept as an answer")


def test_no_verdict_is_kept():
    """A PASS belongs to evidence that binds the tool, the environment and the tree. Here it would outlive all three."""
    with tempfile.TemporaryDirectory() as tmp:
        store = Store(Path(tmp), "record")
        for key in ("verdict", "exit_code", "receipt_id"):
            try:
                store.record("k", lambda key=key: {key: "PASS"})
            except ValueError:
                assert store.get("k") is None
            else:
                raise AssertionError(f"a record carrying {key} was kept")


def test_a_store_it_cannot_write_costs_only_time():
    with tempfile.TemporaryDirectory() as tmp:
        store = Store(Path(tmp), "record")
        refused = OSError(errno.EROFS, "read-only")
        with mock.patch.object(contentcache.atomicfile, "write_bytes", side_effect=refused):
            assert store.record("k", lambda: {"a": 1}) == {"a": 1}
        assert store.get("k") is None


def test_eviction_takes_the_oldest_and_only_its_own_kind():
    with tempfile.TemporaryDirectory() as tmp:
        store, other = Store(Path(tmp), "a"), Store(Path(tmp), "b")
        other.put("x", b"x")
        for at, key in enumerate(("z", "y", "w")):
            store.put(key, b"v")
            os.utime(store.path(key), ns=(at, at))
        assert store.keep(at_most=2) == 1 and store.get("z") is None and store.get("w")
        assert store.keep(["w"]) == 1 and store.get("w") and other.get("x")


def test_code_edited_under_a_running_process_names_nothing():
    """The new file's hash must not become the name of what the old code, still loaded, derives."""
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        (folder / "m.py").write_text("a = 1\n", encoding="utf-8")
        assert contentcache.code_beside(folder) is None, "code written after this process loaded was named"
        later = (folder / "m.py").stat().st_ctime_ns + 1
        seen = []
        for text in ("a = 1\n", "a = 2\n"):
            (folder / "m.py").write_text(text, encoding="utf-8")
            with mock.patch.object(contentcache, "LOADED_NS", later + 10**12):
                contentcache.code_beside.cache_clear()
                seen.append(contentcache.code_beside(folder))
        contentcache.code_beside.cache_clear()
        assert None not in seen and seen[0] != seen[1], "an edited module kept its name"


def test_a_plan_opens_nothing_its_key_leaves_out():
    """Every repository file a compile opens or lists is an input `_plan_key` reads, asked of the interpreter."""
    import subprocess

    probe = """
import json, os, sys
sys.path.insert(0, sys.argv[1])
import agenteffects, agentpolicy, agentvocab, dirscope, headronlang
from pathlib import Path
root, seen = str(headronlang.ROOT) + os.sep, set()
def note(event, args):
    if event in ("open", "os.listdir", "os.scandir") and isinstance(args[0], (str, os.PathLike)):
        path = os.path.abspath(os.fspath(args[0]))
        if path.startswith(root) and "__pycache__" not in path:
            seen.add(path[len(root):])
sys.addaudithook(note)
headronlang._planned(Path(sys.argv[2]).read_text(encoding="utf-8"), "probe")
print(json.dumps(sorted(seen)))
"""
    for program in (PROGRAM, *sorted((ROOT / "examples" / "headron").glob("*.headron"))):
        done = subprocess.run(
            [sys.executable, "-c", probe, str(HERE), str(program)],
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )
        assert done.returncode == 0, done.stderr
        opened = set(json.loads(done.stdout)) - {program.relative_to(ROOT).as_posix()}
        unnamed = {
            name
            for name in opened
            if name not in headronlang.PLAN_INPUTS
            and name != "skills"
            and not (name.startswith("languages/") and name.endswith("/tools.yaml"))
            and not name.endswith(".py")
        }
        assert "atlas.yaml" in opened and not unnamed, f"{program.name} read {sorted(unnamed)}, which no key names"


def test_a_plan_is_kept_by_every_input():
    """The same inputs give the kept plan; a change to any one gives another key; a refusal is kept as a refusal."""
    text = PROGRAM.read_text(encoding="utf-8")
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        for name in headronlang.PLAN_INPUTS:
            (root / name).parent.mkdir(parents=True, exist_ok=True)
            (root / name).write_text("one", encoding="utf-8")
        for name in ("languages/python", "skills/one"):
            (root / name).mkdir(parents=True)
        (root / "languages/python/tools.yaml").write_text("one", encoding="utf-8")
        with (
            mock.patch.object(headronlang, "ROOT", root),
            mock.patch.object(headronlang, "code_beside", lambda _: "code"),
        ):
            keys = [headronlang._plan_key(text), headronlang._plan_key(text + "# more\n")]
            assert keys[0] == headronlang._plan_key(text)
            for name in (*headronlang.PLAN_INPUTS, "languages/python/tools.yaml"):
                (root / name).write_text("two", encoding="utf-8")
                keys.append(headronlang._plan_key(text))
            (root / "skills" / "two").mkdir()
            keys.append(headronlang._plan_key(text))
            with mock.patch.object(headronlang, "code_beside", lambda _: "other code"):
                keys.append(headronlang._plan_key(text))
        assert len(set(keys)) == len(keys), "an input changed and the key did not"

    with (
        tempfile.TemporaryDirectory() as tmp,
        mock.patch.object(headronlang, "store_dir", lambda _: Path(tmp)),
        mock.patch.object(headronlang, "code_beside", lambda _: "code"),
        mock.patch.object(headronlang, "_planned", wraps=headronlang._planned) as derived,
    ):
        shell = Path(tmp) / "shell.headron"
        shell.write_text(text.replace("allow git\n", "allow bash\n"), encoding="utf-8")
        for program, clean in ((PROGRAM, True), (shell, False)):
            derived.reset_mock()
            first, again = headronlang.plan(program), headronlang.plan(program)
            assert first == again and derived.call_count == 1, "the same program was compiled twice"
            assert (not again["refusals"]) is clean and bool(again["steps"]) is clean, again["refusals"]
        with mock.patch.object(headronlang, "code_beside", lambda _: None):
            derived.reset_mock()
            assert headronlang.plan(PROGRAM)["plan"] is None and derived.call_count == 1


def test_a_query_answer_does_not_outlive_its_corpus():
    """SIGHTED: mind.search was keyed on the query alone, so a running server cited an edited file as current."""
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp).resolve()
        (root / "a.md").write_text("# a\nzebra\n", encoding="utf-8")
        with (
            mock.patch.object(atlasindex, "ROOT", root),
            mock.patch.object(atlasindex, "tracked", lambda: [root / "a.md"]),
            mock.patch.object(atlasindex, "_INDEX", None),
        ):
            assert mind.search("zebra")
            before = mind._cache_hits
            assert mind.search("zebra") and mind._cache_hits == before + 1
            (root / "a.md").write_text("# a\nhorse\n", encoding="utf-8")
            assert not mind.search("zebra"), "a deleted word was still found, and called current"


# A cache kept by hand in a module, and why nothing can go stale under it.
HAND_KEPT = {("microprogram.py", "_CACHE"): "holds the program object itself, and the code cannot change in process"}


def _hand_kept(name: str, source: str) -> set[tuple[str, str]]:
    """Module-level containers named as a cache: each has a key someone wrote, so an input someone can forget."""
    found = set()
    for node in ast.parse(source).body:
        if isinstance(node, (ast.Assign, ast.AnnAssign)):
            holds = isinstance(node.value, (ast.Dict, ast.List, ast.Set))
            made = isinstance(node.value, ast.Call) and getattr(node.value.func, "id", "") in {
                "dict",
                "list",
                "set",
                "OrderedDict",
            }
            empty = not getattr(node.value, "keys", None) and not getattr(node.value, "elts", None)
            for target in node.targets if isinstance(node, ast.Assign) else [node.target]:
                if (
                    (holds or made)
                    and empty
                    and isinstance(target, ast.Name)
                    and re.search("cache|memo", target.id, re.I)
                ):
                    found.add((name, target.id))
    return found


def test_no_module_keeps_a_cache_by_hand():
    """SIGHTED: mind.py and atlasindex.py each kept one, and neither key named every input the answer came from."""
    planted = "_seen_cache: dict[str, int] = {}\nMEMO = OrderedDict()\nCACHE_LIMIT = 3\nCACHE_KINDS = {'a': 1}\n"
    assert _hand_kept("x.py", planted) == {("x.py", "_seen_cache"), ("x.py", "MEMO")}
    found = set().union(*(_hand_kept(p.name, p.read_text(encoding="utf-8")) for p in HERE.glob("*.py")))
    assert found == set(HAND_KEPT), (
        f"derive it through contentcache, or hang it on what it came from: {found ^ set(HAND_KEPT)}"
    )


def test_a_decision_names_its_rules():
    """The version is the rules' content: equal rules share it, and an edit or a new order moves it."""
    rows = {"a": {"pattern": "^a", "risk": 0}, "b": {"pattern": "^ab", "risk": 2}}
    seen = []
    for table in (rows, dict(reversed(rows.items())), {**rows, "b": {"pattern": "^ab", "risk": 1}}):
        with mock.patch.object(decide, "_load_tables", return_value={"command_categories": table}):
            seen.append((decide.compiled().version, decide.command_verdict("ab")))
    assert len({version for version, _ in seen}) == 3, seen
    assert [verdict for _, verdict in seen] == [("a", 0), ("b", 2), ("a", 0)], seen
    assert len(decide.compiled().version) == 64


TESTS = (
    test_parts_cannot_run_together,
    test_every_kind_of_change_moves_the_digest,
    test_what_has_no_bytes_is_refused,
    test_a_file_that_moves_under_the_read_is_refused,
    test_a_snapshot_reads_once_and_the_next_reads_again,
    test_by_value_sees_an_edit_in_place,
    test_a_doubtful_entry_is_a_miss,
    test_a_record_is_derived_once_and_repaired,
    test_no_verdict_is_kept,
    test_a_store_it_cannot_write_costs_only_time,
    test_eviction_takes_the_oldest_and_only_its_own_kind,
    test_code_edited_under_a_running_process_names_nothing,
    test_a_plan_opens_nothing_its_key_leaves_out,
    test_a_plan_is_kept_by_every_input,
    test_a_query_answer_does_not_outlive_its_corpus,
    test_no_module_keeps_a_cache_by_hand,
    test_a_decision_names_its_rules,
)


def run(module: ModuleType) -> None:
    """The cases as one planted group, so the caller states how many defects were planted and what each one is."""
    for test in TESTS:
        test()
        name = test.__name__.removeprefix("test_").replace("_", " ")
        module.CASES.append((name, "a kept answer standing in for work whose input moved"))
        print(f"  ok    {name}")


if __name__ == "__main__":
    counted = ModuleType("contentcache_cases")
    counted.__dict__["CASES"] = []
    run(counted)
    print(f"contentcache_test: {len(counted.CASES)} cases")
