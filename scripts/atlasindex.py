#!/usr/bin/env python3
"""A retrieval index that obeys the policy this repository declares, instead of describing one.

WHY (2.16.0). `atlas.yaml/retrieval_policy` named AST chunking, hybrid search, checksum
invalidation and a citation rule, and nothing here implemented any of it — a declaration with no
artifact, the shape a capability declared and never shipped takes. This builds
it, with the same standard-library-only constraint as the rest of the harness.

TWO RANKED ARMS AND ONE EXACT ONE. BM25 over words, where an identifier also counts as the words it is made of, so
"command verdict" finds `command_verdict`. BM25 over STRUCTURE, the shape syntaxtree.py reads from each declared part (a
Python or Go definition, a `.headron` task), asked only when the query is code or names a shape (a call to `run`, an
async function). And symbol, prefix, acronym and pointer matches, which outrank both. None of it is a neural embedding:
it matches VOCABULARY and SHAPE, not meaning, so a paraphrase sharing no terms is missed. A consumer who needs semantic
recall brings a model and swaps the scorer.

INCREMENTAL BY CONTENT. Chunks and posting lists live in immutable segments, each keyed (contentcache) by the bytes of
the files in it and by the code that chunked them. A changed file is chunked into a small new segment and its old rows
stop counting; the rest is untouched. BM25's corpus figures are counted from live postings when asked, never stored,
so an index updated a file at a time ranks exactly as one built from nothing. sweep_test.py holds the two equal.

EVERY RESULT CARRIES ITS PATH, ITS LINE RANGE AND THE CHECKSUM IT WAS READ AT. An answer whose
source cannot be opened is an answer that cannot be checked, and a chunk whose file has since
changed is reported STALE rather than returned as current.
"""

from __future__ import annotations

import ast
import hashlib
import json
import re
import shutil
import sys
import threading
from array import array
from collections import Counter, defaultdict
from collections.abc import Iterable
from functools import lru_cache
from pathlib import Path
from typing import NamedTuple

import atomicfile
import bm25
import contentcache
from atlascore import ROOT, atlas, ls_files, parsed_python, resolved_once, route_for, tracked, walked
from contentcache import Snapshot, Store, code_identity, identity
from dirscope import SHARDS, layer_of, shard_of, stack_tiers, tier_of
from syntaxtree import READERS, parts_of, shape_of

STORE, RELEASE_MARKER = contentcache.STORE, contentcache.RELEASE_MARKER
# The suffixes with a declared chunk boundary. build() indexes exactly these and verify() expects exactly
# these, so the store and its freshness check can never disagree about what belongs in it.
INDEXED_SUFFIXES = frozenset({".py", ".md", ".yaml", ".yml", ".json", ".txt", ".toml", ".sh"}) | READERS.keys()
WORD = re.compile(r"[A-Za-z_][A-Za-z0-9_]+")
PART = re.compile(r"[A-Z]+(?![a-z])|[A-Z]?[a-z]+|[0-9]+")  # HTTPServer_v2 -> HTTP, Server, v, 2
STOP = frozenset(
    "the a an and or of to in is it its that this for with on by as be are was not no from at which one so what when "
    "how".split()
)
SHAPE = re.compile(r"(?:ast|sig|call|from)_[a-z0-9_]+")
SYMBOL_WEIGHT = 2  # a chunk's own name counts this many times more than one mention in its body
MAX_TAIL_SEGMENTS = 8  # past this the small segments are merged into one
MAX_DEAD_SHARE = 0.25  # past this share of rows nobody can reach, everything is merged


def policy() -> dict:
    return atlas().get("retrieval_policy") or {}


@lru_cache(maxsize=65536)
def _parts(word: str) -> tuple[str, ...]:
    """A word and, for a compound identifier, the words it is made of; plural and singular are one term."""
    found = [word.lower()]
    pieces = [piece.lower() for piece in PART.findall(word)]
    if len(pieces) > 1:
        found += [piece for piece in pieces if len(piece) > 1]
    return tuple(
        term[:-1] if len(term) > 3 and term.endswith("s") and not term.endswith("ss") else term
        for term in found
        if term not in STOP
    )


