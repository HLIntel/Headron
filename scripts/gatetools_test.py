#!/usr/bin/env python3
"""Planted cases for the tool gates: each declared gate refuses a planted defect, and follows its condition.

Pairs: a clean tree passes and a planted defect fails. Grid: one pivot file under four configs (two that
refuse it, two wordings of a waiver) must flip with the condition, and under every config a clean file
passes and an unwaived defect fails.

The argv is read from verification_policy/done_set and run by verify.run_gate in a scratch tree, so a gate
dropped or weakened in the declaration fails here. A machine without the program names its cases through
`host_skipped`: verify reads the same absence as NOT RUN, never PASS, and CI refuses it.
"""

from __future__ import annotations

import contextlib
import hashlib
import io
import os
import tarfile
import tempfile
from pathlib import Path
from types import ModuleType
from unittest import mock

import secretscan
import verify
from atlascore import ROOT, atlas

CLEAN = (
    "name: ok\non: push\npermissions: {}\njobs:\n  a:\n    runs-on: ubuntu-latest\n    steps:\n      - run: echo hi\n"
)
INJECT = CLEAN.replace("echo hi", "echo ${{ github.event.issue.title }}")
SYNTAX = CLEAN.replace("runs-on: ubuntu-latest", "runs-onn: ubuntu-latest")
# Joined at run time: `+` on two literals is constant-folded into the .pyc, which `gitleaks dir` then flags.
BAIT = "".join(("ghp_", "aB3dE5fG7hJ9kL1mN3pQ5rS7tU9vW1xY3zA5"))


def _gate(gate_id: str) -> dict:
    rows = [g for g in (atlas().get("verification_policy") or {}).get("done_set") or [] if g["id"] == gate_id]
    if len(rows) != 1:
        raise SystemExit(f"FAIL done_set declares {len(rows)} '{gate_id}' gate(s), not one")
    # Its cases run in a scratch tree, so a gate that is one of our scripts is named by its place in this one.
    return rows[0] | {"argv": [str(ROOT / a) if a.startswith("scripts/") else a for a in rows[0]["argv"]]}


def _verdict(gate_id: str, files: dict[str, str]) -> str:
    with tempfile.TemporaryDirectory() as scratch:
        (Path(scratch) / ".git").mkdir()  # actionlint finds its project by the repository root
        for rel, text in files.items():
            (Path(scratch) / rel).parent.mkdir(parents=True, exist_ok=True)
            (Path(scratch) / rel).write_text(text, encoding="utf-8")
        return verify.run_gate(_gate(gate_id), cwd=Path(scratch))["verdict"]


def run(module: ModuleType) -> None:
    from testgroups import host_skipped

    flow = ".github/workflows/w.yml"
    for gate_id, clean, planted in (
        ("secret_scan", {"a.txt": "nothing here\n"}, {"a.txt": BAIT + "\n"}),
        ("workflow_lint", {flow: CLEAN}, {flow: SYNTAX}),
        ("workflow_audit", {flow: CLEAN}, {flow: INJECT}),
        # Both sides of one pair: a gate that refuses everything fails the clean side, one that passes
        # everything fails the planted side. Only the pair separates a checker from a constant.
        ("lint", {"a.py": "x = 1\n"}, {"a.py": "import os\n"}),
        ("format", {"a.py": "x = 1\n"}, {"a.py": "x=1\n"}),
        ("typecheck", {"a.py": "x: int = 1\n"}, {"a.py": 'x: int = "a"\n'}),
    ):
        good, bad = _verdict(gate_id, clean), _verdict(gate_id, planted)
        if "NOT RUN" in (good, bad):
            host_skipped(module, 1, f"{gate_id}: its program is not installed (verify reads NOT RUN)")
            continue
        if (good, bad) != ("PASS", "FAIL"):
            raise SystemExit(f"FAIL {gate_id}: a clean tree read {good} and a planted defect read {bad}")
        module.CASES.append(
            (
                f"{gate_id} passes a clean scratch tree and refuses a planted defect",
                "a gate that is declared but passes whatever it is given",
            )
        )
    print("  ok    secret, workflow, lint, format and typecheck gates: clean passes, planted refused")
    condition_grid(module)
    launcher_cases(module)


