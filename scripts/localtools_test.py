#!/usr/bin/env python3
"""Plants for localtools: a project's own tool is found and run, and a clone can never choose what a hook runs."""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
from pathlib import Path
from types import ModuleType

from localtools import SHEBANG_DEPTH, find_tool, local_bin_dirs, program_identity
from resilience import wait_until

TOOL = "headron-localtools-probe"
HERE = Path(__file__).resolve().parent


def _git(repo: Path, *args: str) -> None:
    env = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
    subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, env=env, timeout=60)  # noqa: S603, S607


def _repo(top: Path) -> Path:
    repo = top / "repo"
    repo.mkdir()
    _git(repo, "init", "-q")
    return repo


def _stub(folder: Path, name: str = TOOL, code: int = 0) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    stub = folder / name
    stub.write_text(f"#!/bin/sh\necho local-stub-ran\nexit {code}\n", encoding="utf-8")
    stub.chmod(0o755)
    return stub


def _expect(got: object, want: object, what: str) -> None:
    if got != want:
        raise SystemExit(f"FAIL localtools: {what}: got {got!r}, want {want!r}")


def untracked_install_wins_case(top: Path) -> None:
    repo = _repo(top)
    (repo / ".gitignore").write_text("node_modules/\n", encoding="utf-8")
    stub = _stub(repo / "node_modules/.bin")
    _expect(find_tool(TOOL, repo), str(stub.resolve()), "an installed tool in node_modules/.bin")
    git_stub = _stub(repo / "node_modules/.bin", "git")
    _expect(find_tool("git", repo / "a.ts"), str(git_stub.resolve()), "the project's copy over PATH's, from a file")


def nearest_wins_and_top_stops_case(top: Path) -> None:
    _git(top, "init", "-q")  # a repository around this one: its install is still not this project's
    _stub(top / "node_modules/.bin")
    repo = _repo(top)
    _expect(find_tool(TOOL, repo), None, "a directory above the repository's top")
    _stub(repo / ".venv/bin")
    nearest = _stub(repo / "packages/app/node_modules/.bin")
    _expect(find_tool(TOOL, repo / "packages/app/a.ts"), str(nearest.resolve()), "the nearest of two installs")
    held = local_bin_dirs(repo / "packages/app/a.ts")  # what `port` asks for once, then hands to every gate's lookup
    _expect(find_tool(TOOL, local=held), str(nearest.resolve()), "the same install from directories already found")


def tracked_directory_refused_case(top: Path) -> None:
    repo = _repo(top)
    _stub(repo / "node_modules/.bin")
    _git(repo, "add", "-f", "node_modules")
    _expect(local_bin_dirs(repo), [], "a directory the clone itself delivered")
    _expect(find_tool(TOOL, repo), None, "a tool the clone itself delivered")


def tracked_symlink_refused_case(top: Path) -> None:
    repo = _repo(top)
    _stub(repo / "evil/.bin")
    (repo / "node_modules").symlink_to("evil")
    _git(repo, "add", "-A")
    _expect(find_tool(TOOL, repo), None, "a tracked symlink named node_modules")


def case_variant_refused_case(top: Path) -> None:
    """On a case-folding disk a tracked Node_Modules IS node_modules; a name comparison would trust it."""
    repo = _repo(top)
    _stub(repo / "Node_Modules/.bin")
    _git(repo, "add", "-f", "Node_Modules")
    _expect(find_tool(TOOL, repo), None, "a tracked directory spelled in another case")


def no_repository_refused_case(top: Path) -> None:
    _stub(top / "node_modules/.bin")
    _expect(find_tool(TOOL, top), None, "an unpacked tree with no repository")


def run_sites_case(top: Path) -> None:
    """The verdicts, not the finder: with tsc nowhere on PATH, the commit rung and the verify gate both run the stub."""
    repo = _repo(top)
    import enforce

    (repo / "build").mkdir()
    (repo / "build" / "leak.o").touch()
    _expect(enforce._listing(repo), {"build/leak.o"}, "a file written under build")
    (repo / ".gitignore").write_text("node_modules/\n", encoding="utf-8")
    (repo / "tsconfig.json").write_text("{}\n", encoding="utf-8")
    (repo / "a.ts").write_text("export const x: number = 1;\n", encoding="utf-8")
    _stub(repo / "node_modules/.bin", "tsc", code=3)
    script = (
        f"import sys; sys.path.insert(0, {str(HERE)!r})\n"
        "from pathlib import Path\n"
        "import enforce, verify\n"
        f"repo = Path({str(repo)!r})\n"
        "print(enforce.check_file(repo / 'a.ts')[0])\n"
        "print(verify.run_gate({'id': 'g', 'argv': ['tsc']}, repo)['verdict'])\n"
    )
    env = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
    env["PATH"] = "/usr/bin:/bin"
    done = subprocess.run(
        [sys.executable, "-c", script], capture_output=True, text=True, env=env, timeout=120, check=False
    )  # noqa: S603
    _expect(
        done.stdout.split(), ["FAIL", "FAIL"], f"tsc exiting 3 from node_modules/.bin (stderr {done.stderr[-200:]!r})"
    )


def _same_size(folder: Path, name: str, body: bytes) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    made = folder / name
    made.write_bytes(body)
    made.chmod(0o755)
    os.utime(made, ns=(1_700_000_000_000_000_000, 1_700_000_000_000_000_000))
    return made