def terms_of(text: str) -> Counter[str]:
    """How often each term occurs in a text."""
    counts: Counter[str] = Counter()
    for word, times in Counter(WORD.findall(text)).items():
        for term in _parts(word):
            counts[term] += times
    return counts


def store_dir() -> Path:
    return contentcache.store_dir(ROOT)


class Row(NamedTuple):
    """One chunk as a segment lists it; its position there is the number its postings use."""

    path: str
    start: int
    end: int
    symbol: str
    rule: str
    words: int
    shapes: int


def _made_by() -> str:
    """The code whose change makes every stored segment unusable: the chunker, the parser it calls, and this format."""
    return identity("atlasindex", code_identity(terms_of, parts_of, parsed_python), sys.byteorder)


MADE_BY = _made_by()  # as this module loaded: a process that outlives an edit still runs the old chunker


def _segment_key(made_by: str, files: dict[str, str]) -> str:
    return identity("segment", made_by, json.dumps(sorted(files.items())))


def _chunk(path: Path, rel_path: str) -> tuple[str, list[tuple[Row, Counter[str]]]]:
    """One file's checksum and chunks, both from ONE read: a checksum of other bytes would call a stale chunk current."""
    raw = path.read_bytes()
    source = raw.decode("utf-8", errors="replace")
    lines = source.splitlines()
    parts, rule = parts_of(rel_path, source)
    named = terms_of(rel_path)
    rows = []
    for part in parts:
        words = terms_of("\n".join(lines[part.first - 1 : part.last]))
        for term, times in terms_of(part.name).items():
            words[term] += SYMBOL_WEIGHT * times
        words.update(named)
        shape = Counter(part.shape)
        row = Row(rel_path, part.first, part.last, part.name, rule, words.total(), shape.total())
        rows.append((row, words + Counter({f"~{token}": times for token, times in shape.items()})))
    return hashlib.sha256(raw).hexdigest(), rows


class Segment:
    """An immutable set of files, their chunks and their posting lists. Bytes: a JSON header line, then the postings.

    A posting list is (row, count) pairs of unsigned ints found through the header's offsets, so a query decodes the
    lists it asks for and no others."""

    def __init__(self, key: str, body: bytes) -> None:
        cut = body.index(b"\n")
        header = json.loads(body[:cut])
        self.key, self.body, self.base = key, body, cut + 1
        self.files: dict[str, str] = dict(zip(header["files"], header["contents"], strict=True))
        self.rows = [Row(*row) for row in header["rows"]]
        self.terms: dict[str, list[int]] = header["terms"]

    @classmethod
    def of(cls, made_by: str, files: dict[str, str], rows: list[Row], lists: dict[str, array]) -> Segment:
        offsets, blob = {}, bytearray()
        for term, pairs in lists.items():
            offsets[term] = [len(blob), len(pairs) * pairs.itemsize]
            blob += pairs.tobytes()
        # NAMES AND DIGESTS APART. `"tokens.json":"<64 hex>"` is what a secret scanner looks for, and it cannot know
        # this one is a checksum: a scan of a consumer's tree would refuse on Headron's own index.
        kept = {"files": list(files), "contents": list(files.values()), "rows": rows, "terms": offsets}
        header = json.dumps(kept, separators=(",", ":")).encode()
        return cls(_segment_key(made_by, files), header + b"\n" + bytes(blob))

    def pairs(self, term: str) -> array:
        found = array("I")
        if at := self.terms.get(term):
            found.frombytes(self.body[self.base + at[0] : self.base + at[0] + at[1]])
        return found


