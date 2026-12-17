#!/usr/bin/env python3
"""Interaction bridge cases, offline: every shipped manifest loads, and the host guard is exact.

proves: each manifest under integrations/bridge passes the schema and the code-only checks; a URL whose
  host is not listed verbatim in allowed_hosts is refused at load and at request, including the
  suffix, userinfo, port, scheme and case spellings of an allowed host; a Sphinx inventory cut short is
  refused; a kept answer is served only to the manifest and operation that fetched it; a JSON Pointer
  indexes an array only by the RFC 6901 spelling
does_not_prove: that a source answers — `headron bridge --doctor` probes each one live
closed_by: this file
"""

from __future__ import annotations

import copy
import sys
import tempfile
import types
import zlib
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import bridge  # noqa: E402

AT = chr(64)  # userinfo is built, so no address-shaped literal sits in the public tree
ALLOWED = ("api.osv.dev",)
ADMITTED = ("https://api.osv.dev/v1/query", "https://api.osv.dev/v1/vulns/GHSA-xxxx")
REFUSED = (
    "https://api.osv.dev.evil.example/v1/query",
    "https://evil.example/api.osv.dev/v1/query",
    f"https://api.osv.dev{AT}evil.example/v1/query",
    f"https://user{AT}api.osv.dev/v1/query",
    "https://api.osv.dev:8443/v1/query",
    "http://api.osv.dev/v1/query",
    "https://API.OSV.DEV/v1/query",
    "https://osv.dev/v1/query",
)


def test_manifests_load() -> None:
    manifests, errors = bridge.check()
    assert not errors, errors
    assert manifests, "no manifest loaded"


def test_host_guard_admits_listed_host() -> None:
    for url in ADMITTED:
        assert bridge.host_refusal(url, ALLOWED) is None, url


def test_host_guard_refuses_every_other_spelling(module: types.ModuleType = bridge) -> None:
    for url in REFUSED:
        assert module.host_refusal(url, ALLOWED) is not None, f"admitted {url}"


def test_manifest_with_unlisted_host_is_refused() -> None:
    manifests, _ = bridge.check()
    osv = copy.deepcopy(manifests["osv"])
    osv.pop("manifest_sha256", None)
    assert not bridge.manifest_errors(osv, "osv", "osv"), "the shipped osv manifest should pass"
    for url in REFUSED[:3]:
        bad = copy.deepcopy(osv)
        op = bad["operations"][bad["default_operation"]]
        op["url"] = url
        errors = bridge.manifest_errors(bad, "osv", "osv")
        assert errors, f"manifest naming {url} was accepted"


def test_fetch_refuses_before_any_request(module: types.ModuleType = bridge) -> None:
    opened: list[object] = []

    class Opener:
        def open(self, request: object, timeout: float) -> None:
            opened.append(request)
            raise AssertionError("a refused URL reached the network")

    saved = module._OPENER
    setattr(module, "_OPENER", Opener())  # a stub opener; the module attribute is not typed
    try:
        for url in REFUSED:
            try:
                module.fetch(url, None, {"allowed_hosts": list(ALLOWED), "max_bytes": 1024})
            except module.Refused:
                continue
            raise AssertionError(f"fetch admitted {url}")
    finally:
        setattr(module, "_OPENER", saved)
    assert not opened, f"{len(opened)} refused URL(s) were opened"


INVENTORY = b"# Sphinx inventory version 2\n# Project: demo\n# Version: 1\n# The rest is compressed with zlib.\n"


