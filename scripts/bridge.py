#!/usr/bin/env python3
"""The interaction bridge: keyless public sources, one declarative manifest each, one engine for all.

WHAT AN AGENT SEES. Three verbs instead of one schema per source: `discover` names the providers that
answer a question (offline, from the manifests alone), `retrieve` fetches one operation of one provider
and returns a bounded summary with its evidence, and `read` pages through a retrieved document that is
already on this machine. A new source is a YAML file under integrations/bridge/, checked against
tools/bridge-manifest.schema.json; it is never new code.

WHERE IT FITS, AND WHAT IT REUSES RATHER THAN COPIES:

  manifest shape   packmanifest.validate, the one JSON-Schema-subset validator in this tree, so a
                   keyword it does not implement is refused here as everywhere else
  YAML             atlascore.strict_yaml (duplicate keys refused, parse cached)
  retries          resilience.call with a wall deadline under the MCP child's timeout; a 4xx is
                   terminal and is never retried, a 429 or 5xx is
  answered-or-not  resilience.missing and resilience.at, the one dotted-path walker: a path a doctor
                   probe accepts is a path a summary reads the same way
  redirects        mind_verifier.NoRedirect: a redirect is refused, so a fetch cannot leave its host
  writes           atomicfile, under atlascore.headron_home(); never the tree
  MCP              headron_mcp runs the `bridge` verb as its read-only child, like every typed tool

WHAT IT DOES NOT REUSE, AND WHY. receipt.py binds a verify run to a tree and a gate list, and
crosscache.py caches gate verdicts in git metadata keyed by tree; neither has a place for "these
bytes came from this URL at this time". mind_verifier.url_refusal admits loopback http and refuses a
query string, which is right for a configured service URL and wrong for a public API. So the bridge
keeps a small evidence record of its own — source URL, method, status, retrieval time, content hash,
manifest hash — and ONE host guard, `host_refusal`, run on every manifest at load and on every URL
again just before the request.

THE HOST GUARD IS EXACT. A URL is fetched only over https, with no userinfo, no port and no other
spelling of its host, and only when that host is listed verbatim in the manifest's allowed_hosts. A
suffix match would admit api.osv.dev.attacker.example; bridge_test.py plants that mutant and others
(MUTANTS in that file) and each must fail a named case.

WHAT IT DOES NOT PROVE. That a source is right — only what it said, when, and the hash of the bytes.
That a cached object is still current past its TTL: a stale entry is refetched, never served.
"""

from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import zlib
from pathlib import Path

import atomicfile
import resilience
from atlascore import ROOT, headron_home, strict_yaml, text_of
from mind_verifier import NoRedirect
from packmanifest import validate

SPEC = "headron-bridge/1"
MANIFEST_DIR = ROOT / "integrations" / "bridge"
SCHEMA_PATH = ROOT / "tools" / "bridge-manifest.schema.json"
USER_AGENT = "headron-bridge/1 (+https://github.com/HLIntel/Headron)"
TIMEOUT = 30.0  # one socket read
DEADLINE = 120.0  # every attempt together; under the MCP child's own timeout
STORE_LIMIT = 512  # objects kept; the oldest go first
INFLATE_FACTOR = 16  # a compressed inventory may inflate to this many times max_bytes, no more
PLACEHOLDER = re.compile(r"\{([a-z][a-z0-9_]*)\}")
RESOURCE_ID = re.compile(r"^[0-9a-f]{32}$")
ARRAY_INDEX = re.compile(r"0|[1-9][0-9]{0,17}")  # RFC 6901 section 4: ASCII digits, no leading zero
_OPENER = urllib.request.build_opener(NoRedirect())


class Refused(ValueError):
    """A request the bridge will not make, or an answer it will not keep. The message says which and why."""


def host_refusal(url: str, allowed: list[str] | tuple[str, ...]) -> str | None:
    """Why `url` may not be fetched under `allowed`, or None. THE ONE HOST GUARD: load and request both call it."""
    parts = urllib.parse.urlsplit(url)
    if parts.scheme != "https":
        return f"scheme {parts.scheme!r} is not https"
    if "@" in parts.netloc:
        return "a URL carrying userinfo is refused"
    host = parts.hostname or ""
    if parts.netloc != host:
        return f"host {parts.netloc!r} is not written as a bare lowercase name"
    if host not in allowed:
        return f"host {host!r} is not in allowed_hosts {sorted(allowed)}"
    return None