class Index:
    """The segments and, for each path, the one segment that answers for it."""

    def __init__(self, made_by: str, segments: Iterable[Segment], owner: dict[str, str]) -> None:
        self.made_by, self.owner = made_by, owner
        # What callers derived from this corpus. It hangs here so that it is gone with the corpus: no key to forget.
        self.tiers: dict | None = None
        self.places: dict[str, tuple[str, str, str]] = {}
        self.answers: dict[tuple, list[dict]] = {}
        self._file_words: dict[str, int] | None = None  # each path's words over all its chunks, worked out on first use
        used = set(owner.values())
        self.segments = [s for s in segments if s.key in used]
        self.checksums = {rel: s.files[rel] for s in self.segments for rel in s.files if owner.get(rel) == s.key}
        # Per segment, the rows that count, or None when they all do.
        self.live: list[set[int] | None] = []
        self.count = self.words = self.shapes = self.dead = 0
        for segment in self.segments:
            rows = {at for at, row in enumerate(segment.rows) if owner.get(row.path) == segment.key}
            self.dead += len(segment.rows) - len(rows)
            self.live.append(None if len(rows) == len(segment.rows) else rows)
            self.count += len(rows)
            self.words += sum(segment.rows[at].words for at in rows)
            self.shapes += sum(segment.rows[at].shapes for at in rows)

    @property
    def id(self) -> str:
        """The corpus this index answers from: equal ids are equal files under equal chunking."""
        return _segment_key(self.made_by, self.checksums)

    def rows(self) -> list[tuple[int, int, Row]]:
        return [
            (at, number, row)
            for at, (segment, live) in enumerate(zip(self.segments, self.live, strict=True))
            for number, row in enumerate(segment.rows)
            if live is None or number in live
        ]

    def postings(self, term: str) -> list[tuple[tuple[int, int], int]]:
        """((segment, row), count) for each live chunk holding a term."""
        found = []
        for at, (segment, live) in enumerate(zip(self.segments, self.live, strict=True)):
            pairs = segment.pairs(term)
            found += [
                ((at, number), times)
                for number, times in zip(pairs[::2], pairs[1::2], strict=True)
                if live is None or number in live
            ]
        return found

    def filed(self, terms: Iterable[str]) -> dict[str, float]:
        """Each file holding any of these words, scored as one document: a chunk's file says what the chunk is about.

        A file's length is the words of all its chunks, worked out once per corpus."""
        if (lengths := self._file_words) is None:
            counted: dict[str, int] = defaultdict(int)
            for _, _, row in self.rows():
                counted[row.path] += row.words
            self._file_words = lengths = dict(counted)
        average = (sum(lengths.values()) / len(lengths) if lengths else 0) or 1.0
        scores: dict[str, float] = defaultdict(float)
        for term in sorted(set(terms)):
            per: dict[str, int] = defaultdict(int)
            for (at, number), times in self.postings(term):
                per[self.segments[at].rows[number].path] += times
            rare = bm25.rarity(len(lengths), len(per))
            for path, times in sorted(per.items()):
                scores[path] += bm25.weight(rare, times, lengths[path], average)
        return scores

    def ranked(self, terms: Iterable[str], field: str) -> dict[tuple[int, int], float]:
        """Every live chunk holding any of these terms, scored. `field` is "words" or "shapes": each has its own lengths."""
        average = (getattr(self, field) / self.count if self.count else 0) or 1.0
        scores: dict[tuple[int, int], float] = defaultdict(float)
        for term in sorted(set(terms)):  # a fixed order, so float addition gives one total however the index was built
            found = self.postings(term)
            rare = bm25.rarity(self.count, len(found))
            for (at, number), times in found:
                length = getattr(self.segments[at].rows[number], field)
                scores[(at, number)] += bm25.weight(rare, times, length, average)
        return scores


def _merged(made_by: str, segments: list[Segment], owner: dict[str, str]) -> Segment:
    """One segment holding what is still live in several. No file is chunked again."""
    files: dict[str, str] = {}
    rows: list[Row] = []
    lists: dict[str, array] = defaultdict(lambda: array("I"))
    for segment in segments:
        files |= {rel: checksum for rel, checksum in segment.files.items() if owner.get(rel) == segment.key}
        moved = {}
        for number, row in enumerate(segment.rows):
            if owner.get(row.path) == segment.key:
                moved[number] = len(rows)
                rows.append(row)
        for term in segment.terms:
            pairs = segment.pairs(term)
            kept = [
                n
                for old, times in zip(pairs[::2], pairs[1::2], strict=True)
                if old in moved
                for n in (moved[old], times)
            ]
            if kept:
                lists[term].extend(kept)
    return Segment.of(made_by, files, rows, lists)


