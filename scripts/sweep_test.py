#!/usr/bin/env python3
"""Sweep and Instant Search test suite.

proves: fast semantic sweep and instant web-like search return structured, verified records
does_not_prove: full linguistic synonymy — only prefix, acronym, pointer, and token overlap
closed_by: this file
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import os
import re
import sys
from collections.abc import Iterator
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))  # noqa: E402

import atlasindex  # noqa: E402
import dirscope  # noqa: E402
import port  # noqa: E402
import sweep  # noqa: E402
import syntaxtree  # noqa: E402
from atlascore import ROOT, parsed_python  # noqa: E402


def test_shard_of():
    """The published search areas. These values are a contract with programs outside this repository: never repoint one."""
    assert sweep.shard_of("atlas.yaml") == "core"
    assert sweep.shard_of("scripts/atlas.py") == "core"
    assert sweep.shard_of("scripts/mind.py") == "mind"
    assert sweep.shard_of("scripts/pipeline.py") == "mind"
    assert sweep.shard_of("scripts/graph.py") == "graph"
    assert sweep.shard_of("scripts/sweep.py") == "retrieval"
    assert sweep.shard_of("scripts/atlasindex.py") == "retrieval"
    assert sweep.shard_of("scripts/verify.py") == "verification"
    assert sweep.shard_of("languages/python/tools.yaml") == "languages"
    assert sweep.shard_of("examples/python/simple.py") == "languages"
    assert sweep.shard_of("models/claude/README.md") == "adapters"
    assert sweep.shard_of("skills/headron/SKILL.md") == "adapters"
    assert sweep.shard_of("docs/wiki/CODE-ROUTING.md") == "docs"
    assert sweep.shard_of("README.md") == "docs"
    frozen = json.loads((ROOT / "tools/atlas-output.schema.json").read_text(encoding="utf-8"))["$defs"]["shard"]["enum"]
    assert tuple(frozen) == dirscope.SHARDS


def test_layer_of():
    """A file's label is the one atlas.yaml/layers declares, for each layer and for a path outside the repository's."""
    for path, layer in {
        "atlas.yaml": "base",
        "scripts/atlascore.py": "base",
        "scripts/verify.py": "checks",
        "scripts/mind_test.py": "checks",
        "scripts/mind.py": "cli",
        "scripts/headron_mcp.py": "field",
        "integrations/headronist/README.md": "field",
        "languages/python/tools.yaml": "packs",
        "skills/headron/SKILL.md": "hosts",
        "README.md": "docs",
        "src/unknown.zz": "none",
    }.items():
        assert sweep.layer_of(path) == layer, path


def test_shape_tokens():
    """The AST shape tokens fused into each index chunk (folded in from the retired microcode module)."""
    tree = parsed_python("async def fetch(url: str) -> dict:\n    return await client.get(url)\n", "<test>")
    assert tree is not None
    tokens = syntaxtree.shape_of(tree)
    for token in ("ast_asyncfunctiondef", "sig_async", "sig_typed", "sig_args_1", "call_get"):
        assert token in tokens, token


def test_repo_topology():
    """Verify repository topology computation."""
    top = sweep.repo_topology(ROOT)
    assert top["total_files"] > 100
    assert "backend" in top["tiers"]
    assert "core" in top["shards"] and set(top["shards"]) <= set(dirscope.SHARDS)
    assert "base" in top["layers"]
    assert "checks" in top["layers"]
    assert "python" in top["top_routes"]


def test_repo_semantics():
    """Verify semantics block exports contract version and principles."""
    sem = sweep.repo_semantics()
    assert sem["contract_version"]
    assert len(sem["invariants"]) > 10
    assert len(sem["fast_loop"]) >= 1
    assert any("Universal runtime agnosticism" in p for p in sem["principles"])


def test_sweep_record():
    """Verify sweep record schema and completeness."""
    rec = sweep.sweep_record(ROOT)
    assert rec["schema"] == "headron-sweep/1"
    assert rec["command"] == "sweep"
    assert rec["version"] == rec["semantics"]["contract_version"]
    assert len(rec["tunnels"]) > 0
    assert "headron find" in rec["instant_search"]["symbol_lookup"]
    assert len(rec["next"]) >= 3


def test_format_sweep():
    """Verify text rendering of sweep."""
    rec = sweep.sweep_record(ROOT)
    text = sweep.format_sweep(rec)
    assert "Headron Semantic Sweep" in text
    assert "tiers:" in text
    assert "layers:" in text
    assert "instant search:" in text


def test_search_single_letter():
    """Verify web-like instant search resolves single-letter queries."""
    hits = atlasindex.search("m", limit=5)
    assert len(hits) > 0
    assert any("symbol_letter" in h["found_by"] or "path_letter" in h["found_by"] for h in hits)
    assert all("shard" in h and "layer" in h and "tier" in h for h in hits)


def test_search_prefix():
    """Verify prefix search resolves partial symbols."""
    hits = atlasindex.search("min", limit=5)
    assert len(hits) > 0
    assert any("mind" in h["path"] or any(s.startswith("min") for s in h.get("symbols", [])) for h in hits)


def test_search_acronym():
    """Verify acronym search matches multi-word symbols."""
    hits = atlasindex.search("cc", limit=5)
    assert len(hits) > 0
    assert any("symbol_acronym" in h["found_by"] or "path_acronym" in h["found_by"] for h in hits)


def test_search_pointer():
    """Verify [[pointer]] queries match symbols directly."""
    hits = atlasindex.search("[[mind]]", limit=5)
    assert len(hits) > 0
    assert any("pointer_exact" in h["found_by"] for h in hits)
    assert any("mind.py" in h["path"] for h in hits)


@contextlib.contextmanager
def _planted(files: dict[str, str]) -> Iterator[Path]:
    """A tree of these files, indexed as this repository is; what is tracked is what the disk holds."""
    import tempfile
    from unittest.mock import patch

    def listed() -> list[Path]:
        return sorted(p for p in root.rglob("*") if p.is_file() and ".agent" not in p.parts)

    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp).resolve()
        for name, text in files.items():
            (root / name).parent.mkdir(parents=True, exist_ok=True)
            (root / name).write_text(text, encoding="utf-8")
        with (
            patch.object(atlasindex, "ROOT", root),
            patch.object(atlasindex, "tracked", side_effect=listed),
            patch.object(atlasindex, "_INDEX", None),
        ):
            yield root


def _paths(query: str, **asked: Any) -> list[str]:
    return [hit["path"] for hit in atlasindex.search(query, **asked)]


def _forget() -> None:
    """What a new process knows: nothing but the store."""
    atlasindex._INDEX = None


def test_search_finds_path_terms_without_body_overlap():
    """Framework names in directories remain discoverable."""
    with _planted({"models/agent-framework/README.md": "# Overview\n", "other.md": "# Other\n"}):
        assert _paths("agent framework") == ["models/agent-framework/README.md"]
        assert not atlasindex.search("agent framework", exact_only=True)
        assert not atlasindex.search("agent framework -models")


def test_words_reach_the_identifier_made_of_them():
    """A question in plain words finds the compound name, and a rare word outweighs a common one."""
    source = "def command_verdict(line):\n    return line\n\n\ndef other(line):\n    return line\n"
    with _planted({"a.py": source, "b.md": "# command\ncommand command\n"}):
        top = atlasindex.search("the verdicts for a command")[0]
        assert top["symbols"] == ["command_verdict"] and top["found_by"] == "bm25", top


def test_a_chunk_whose_file_is_about_the_question_ranks_first():
    """Two chunks say the question's words alike; the one in a file about them, not the stray mention, comes first.

    Measured on 300 fix commits of 10 Python projects the chunk arm never saw: MRR 0.502 to 0.524."""
    alike = "def handle(req):\n    return retry(req)\n"
    about = alike + "".join(
        f"\n\ndef retry_{n}(req):\n    # retry the timeout with backoff\n    return req\n" for n in range(4)
    )
    stray = alike + "".join(f"\n\ndef render_{n}(page):\n    return page.html\n" for n in range(4))
    from unittest.mock import patch

    with _planted({"net.py": about, "ui.py": stray}), patch.object(atlasindex, "_enrich_hit", return_value={}):
        hits = [h for h in atlasindex.search("retry the timeout", limit=20) if h["symbols"] == ["handle"]]
        assert [h["path"] for h in hits] == ["net.py", "ui.py"], hits
        assert hits[0]["score"] > hits[1]["score"]
        symbol = atlasindex.search("render_0", limit=20)[0]
        assert symbol["symbols"] == ["render_0"] and symbol["score"] > 1.5, symbol
        assert all(h["score"] < 1.5 for h in atlasindex.search("retry timeout backoff req", limit=20)), (
            "a topical match outranked the floor an exact symbol sits on"
        )


def test_structure_is_asked_only_by_code():
    """Code finds code of its shape though they share no word; plain words never wake the structural arm."""
    shaped = "async def alpha(one, two) -> int:\n    return await one.fetch(two)\n"
    with _planted({"a.py": shaped, "b.py": "def beta(one):\n    return one\n"}):
        hits = atlasindex.search("async def zulu(x, y) -> str:\n    return await x.fetch(y)")
        assert hits[0]["symbols"] == ["alpha"] and "structure" in hits[0]["found_by"], hits
        assert [h["symbols"] for h in atlasindex.search("ast_asyncfunctiondef")] == [["alpha"]]
        assert all("structure" not in h["found_by"] for h in atlasindex.search("beta function"))


def test_search_citation_freshness():
    """Never attach live lines to an index citation for different file content."""
    source = "original indexed source\n"
    with _planted({"target.md": source}) as root:
        path = root / "target.md"
        record = {"path": "target.md", "lines": [1, 1], "checksum": hashlib.sha256(source.encode()).hexdigest()}
        current = atlasindex.source_status(record, with_snippet=True)
        assert current["freshness"] == "current"
        assert "original indexed source" in current["snippet"]
        path.write_text("new live source\n", encoding="utf-8")
        assert atlasindex.source_status(record, with_snippet=True) == {"freshness": "stale"}
        path.unlink()
        assert atlasindex.source_status(record, with_snippet=True) == {"freshness": "missing"}
        path.write_text(source, encoding="utf-8")
        held = atlasindex.current()
        assert atlasindex.search("target", with_snippet=True)[0]["freshness"] == "current"
        path.write_text("changed\n", encoding="utf-8")
        from unittest.mock import patch

        with patch.object(atlasindex, "current", return_value=held):  # the file moved after the index was read
            hit = atlasindex.search("target", with_snippet=True)[0]
        assert hit["freshness"] == "stale" and "snippet" not in hit


def test_find_refuses_empty_index():
    """A missing index is not evidence that a query has no matches."""
    from contextlib import redirect_stderr
    from io import StringIO

    errors = StringIO()
    with _planted({}), redirect_stderr(errors):
        assert atlasindex.find_main(["missing", "--json"]) != 0
    assert "python scripts/atlasindex.py build" in errors.getvalue()


def test_every_read_answers_from_the_tree_as_it_is():
    """A cold, a stale and a damaged store each answer like a fresh one, in this process and in the next.

    Measured at 3.63.0: a long-lived checkout at the same SHA as a fresh clone cited 4 changed
    files as `stale` and had never indexed 7 tracked files (a skill added that day among them),
    because the store was built only when missing. A fresh clone answered correctly.
    """
    with _planted({"kept.md": "# kept\nalpha\n"}) as root:
        for forget in (lambda: None, _forget):
            assert _paths("alpha") == ["kept.md"], "a fresh checkout answered with silence"
            (root / "added.md").write_text("# added\nbeta\n", encoding="utf-8")
            forget()
            assert _paths("beta") == ["added.md"], "a file added since was invisible"
            stamp = (root / "kept.md").stat()
            (root / "kept.md").write_text("# kept\ngamma\n", encoding="utf-8")
            os.utime(root / "kept.md", ns=(stamp.st_atime_ns, stamp.st_mtime_ns))  # same size, same mtime
            forget()
            assert _paths("gamma") == ["kept.md"] and not _paths("alpha"), "changed bytes answered as they were"
            (root / "added.md").unlink()
            forget()
            assert not _paths("beta"), "a deleted file was cited"
            (root / "kept.md").write_text("# kept\nalpha\n", encoding="utf-8")
            forget()
        atlasindex.build()
        for damaged in sorted((root / atlasindex.STORE).iterdir()):
            whole = damaged.read_bytes()
            for bad in (whole[: len(whole) // 2], b"", whole.replace(b"kept", b"kelp")):
                damaged.write_bytes(bad)
                _forget()
                assert _paths("alpha") == ["kept.md"], f"{damaged.name} damaged gave another answer"
                assert not atlasindex.verify(), "a damaged store was served and never repaired"


def test_verify_names_what_moved():
    """`verify` reads the store as it is and repairs nothing, so the gate can fail."""
    with _planted({"kept.md": "# kept\n", "gone.md": "# gone\n"}) as root:
        assert any("empty" in p for p in atlasindex.verify())
        atlasindex.build()
        assert not atlasindex.verify()
        (root / "kept.md").write_text("# kelp\n", encoding="utf-8")
        (root / "gone.md").unlink()
        (root / "new.md").write_text("# new\n", encoding="utf-8")
        found = " | ".join(atlasindex.verify())
        for words in ("kept.md changed since", "gone.md is indexed and no longer", "new.md is tracked and not indexed"):
            assert words in found, found


def test_a_rebuild_chunks_only_what_changed():
    """One changed file costs one file; a store other code made is worth nothing."""
    from unittest.mock import patch

    files = {f"f{n}.py": f"def name{n}():\n    return {n}\n" for n in range(6)}
    with _planted(files) as root, patch.object(atlasindex, "parts_of", wraps=atlasindex.parts_of) as chunked:
        atlasindex.build()
        assert chunked.call_count == len(files)
        chunked.reset_mock()
        (root / "f3.py").write_text("zebra = 1\n", encoding="utf-8")
        _forget()
        atlasindex.build()
        assert [call.args[0] for call in chunked.call_args_list] == ["f3.py"]
        chunked.reset_mock()
        _forget()
        atlasindex.build()
        assert not chunked.call_count, "an unchanged tree was chunked again"
        with patch.object(atlasindex, "MADE_BY", "another chunker"):
            _forget()
            atlasindex.build()
        assert chunked.call_count == len(files), "a store another chunker built was reused"


def test_an_updated_index_equals_a_fresh_one():
    """Edits, additions, deletions and the merges they cause leave the chunks and the RANKING a clean build gives.

    The words are few and shared, so a stale count, length or total moves a score."""
    import random
    from unittest.mock import patch

    pick = random.Random(11)
    words = ["alpha", "beta", "gamma", "delta", "alpha_beta", "gammaDelta"]

    def text() -> str:
        return "".join(
            f"def {pick.choice(words)}{n}(x):\n    return x.{pick.choice(words)}('{' '.join(pick.choices(words, k=5))}')\n"
            for n in range(pick.randint(1, 4))
        )

    def answers() -> list:
        asked = [*words, "alpha gamma", "x.beta(1)"]
        return [*(atlasindex.search(query, limit=50) for query in asked), atlasindex.load()]

    merges = 0
    with (
        _planted({f"d/f{n}.py": text() for n in range(12)}) as root,
        patch.object(atlasindex, "_enrich_hit", return_value={}),
    ):
        with patch.object(atlasindex, "_merged", wraps=atlasindex._merged) as merged:
            for step in range(40):
                path = root / "d" / f"f{pick.randrange(16)}.py"
                if path.exists() and pick.random() < 0.25:
                    path.unlink()
                else:
                    path.write_text(text(), encoding="utf-8")
                if step % 3 == 0:
                    _forget()
                updated = answers()
                with (
                    patch.object(atlasindex, "_INDEX", None),
                    patch.object(atlasindex, "store_dir", return_value=root / ".agent" / f"fresh{step}"),
                ):
                    assert answers() == updated, f"step {step}: an updated index answers unlike a fresh one"
            merges = merged.call_count
        kept = [p.name for p in (root / atlasindex.STORE).glob("segment-*")]
    assert merges >= 2 and len(kept) <= atlasindex.MAX_TAIL_SEGMENTS + 1, (merges, kept)


def test_the_store_is_written_whole_and_a_lost_segment_is_chunked_again():
    """The manifest is replaced after every segment it names, and a neighbour's sweep costs time, not files."""
    from unittest.mock import patch

    order = []
    real = atlasindex.atomicfile.write_bytes

    def write(path: Path, data: bytes) -> None:
        order.append(Path(path).name.split("-")[0])
        real(path, data)

    with _planted({"a.md": "# a\nalpha\n", "b.md": "# b\nbeta\n"}) as root:
        with patch.object(atlasindex.atomicfile, "write_bytes", side_effect=write):
            atlasindex.build()
        assert order == ["segment", "manifest.json"], order
        for path in (root / atlasindex.STORE).glob("segment-*"):
            path.unlink()
        _forget()
        assert _paths("beta") == ["b.md"] and not atlasindex.verify()


