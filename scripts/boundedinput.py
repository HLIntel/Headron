"""Input a command refuses: oversized or undecodable stdin, a path with no route, a name nobody declared."""

import os
import sys
from collections.abc import Iterable
from typing import IO

MAX_INPUT_BYTES = 1024 * 1024


def read_stdin(stream: IO[bytes] | IO[str] | None = None, limit: int = MAX_INPUT_BYTES) -> str:
    source = sys.stdin if stream is None else stream
    reader = getattr(source, "buffer", source)
    try:
        raw = reader.read(limit + 1)
        size = len(raw) if isinstance(raw, bytes) else len(raw.encode("utf-8"))
        if size > limit:
            raise SystemExit(f"stdin exceeds {limit} UTF-8 bytes; reduce the hook payload or decision input")
        return raw.decode("utf-8") if isinstance(raw, bytes) else raw
    except UnicodeDecodeError as exc:
        raise SystemExit("stdin is not valid UTF-8") from exc


def fault(error: Exception) -> str | None:
    """One line for an input no command could read: a file absent, unreadable, undecodable, malformed or nested too
    deep. None for anything else, a defect that must keep its traceback. ONE boundary, called by `atlas.main`:
    a traceback exits 1, which is a FAIL verdict nothing measured. HEADRON_DEBUG=1 keeps every traceback."""
    if os.environ.get("HEADRON_DEBUG") == "1" or isinstance(error, BrokenPipeError):
        return None
    if isinstance(error, OSError) and error.filename is not None:
        return f"cannot read {str(error.filename)[:200]!r}: {error.strerror}"
    if isinstance(error, UnicodeDecodeError):
        return f"input is not {error.encoding}: {error.reason} at byte {error.start}"
    if isinstance(error, RecursionError):
        return "input is nested too deeply to read"
    kind = type(error)
    if kind.__module__.startswith("yaml.") or kind.__name__ in (
        "JSONDecodeError",
        "HeadronSyntaxError",
        "UnreadableYaml",
    ):
        return " ".join(str(error).split())[:300]
    return None


def routed(path_value: str, language: str | None) -> str:
    """The route of a path a command was asked about; a path with none is refused (`one_of` says how)."""
    if not language:
        raise ValueError(f"REFUSED: no Atlas route for {path_value}")
    return language


def one_of(kind: str, name: str, known: Iterable[str]) -> str:
    """`name` when it is declared, else a refusal. RAISED, never printed: `atlas.main` puts a refusal on stderr,
    where five commands printed theirs on stdout and handed `--json` a reader that is not JSON."""
    if name not in (names := list(known)):
        raise ValueError(f"REFUSED: unknown {kind} {name!r}; one of: {', '.join(names)}")
    return name
