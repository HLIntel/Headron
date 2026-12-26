"""Read-only metadata navigation with compact query responses."""

import argparse
import hashlib
import json
from pathlib import Path

from . import registry

CATALOG = Path(__file__).resolve().parents[1] / "contracts/catalog.v1.json"
_CACHE = {"key": None, "groups": None, "entries": None}


def _index():
    reg = registry.load()
    raw = CATALOG.read_bytes()
    key = (hashlib.sha256(raw).digest(), registry._CACHE["key"])
    if _CACHE["key"] != key:
        catalog = json.loads(raw)
        alias_map = {}
        for alias, target in reg["aliases"].items():
            alias_map.setdefault(target, []).append(alias)
        entries = []
        for route_id, paths in reg["routes"].items():
            meta = catalog["routes"].get(route_id, {})
            aliases = alias_map.get(route_id, ())
            hay = " ".join([route_id, meta.get("label", ""), " ".join(meta.get("tags", ())), " ".join(aliases)]).lower()
            entries.append(
                (
                    meta.get("priority", 99),
                    route_id,
                    hay,
                    meta.get("group", "other"),
                    {
                        "id": route_id,
                        "label": meta.get("label", route_id),
                        "group": meta.get("group", "other"),
                        "priority": meta.get("priority", 99),
                        "status": reg["status"].get(route_id, "unspecified"),
                        "files": len(paths),
                        "tags": meta.get("tags", []),
                    },
                )
            )
        entries.sort(key=lambda item: (item[0], item[1]))
        _CACHE["groups"] = frozenset(catalog["groups"])
        _CACHE["entries"] = tuple(entries)
        _CACHE["key"] = key
    return _CACHE["groups"], _CACHE["entries"]


def discover(query="", group=None, limit=12):
    if not isinstance(query, str) or len(query) > 120:
        raise ValueError("Invalid query")
    if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 50:
        raise ValueError("Invalid limit")
    groups, entries = _index()
    if group is not None and group not in groups:
        raise ValueError("Invalid group")
    terms = query.lower().split()
    result = [
        item
        for _, _, hay, item_group, item in entries
        if (group is None or item_group == group) and all(term in hay for term in terms)
    ]
    return {"version": "1", "total": len(result), "results": result[:limit], "truncated": len(result) > limit}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--query", default="")
    parser.add_argument("--group")
    parser.add_argument("--limit", type=int, default=12)
    args = parser.parse_args()
    print(json.dumps(discover(args.query, args.group, args.limit), separators=(",", ":"), sort_keys=True))


if __name__ == "__main__":
    main()