def test_the_store_reads_as_no_secret():
    """SIGHTED: `"tokens.json":"<64 hex>"` in the store made this repository's own secret scan refuse."""
    with _planted({"auth_token.json": '{"a": 1}\n', "secret_key.md": "# b\nbeta\n"}) as root:
        atlasindex.build()
        for path in (root / atlasindex.STORE).iterdir():
            assert not re.search(rb'(token|secret|key)[^"]{0,20}"\s*:\s*"[0-9a-f]{40}', path.read_bytes()), path.name


def test_port_sweep_integration():
    """Verify port incorporates sweep for agents."""
    rec = port.record(".", "codebase", "agent", None, sweep=True)
    assert "sweep" in rec
    assert rec["sweep"]["schema"] == "headron-sweep/1"
    text = port.text(rec, color=False)
    narrow = port.record("scripts/port.py", None, "codebase", None)
    line = port.line(narrow, color=False)
    assert "✓" not in line and "req:" in line
    summary = port.text(narrow, color=False)
    assert "Required checks" in summary and "headron gate scripts/port.py" in summary
    assert "sweep:" in text
    assert "instant search:" in text


def test_port_agent_frame_says_what_a_directory_proves():
    """The JSON record carried `proves` while the text an agent reads dropped it."""
    rec = port.record("scripts", None, "agent", None)
    assert rec["proves"], "scripts is a declared scope with gates"
    assert "  proves: " + " · ".join(rec["proves"]) in port.text(rec, color=False)