def _sha(data: bytes | str) -> str:
    return hashlib.sha256(data.encode("utf-8") if isinstance(data, str) else data).hexdigest()


def _schema() -> dict:
    return json.loads(text_of(SCHEMA_PATH))


def _operation_errors(name: str, op: dict, allowed: list[str], where: str) -> list[str]:
    """What the schema cannot say about one operation: a literal host, declared placeholders, a doctor that fits."""
    errors: list[str] = []
    url, params = op["url"], op.get("params", {})
    if "{" in url.removeprefix("https://").split("/", 1)[0]:
        errors.append(f"{where}.url: the host is a template; it must be written literally")
    if reason := host_refusal(PLACEHOLDER.sub("x", url), allowed):
        errors.append(f"{where}.url: {reason}")
    in_url = PLACEHOLDER.findall(url)
    in_body = PLACEHOLDER.findall(json.dumps(op.get("body", {})))
    errors += [
        f"{where}: placeholder {{{p}}} is not a declared param" for p in sorted(set(in_url + in_body) - set(params))
    ]
    errors += [
        f"{where}.params.{p}: a URL placeholder must be required or carry a default"
        for p in sorted(set(in_url) & set(params))
        if not params[p].get("required") and "default" not in params[p]
    ]
    if (op.get("method", "GET") == "POST") != ("body" in op):
        errors.append(f"{where}: a body is declared exactly when the method is POST")
    for p, spec in params.items():
        try:
            rx = re.compile(spec["pattern"])
        except re.error as exc:
            errors.append(f"{where}.params.{p}.pattern: {exc}")
            continue
        if "default" in spec and not rx.fullmatch(spec["default"]):
            errors.append(f"{where}.params.{p}.default does not match its own pattern")
    for ref, label in ((op.get("query_param"), "query_param"), ((op.get("filter") or {}).get("param"), "filter.param")):
        if ref is not None and ref not in params:
            errors.append(f"{where}.{label}: {ref!r} is not a declared param")
    probe = op["doctor"]["params"]
    errors += [f"{where}.doctor.params: {p!r} is not a declared param" for p in sorted(set(probe) - set(params))]
    errors += [
        f"{where}.doctor.params: required {p!r} is not given"
        for p, spec in params.items()
        if spec.get("required") and p not in probe
    ]
    return errors


def manifest_errors(data: object, where: str, stem: str | None = None) -> list[str]:
    """Every reason `data` is not a usable manifest: the schema's, then the ones only code can check."""
    errors = validate(data, _schema(), where)
    if errors or not isinstance(data, dict):
        return errors
    if stem is not None and data["id"] != stem:
        errors.append(f"{where}: id {data['id']!r} is not the file name {stem!r}")
    if data["default_operation"] not in data["operations"]:
        errors.append(f"{where}: default_operation {data['default_operation']!r} is not a declared operation")
    allowed = data["policy"]["allowed_hosts"]
    for name, op in data["operations"].items():
        errors += _operation_errors(name, op, allowed, f"{where}.operations.{name}")
    return errors


def check() -> tuple[dict[str, dict], list[str]]:
    """Every manifest under integrations/bridge, and every error in any of them."""
    manifests: dict[str, dict] = {}
    errors: list[str] = []
    paths = sorted(MANIFEST_DIR.glob("*.yaml"))
    if not paths:
        errors.append(f"{MANIFEST_DIR.relative_to(ROOT)}: no manifests")
    for path in paths:
        rel = str(path.relative_to(ROOT))
        text = text_of(path)
        try:
            data = strict_yaml(text, rel)
        except (ValueError, SystemExit) as exc:
            errors.append(f"{rel}: {exc}")
            continue
        found = manifest_errors(data, rel, path.stem)
        errors += found
        if not found:
            manifests[data["id"]] = data | {"manifest_sha256": _sha(text)}
    return manifests, errors