def _updated(index: Index, live: dict[str, str], root: Path) -> Index:
    """The index of `live`, chunking only the paths whose bytes it does not already hold."""
    owner = {rel: index.owner[rel] for rel, checksum in live.items() if index.checksums.get(rel) == checksum}
    segments = [s for s in index.segments if s.key in set(owner.values())]
    files: dict[str, str] = {}
    rows: list[Row] = []
    lists: dict[str, array] = defaultdict(lambda: array("I"))
    for rel_path in sorted(live.keys() - owner.keys()):
        try:
            files[rel_path], chunks = _chunk(root / rel_path, rel_path)
        except FileNotFoundError:  # deleted since it was listed: the next read lists again
            continue
        for row, counts in chunks:
            for term, times in counts.items():
                lists[term].extend((len(rows), times))
            rows.append(row)
    if files:
        segments.append(Segment.of(index.made_by, files, rows, lists))
        owner |= dict.fromkeys(files, segments[-1].key)
    made = Index(index.made_by, segments, owner)
    merge = segments if made.dead > MAX_DEAD_SHARE * max(made.count, 1) else segments[1:]
    if len(merge) > MAX_TAIL_SEGMENTS or (merge is segments and segments):
        one = _merged(index.made_by, merge, owner)
        owner |= dict.fromkeys(one.files, one.key)
        made = Index(index.made_by, [*(s for s in segments if s not in merge), one], owner)
    return made


def _load(folder: Path | None = None) -> Index:
    """The index on disk; whatever of it is absent, damaged or made by other code is left out, so it is chunked again."""
    made_by, folder = MADE_BY, folder or store_dir()
    store = Store(folder, "segment")
    try:
        manifest = json.loads((folder / "manifest.json").read_bytes())
        current = manifest["made_by"] == made_by
        owner = {rel: key for key, files in manifest["segments"] for rel in files} if current else {}
        kept = {key: body for key in set(owner.values()) if (body := store.get(key)) is not None}
        segments = {key: Segment(key, body) for key, body in kept.items()}
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return Index(made_by, [], {})
    owner = {rel: key for rel, key in owner.items() if key in segments and rel in segments[key].files}
    # Largest first, so the segments a merge gathers are the small ones; the key settles a tie.
    return Index(made_by, sorted(segments.values(), key=lambda s: (-len(s.rows), s.key)), owner)


def _save(index: Index, folder: Path | None = None) -> None:
    """Segments first, then the manifest that names them, so a reader never sees a name with nothing behind it.

    Under a lock: a neighbour's sweep could otherwise remove a segment between this process's two writes."""
    folder = folder or store_dir()
    store = Store(folder, "segment")
    with atomicfile.optional(folder / "manifest.json"):
        folder.mkdir(parents=True, exist_ok=True)
        with atomicfile.locked(folder / "lock", timeout=120):
            for segment in index.segments:
                if store.get(segment.key) is None:  # absent, or damaged: a file merely being there proves nothing
                    store.put(segment.key, segment.body)
            owned = [[s.key, sorted(rel for rel, key in index.owner.items() if key == s.key)] for s in index.segments]
            manifest = {"made_by": index.made_by, "segments": owned}
            atomicfile.write_text(folder / "manifest.json", json.dumps(manifest, separators=(",", ":")))
            store.keep([segment.key for segment in index.segments])
            (folder / "chunks.jsonl").unlink(missing_ok=True)  # the store before segments, 10 MB nothing reads now
        if folder.parent == ROOT.parent:  # beside a release: drop the indexes of releases already pruned
            for old in folder.parent.glob("atlas-*.index"):
                if not old.with_suffix("").exists():
                    shutil.rmtree(old, ignore_errors=True)


def _live(root: Path | None = None) -> dict[str, str]:
    """Each indexable path and the checksum of its bytes, read now."""
    now, found = Snapshot(root or ROOT), {}
    for rel_path in _indexable([root / name for name in ls_files(root)] if root else tracked(), root or ROOT):
        if checksum := now.content(rel_path):
            found[rel_path] = checksum
    return found


_INDEX: Index | None = None
_CACHE_LOCK = threading.RLock()


def current() -> Index:
    """The index of the tree as it is now: every indexed file's bytes are read and compared before it answers.

    A missing store is a fresh checkout, not a repo with no matches, and a stale one answers worse than a cold one, so
    both are brought up to date here. By content, never by modification time."""
    global _INDEX
    with _CACHE_LOCK:
        live = _live()
        for held in (lambda: _INDEX, _load):  # another process may have updated the store since this one read it
            index = held()
            if index is not None and index.checksums == live and index.made_by == MADE_BY:
                _INDEX = index
                return index
        _INDEX = _updated(index or _load(), live, ROOT)
        _save(_INDEX)
        return _INDEX