def _reference_ms() -> float:
    """CPU ms of a fixed pure-Python loop, best of 3: this core's speed right now (~26 ms on a performance core)."""
    import time

    best = float("inf")
    for _ in range(3):
        t0, s = time.process_time(), 0
        for i in range(300_000):
            s += hash(str(i)) & 7
        best = min(best, (time.process_time() - t0) * 1000)
    return best


def _best_search_ms(cold: bool) -> tuple[float, list]:
    """CPU ms of one search, best of 3 as `_reference_ms` is, cold meaning every cache emptied first.

    One sample against a best-of-3 reference is asymmetric: under `enforce check --tracked`, eight test
    files at once, one cold search measured 25.5 and 26.5 loops where the same tree idle measures 13-15
    (3.64.1). The loop fits in cache and the search does not, so contention inflates the search alone.
    """
    import time
    from unittest.mock import patch

    best, hits = float("inf"), []
    for _ in range(3):
        with patch.object(atlasindex, "_INDEX", None) if cold else contextlib.nullcontext():
            t0 = time.process_time()
            hits = atlasindex.search("mind", limit=5)
            best = min(best, (time.process_time() - t0) * 1000)
    return best, hits


def test_search_timing_takes_the_best_sample():
    """A planted slow first sample (a neighbour's burst) must not decide the verdict; the fastest of three does."""
    from unittest.mock import patch

    clock = iter([0.0, 10.0, 10.0, 10.001, 10.001, 10.002])  # samples of 10 s, 1 ms, 1 ms
    with patch("time.process_time", side_effect=lambda: next(clock)), patch.object(atlasindex, "search") as search:
        search.return_value = ["hit"]
        ms, hits = _best_search_ms(cold=False)
    assert round(ms) == 1 and hits == ["hit"] and search.call_count == 3, (ms, search.call_count)