def load() -> dict[str, dict]:
    """The manifests, or a refusal naming every error: one bad manifest stops the engine, it is never skipped."""
    manifests, errors = check()
    if errors:
        raise Refused("manifest check failed: " + "; ".join(errors))
    return manifests


def resolve_params(op: dict, given: dict) -> dict[str, str]:
    """The declared parameters with defaults applied, each matched against its pattern, or a refusal."""
    declared = op.get("params", {})
    unknown = sorted(set(given) - set(declared))
    if unknown:
        raise Refused(f"undeclared parameter(s) {unknown}; declared: {sorted(declared)}")
    values: dict[str, str] = {}
    for name, spec in declared.items():
        value = given.get(name, spec.get("default"))
        if value is None:
            if spec.get("required"):
                raise Refused(f"parameter {name!r} is required: {spec['description']}")
            continue
        value = str(value)
        if not re.fullmatch(spec["pattern"], value):
            raise Refused(f"parameter {name!r}={value!r} does not match {spec['pattern']}")
        values[name] = value
    return values


def encode(value: str, how: str) -> str:
    """One parameter as it is written into a URL. `segment` escapes every reserved character, `/` included."""
    if how in ("path", "gomodule"):
        if any(part in ("", ".", "..") for part in value.split("/")):
            raise Refused(f"{value!r}: an empty, '.' or '..' path segment is refused")
        if how == "gomodule":  # the module proxy's case encoding: an upper-case letter is '!' and its lower case
            value = re.sub(r"[A-Z]", lambda m: "!" + m.group(0).lower(), value)
        return urllib.parse.quote(value, safe="/!")
    if how == "pypi":  # the normalised project name, so a cache key does not split on spelling
        return re.sub(r"[-_.]+", "-", value).lower()
    return urllib.parse.quote(value, safe="")


def _fill(node: object, values: dict[str, str]) -> object:
    """A body template with values in place. A key whose whole value is an absent optional parameter is dropped."""
    if isinstance(node, dict):
        out = {}
        for key, item in node.items():
            whole = PLACEHOLDER.fullmatch(item) if isinstance(item, str) else None
            if whole and whole.group(1) not in values:
                continue
            out[key] = _fill(item, values)
        return out
    if isinstance(node, list):
        return [_fill(item, values) for item in node]
    if isinstance(node, str):

        def value(m: re.Match[str]) -> str:
            if m.group(1) not in values:
                raise Refused(f"parameter {m.group(1)!r} is needed by the request body")
            return values[m.group(1)]

        return PLACEHOLDER.sub(value, node)
    return node


def render(op: dict, values: dict[str, str]) -> tuple[str, bytes | None]:
    params = op.get("params", {})
    url = PLACEHOLDER.sub(lambda m: encode(values[m.group(1)], params[m.group(1)].get("encode", "segment")), op["url"])
    body = json.dumps(_fill(op["body"], values), sort_keys=True).encode("utf-8") if "body" in op else None
    return url, body


def fetch(url: str, body: bytes | None, policy: dict) -> tuple[int, str, bytes]:
    """(status, content type, bytes) from an allowed host, bounded in bytes and in wall time, or a refusal."""
    if reason := host_refusal(url, policy["allowed_hosts"]):
        raise Refused(f"refused before any request: {reason}")
    headers = {"User-Agent": USER_AGENT, "Accept": "application/json, text/plain;q=0.9, */*;q=0.5"}
    if body is not None:
        headers["Content-Type"] = "application/json"
    request = urllib.request.Request(url, data=body, headers=headers, method="POST" if body is not None else "GET")
    limit = policy["max_bytes"]

    def once() -> tuple[int, str, bytes]:
        with _OPENER.open(request, timeout=TIMEOUT) as response:
            return response.status, response.headers.get("Content-Type", ""), response.read(limit + 1)

    try:
        status, kind, data = resilience.call(once, attempts=3, base=0.5, cap=8.0, deadline=DEADLINE)
    except urllib.error.HTTPError as err:
        said = err.read(300).decode("utf-8", "replace").strip()
        err.close()
        what = "a redirect, refused" if 300 <= err.code < 400 else err.reason
        raise Refused(f"HTTP {err.code} from {urllib.parse.urlsplit(url).hostname}: {what} {said}".strip()) from None
    except (urllib.error.URLError, TimeoutError, OSError) as err:
        raise Refused(f"no answer from {urllib.parse.urlsplit(url).hostname}: {getattr(err, 'reason', err)}") from None
    if len(data) > limit:
        raise Refused(f"the answer exceeds max_bytes={limit}; nothing was kept")
    return status, kind, data


