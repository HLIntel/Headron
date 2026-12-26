#!/usr/bin/env python3
"""Fast semantic sweep: repo-wide understanding, layers, joint embeddings, edges, pointers, tunnels.

WHY (3.60.0). When an agent or chat assistant plugs into Headron, reading files breadth-first violates
the entry rule ('Load what the route names first'). A fast semantic
sweep generates an instantaneous, low-token mental map of the entire repository:
1. Repository topology and stack tiers (frontend -> middle -> backend -> database)
2. Repository layers (atlas.yaml/layers), each with its symbol
3. Active knowledge pointers and verified decision tunnels
4. Headron native semantics (contract version, invariants, fast loops, refusal policies)
5. Actionable instant navigation commands (find, port, gate, verify)

proves: the repository can be semantically surveyed in one pass without breadth-first traversal
does_not_prove: that individual files are syntactically valid (closed by own_enforcement)
closed_by: sweep_test.py
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path
from typing import Any

import graph
from atlascore import atlas, ls_files, route_for, worktree
from dirscope import layer_label, layer_of, layers, shard_of, stack_tiers, tier_of


def repo_topology(tree: Path) -> dict[str, Any]:
    """Tracked files partitioned by tier, layer, and language route."""

    files = ls_files(tree)
    tiers = stack_tiers(tree)
    tier_counts = Counter(tier_of(f, tiers) for f in files)
    layer_counts = Counter(layer_of(path, layers(tree)) for path in files) if layers(tree) else Counter()
    routes = Counter(r for r in map(route_for, files) if r)
    return {
        "total_files": len(files),
        "tiers": dict(tier_counts.most_common()),
        "shards": dict(Counter(map(shard_of, files)).most_common()),
        "layers": dict(layer_counts.most_common()),
        "top_routes": dict(routes.most_common(8)),
    }


def repo_semantics() -> dict[str, Any]:
    """Contract facts, invariants, fast loop gates, and universal operating principles."""
    data = atlas()
    inv = data.get("hard_invariants") or []
    vp = data.get("verification_policy") or {}
    return {
        "contract_version": str(data.get("version")),
        "invariants": list(inv),
        "fast_loop": list(vp.get("fast_loop") or []),
        "principles": [
            "Deterministic exit-code verification (never output scraping)",
            "Universal runtime agnosticism: no vendor lock-in or single-runtime privilege",
            "A skipped check is never a pass (SKIP != PASS)",
            "No unmeasured counts in prose (generated or measured by instruments)",
            "Zero calendar dates (contract version pinning only)",
        ],
    }


def repo_tunnels() -> list[dict[str, Any]]:
    """Verified operational and decision tunnels from the knowledge graph."""
    g = graph.get_graph()
    return [{"name": t.name, "path": t.path} for t in g.get_tunnels()]


def repo_pointers() -> list[dict[str, str]]:
    """Obsidian-style wiki-links and symbol pointers from the knowledge graph."""
    g = graph.get_graph()
    return [{"from": p.from_node, "to": p.to_node, "context": p.context} for p in g.pointers]


def sweep_record(tree: Path | None = None) -> dict[str, Any]:
    """The complete fast semantic sweep record."""
    target_tree = (tree or worktree()).resolve()
    top = repo_topology(target_tree)
    sem = repo_semantics()
    tunnels = repo_tunnels()
    pointers = repo_pointers()
    return {
        "schema": "headron-sweep/1",
        "command": "sweep",
        "version": sem["contract_version"],
        "target": str(target_tree),
        "topology": top,
        "semantics": sem,
        "tunnels": tunnels,
        "pointers": pointers,
        "instant_search": {
            "symbol_lookup": "headron find <letter|symbol|pointer>",
            "examples": [
                "headron find m",
                "headron find mind",
                "headron find cc",
                "headron find [[mind]]",
                "headron find ast_asyncfunctiondef",
            ],
            "embeddings": "joint dual (BM25 over words + BM25 over syntax shape)",
        },
        "next": ["headron port .", "headron find <query>", "headron gate <file>", "headron verify"],
    }


def format_sweep(rec: dict[str, Any]) -> str:
    """Format the sweep record into compact high-density text."""
    top = rec["topology"]
    sem = rec["semantics"]
    lines = [
        f"○ Headron Semantic Sweep │ contract {rec['version']} │ {top['total_files']} files │ {len(top['layers'])} layers │ {len(rec['tunnels'])} tunnels",
        "  tiers: " + " · ".join(f"{k}: {v}" for k, v in top["tiers"].items() if k != "none"),
        "  layers: " + " · ".join(f"{layer_label(k)} ({v})" for k, v in top["layers"].items()),
        "  tunnels: " + " · ".join(t["name"] for t in rec["tunnels"][:6]),
        "  invariants: " + " · ".join(sem["invariants"][:5]) + f" (+{len(sem['invariants']) - 5} more)",
        "  instant search: " + rec["instant_search"]["symbol_lookup"] + " (e.g. 'headron find m', 'headron find cc')",
        "  next: " + " · ".join(rec["next"]),
    ]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="headron sweep", description="Fast semantic sweep of the repository")
    parser.add_argument("target", nargs="?", default=".", help="target path or directory; defaults to repo root")
    parser.add_argument("--line", action="store_true", help="emit as a compact single glyph line")
    parser.add_argument("--json", action="store_true", help="emit as JSON record")
    args = parser.parse_args(argv)

    target_path = Path(args.target).resolve()
    if not target_path.exists():
        raise ValueError(f"REFUSED: {args.target} does not exist, so there is nothing to sweep")
    target_tree = target_path if target_path.is_dir() else target_path.parent
    rec = sweep_record(target_tree)
    if args.json:
        print(json.dumps(rec, separators=(",", ":")))
    elif args.line:
        top = rec["topology"]
        print(
            f"○ sweep {rec['version']} │ files={top['total_files']} tiers={len(top['tiers'])} shards={len(top['shards'])} tunnels={len(rec['tunnels'])} layers={len(top['layers'])}"
        )
    else:
        print(format_sweep(rec))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