def test_search_speed_and_cache():
    """Search stays under 600 ms cold and 250 ms warm, at a performance core's speed (23 and 9 reference loops)."""
    # A stale store rebuilds on the first read (~0.9 s measured); this test times reading a current one.
    if atlasindex.verify():
        atlasindex.build()
    # MEASURED IN REFERENCE LOOPS, NOT MILLISECONDS (3.63.0). Neither clock is load-invariant here: wall
    # clock counted the other gates verify runs beside this, and macOS moves a loaded process to an
    # efficiency core, where the same cold search costs 1103-1173 ms of CPU time against 285-291 ms on a
    # performance core. Timing a fixed loop before and after the search, and taking the slower, expresses
    # the old 600/250 ms ceilings in this core's speed (600 / 26 ms per loop = 23 loops). Both sides are
    # best of 3, so a burst from a neighbouring test inflates neither (`_best_search_ms`).
    before = _reference_ms()
    cold_ms, hits_cold = _best_search_ms(cold=True)
    warm_ms, hits_warm = _best_search_ms(cold=False)
    loop = max(before, _reference_ms())
    assert hits_cold and hits_warm
    assert cold_ms / loop < 23, (
        f"Cold search took {cold_ms:.0f}ms = {cold_ms / loop:.1f} loops of {loop:.0f}ms, want < 23"
    )
    assert warm_ms / loop < 9, (
        f"Warm search took {warm_ms:.0f}ms = {warm_ms / loop:.1f} loops of {loop:.0f}ms, want < 9"
    )