def sphinx_inventory(data: bytes, base: str, limit: int) -> list[dict]:
    """A Sphinx v2 objects.inv as entries {name, role, uri, display}, each uri absolute under `base`."""
    head = data.split(b"\n", 4)
    if len(head) < 5 or head[0].strip() != b"# Sphinx inventory version 2" or b"zlib" not in head[3]:
        raise Refused("not a Sphinx version 2 inventory")
    inflater = zlib.decompressobj()
    try:
        raw = inflater.decompress(head[4], limit + 1)
    except zlib.error as exc:
        raise Refused(f"the inventory does not inflate: {exc}") from None
    if len(raw) > limit:
        raise Refused(f"the inventory inflates past {limit} bytes; nothing was kept")
    if not inflater.eof:  # a cut download inflates cleanly up to the cut, and its checksum is never read
        raise Refused("the inventory stops before its compressed stream ends; nothing was kept")
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise Refused(f"the inventory does not inflate: {exc}") from None
    entries = []
    for line in text.splitlines():
        m = re.fullmatch(r"(.+?)\s+(\S+?:\S+)\s+(-?\d+)\s+(\S*)\s+(.*)", line)
        if not m:
            continue
        name, role, _, uri, display = m.groups()
        uri = uri[:-1] + name if uri.endswith("$") else uri
        entries.append({"name": name, "role": role, "uri": base + uri, "display": name if display == "-" else display})
    return entries


def decode(transport: str, data: bytes, url: str, max_bytes: int) -> object:
    try:
        if transport == "json":
            return json.loads(data)
        if transport == "text":
            return {"lines": [line for line in data.decode("utf-8").splitlines() if line.strip()]}
    except (ValueError, UnicodeDecodeError) as exc:
        raise Refused(f"the answer is not {transport}: {exc}") from None
    return sphinx_inventory(data, url.rsplit("/", 1)[0] + "/", max_bytes * INFLATE_FACTOR)


def _store() -> Path:
    return headron_home() / "bridge"


def _read_json(path: Path) -> object:
    try:
        return json.loads(path.read_bytes())
    except (OSError, ValueError):
        return None


def _write_json(path: Path, value: object) -> bool:
    """Fails open: a store that cannot be written costs a refetch next time, never an answer now."""
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        atomicfile.write_text(path, json.dumps(value, ensure_ascii=False, sort_keys=True))
        return True
    except OSError:
        return False


def _prune(objects: Path) -> None:
    try:
        held = sorted(objects.glob("*.json"), key=lambda p: p.stat().st_mtime)
        for stale in held[: max(0, len(held) - STORE_LIMIT)]:
            stale.unlink(missing_ok=True)
    except OSError:
        return


def obtain(
    manifest: dict, operation: str, url: str, body: bytes | None, *, refresh: bool = False
) -> tuple[object, dict]:
    """(document, evidence) for one request: from the store while its TTL holds, else fetched and stored."""
    op, policy = manifest["operations"][operation], manifest["policy"]
    method = op.get("method", "GET")
    # The manifest and the operation are part of the question: either one changes how the same bytes are fetched,
    # allowed and decoded, so an answer kept under another manifest is refetched, never served as this one's.
    key = _sha(f"{manifest['manifest_sha256']} {operation} {method} {url}\n".encode() + (body or b""))
    requests, objects = _store() / "requests", _store() / "objects"
    if not refresh and policy["cache_ttl_seconds"] > 0:
        entry = _read_json(requests / f"{key}.json")
        if isinstance(entry, dict) and time.time() - float(entry.get("at", 0)) <= policy["cache_ttl_seconds"]:
            held = _read_json(objects / f"{entry.get('resource_id')}.json")
            if isinstance(held, dict) and "document" in held:
                return held["document"], held["evidence"] | {"cache": "hit"}
    status, kind, data = fetch(url, body, policy)
    document = decode(op["transport"], data, url, policy["max_bytes"])
    content = _sha(data)
    resource_id = _sha(f"{key}:{content}")[:32]
    evidence = {
        "provider": manifest["id"],
        "operation": operation,
        "resource_id": resource_id,
        "source_url": url,
        "method": method,
        "status": status,
        "content_type": kind,
        "retrieved_at": datetime.datetime.now(datetime.UTC).isoformat(timespec="seconds"),
        "sha256": content,
        "bytes": len(data),
        "transport": op["transport"],
        "manifest_sha256": manifest["manifest_sha256"],
    }
    stored = _write_json(objects / f"{resource_id}.json", {"evidence": evidence, "document": document})
    if stored:
        _write_json(requests / f"{key}.json", {"resource_id": resource_id, "at": time.time()})
        _prune(objects)
    return document, evidence | {"cache": "miss" if stored else "unwritable"}


