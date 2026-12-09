"""Content identities for verification evidence."""

from __future__ import annotations

import hashlib
import os
import stat
import subprocess
from pathlib import Path

from atlascore import ROOT, atlas, ls_files, resolved_once

CHUNK_BYTES = 65536


def _input_names(root: Path) -> list[bytes]:
    names = ls_files(root, flags=("--cached", "--others", "--exclude-standard"))
    return sorted(name.encode("utf-8", "surrogateescape") for name in names)


def _update_field(digest: hashlib._Hash, field: bytes) -> None:
    digest.update(len(field).to_bytes(8, "big"))
    digest.update(field)


def _update_streamed_content(digest: hashlib._Hash, prefix: bytes, path: Path, expected_size: int) -> None:
    digest.update((len(prefix) + expected_size).to_bytes(8, "big"))
    if prefix:
        digest.update(prefix)
    read_bytes = 0
    with path.open("rb") as handle:
        while chunk := handle.read(CHUNK_BYTES):
            read_bytes += len(chunk)
            if read_bytes > expected_size:
                raise OSError(f"verification input grew while reading: {path}")
            digest.update(chunk)
    if read_bytes != expected_size:
        raise OSError(f"verification input shrank while reading: {path}")


def _digest(root: Path, names: list[bytes]) -> str:
    digest = hashlib.sha256(b"headron-verification-inputs-v2\0")
    for raw in names:
        path = root / os.fsdecode(raw)
        streamed: tuple[bytes, int] | None = None
        try:
            info = path.lstat()
        except FileNotFoundError:
            kind, mode, content = b"missing", 0, b""
        else:
            mode = stat.S_IMODE(info.st_mode)
            if stat.S_ISLNK(info.st_mode):
                kind = b"symlink"
                target = os.fsencode(os.readlink(path))
                if path.is_file():
                    target_stat = path.stat()
                    mode = stat.S_IMODE(target_stat.st_mode)
                    streamed = (len(target).to_bytes(8, "big") + target, target_stat.st_size)
                    content = b""
                elif not path.exists():
                    content = len(target).to_bytes(8, "big") + target
                else:
                    raise ValueError(f"unsupported verification symlink target: {path}")
            elif stat.S_ISREG(info.st_mode):
                kind, streamed, content = b"file", (b"", info.st_size), b""
            else:
                raise ValueError(f"unsupported verification input: {path}")
        for field in (raw, kind, str(mode).encode()):
            _update_field(digest, field)
        if streamed is not None:
            _update_streamed_content(digest, streamed[0], path, streamed[1])
        else:
            _update_field(digest, content)
    return digest.hexdigest()


def input_digest(root: Path = ROOT) -> str:
    """Bind each path, file kind, mode and bytes with unambiguous lengths."""
    return _digest(root, _input_names(root))


def undecided_exit(tool: str, code: int) -> str:
    """The declared reason this exit code means the tool DECIDED NOTHING, or "" when it decided."""
    spec = (atlas().get("enforcement") or {}).get("undecided_exits") or {}
    codes = spec.get(tool.rsplit("/", 1)[-1]) or []
    reason = " ".join(str(spec.get("reason") or "could not decide").split()).split(". ")[0]  # the rule, not its history
    return reason if code in [int(c) for c in codes] else ""


def target_tree() -> Path:
    """The repository `verify` proves: the caller's, found from the working directory; ROOT outside any repository.

    SIGHTED (3.51.0): `headron verify` in a consumer ran THIS atlas's done set over ROOT and wrote its marker
    into the atlas's git dir, so the consumer's dashboard never got a verdict. An atlas checkout (a lane of
    this repository included) keeps the done set; any other repository gets the gates routed for its change.
    """
    done = subprocess.run(
        ["git", "rev-parse", "--show-toplevel"],
        cwd=Path.cwd(),
        capture_output=True,
        text=True,
        check=False,
        timeout=600,
    )
    return Path(done.stdout.strip()).resolve() if done.returncode == 0 else resolved_once(ROOT)


def is_atlas_checkout(tree: Path) -> bool:
    return (tree / "atlas.yaml").is_file() and (tree / "scripts" / "verify.py").is_file()