def test_plain_questions_reach_the_file_that_answers():
    """Recall at 5 over questions nobody wrote for this test: what each recorded failure looks like, against the module
    whose guard refuses it, and what each instrument proves, against its script.

    MEASURED on all of them when BM25 replaced TF-IDF cosine: 0.52 against 0.28, and 0.96 against 0.28. The floors sit
    below the measurement, so they catch a scorer that stopped working and not one reworded sentence.

    Every question is asked. Every third one gave 0.29 to 0.54 by the order of the rows alone, so one added row failed it."""
    from unittest.mock import patch

    policy = atlasindex.atlas()
    guards = [
        (
            str(row.get("looks_like") or ""),
            {f"scripts/{str(ref).split('.')[0]}.py" for ref in row.get("enforced_by") or []},
        )
        for row in policy["agent_failure_modes"].values()
    ]
    asked = {
        "failures": ([(q, {f for f in files if (ROOT / f).is_file()}) for q, files in guards], 0.40),
        "instruments": ([(row["proves"], {row["script"]}) for row in policy["instruments"].values()], 0.85),
    }
    index = atlasindex.current()
    with (
        patch.object(atlasindex, "current", return_value=index),
        patch.object(atlasindex, "_enrich_hit", return_value={}),
    ):
        for name, (pairs, floor) in asked.items():
            pairs = [(q, files) for q, files in pairs if q and files]
            found = 0
            for question, files in pairs:
                hits = list(dict.fromkeys(_paths(question, limit=15, path_filter="scripts/")))[:5]
                found += bool(files & set(hits))
            assert found / len(pairs) >= floor, f"{name}: {found} of {len(pairs)} questions reached their file"