def view(op: dict, document: object, values: dict[str, str]) -> object:
    """The document an operation answers with: a declared filter applied to a list document, else the document."""
    rule = op.get("filter")
    if not rule or not isinstance(document, list):
        return document
    needle = values.get(rule["param"], "").lower()
    hits = [d for d in document if isinstance(d, dict) and needle in str(d.get(rule["field"], "")).lower()]
    hits.sort(key=lambda d: (str(d.get(rule["field"], "")).lower() != needle, len(str(d.get(rule["field"], "")))))
    return hits[: rule["limit"]]


def _brief(value: object, width: int = 300) -> object:
    """A value small enough to sit in a summary: scalars whole up to `width`, collections counted and sampled."""
    if isinstance(value, str):
        return value if len(value) <= width else value[:width] + "…"
    if isinstance(value, list):
        out: dict = {"count": len(value), "first": [_brief(v, 160) for v in value[:8]]}
        if len(value) > 8:
            out["last"] = [_brief(v, 160) for v in value[-3:]]
        return out
    if isinstance(value, dict):
        text = json.dumps(value, ensure_ascii=False)
        return value if len(text) <= width else {"keys": sorted(value)[:40], "count": len(value)}
    return value


def _fit(record: dict, chars: int) -> dict:
    """The record within `chars` characters of JSON; a field that does not fit is cut and the cut is named."""
    if len(json.dumps(record, ensure_ascii=False)) <= chars:
        return record
    for field in ("matches", "summary"):
        if field in record:
            text = json.dumps(record[field], ensure_ascii=False)
            room = max(200, chars - len(json.dumps({k: v for k, v in record.items() if k != field})) - 200)
            if len(text) > room:
                record[field] = text[:room] + "…"
                record.setdefault("truncated", []).append(field)
    if "truncated" in record:
        record["next"] = "read(resource_id, section) pages through the whole document"
    return record


def retrieve(
    provider: str,
    query: str | None = None,
    params: dict | None = None,
    operation: str | None = None,
    *,
    refresh: bool = False,
) -> dict:
    """One operation of one provider: a bounded summary, the declared sections, and the evidence."""
    manifests = load()
    if provider not in manifests:
        raise Refused(f"no provider {provider!r}; discover names them: {sorted(manifests)}")
    manifest = manifests[provider]
    name = operation or manifest["default_operation"]
    if name not in manifest["operations"]:
        raise Refused(f"{provider} has no operation {name!r}; it declares {sorted(manifest['operations'])}")
    op = manifest["operations"][name]
    given = dict(params or {})
    if query is not None:
        if "query_param" not in op:
            raise Refused(f"{provider}.{name} takes no query; pass params {sorted(op.get('params', {}))}")
        given.setdefault(op["query_param"], query)
    values = resolve_params(op, given)
    url, body = render(op, values)
    document, evidence = obtain(manifest, name, url, body, refresh=refresh)
    answer = view(op, document, values)
    record: dict = {"provider": provider, "operation": name, "resource_id": evidence["resource_id"]}
    if "summary" in op:
        record["summary"] = {label: _brief(resilience.at(answer, path)) for label, path in op["summary"].items()}
    if "filter" in op:
        record["matches"] = answer
    record["sections"] = sorted(op.get("sections", {}))
    record["evidence"] = evidence
    return _fit(record, manifest["policy"]["token_cap"] * 4)


