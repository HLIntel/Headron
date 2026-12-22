#!/usr/bin/env python3
"""The toolchain invariant: every typed pin equals the atlas.yaml/toolchain declaration.

proves: a toolchain version typed in a workflow, the replay shell, or a derived tool is the
declared one, so an upgrade is one declaration edit plus a regenerate and a stale pin cannot land.
does_not_prove: that the pinned tool runs correctly on every host; each gate still checks its own.
closed_by: atlas_test's invariant cases and `headron check`.
"""

from __future__ import annotations

import re
from pathlib import Path

from atlascore import ROOT, rel, text_of, toolchain


def _workflows() -> list:
    """The workflow files, found here so this invariant stays outside the module import cycle."""
    return sorted((ROOT / ".github" / "workflows").glob("*.yml"))


def _uv_lock_drift(uv_pin: str | None) -> str | None:
    """The hash lock the workflows install uv from carries the typed uv pin now that no workflow does."""
    uv_lock = ROOT / "scripts" / "ci-tools.lock.txt"
    if not uv_lock.is_file():
        return "scripts/ci-tools.lock.txt is missing: the gate and release workflows install uv from it"
    for n, line in enumerate(text_of(uv_lock).splitlines(), 1):
        found = re.search(r"uv==([\d.]+)", line)
        if found and found.group(1) != uv_pin:
            return f"{rel(uv_lock)}:{n} pins uv {found.group(1)!r}, not the declared {uv_pin!r}"
    return None


def _inv_toolchain_pins_agree() -> str | None:
    """toolchain_pins_agree — every typed toolchain pin equals the atlas.yaml/toolchain declaration.

    THE OWNER PATTERN (see identity): a value declared once, derived in the Python tools, and CHECKED
    in the places that must stay literal — GitHub Actions yaml and the replay shell cannot import this
    package, so their pins are typed and this check refuses their drift. An upgrade is: edit the
    declaration, run the rewrite where a generator writes it, and this names any site left behind."""
    pins = toolchain()
    py, uv_pin = pins.get("python"), pins.get("uv")

    def typed_version(line: str) -> str | None:
        found = re.search(r'"(\d+(?:\.\d+)+)"', line)
        return found.group(1) if found else None

    def typed_uv(where: Path, n: int, line: str) -> str | None:
        found = re.search(r"uv==([\d.]+)", line)
        if found and found.group(1) != uv_pin:
            return f"{rel(where)}:{n} pins uv {found.group(1)!r}, not the declared {uv_pin!r}"
        return None

    for workflow in _workflows():
        for n, line in enumerate(text_of(workflow).splitlines(), 1):
            stripped = line.strip()
            if stripped.startswith("python-version:") and typed_version(stripped) != py:
                return f"{rel(workflow)}:{n} pins python {typed_version(stripped)!r}, not the declared {py!r}"
            if stale := typed_uv(workflow, n, line):
                return stale

    # THE VENV'S PIN, where uv makes one: with none, a fresh worktree took the host's newest Python and every
    # pinned gate refused it. The plural name on purpose: pyenv obeys `.python-version` and fails without that build.
    venv_pin = ROOT / ".python-versions"
    held = text_of(venv_pin).strip() if venv_pin.is_file() else None
    if held != py:
        return f".python-versions gives a new venv python {held!r}, not the declared {py!r}"

    # THE REPLAY SHELL PINS uv TOO (its uvx wrappers): a merge that moved the declaration kept the
    # shell's old literal once, and local-ci then refused every land on "uv is not the pinned" alone.
    shell = ROOT / ".github" / "ci-local.sh"
    if shell.is_file():
        for n, line in enumerate(text_of(shell).splitlines(), 1):
            found = re.search(r"uv run --frozen --python (\d+(?:\.\d+)*)", line)
            if found and found.group(1) != py:
                return f"{rel(shell)}:{n} replays python {found.group(1)!r}, not the declared {py!r}"
            if stale := typed_uv(shell, n, line):
                return stale

    if drift := _uv_lock_drift(uv_pin):
        return drift

    # the derived sites read the declaration — a generator that stopped reading it is named here
    pipeline = text_of(ROOT / "scripts" / "cipipeline.py")
    if "toolchain()" not in pipeline:
        return "scripts/cipipeline.py no longer derives its pins from atlas.yaml/toolchain"
    return None