def build() -> dict:
    """Bring the store up to date, and say what it covers and what it does not."""
    index = current()
    if not (store_dir() / "manifest.json").exists():  # the process holds it and the store was removed
        _save(index)
    # WHAT IT DID NOT INDEX, BY SUFFIX. The first version skipped every suffix it could not chunk
    # and said nothing, so `1156 chunks` read as coverage of the tree when it covered eight
    # suffixes. A list that narrows silently is the shape this repository refuses everywhere
    # else, and an index is a list of what a reader can be told about.
    outside = [p for p in tracked() if p.suffix.lower() not in INDEXED_SUFFIXES and not p.is_symlink() and p.is_file()]
    fields = [str(f) for f in policy().get("sidecar_fields") or []]
    sample = next((_record(index, row) for _, _, row in index.rows()), None)
    return {
        "chunks": index.count,
        "files": len(index.checksums),
        "missing_sidecar_fields": [f for f in fields if sample is not None and f not in sample],
        "skipped_by_suffix": dict(sorted(Counter(p.suffix.lower() or "(no suffix)" for p in outside).items())),
    }


def _rel(path: Path, root: Path) -> str:
    """A tracked path from the root. `tracked` joins names to ROOT, so the walk `resolve` makes is for any other."""
    text, top = str(path), f"{root}/"
    return text[len(top) :] if text.startswith(top) else path.resolve().relative_to(resolved_once(root)).as_posix()


def _indexable(paths: Iterable[Path], root: Path) -> list[str]:
    """The tracked files that are chunked: regular files with a declared boundary rule."""
    return [_rel(p, root) for p in paths if p.suffix.lower() in INDEXED_SUFFIXES and p.is_file() and not p.is_symlink()]


def _record(index: Index, row: Row) -> dict:
    """A chunk as a citation carries it. Its contract is the one now in force: its bytes were compared under it."""
    return {
        "path": row.path,
        "lines": [row.start, row.end],
        "symbols": [row.symbol],
        "checksum": index.checksums[row.path],
        "route": route_for(row.path),
        "class": "unstructured",
        "last_verified_contract": str(atlas().get("version")),
        "boundary_rule": row.rule,
    }


def load() -> list[dict]:
    """Every chunk the store on disk holds, in path and line order."""
    index = _load()
    return sorted((_record(index, row) for _, _, row in index.rows()), key=lambda r: (r["path"], r["lines"]))


def _place(index: Index, path: str) -> tuple[str, str, str]:
    """A path's (tier, shard, layer). The tiers are read once per index: `tier_of` alone asks git at every call."""
    if index.tiers is None:
        index.tiers = stack_tiers()
    if path not in index.places:
        index.places[path] = (tier_of(path, index.tiers), shard_of(path), layer_of(path))
    return index.places[path]


def source_status(record: dict, with_snippet: bool = False) -> dict:
    """Compare cited content with the live file before displaying its lines."""
    path = ROOT / record["path"]
    try:
        raw = path.read_bytes()
    except FileNotFoundError:
        return {"freshness": "missing"}
    except OSError:
        return {"freshness": "unreadable"}
    if hashlib.sha256(raw).hexdigest() != record["checksum"]:
        return {"freshness": "stale"}
    result = {"freshness": "current"}
    if with_snippet:
        content = raw.decode("utf-8", errors="replace").splitlines()
        lines = record.get("lines") or [1, 1]
        start = max(1, lines[0])
        end = min(len(content), lines[1], start + 2)
        result["snippet"] = "\n".join(f"{i:>4} | {content[i - 1]}" for i in range(start, end + 1))
    return result


@lru_cache(maxsize=65536)
def _stem(path: str) -> str:
    return Path(path).stem.lower()


@lru_cache(maxsize=65536)
def _acronym(symbol: str) -> str:
    """Generate acronym for snake_case or camelCase symbol."""
    if "_" in symbol:
        return "".join(part[0].lower() for part in symbol.split("_") if part)
    letters = [ch.lower() for ch in symbol if ch.isupper()]
    return "".join(letters) if letters else symbol[:2].lower()