# Condition grid: one pivot file, byte-identical across four configurations. Two wordings refuse it (the
# tool's default, and an explicit config that leaves the pivot's rule on); two wordings of a waiver admit it.
# A checker that reads only the file gives all four one verdict, so it can never pass both sides of a flip.
# Under every wording a clean file must pass and an unwaived defect must fail: that triplet catches the
# opposite shortcut, a checker that passes whenever a waiver config is present.
LONG = "x = [" + ", ".join(f'"{i:03d}"' for i in range(16)) + "]\n"
UNPINNED = CLEAN.replace("      - run: echo hi\n", "      - uses: actions/checkout@v4\n")
LEAKS = "[extend]\nuseDefault = true\n"
FLOW = ".github/workflows/w.yml"
GRID = (
    # gate, (pivot, clean, other), restrictive wordings, waiver wordings
    (
        "lint",
        ({"a.py": "import os\n"}, {"a.py": "x = 1\n"}, {"a.py": "print(y)\n"}),
        ({}, {"ruff.toml": '[lint]\nextend-select = ["F401"]\n'}),
        ({"pyproject.toml": '[tool.ruff.lint]\nignore = ["F401"]\n'}, {"ruff.toml": '[lint]\nignore = ["F401"]\n'}),
    ),
    (
        "format",
        ({"a.py": LONG}, {"a.py": "x = 1\n"}, {"a.py": "x=1\n"}),
        ({}, {"ruff.toml": "line-length = 88\n"}),
        ({"pyproject.toml": "[tool.ruff]\nline-length = 120\n"}, {"ruff.toml": "line-length = 120\n"}),
    ),
    (
        "typecheck",
        ({"a.py": "import os\n"}, {"a.py": "x: int = 1\n"}, {"a.py": 'x: int = "a"\n'}),
        ({}, {"pyrightconfig.json": '{"reportUnusedImport": "error"}\n'}),
        (
            {"pyrightconfig.json": '{"reportUnusedImport": false}\n'},
            {"pyproject.toml": "[tool.basedpyright]\nreportUnusedImport = false\n"},
        ),
    ),
    (
        "workflow_audit",
        ({FLOW: INJECT}, {FLOW: CLEAN}, {FLOW: UNPINNED}),
        ({}, {"zizmor.yml": "rules:\n  dangerous-triggers:\n    disable: true\n"}),
        (
            {"zizmor.yml": "rules:\n  template-injection:\n    disable: true\n"},
            {".github/zizmor.yml": "rules:\n  template-injection:\n    ignore:\n      - w.yml\n"},
        ),
    ),
    (
        "secret_scan",
        ({"a.txt": BAIT + "\n"}, {"a.txt": "nothing here\n"}, {"b.txt": BAIT + "\n"}),
        ({}, {".gitleaks.toml": LEAKS + "[allowlist]\npaths = ['''z\\.txt''']\n"}),
        (
            {".gitleaks.toml": LEAKS + "[allowlist]\npaths = ['''a\\.txt''']\n"},
            {".gitleaks.toml": LEAKS + "[[allowlists]]\npaths = ['''a\\.txt''']\n"},
        ),
    ),
)


def condition_grid(module: ModuleType) -> None:
    from testgroups import host_skipped

    for gate_id, (pivot, clean, other), restrict, waive in GRID:
        got: dict[tuple[str, int, str], str] = {}
        for side, wordings in (("restrict", restrict), ("waive", waive)):
            for n, config in enumerate(wordings):
                for name, files in (("pivot", pivot), ("clean", clean), ("other", other)):
                    got[(side, n, name)] = _verdict(gate_id, {**files, **config})
        if "NOT RUN" in got.values():
            host_skipped(module, 2, f"{gate_id} grid: its program is not installed (verify reads NOT RUN)")
            continue
        want = {
            key: ("FAIL" if key[2] == "other" or (key[2] == "pivot" and key[0] == "restrict") else "PASS")
            for key in got
        }
        wrong = sorted(f"{s}[{n}] {c}: {got[(s, n, c)]}" for s, n, c in got if got[(s, n, c)] != want[(s, n, c)])
        if wrong:
            raise SystemExit(f"FAIL {gate_id} grid: verdict did not follow the condition: {'; '.join(wrong)}")
        module.CASES.extend(
            [
                (
                    f"{gate_id}: one pivot file, four configs; the verdict flips with the condition, not the wording",
                    "a gate that reads the file and ignores the repository's declared condition",
                ),
                (
                    f"{gate_id}: under every config a clean file passes and an unwaived defect fails",
                    "a gate that passes whenever a waiver config is present",
                ),
            ]
        )
    print("  ok    condition grid: flips follow the condition, paraphrases agree, controls hold")