def test_inventory_cut_short_is_refused(module: types.ModuleType = bridge) -> None:
    rows = "".join(f"demo.f{n} py:function 1 api.html#$ -\n" for n in range(2000)).encode()
    packed = zlib.compress(rows)
    whole = module.sphinx_inventory(INVENTORY + packed, "https://docs.example/", len(rows))
    assert len(whole) == 2000, f"{len(whole)} entries from a whole inventory of exactly the limit"
    # The last cut drops only the checksum: every entry is there, and nothing proves it.
    for cut, limit, why in (
        (len(packed) // 2, len(rows), "stops before"),
        (len(packed) - 4, len(rows), "stops before"),
        (len(packed), len(rows) - 1, "past"),
    ):
        try:
            got = module.sphinx_inventory(INVENTORY + packed[:cut], "https://docs.example/", limit)
        except module.Refused as refused:
            assert why in str(refused), f"cut at {cut}, limit {limit}: {refused}"
            continue
        raise AssertionError(f"cut at {cut} of {len(packed)}, limit {limit}: {len(got)} entries kept")


def test_pointer_takes_only_rfc_6901_indices(module: types.ModuleType = bridge) -> None:
    document = {"a": ["zero", "one"], "01": "a key, not an index"}
    for pointer, want in (("/a/0", "zero"), ("/a/1", "one"), ("/01", "a key, not an index"), ("/a/2", None)):
        assert module._pointer(document, pointer) == want, pointer
    for index in ("01", "00", "-1", "+1", "", " 1", "1\n", chr(0x661), chr(0xB2), "9" * 5000):
        try:
            got = module._pointer(document, f"/a/{index}")
        except ValueError as exc:
            raise AssertionError(f"index {index[:8]!r} crashed: {exc}") from None
        assert got is None, f"index {index[:8]!r} read {got!r}"


def test_kept_answer_belongs_to_its_manifest_and_operation(module: types.ModuleType = bridge) -> None:
    manifest = {
        "id": "demo",
        "manifest_sha256": "a" * 64,
        "policy": {"allowed_hosts": ["docs.example"], "max_bytes": 1024, "cache_ttl_seconds": 3600},
        "operations": {"doc": {"transport": "json"}, "lines": {"transport": "text"}},
    }
    edited = copy.deepcopy(manifest) | {"manifest_sha256": "b" * 64}
    saved = module._store, module.fetch
    with tempfile.TemporaryDirectory() as home:
        setattr(module, "_store", lambda: Path(home))
        setattr(module, "fetch", lambda url, body, policy: (200, "application/json", b'{"v": 1}'))
        try:
            for who, operation, cache, want in (
                (manifest, "doc", "miss", {"v": 1}),
                (manifest, "doc", "hit", {"v": 1}),
                (manifest, "lines", "miss", {"lines": ['{"v": 1}']}),
                (edited, "doc", "miss", {"v": 1}),
                (manifest, "doc", "hit", {"v": 1}),
            ):
                document, evidence = module.obtain(who, operation, "https://docs.example/v", None)
                seen = (evidence["cache"], document, evidence["operation"], evidence["manifest_sha256"])
                assert seen == (cache, want, operation, who["manifest_sha256"]), f"{operation}: {seen}"
        finally:
            setattr(module, "_store", saved[0])
            setattr(module, "fetch", saved[1])


# Each mutant weakens one guard one way; the case named beside it must fail on it. Applied by
# source replacement into a fresh module, never by patching the imported one.
MUTANTS = (
    (
        "suffix_match",
        "    if host not in allowed:",
        "    if not any(host.startswith(a) for a in allowed):",
        "test_host_guard_refuses_every_other_spelling",
    ),
    (
        "substring_in_url",
        "    if host not in allowed:",
        "    if not any(a in url for a in allowed):",
        "test_host_guard_refuses_every_other_spelling",
    ),
    (
        "no_netloc_check",
        "    if parts.netloc != host:",
        "    if False:",
        "test_host_guard_refuses_every_other_spelling",
    ),
    (
        "http_admitted",
        '    if parts.scheme != "https":',
        '    if parts.scheme not in ("https", "http"):',
        "test_host_guard_refuses_every_other_spelling",
    ),
    (
        "no_request_guard",
        '    if reason := host_refusal(url, policy["allowed_hosts"]):',
        "    if reason := None:",
        "test_fetch_refuses_before_any_request",
    ),
    ("cut_inventory_kept", "    if not inflater.eof:", "    if False:", "test_inventory_cut_short_is_refused"),
    (
        "inventory_limit_off_by_one",
        "inflater.decompress(head[4], limit + 1)",
        "inflater.decompress(head[4], limit)",
        "test_inventory_cut_short_is_refused",
    ),
    (
        "any_digit_is_an_index",
        "ARRAY_INDEX.fullmatch(key)",
        "key.isdigit()",
        "test_pointer_takes_only_rfc_6901_indices",
    ),
    (
        "cache_ignores_the_manifest",
        "{manifest['manifest_sha256']} {operation} {method}",
        "{operation} {method}",
        "test_kept_answer_belongs_to_its_manifest_and_operation",
    ),
    (
        "cache_ignores_the_operation",
        "{manifest['manifest_sha256']} {operation} {method}",
        "{manifest['manifest_sha256']} {method}",
        "test_kept_answer_belongs_to_its_manifest_and_operation",
    ),
)


def _mutant(old: str, new: str) -> types.ModuleType:
    src = Path(bridge.__file__).read_text(encoding="utf-8")
    if src.count(old) != 1:
        raise AssertionError(f"mutation site is not unique: {old!r}")
    mod = types.ModuleType("bridge")
    mod.__file__ = bridge.__file__
    exec(compile(src.replace(old, new), "bridge_mutant.py", "exec"), mod.__dict__)  # noqa: S102
    return mod


KILLERS = {
    "test_host_guard_refuses_every_other_spelling": test_host_guard_refuses_every_other_spelling,
    "test_fetch_refuses_before_any_request": test_fetch_refuses_before_any_request,
    "test_inventory_cut_short_is_refused": test_inventory_cut_short_is_refused,
    "test_pointer_takes_only_rfc_6901_indices": test_pointer_takes_only_rfc_6901_indices,
    "test_kept_answer_belongs_to_its_manifest_and_operation": test_kept_answer_belongs_to_its_manifest_and_operation,
}


def test_every_mutant_is_killed_by_its_case() -> None:
    survived = []
    for name, old, new, killer in MUTANTS:
        KILLERS[killer](bridge)  # control: the unmutated module passes the same case
        try:
            KILLERS[killer](_mutant(old, new))
        except AssertionError:
            continue
        survived.append(name)
    assert not survived, f"mutants survived: {survived}"


def main() -> int:
    cases = (
        test_manifests_load,
        test_host_guard_admits_listed_host,
        test_host_guard_refuses_every_other_spelling,
        test_manifest_with_unlisted_host_is_refused,
        test_fetch_refuses_before_any_request,
        test_inventory_cut_short_is_refused,
        test_pointer_takes_only_rfc_6901_indices,
        test_kept_answer_belongs_to_its_manifest_and_operation,
        test_every_mutant_is_killed_by_its_case,
    )
    failed = 0
    for case in cases:
        try:
            case()
        except AssertionError as exc:
            failed += 1
            print(f"FAIL {case.__name__}: {exc}")
    print(f"bridge_test: {len(cases) - failed} passed, {failed} failed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
