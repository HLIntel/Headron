"""Input a command refuses: oversized or undecodable stdin, a path with no route, a name nobody declared."""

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
