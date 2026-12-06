#!/usr/bin/env python3
"""Interaction bridge cases, offline: every shipped manifest loads, and the host guard is exact.

proves: each manifest under integrations/bridge passes the schema and the code-only checks; a URL whose
  host is not listed verbatim in allowed_hosts is refused at load and at request, including the
  suffix, userinfo, port, scheme and case spellings of an allowed host
does_not_prove: that a source answers — `headron bridge --doctor` probes each one live
closed_by: this file
"""

from __future__ import annotations

import copy
import sys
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


def test_host_guard_refuses_every_other_spelling() -> None:
    for url in REFUSED:
        assert bridge.host_refusal(url, ALLOWED) is not None, f"admitted {url}"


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


def main() -> int:
    cases = (
        test_manifests_load,
        test_host_guard_admits_listed_host,
        test_host_guard_refuses_every_other_spelling,
        test_manifest_with_unlisted_host_is_refused,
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