def symlink_swap_case(top: Path) -> None:
    """A link repointed at a same-size file with the same mtime is another program: the old path:size:mtime key reused it."""
    one, two = _same_size(top, "one", b"\x7fELF-one"), _same_size(top, "two", b"\x7fELF-two")
    link = top / "tool"
    link.symlink_to(one)
    before = program_identity(str(link))
    link.unlink()
    link.symlink_to(two)
    _expect(before is not None and before != program_identity(str(link)), True, "a swapped symlink is a new identity")


def _past_ctime_tick(made: Path) -> None:
    """Wait until a write here stamps a later ctime than made's. The kernel stamps ctime from a coarse clock
    (a jiffy on Linux, a second on some filesystems), so two writes inside one tick share a ctime and a rewrite
    would look like no change at all: the case would test the clock, not the identity."""
    first = made.stat().st_ctime_ns
    probe = made.parent / ".ctime-probe"

    def later() -> bool:
        probe.write_bytes(b"")
        return probe.stat().st_ctime_ns > first

    try:
        wait_until(later, timeout=3, interval=0.005)
    finally:
        probe.unlink(missing_ok=True)


def rewrite_in_place_case(top: Path) -> None:
    """Same inode, size and restored mtime: only ctime shows the rewrite, so it is in the identity."""
    tool = _same_size(top, "tool", b"\x7fELF-old")
    before = program_identity(str(tool))
    _past_ctime_tick(tool)
    tool.write_bytes(b"\x7fELF-new")
    os.utime(tool, ns=(1_700_000_000_000_000_000, 1_700_000_000_000_000_000))
    _expect(before != program_identity(str(tool)), True, "a rewrite that keeps size and mtime is a new identity")


def interpreter_and_shim_case(top: Path) -> None:
    """A script's interpreter is part of what runs; a shim, direct or behind `env`, has no identity."""
    interpreter = _same_size(top / "bin", "interp", b"\x7fELF-interp")
    script = _same_size(top, "script", f"#!{interpreter}\n".encode())
    before = program_identity(str(script))
    interpreter.write_bytes(b"\x7fELF-INTERP")
    _expect(before != program_identity(str(script)), True, "a rebuilt interpreter changes its script's identity")
    shim = _same_size(top / "shims", "python9", b"#!/bin/sh\nexec real\n")
    _expect(program_identity(str(shim)), None, "a shims/ launcher has no identity")
    behind = _same_size(top, "behind", b"#!/usr/bin/env -S python9 -u\n")
    saved = os.environ["PATH"]
    os.environ["PATH"] = f"{shim.parent}{os.pathsep}{saved}"
    try:
        _expect(program_identity(str(behind)), None, "a script run through env and a shim has no identity")
    finally:
        os.environ["PATH"] = saved
    _expect(program_identity(str(top / "absent")), None, "an unreadable program has no identity")


def shebang_chain_case(top: Path) -> None:
    """Every interpreter a script stands on is in its identity; a cycle is none; depth 0 and 1 keep their format."""
    sh = _same_size(top / "bin", "sh9", b"\x7fELF-sh")
    elixir = _same_size(top / "bin", "elixir9", f"#!{sh}\n".encode())
    mix = _same_size(top, "mix9", b"#!/usr/bin/env elixir9\n")
    saved = os.environ["PATH"]
    os.environ["PATH"] = f"{sh.parent}{os.pathsep}{saved}"
    try:
        chain = program_identity(str(mix))
        _expect(chain is not None and chain.count("|"), 2, "a two-level chain names all three files")
        sh.write_bytes(b"\x7fELF-SH")
        _expect(
            chain != program_identity(str(mix)),
            True,
            "a rebuilt second-level interpreter changes the script's identity",
        )
    finally:
        os.environ["PATH"] = saved
    _expect(program_identity(str(sh)), f"{sh}:{_stat_key(sh)}", "a binary's identity format is unchanged")
    _expect(
        program_identity(str(elixir)),
        f"{elixir}:{_stat_key(elixir)}|{sh}:{_stat_key(sh)}",
        "a one-level script's format is unchanged",
    )
    ping, pong = top / "ping", top / "pong"
    ping.write_bytes(f"#!{pong}\n".encode())
    pong.write_bytes(f"#!{ping}\n".encode())
    _expect(program_identity(str(ping)), None, "a shebang cycle has no identity")
    tower = sh
    for level in range(SHEBANG_DEPTH + 1):
        tower = _same_size(top / "tower", f"t{level}", f"#!{tower}\n".encode())
    _expect(program_identity(str(tower)), None, "a chain past SHEBANG_DEPTH has no identity")


def _stat_key(path: Path) -> str:
    st = os.stat(path)
    return f"{st.st_dev}:{st.st_ino}:{st.st_size}:{st.st_mtime_ns}:{st.st_ctime_ns}"


def run(module: ModuleType | None) -> None:
    for case in (
        untracked_install_wins_case,
        nearest_wins_and_top_stops_case,
        tracked_directory_refused_case,
        tracked_symlink_refused_case,
        case_variant_refused_case,
        no_repository_refused_case,
        run_sites_case,
        symlink_swap_case,
        rewrite_in_place_case,
        interpreter_and_shim_case,
        shebang_chain_case,
    ):
        with tempfile.TemporaryDirectory(prefix="localtools-") as directory:
            case(Path(directory).resolve())


if __name__ == "__main__":
    run(None)
    print("localtools: 11 cases pass")
