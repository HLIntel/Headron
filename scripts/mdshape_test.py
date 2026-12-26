#!/usr/bin/env python3
"""Planted house words: each is refused where a person reads it, and left alone where it is a name."""

from __future__ import annotations

import subprocess
import tempfile
from pathlib import Path

import mdshape

SPEC = {"plain_words": {"roster": "list"}, "record": ["LOG"]}
REFUSED = {
    "note.md": "Two Rosters.\n",
    "comment.py": "x = 1  # the roster\n",
    "docstring.py": 'def f():\n    """A ROSTER\'s rows."""\n',
}
NAMES = {
    "span.md": "Run `roster` or read [it](roster.md).\n",
    "fence.md": "```\nroster\n```\n",
    "LOG.md": "The roster as it was.\n",
    "code.py": '"""Reads `roster`."""\nroster = load("roster", "one roster")\n',
}


def refused(files: dict[str, str], spec: dict) -> list[str]:
    """The files word_errors names in a repository holding exactly these."""
    with tempfile.TemporaryDirectory() as scratch:
        tree = Path(scratch).resolve()
        for name, text in files.items():
            (tree / name).write_text(text, encoding="utf-8")
        for argv in (["init", "-q"], ["add", "-A"]):
            subprocess.run(["git", "-C", scratch, *argv], check=True, capture_output=True, timeout=30)
        return sorted(line.split(":")[0] for line in mdshape.word_errors(tree, mdshape.tracked_md(tree), spec))


def test_a_house_word_is_refused_in_prose_and_kept_as_a_name() -> None:
    assert refused(REFUSED | NAMES, SPEC) == sorted(REFUSED)


def test_a_repository_that_uses_headron_is_not_held_to_its_house_words() -> None:
    with tempfile.TemporaryDirectory() as consumer:
        assert refused(REFUSED, mdshape.policy(Path(consumer).resolve())) == []


if __name__ == "__main__":
    test_a_house_word_is_refused_in_prose_and_kept_as_a_name()
    test_a_repository_that_uses_headron_is_not_held_to_its_house_words()
    print("mdshape_test: ok")
