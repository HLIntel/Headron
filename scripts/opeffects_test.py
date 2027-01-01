#!/usr/bin/env python3
"""opeffects: each refusal planted against the judge and the declarations, and one real sample measured."""

from __future__ import annotations

import os
import sys
import tempfile
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))

import atlasgit
import capability_catalog
import opeffects

GIT = {"effects": ["read", "spawn"], "executables": ["git"]}


def _event(effect: str, exe: str = "", git: str = "", detail: str = "planted") -> dict:
    return {"effect": effect, "exe": exe, "detail": detail, "git": git}


def test_a_write_is_sorted_by_where_it_lands() -> None:
    roots = [Path("/state/headron"), Path("/repo/.agent/index")]
    named = [Path("/tmp/out/review.json")]
    assert opeffects.sort_write("/state/headron/tasks/x.head", roots, named) == "state"
    assert opeffects.sort_write("/repo/.agent/index/chunks.jsonl", roots, named) == "state"
    assert opeffects.sort_write("/tmp/out/review.json", roots, named) == "output"
    assert opeffects.sort_write("/tmp/out/.atomic-ab12.tmp", roots, named) == "output"
    assert opeffects.sort_write("/repo/README.md", roots, named) == "write"
    assert opeffects.sort_write("/state/headronist/x", roots, named) == "write", "a sibling named like a root is not it"


def test_git_reads_only_where_nothing_is_set() -> None:
    reads = {
        ("git", "--version"): "",
        ("git", "-C", "x", "rev-parse", "HEAD"): "rev-parse",
        ("git", "config", "core.hooksPath"): "config",
        ("git", "branch", "--show-current"): "branch",
    }
    writes = {("git", "config", "a", "b"), ("git", "config", "--unset", "a"), ("git", "branch", "-D", "x")}
    assert all(atlasgit.git_reads(list(a)) == want for a, want in reads.items())
    assert all(atlasgit.git_reads(list(a)).startswith("+") for a in writes)
    assert atlasgit.git_reads(["git", "commit", "-m", "x"]) not in atlasgit.READ_GIT


def test_the_judge_refuses_each_undeclared_effect() -> None:
    assert opeffects.judge(GIT, [_event("spawn", "git", "rev-parse")]) == []
    planted = {
        "a write": [_event("write")],
        "an output": [_event("output")],
        "a connection": [_event("net")],
        "another executable": [_event("spawn", "sh")],
        "a writing git": [_event("spawn", "git", "commit")],
        "a git that sets": [_event("spawn", "git", "+config")],
    }
    for case, observed in planted.items():
        assert opeffects.judge(GIT, observed), f"the judge must refuse {case}"
    assert opeffects.judge("undeclared", [_event("write")]), "nothing is declared, so a write is not covered"
    assert opeffects.judge(GIT | {"effects": ["read", "spawn", "write"]}, [_event("spawn", "git", "commit")]) == []


def test_a_declaration_needs_a_sample_for_each_operation() -> None:
    rows: list[dict] = []
    bound = capability_catalog.BINDINGS[130]
    with patch.dict(capability_catalog.BINDINGS, {130: replace(bound, operations=(*bound.operations, "planted"))}):
        assert any("planted declares permissions with no sample" in e for e in opeffects.errors(rows))
    found = opeffects.errors([{"operation": "why", "argv": ["why"], "observed": [_event("write")], "stderr": ""}])
    assert any("undeclared write" in e for e in found), "a measured write under read-only permissions is refused"
    assert opeffects.errors([{"operation": "why", "argv": ["why"], "observed": None, "stderr": "boom"}])


def test_one_real_sample_is_measured_in_its_own_process() -> None:
    row = opeffects.measure("route", ["route", "scripts/effects.py", "--json"])
    assert row["observed"] is not None, row["stderr"]
    assert not opeffects.judge(capability_catalog.permissions_record(capability_catalog.BINDINGS[130]), row["observed"])


def test_doctor_is_covered_where_headron_is_installed_and_on_macos() -> None:
    """MEASURED 3.70.1: CI has no installed launcher and Linux never asks `file`, so main passed there and
    refused every landing from a Mac with headron on PATH."""
    declared = capability_catalog.permissions_record(capability_catalog.BINDINGS[510])
    with tempfile.TemporaryDirectory(prefix="headron-launcher-") as made:
        launcher = Path(made) / "headron"
        launcher.write_text('#!/bin/sh\necho \'{"version": "0.0.0"}\'\n', encoding="utf-8")
        launcher.chmod(0o755)
        with patch.dict(os.environ, {"PATH": os.pathsep.join([made, os.environ.get("PATH", os.defpath)])}):
            row = opeffects.measure("doctor", ["doctor", "--json"])
    assert row["observed"] is not None, row["stderr"]
    assert "headron" in {e["exe"] for e in row["observed"]}, "the planted launcher was not reached"
    assert not opeffects.judge(declared, row["observed"])
    assert not opeffects.judge(declared, [_event("spawn", "file")]), "platform.platform() asks file on macOS"
    assert opeffects.judge(declared, [_event("spawn", "sh")]), "naming two more programs does not allow a third"


if __name__ == "__main__":
    test_a_write_is_sorted_by_where_it_lands()
    test_git_reads_only_where_nothing_is_set()
    test_the_judge_refuses_each_undeclared_effect()
    test_a_declaration_needs_a_sample_for_each_operation()
    test_one_real_sample_is_measured_in_its_own_process()
    test_doctor_is_covered_where_headron_is_installed_and_on_macos()
    print("opeffects_test: PASS")