def test_search_filters():
    """Verify tier, layer, and exclude filters narrow search accurately."""
    hits = atlasindex.search("mind", limit=5, layer="cli", tier="backend")
    assert len(hits) > 0
    assert all(h["layer"] == "cli" and h["tier"] == "backend" for h in hits)
    hits = atlasindex.search("mind", limit=5, shard="mind", tier="backend")
    assert hits and all(h["shard"] == "mind" and h["tier"] == "backend" for h in hits)

    hits_no_test = atlasindex.search("mind", limit=5, exclude="test")
    assert all("test" not in h["path"] for h in hits_no_test)


def test_search_snippet():
    """Verify snippet extraction provides readable source context."""
    hits = atlasindex.search("mind", limit=3, with_snippet=True)
    assert len(hits) > 0
    assert any("snippet" in h and len(h["snippet"]) > 0 for h in hits)


def test_sweep_line_mode():
    """Verify sweep line mode format."""
    rec = sweep.sweep_record(ROOT)
    top = rec["topology"]
    line = f"○ sweep {rec['version']} │ files={top['total_files']} tiers={len(top['tiers'])} shards={len(top['shards'])} tunnels={len(rec['tunnels'])} layers={len(top['layers'])}"
    assert "○ sweep" in line
    assert "shards=" in line and "layers=" in line


def main() -> int:
    tests = [
        test_shard_of,
        test_layer_of,
        test_shape_tokens,
        test_repo_topology,
        test_repo_semantics,
        test_sweep_record,
        test_format_sweep,
        test_search_single_letter,
        test_search_prefix,
        test_search_acronym,
        test_search_pointer,
        test_search_finds_path_terms_without_body_overlap,
        test_search_citation_freshness,
        test_find_refuses_empty_index,
        test_words_reach_the_identifier_made_of_them,
        test_structure_is_asked_only_by_code,
        test_every_read_answers_from_the_tree_as_it_is,
        test_verify_names_what_moved,
        test_a_rebuild_chunks_only_what_changed,
        test_an_updated_index_equals_a_fresh_one,
        test_the_store_is_written_whole_and_a_lost_segment_is_chunked_again,
        test_port_sweep_integration,
        test_port_agent_frame_says_what_a_directory_proves,
        test_search_timing_takes_the_best_sample,
        test_search_speed_and_cache,
        test_plain_questions_reach_the_file_that_answers,
        test_a_chunk_whose_file_is_about_the_question_ranks_first,
        test_search_filters,
        test_search_snippet,
        test_sweep_line_mode,
    ]
    passed = 0
    for t in tests:
        t()
        passed += 1
        print(f"✓ {t.__name__}")
    print(f"\n{passed}/{len(tests)} tests passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