def _symbol_match_score(query: str, symbols: list[str], path: str) -> tuple[float, str]:
    """Score symbol overlap: exact, pointer, prefix, acronym, or single-letter match."""
    q = query.lower()
    fname = _stem(path)
    if any(q == s.lower() for s in symbols) or q == fname:
        return 3.0, "symbol_exact"
    if q.startswith("[[") and q.endswith("]]"):
        inner = q[2:-2].strip().lower()
        if any(inner == s.lower() for s in symbols) or inner == fname:
            return 3.5, "pointer_exact"
    if len(q) == 1:
        if any(s.lower().startswith(q) for s in symbols):
            return 2.0, "symbol_letter"
        if fname.startswith(q):
            return 1.5, "path_letter"
        return 0.0, "none"
    for s in symbols:
        if s.lower().startswith(q):
            return round(2.0 + (len(q) / max(len(s), 1)), 4), "symbol_prefix"
    if fname.startswith(q):
        return round(1.5 + (len(q) / max(len(fname), 1)), 4), "path_prefix"
    for s in symbols:
        if len(q) >= 2 and _acronym(s) == q:
            return 2.5, "symbol_acronym"
    if len(q) >= 2 and _acronym(fname) == q:
        return 2.2, "path_acronym"
    return 0.0, "none"


def _enrich_hit(index: Index, record: dict, with_snippet: bool = False) -> dict:
    """Enrich a search hit with stack tier, shard, layer, and knowledge graph edges/tunnels."""
    import graph  # noqa: PLC0415

    path = record["path"]
    tier, shard, layer = _place(index, path)
    symbols = record.get("symbols") or []
    fname = Path(path).stem
    g = graph.get_graph()

    matched_nodes = [node_id for s in [fname, *symbols] if (node_id := s.lower()) in g.nodes]
    pointers = [p.to_node for p in g.pointers if p.from_node in matched_nodes]
    edges = [f"{e.type.value} → {e.target}" for e in g.edges if e.source in matched_nodes]
    tunnels = [t.name for t in g.tunnels if any(n in t.path for n in matched_nodes)]

    res = {
        "tier": tier,
        "shard": shard,
        "layer": layer,
        "pointers": sorted(set(pointers)),
        "edges": sorted(set(edges)),
        "tunnels": sorted(set(tunnels)),
    }
    res.update(source_status(record, with_snippet))
    return res


def _shape_terms(query: str) -> list[str]:
    """The structural terms a query asks for: shapes it names, or the shape of the code it is. Plain words ask for none."""
    named = SHAPE.findall(query.lower())
    tree = None if named else parsed_python(query, "<query>")
    if tree is not None and any(isinstance(n, (ast.Call, ast.FunctionDef, ast.AsyncFunctionDef)) for n in walked(tree)):
        named = [token for token in shape_of(tree) if token not in ("ast_module", "ast_expr")]
    return [f"~{token}" for token in named]


