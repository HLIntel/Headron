#!/usr/bin/env python3
"""symslice: a slice answers its question alone, closes over what it reads, and names what it cannot find."""

from __future__ import annotations

import contextlib
import io
import sys
import tempfile
from pathlib import Path
from types import ModuleType
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))

import symslice
from atlascore import ROOT, text_of

RECEIPT = ("RECEIPT_SCHEMA", "KIND", "PROVENANCE", "verdict_of")


def _receipt_answer() -> str | None:
    """The paired run's receipt task, answered from the slice ALONE: None when it answers, else why not."""
    record = symslice.slice_text(text_of(ROOT / "scripts/receipt.py"), list(RECEIPT))
    space: dict = {}
    try:
        exec(compile(record["source"], "<slice>", "exec"), space)  # noqa: S102 — the repository's own source
        verdict = space["verdict_of"](["PASS", "PASS", "NOT RUN"])
    except (NameError, KeyError, SyntaxError) as exc:
        return f"the slice does not run alone: {exc!r}"
    if verdict != "NOT RUN" or space["KIND"] != "headron.receipt" or record["missing"]:
        return f"the slice answers wrongly: verdict {verdict!r}, missing {record['missing']}"
    return None


def receipt_task_case() -> tuple[str, str]:
    why = _receipt_answer()
    if why:
        raise SystemExit(f"FAIL {why}")
    # The planted defect: closure without its transitive step is the hand-cut slice the run carried.
    with mock.patch.object(symslice, "_reads", lambda node: set()):
        if _receipt_answer() is None:
            raise SystemExit("FAIL a slice with no closure still answered: the case cannot see a missing callee")
    return "the receipt task's slice runs alone and answers; without closure it cannot", "a slice with no closure"


def shape_case() -> tuple[str, str]:
    text = (
        "import os\nimport json as j\n\nLIMIT = 3\nUNUSED = 9\n\n"
        "def deco(f):\n    return f\n\n"
        "@deco\ndef helper(x=LIMIT):\n    return j.dumps(x)\n\n"
        "def unrelated():\n    return os.sep\n\n"
        "class Box:\n    def get(self):\n        return helper()\n"
    )
    record = symslice.slice_text(text, ["Box", "absent"])
    if record["included"] != ["Box", "LIMIT", "deco", "helper", "j"] or record["missing"] != ["absent"]:
        raise SystemExit(f"FAIL closure read {record['included']} missing {record['missing']}")
    if not record["source"].startswith("import json as j") or "@deco\ndef helper" not in record["source"]:
        raise SystemExit(f"FAIL the slice lost file order or a decorator:\n{record['source']}")
    if "UNUSED" in record["source"] or "unrelated" in record["source"]:
        raise SystemExit("FAIL the slice carried a statement nothing it answers for reads")
    return "closure takes decorators, defaults and imports in file order, and leaves the rest", "a reordered slice"


BLOCKS = """\
try:
    import json as j
except ImportError:
    j = None

if j:
    def helper():
        return j.dumps(LIMITS)
else:
    def helper():
        return ""

LIMITS = {}
for key in ("a", "b"):
    LIMITS[key] = [spare for spare in (1, 2)]

spare = 0
UNUSED = [lambda: (hidden := 1)]

def main():
    return helper()
"""


def block_case() -> tuple[str, str]:
    record = symslice.slice_text(BLOCKS, ["main", "hidden"])
    if record["included"] != ["LIMITS", "helper", "j", "key", "main", "spare"] or record["missing"] != ["hidden"]:
        raise SystemExit(f"FAIL blocks read {record['included']} missing {record['missing']}")
    if (alone := symslice.slice_text(BLOCKS, ["spare"])["included"]) != ["spare"]:
        raise SystemExit(f"FAIL a comprehension's own name was read as the module's: {alone}")
    space: dict = {}
    exec(compile(record["source"], "<slice>", "exec"), space)  # noqa: S102 — the text above
    if space["main"]() != '{"a": [1, 2], "b": [1, 2]}':
        raise SystemExit(f"FAIL the slice lost a branch, or a loop that fills a table:\n{record['source']}")
    return "a name bound inside if, try or for brings its whole statement", "a conditional helper called undefined"


def exit_case(directory: Path) -> tuple[str, str]:
    (directory / "a.py").write_text("X = 1\n", encoding="utf-8")
    (directory / "bad.py").write_text("def (:\n", encoding="utf-8")
    (directory / "a.yaml").write_text("x: 1\n", encoding="utf-8")
    got = {}
    for name, symbols in (("a.py", ["X"]), ("a.py", ["Y"]), ("bad.py", ["X"]), ("a.yaml", ["x"])):
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            got[(name, symbols[0])] = symslice.main([str(directory / name), *symbols, "--json"])
    want = {("a.py", "X"): 0, ("a.py", "Y"): 1, ("bad.py", "X"): 2, ("a.yaml", "x"): 2}
    if got != want:
        raise SystemExit(f"FAIL exits {got}, want {want}: a short or refused slice must not exit 0")
    return "found 0, a name not defined 1, unparsable or not Python 2", "a short slice exiting 0"


def run(module: ModuleType | None) -> None:
    with tempfile.TemporaryDirectory(prefix="symslice-") as directory:
        for proved in (receipt_task_case, shape_case, block_case, lambda: exit_case(Path(directory))):
            name, kills = proved()
            print(f"  ok    {name}")
            if module is not None:
                module.CASES.append((name, kills))


if __name__ == "__main__":
    run(None)
