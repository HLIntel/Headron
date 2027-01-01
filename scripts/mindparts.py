"""What the task lifecycle adds to the engine, in one place: its commands, tool, block, option and microprograms.

The engine asks extension.load("parts") for each, so this file is the whole seam, and a tree without it still runs.
Every part is imported when it is asked for, not before.

proves: each addition is wired where the engine looks for it
does_not_prove: that a part does its work; the part's own tests do
closed_by: mindparts_test.py, which reads each addition where the engine does
"""

from __future__ import annotations

from importlib import import_module
from pathlib import Path
from typing import Any

from commands import _ON, _arg

ROWS: tuple[tuple[str, str, str, tuple], ...] = (
    (
        "map",
        "the parts of a repository worth reading, best first, within a number of tokens",
        "emit the map as JSON: each part's role, path, lines, name and its file's sha256",
        (
            _arg("files", nargs="*", help="the files the work is about; none maps the whole repository"),
            _arg("--goal", default="", help="what the work is for, in words"),
            _arg("--tokens", type=int, default=1000, help="the most the map may cost"),
        ),
    ),
    (
        "head",
        "open a task: a .headron program as a .head that pins its start, what it owes and what to read; or read one",
        "emit the .head and what moved since as a record",
        (
            _arg("path", help="a .headron program or contract to open, or a .head to read"),
            _arg("--out", default=None, help="where to write the .head (default: under HEADRON_HOME/tasks)"),
        ),
    ),
    (
        "ron",
        "close a .head into a .ron proof bundle, or verify a .ron against the .head it answers",
        "emit integrity, standing and proof counts as a record",
        (
            _arg("path", help="a .head to close, or a .ron to verify"),
            _arg("--out", default=None, help="where to write the .ron (default: under HEADRON_HOME/tasks)"),
            _arg("--run", **_ON, help="run each owed gate under the contract's limits and keep its output as evidence"),
            _arg("--receipt", action="append", default=[], help="a `headron verify --receipt` file; repeatable"),
            _arg("--evidence", action="append", default=[], help="any other file to carry; repeatable"),
            _arg("--usage", default=None, help="the model host's report of tokens and cost spent"),
            _arg(
                "--claim", action="append", default=[], help="something said and not checked, kept as such; repeatable"
            ),
            _arg("--reproduce", **_ON, help="run a .ron's checks again here, worked out from this checkout"),
            _arg("--key", default=None, help="sign the bundle, or the --attest file, with this private key"),
            _arg("--attest", default=None, help="write what a proven .ron shows as an in-toto Statement"),
            _arg("--attested", default=None, help="check a signed --attest file; needs --signed-by"),
            _arg("--tree", **_ON, help="judge standing on the current checkout, not the bundle's own tree"),
            _arg("--signed-by", default=None, help="require this identity's signature; needs --trust"),
            _arg("--trust", default=None, help="an allowed_signers file"),
            _arg("--revoked", default=None, help="a file of revoked keys"),
        ),
    ),
)

COMMANDS: dict[str, Any] = {
    "map": lambda a: import_module("repomap").main(
        [f"--goal={a.goal}", f"--tokens={a.tokens}", *(["--json"] if a.json else []), "--", *a.files]
    ),
    "head": lambda a: import_module("taskentry").run(a),
    "ron": lambda a: import_module("taskentry").run(a),
}

# The capability each command belongs to (capability_catalog.py binds the open ones).
CAPABILITIES: dict[str, int] = {"map": 700, "head": 620, "ron": 620}

FIRST = "Start with `map_code` to find the parts to read, then `brief_file`"
START = [
    "headron head ../t.headron        # what it owes; next lines",
    "headron ron <opened>.head --run  # proof, or why not",
]
TOOLS: dict[str, dict] = {
    # TEXT, NOT A RECORD: `tokens` is a promise about what the caller receives, and the record costs several times it.
    "map_code": {
        "verb": "map",
        "about": "Repository or files: list the parts worth reading first, with line ranges, within a token limit: the files' own, what they call, what calls them, and what `goal` finds. To look up a name use search_code.",
        "args": {"files": "files", "goal": "goal", "tokens": "tokens"},
        "required": [],
        "paths": {"files": True},
        "text": True,
    }
}

# An option on an open command: (command, its flag and help).
OPTIONS: tuple[tuple[str, tuple], ...] = (
    (
        "compile",
        _arg(
            "--graph",
            **_ON,
            help="print the checked graph a runner executes, or every reason this program could never finish",
        ),
    ),
)


def graph(path: Path | str) -> int:
    """`headron compile --graph`: the checked graph a runner executes."""
    return import_module("headronir").graph_command(import_module("headronlang").load_contract(path))


def head_record(data: bytes) -> tuple[dict, list[str]]:
    """An opened task as a contract is read from it, or why it is not intact."""
    return import_module("taskproof").head_record(data)


def hold(contract: dict[str, Any], root: Path, began_ns: int) -> list[tuple[str, bool | None, str]]:
    """Each `ensure` line of a contract, read after its gates ran."""
    return import_module("headronir").hold(contract, root, began_ns)


BLOCKS: dict[str, Any] = {
    "headron-operations": (("docs/TASK-LIFECYCLE.md",), lambda: import_module("headronir").reference())
}


def __getattr__(name: str) -> Any:
    """PROGRAMS is built when asked for, so loading the seam imports no part."""
    if name == "PROGRAMS":
        programs = import_module("taskprogram")
        return (programs.HeadVerify(), programs.RonVerify())
    raise AttributeError(name)