def search(
    query: str,
    limit: int = 5,
    path_filter: str | None = None,
    tier: str | None = None,
    shard: str | None = None,
    exclude: str | None = None,
    exact_only: bool = False,
    with_snippet: bool = False,
    layer: str | None = None,
) -> list[dict]:
    """Hybrid search: BM25 over words, over syntax shape and over each chunk's whole file, and exact, prefix, acronym and
    pointer symbol matches.

    Only the posting lists of the query's own terms are read. Top candidates are enriched with their repository
    layer, stack tier and knowledge-graph tunnels.
    """
    index = current()
    shape = _shape_terms(query)
    asked = query.split() if not shape else [w for w in query.split() if w != "->"]  # an arrow in code excludes nothing
    negatives = [w[1:].lower() for w in asked if w.startswith("-") and len(w) > 1] + (
        [exclude.lower()] if exclude else []
    )
    text = " ".join(w for w in asked if not w.startswith("-"))
    words = index.ranked(terms_of(text), "words")
    filed = index.filed(terms_of(text))
    shapes = index.ranked(shape, "shapes")

    scored: list[tuple[float, str, Row]] = []
    for at, number, row in index.rows():
        lexical, alike = words.get((at, number), 0.0), shapes.get((at, number), 0.0)
        symbol, found = _symbol_match_score(text, [row.symbol], row.path) if text else (0.0, "none")
        if not (lexical or alike or symbol) or (exact_only and found not in ("symbol_exact", "pointer_exact")):
            continue
        place = row.path.lower()
        if any(word in place or word in row.symbol.lower() for word in negatives):
            continue
        if path_filter and path_filter.lower() not in place:
            continue
        # Each ranked arm is squeezed below 1, order kept, and the three together below 1.5, so a symbol match (1.5
        # and up) outranks any topical one. The file arm lifts a chunk whose whole file is about the question.
        whole = filed.get(row.path, 0.0)
        topical = lexical / (lexical + 10) + 0.5 * alike / (alike + 10) + whole / (whole + 20)
        score = symbol + 0.6 * topical
        arms = [found] * bool(symbol) + ["bm25"] * bool(lexical) + ["structure"] * bool(alike)
        scored.append((round(score, 6), "+".join(arms), row))
    scored.sort(key=lambda item: (-item[0], item[2].path, item[2].start))

    results = []
    for score, found_by, row in scored:
        if len(results) >= limit:
            break
        wanted = (tier, shard, layer)
        if any(wanted) and any(w and w != got for w, got in zip(wanted, _place(index, row.path), strict=True)):
            continue
        record = _record(index, row)
        results.append(
            {
                **{k: record[k] for k in ("path", "lines", "symbols", "checksum", "route", "last_verified_contract")},
                **_enrich_hit(index, record, with_snippet=with_snippet),
                "score": score,
                "found_by": found_by,
            }
        )
    return results


def verify() -> list[str]:
    """Invalidation by CONTENT. A chunk whose file no longer hashes the same is STALE, not current.

    Modification time is refused by `retrieval_policy/never_invalidate_by` for a measured reason: a
    checkout, a clone and a format-on-save all move it without changing a byte.
    """
    stored = _load().checksums
    if not stored:
        return [
            "the index is empty — `atlas index build` first; an empty index answers every "
            "question with silence, which reads exactly like a question with no answer"
        ]
    live = _live()
    problems = [f"{rel} is indexed and no longer a tracked indexable file" for rel in stored.keys() - live.keys()]
    # The other direction: a tracked file the store never chunked is invisible to every query.
    problems += [f"{rel} is tracked and not indexed (STALE, not current)" for rel in live.keys() - stored.keys()]
    problems += [
        f"{rel} changed since it was indexed (STALE, not current)"
        for rel in live.keys() & stored.keys()
        if live[rel] != stored[rel]
    ]
    return sorted(problems)


def main(argv: list[str] | None = None) -> int:
    import argparse

    parser = argparse.ArgumentParser(prog="atlasindex.py")
    parser.add_argument("command", choices=("build", "search", "verify", "check"))
    parser.add_argument("query", nargs="*", default=[])
    parser.add_argument("--limit", type=int, default=5)
    args = parser.parse_args(argv)
    if args.command == "build":
        state = build()
        print(f"indexed {state['chunks']} chunks over {state['files']} files, split on declared boundaries only")
        gap = state["skipped_by_suffix"]
        print(
            f"NOT indexed: {sum(gap.values())} tracked files across {len(gap)} suffixes this "
            f"index cannot chunk on a declared boundary — " + (", ".join(f"{k}x{v}" for k, v in gap.items()) or "none")
        )
        print("  a binary or a format with no declared splitter is REPORTED, never chunked by")
        print("  length: half a document retrieves as a confident fragment of something that was")
        print("  never true on its own. Closing one means declaring its boundary rule first.")
        if state["missing_sidecar_fields"]:
            print(f"- sidecar fields declared and not written: {state['missing_sidecar_fields']}")
            return 1
        return 0
    if args.command in ("verify", "check"):
        if args.command == "check":
            # ONE GATE, NOT TWO: readers run concurrently, so a separate build gate raced verify and found an empty index.
            build()
        problems = verify()
        for problem in problems:
            print(f"- {problem}")
        print(
            f"index: {len(load())} chunks, {len(problems)} stale or missing — invalidated by "
            "content, never by a modification time"
        )
        return 1 if problems else 0
    for hit in search(" ".join(args.query), args.limit):
        extra = f" ({hit.get('layer')}/{hit.get('tier')})" if hit.get("layer") else ""
        print(
            f"{hit['score']:>8.4f} [{hit['found_by']:<16}] {hit['path']}:"
            f"{hit['lines'][0]}-{hit['lines'][1]}  {', '.join(hit['symbols'])}{extra}"
        )
        print(f"{'':>8}  cite: {hit['path']}@{hit['checksum'][:12]} (contract {hit['last_verified_contract']})")
        if hit["freshness"] != "current":
            print(f"{'':>8}  source: {hit['freshness']} — rebuild the index before relying on this citation")
        if hit.get("tunnels"):
            print(f"{'':>8}  tunnels: {' · '.join(hit['tunnels'][:3])}")
        if hit.get("pointers"):
            print(f"{'':>8}  pointers: {' · '.join(hit['pointers'][:3])}")
    print("SCOPE: vocabulary overlap, not meaning. A paraphrase sharing no terms with the query is")
    print("       missed; bring a model and swap the scorer if you need semantic recall.")
    return 0