def _launch(
    served: bytes | OSError, digest: str, cached: bytes = b"", found: str = "", strict: bool = False
) -> tuple[int, int, bytes]:
    """(exit, downloads, what the cache holds after) for secretscan.main; `found` is the version PATH holds, none if empty.

    The PATH program always says clean and the archived one always finds, so the exit tells which of them ran."""
    where = (secretscan.platform.system(), secretscan.platform.machine())
    fetch = mock.Mock(side_effect=served) if isinstance(served, OSError) else mock.Mock(return_value=served)
    with (
        tempfile.TemporaryDirectory() as cache,
        mock.patch.dict(os.environ, {"XDG_CACHE_HOME": cache}),
        mock.patch.object(secretscan, "installed", return_value=("true", found) if found else None),
        mock.patch.object(secretscan, "ARCHIVES", {where: ("fixture", digest)}),
        mock.patch.object(secretscan, "fetch", fetch),
        contextlib.redirect_stderr(io.StringIO()),
    ):
        store = Path(cache, "headron", f"gitleaks_{secretscan.VERSION}_fixture.tar.gz")
        if cached:
            store.parent.mkdir()
            store.write_bytes(cached)
        code = secretscan.main(strict)
        return code, fetch.call_count, store.read_bytes() if store.exists() else b""


def launcher_cases(module: ModuleType) -> None:
    """The scanner's delivery, on a planted archive: no network is used, so these run on every host."""
    program = b"#!/bin/sh\nexit 1\n"  # a scanner that always reports a finding: its code must reach the gate
    packed = io.BytesIO()
    with tarfile.open(fileobj=packed, mode="w:gz") as bundle:
        info = tarfile.TarInfo("gitleaks")
        info.size = len(program)
        bundle.addfile(info, io.BytesIO(program))
    data = packed.getvalue()
    good = hashlib.sha256(data).hexdigest()
    altered = data + b"x"
    for name, defect, got, want in (
        (
            "secretscan fetches once, caches, and returns the scanner's own exit code",
            "a launcher that swallows a finding, or downloads on every run",
            (_launch(data, good), _launch(altered, good, cached=data)),
            ((1, 1, data), (1, 0, data)),
        ),
        (
            "secretscan never runs an archive whose digest is not the pinned one, cached or fetched",
            "a changed download or cache entry executed as the scanner",
            (_launch(altered, good), _launch(data, good, cached=altered)),
            ((secretscan.NOT_RUN, 1, b""), (1, 1, data)),
        ),
        (
            "secretscan with no scanner, cache or network exits NOT RUN",
            "a scan that never happened read as a clean tree",
            _launch(OSError("no route"), good),
            (secretscan.NOT_RUN, 1, b""),
        ),
        (
            "secretscan --strict runs only the digest-checked archive, whatever version PATH claims",
            "an unverified or older scanner's clean answer accepted where the pinned one is required",
            [
                _launch(served, good, found=version, strict=strict)[0]
                for strict in (False, True)
                for version in (secretscan.VERSION, "8.0.0")
                for served in (data, OSError("no route"))
            ],
            [0, 0, 1, 0, 1, secretscan.NOT_RUN, 1, secretscan.NOT_RUN],
        ),
    ):
        if got != want:
            raise SystemExit(f"FAIL {name}: {got} is not {want}")
        module.CASES.append((name, defect))
    print("  ok    secretscan: fetched by digest, cached, altered bytes refused, no scanner is NOT RUN")