def _pointer(document: object, pointer: str) -> object:
    """RFC 6901: '/a/0/b'. Keys may hold dots, which is why this is not a dotted path."""
    node = document
    for raw in pointer.split("/")[1:]:
        key = raw.replace("~1", "/").replace("~0", "~")
        if isinstance(node, dict):
            node = node.get(key)
        elif isinstance(node, list) and ARRAY_INDEX.fullmatch(key) and int(key) < len(node):
            node = node[int(key)]
        else:
            return None
    return node


def read(resource_id: str, section: str | None = None, offset: int = 0) -> dict:
    """A page of a retrieved document, local only: a declared section name, a JSON Pointer, or the whole."""
    if not RESOURCE_ID.fullmatch(resource_id or ""):
        raise Refused("resource_id is the 32 hex characters retrieve returned")
    held = _read_json(_store() / "objects" / f"{resource_id}.json")
    if not isinstance(held, dict) or "document" not in held:
        raise Refused(f"no resource {resource_id} on this machine; retrieve it again")
    evidence, document = held["evidence"], held["document"]
    manifest = load().get(evidence["provider"])
    if manifest is None:
        raise Refused(f"its provider {evidence['provider']!r} is no longer declared")
    sections = manifest["operations"].get(evidence["operation"], {}).get("sections", {})
    if section is None or section == "":
        value = document
    elif section.startswith("/"):
        value = _pointer(document, section)
    elif section in sections:
        value = resilience.at(document, sections[section])
    else:
        raise Refused(f"no section {section!r}; declared {sorted(sections)}, or a JSON Pointer such as /info")
    if value is None:
        raise Refused(f"section {section!r} is absent from this document")
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, indent=1)
    page = manifest["policy"]["token_cap"] * 4
    if offset < 0 or (offset and offset >= len(text)):
        raise Refused(f"offset {offset} is outside 0..{len(text) - 1}")
    end = offset + page
    return {
        "resource_id": resource_id,
        "section": section or "",
        "offset": offset,
        "chars_total": len(text),
        "next_offset": end if end < len(text) else None,
        "content": text[offset:end],
        "evidence": evidence,
    }


def discover(query: str = "", category: str | None = None) -> dict:
    """Providers ranked against `query`, offline: identity and keywords weigh most, prose least."""
    manifests = load()
    words = re.findall(r"[a-z0-9][a-z0-9.+-]*", query.lower())
    found = []
    for m in manifests.values():
        if category and m["category"] != category:
            continue
        strong = " ".join([m["id"], *m["keywords"]]).lower()
        medium = f"{m['title']} {m['category']}".lower()
        weak = " ".join([m["description"], *(o["description"] for o in m["operations"].values())]).lower()
        score = sum(3 * (w in strong) + 2 * (w in medium) + (w in weak) for w in words)
        if words and not score:
            continue
        found.append(
            {
                "provider": m["id"],
                "title": m["title"],
                "category": m["category"],
                "description": m["description"],
                "score": score,
                "default_operation": m["default_operation"],
                "operations": {
                    name: {
                        "description": op["description"],
                        **({"query_param": op["query_param"]} if "query_param" in op else {}),
                        "params": {
                            p: {k: s[k] for k in ("description", "required", "default") if k in s}
                            for p, s in op.get("params", {}).items()
                        },
                    }
                    for name, op in m["operations"].items()
                },
            }
        )
    found.sort(key=lambda r: (-r["score"], r["provider"]))
    return {"providers": found, "categories": sorted({m["category"] for m in manifests.values()})}


def shape(value: object) -> list[str]:
    """The top-level keys a document answers with (a list's first item's, marked [0]); what doctor compares."""
    if isinstance(value, list):
        return ["[]"] + [f"[0].{k}" for k in sorted(value[0])] if value and isinstance(value[0], dict) else ["[]"]
    return sorted(value) if isinstance(value, dict) else [type(value).__name__]