def find_main(argv: list[str] | None = None) -> int:
    import argparse

    parser = argparse.ArgumentParser(prog="headron find", description="Instant web-like autonomous search")
    parser.add_argument("query", nargs="+", help="search query, symbol, abbreviation, or single letter")
    parser.add_argument("--limit", type=int, default=5, help="max hits to return")
    parser.add_argument(
        "--tier",
        default=None,
        choices=("frontend", "middle-frontend", "middle", "middle-backend", "backend", "database"),
        help="filter by stack tier",
    )
    parser.add_argument("--shard", default=None, choices=SHARDS, help="filter by architectural shard")
    parser.add_argument("--layer", default=None, choices=tuple(atlas()["layers"]), help="filter by repository layer")
    parser.add_argument("--path", default=None, help="filter by path substring")
    parser.add_argument("--exclude", default=None, help="exclude paths or symbols matching term")
    parser.add_argument("--exact", action="store_true", help="match exact symbols only")
    parser.add_argument("--snippet", action="store_true", help="display inline code snippet preview")
    parser.add_argument("--line", action="store_true", help="emit compact single-line per hit")
    parser.add_argument("--json", action="store_true", help="emit as JSON record")
    args = parser.parse_args(argv)

    q = " ".join(args.query)
    hits = search(
        q,
        limit=args.limit,
        path_filter=args.path,
        tier=args.tier,
        shard=args.shard,
        layer=args.layer,
        exclude=args.exclude,
        exact_only=args.exact,
        with_snippet=args.snippet,
    )
    if not hits and not current().count:  # asked only on no answer: each read verifies the whole store
        print("search index is empty; run `python scripts/atlasindex.py build` first", file=sys.stderr)
        return 1
    if args.json:
        record = {"schema": "headron-find/1", "command": "find", "query": q, "count": len(hits), "hits": hits}
        print(json.dumps(record, separators=(",", ":")))
        return 0
    if args.line:
        for h in hits:
            syms = ",".join(h.get("symbols") or [])
            print(
                f"{h['path']}:{h['lines'][0]}-{h['lines'][1]} [{h.get('shard')}/{h.get('tier')}] score={h['score']:.4f} symbols={syms} cite={h['checksum'][:12]} freshness={h['freshness']} layer={h.get('layer')}"
            )
        return 0
    for hit in hits:
        extra = f" [{hit.get('layer')}/{hit.get('tier')}]" if hit.get("layer") else ""
        print(
            f"{hit['score']:>8.4f} [{hit['found_by']:<16}] {hit['path']}:"
            f"{hit['lines'][0]}-{hit['lines'][1]}  {', '.join(hit['symbols'])}{extra}"
        )
        print(f"{'':>8}  cite: {hit['path']}@{hit['checksum'][:12]} (contract {hit['last_verified_contract']})")
        if hit["freshness"] != "current":
            print(f"{'':>8}  source: {hit['freshness']} — rebuild the index before relying on this citation")
        if hit.get("tunnels"):
            print(f"{'':>8}  tunnels: {' · '.join(hit['tunnels'][:3])}")
        if hit.get("pointers"):
            print(f"{'':>8}  pointers: {' · '.join(hit['pointers'][:3])}")
        if hit.get("snippet"):
            print(f"{'':>8}  snippet:")
            for s_line in hit["snippet"].splitlines():
                print(f"{'':>10}  {s_line}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
