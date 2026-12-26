#!/usr/bin/env python3
"""Run the pinned gitleaks over the working directory, fetching it by digest when this machine has none.

WHY (3.70.0). The secret_scan gate named a program each machine had to install by hand, so a fresh clone read
NOT RUN and the tree's only maintained secret rules never judged it. The other pinned tools arrive through
uvx; this one is a release binary, so its version and digests are declared here and it arrives the same way.

ORDER: the pinned version on PATH; the archive cached under XDG_CACHE_HOME/headron; a download from the
project's release page; any other version on PATH, named on stderr. The archive's digest is checked on every
run, cached or not, and the binary is unpacked into a directory only that run uses.

STRICT (--strict, or HEADRON_ENFORCE_STRICT=1): only the digest-checked archive runs. A program on PATH reports
its own version, which proves nothing about its bytes, so strict mode never runs one, the pinned number included.

EXIT: gitleaks' own code (0 clean, 1 a finding), or 75 when nothing could scan: verify reads that as NOT RUN,
never PASS. privacy_guard.py needs no download and still refuses its own key shapes there.

See also: privacy_guard.py (the built-in key shapes, run at commit), cipipeline.py (the CI step that runs this).
"""

from __future__ import annotations

import hashlib
import io
import os
import platform
import shutil
import subprocess
import sys
import tarfile
import tempfile
import urllib.request
from pathlib import Path

import atomicfile

VERSION = "8.30.1"
RELEASE = f"https://github.com/gitleaks/gitleaks/releases/download/v{VERSION}"
# (system, machine) -> (the release's platform name, the archive's sha256 from its published checksums file)
ARCHIVES = {
    ("Linux", "x86_64"): ("linux_x64", "551f6fc83ea457d62a0d98237cbad105af8d557003051f41f3e7ca7b3f2470eb"),
    ("Linux", "aarch64"): ("linux_arm64", "e4a487ee7ccd7d3a7f7ec08657610aa3606637dab924210b3aee62570fb4b080"),
    ("Darwin", "x86_64"): ("darwin_x64", "dfe101a4db2255fc85120ac7f3d25e4342c3c20cf749f2c20a18081af1952709"),
    ("Darwin", "arm64"): ("darwin_arm64", "b40ab0ae55c505963e365f271a8d3846efbc170aa17f2607f13df610a9aeb6a5"),
}
SCAN = ("dir", "--no-banner", "--redact", ".")
NOT_RUN = 75  # EX_TEMPFAIL: verify.run_gate reads it NOT RUN
MAX_BYTES = 64 << 20
FETCH_TIMEOUT_S = 60
SCAN_TIMEOUT_S = 600


class Unavailable(Exception):
    """No verified scanner could be had here; the message says why."""


def installed() -> tuple[str, str] | None:
    """(path, version) of the gitleaks on PATH, or None."""
    if not (path := shutil.which("gitleaks")):
        return None
    try:
        done = subprocess.run([path, "version"], capture_output=True, text=True, timeout=30, check=False)  # noqa: S603
    except (OSError, subprocess.TimeoutExpired):
        return None
    return (path, done.stdout.strip().removeprefix("v")) if done.returncode == 0 else None


def fetch(url: str) -> bytes:
    with urllib.request.urlopen(url, timeout=FETCH_TIMEOUT_S) as reply:  # noqa: S310 — RELEASE is https
        return reply.read(MAX_BYTES + 1)


def archive() -> bytes:
    """The release archive for this machine, its digest checked whether it came from the cache or the network."""
    where = (platform.system(), platform.machine())
    if where not in ARCHIVES:
        raise Unavailable(f"no pinned gitleaks {VERSION} for {' '.join(where)}")
    name, digest = ARCHIVES[where]
    file = f"gitleaks_{VERSION}_{name}.tar.gz"
    cached = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache", "headron", file)
    try:
        data = cached.read_bytes()
    except OSError:
        data = b""
    if hashlib.sha256(data).hexdigest() == digest:
        return data
    try:
        data = fetch(f"{RELEASE}/{file}")
    except (OSError, ValueError) as exc:  # URLError and a timeout are both OSError
        raise Unavailable(f"gitleaks {VERSION} is not installed and could not be fetched ({exc})") from None
    if hashlib.sha256(data).hexdigest() != digest:
        raise Unavailable(f"the fetched {file} does not match its pinned digest, so it was not run")
    try:
        cached.parent.mkdir(parents=True, exist_ok=True)
        atomicfile.write_bytes(cached, data)
    except OSError as exc:
        print(f"secretscan: not cached ({exc}); the next run fetches again", file=sys.stderr)
    return data


def scan(program: str) -> int:
    return subprocess.run([program, *SCAN], timeout=SCAN_TIMEOUT_S, check=False).returncode  # noqa: S603


def main(strict: bool = False) -> int:
    found = None if strict else installed()
    if found and found[1] == VERSION:
        return scan(found[0])
    try:
        data = archive()
    except Unavailable as exc:
        if found:
            print(f"secretscan: {exc}; ran gitleaks {found[1]} from PATH instead", file=sys.stderr)
            return scan(found[0])
        print(f"secretscan: NOT RUN: {exc}", file=sys.stderr)
        return NOT_RUN
    with tempfile.TemporaryDirectory(prefix="headron-gitleaks-") as scratch:
        with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as bundle:
            member = bundle.extractfile("gitleaks")
            assert member is not None, "the digest-pinned archive holds a gitleaks file"
            program = Path(scratch, "gitleaks")
            program.write_bytes(member.read())
        program.chmod(0o700)
        return scan(str(program))


if __name__ == "__main__":
    if {"-h", "--help"} & set(sys.argv[1:]):  # a script with no parser would RUN on --help
        print((__doc__ or "").strip())
        sys.exit(0)
    if sys.argv[1:] not in ([], ["--strict"]):
        sys.exit("usage: python scripts/secretscan.py [--strict]")
    try:
        sys.exit(main(bool(sys.argv[1:]) or os.environ.get("HEADRON_ENFORCE_STRICT") == "1"))
    except (OSError, subprocess.TimeoutExpired) as exc:
        print(f"secretscan: NOT RUN: the scanner did not finish ({exc})", file=sys.stderr)
        sys.exit(NOT_RUN)