def doctor(provider: str | None = None) -> dict:
    """Every operation's declared probe, fetched live: does it answer at the expected paths, and did its shape move."""
    manifests = load()
    if provider is not None and provider not in manifests:
        raise Refused(f"no provider {provider!r}; declared: {sorted(manifests)}")
    shapes_path = _store() / "doctor.json"
    prior = _read_json(shapes_path)
    prior = prior if isinstance(prior, dict) else {}
    probes = []
    for m in (manifests[provider],) if provider else manifests.values():
        for name, op in m["operations"].items():
            key, row = f"{m['id']}.{name}", {"provider": m["id"], "operation": name}
            try:
                values = resolve_params(op, op["doctor"]["params"])
                url, body = render(op, values)
                document, evidence = obtain(m, name, url, body, refresh=True)
            except Refused as exc:
                probes.append(row | {"status": "failed", "error": str(exc)[:300]})
                continue
            answer = view(op, document, values)
            absent = resilience.missing(answer, tuple(op["doctor"]["expect"]))
            now, was = shape(answer), prior.get(key)
            row |= {
                "status": "schema_changed" if absent else "ok",
                "missing": absent,
                "http": evidence["status"],
                "bytes": evidence["bytes"],
                "sha256": evidence["sha256"],
                "source_url": evidence["source_url"],
            }
            if isinstance(was, list) and was != now:
                row["shape_drift"] = {"added": sorted(set(now) - set(was)), "removed": sorted(set(was) - set(now))}
            if not absent:
                prior[key] = now
            probes.append(row)
    _write_json(shapes_path, prior)
    return {"ok": all(p["status"] == "ok" for p in probes), "probes": probes}


def _parse(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="headron bridge", description=(__doc__ or "").split("\n\n")[0])
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--discover", action="store_true", help="rank providers against --query and --category")
    mode.add_argument("--retrieve", metavar="PROVIDER", help="fetch one operation of a provider")
    mode.add_argument("--read", metavar="RESOURCE_ID", help="page through a retrieved document")
    mode.add_argument("--check", action="store_true", help="validate every manifest; offline")
    mode.add_argument("--doctor", action="store_true", help="probe every operation live; flags changed schemas")
    parser.add_argument("--provider", help="the one provider --doctor probes")
    parser.add_argument("--category", help="the category --discover keeps")
    parser.add_argument("--operation", help="the operation --retrieve runs; default is the manifest's")
    parser.add_argument("--query", help="the --discover words, or the value of the operation's query_param")
    parser.add_argument("--params", help="the operation's parameters as a JSON object of strings")
    parser.add_argument("--section", help="a declared section name or a JSON Pointer for --read")
    parser.add_argument("--offset", type=int, default=0, help="the character --read starts at")
    parser.add_argument("--refresh", action="store_true", help="fetch even when the store holds a fresh answer")
    parser.add_argument("--json", action="store_true", help="emit the record as JSON")
    return parser.parse_args(argv)


def _run(args: argparse.Namespace) -> tuple[dict, int]:
    if args.check:
        manifests, errors = check()
        return {"mode": "check", "ok": not errors, "providers": sorted(manifests), "errors": errors}, int(bool(errors))
    if args.doctor:
        found = doctor(args.provider)
        return {"mode": "doctor", **found}, int(not found["ok"])
    if args.retrieve:
        try:
            params = json.loads(args.params) if args.params else {}
        except ValueError as exc:
            raise Refused(f"--params is not JSON: {exc}") from None
        if not isinstance(params, dict):
            raise Refused("--params is a JSON object")
        return {
            "mode": "retrieve",
            **retrieve(args.retrieve, args.query, params, args.operation, refresh=args.refresh),
        }, 0
    if args.read:
        return {"mode": "read", **read(args.read, args.section, args.offset)}, 0
    return {"mode": "discover", **discover(args.query or "", args.category)}, 0


def main(argv: list[str] | None = None) -> int:
    args = _parse(sys.argv[1:] if argv is None else argv)
    try:
        record, code = _run(args)
    except Refused as exc:
        record, code = {"mode": "refused", "error": str(exc)}, 1
    record = {"command": "bridge", "schema": 1, **record}
    if args.json:
        print(json.dumps(record, indent=2, ensure_ascii=False))
    else:
        print(
            json.dumps(
                {k: v for k, v in record.items() if k not in ("command", "schema")}, indent=1, ensure_ascii=False
            )
        )
    return code


if __name__ == "__main__":
    raise SystemExit(main())
