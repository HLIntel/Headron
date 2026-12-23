#!/usr/bin/env python3
"""Run a built Headron image offline against a mounted repository, and prove the checks can fail.

    python3 integrations/oci/test.py --image headron:local [--mutants] [--tree .]

--tree also runs a checkout's own code inside the image, mounted read-only: the image ships the RELEASED tree, so
a change to that code is not in it yet.

Exit 0 every check passed, 1 a check failed or a mutant survived, 3 NOT RUN (no usable Docker daemon).
The daemon must be on this host: the checks bind-mount a temporary repository.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
import time
import uuid
from pathlib import Path

NOT_RUN = 3
UID = 10001
VERSION = Path(__file__).resolve().parents[2].joinpath("VERSION").read_text().strip()
TREE = f"/opt/headron-cache/headron/atlas-{VERSION}"
LABELS = ("source", "revision", "version", "licenses")


def docker(*args: str, stdin: str = "", timeout: int = 180) -> subprocess.CompletedProcess[str]:
    try:
        return subprocess.run(["docker", *args], input=stdin, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        return subprocess.CompletedProcess(args, 124, "", f"timed out after {timeout}s")


def unusable() -> str:
    """Why no check can run here, else ""."""
    try:
        if docker("version", "--format", "{{.Server.Version}}", timeout=30).returncode:
            return "no Docker daemon answers"
    except OSError:
        return "docker is not installed"
    # With DOCKER_HOST set, the current context reports that endpoint, so one question covers both.
    host = docker("context", "inspect", "--format", "{{.Endpoints.docker.Host}}", timeout=30).stdout.strip()
    if not host.startswith(("unix://", "npipe://")):
        return "the Docker daemon is remote, so it cannot bind-mount this host's repository"
    if not hasattr(os, "getuid") or os.getuid() == UID:
        return f"this host user cannot stand in for a foreign owner of the repository (need a uid other than {UID})"
    return ""


def fixture(root: Path) -> str:
    """A one-commit repository owned by the host user; returns its HEAD."""
    (root / "app.py").write_text('"""A file to route."""\n\nprint("hello")\n')
    (root / "ruff.toml").write_text("")  # the gate names a formatter only for a repository that adopts it
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env |= {"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}
    git = ["git", "-C", str(root), "-c", "user.name=t", "-c", "user.email=t@example.invalid"]
    for step in (["init", "-q"], ["add", "."], ["commit", "-qm", "fixture"]):
        subprocess.run([*git, *step], env=env, check=True, timeout=30)
    for path in [root, *root.rglob("*")]:  # mkdtemp is 0700: the container user must be able to read
        path.chmod(path.stat().st_mode | (0o555 if path.is_dir() else 0o444))
    head = subprocess.run([*git, "rev-parse", "HEAD"], env=env, check=True, timeout=30, capture_output=True, text=True)
    return head.stdout.strip()


def stopped(platform: str, *args: str) -> tuple[float, subprocess.CompletedProcess[str]]:
    """Start a container that waits, ask it to stop, and return how long that took. A refusal is the kill at 20 s."""
    name = f"headron-oci-test-{uuid.uuid4().hex}"
    flags = ["--platform", platform] if platform else []
    started = docker("run", "--detach", "--interactive", "--name", name, "--network", "none", *flags, *args)
    try:
        if started.returncode:
            return 0.0, started
        time.sleep(3)  # long enough to be past its own start
        alive = docker("inspect", "--format", "{{.State.Running}}", name)
        if alive.stdout.strip() != "true":
            return 0.0, subprocess.CompletedProcess(args, 1, "", "it ended before it was asked to stop")
        begun = time.monotonic()
        docker("stop", "--time", "20", name)
        took = time.monotonic() - begun
        state = docker("inspect", "--format", "{{.State.ExitCode}}", name)
        return took, subprocess.CompletedProcess(args, 0, f"stopped in {took:.1f}s, exit {state.stdout.strip()}", "")
    finally:
        docker("rm", "--force", name, timeout=30)


def checks(image: str, platform: str, repo: Path, head: str) -> dict[str, tuple[bool, int, str]]:
    """name -> (passed, exit code, what it said)."""

    def run(entry: str, *args: str, at: str = "/work", stdin: str = "") -> subprocess.CompletedProcess[str]:
        name = f"headron-oci-test-{uuid.uuid4().hex}"
        flags = ["--rm", "--name", name, "--network", "none", "--interactive", "--entrypoint", entry]
        flags += ["--mount", f"type=bind,source={repo},target={at}", "--workdir", at]
        flags += ["--platform", platform] if platform else []
        done = docker("run", *flags, image, *args, stdin=stdin)
        if done.returncode == 124:
            docker("rm", "--force", name, timeout=30)
        return done

    out: dict[str, tuple[bool, int, str]] = {}

    def check(name: str, done: subprocess.CompletedProcess[str], ok: bool) -> None:
        said = (done.stdout + done.stderr).strip()
        out[name] = (ok, done.returncode, said)

    meta = docker("image", "inspect", "--format", "{{json .Config}}", image)
    config = json.loads(meta.stdout) if meta.returncode == 0 else {}
    labels = config.get("Labels") or {}
    missing = [n for n in LABELS if labels.get(f"org.opencontainers.image.{n}") in (None, "", "unknown")]
    check("labels", meta, not missing and labels.get("org.opencontainers.image.version") == VERSION)

    done = run("id", "-u")
    check("user", done, done.returncode == 0 and done.stdout.strip() == str(UID))
    done = run("sh", "-c", "command -v gcc cc make pip pip3; true")
    check("no_build_tools", done, done.returncode == 0 and not done.stdout.strip())
    done = run("headron", "--version")
    check("version", done, done.returncode == 0 and done.stdout.strip() == f"headron {VERSION}")
    done = run("headron", "--where")
    check("tree", done, done.returncode == 0 and TREE in done.stdout and "sha256-checked and locked" in done.stdout)
    done = run("headron", "doctor")
    check("doctor", done, done.returncode == 0 and "0 required missing" in done.stdout)
    done = run("headron", "route", "app.py")
    check("route", done, done.returncode == 0 and "language/domain: python" in done.stdout)
    done = run("headron", "gate", "app.py")
    check("gate", done, done.returncode == 0 and "formatter: ruff format --check app.py" in done.stdout)
    done = run("git", "-C", "/work", "rev-parse", "HEAD")
    check("git", done, done.returncode == 0 and done.stdout.strip() == head)
    done = run("git", "-C", "/elsewhere", "rev-parse", "HEAD", at="/elsewhere")
    check("foreign_mount_refused", done, done.returncode != 0 and "dubious ownership" in done.stderr)

    ask = {"jsonrpc": "2.0", "id": 1, "method": "initialize"}
    ask["params"] = {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "t", "version": "0"}}
    done = run("headron-mcp", stdin=json.dumps(ask) + "\n")
    try:
        reply = json.loads(done.stdout.splitlines()[0])
        served = reply["id"] == 1 and bool(reply["result"]["serverInfo"]["name"])
    except (ValueError, KeyError, IndexError, TypeError):
        served = False
    check("mcp_initialize", done, done.returncode == 0 and served)
    took, done = stopped(platform, "--entrypoint", "headron-mcp", image)
    check("stop", done, "exit 143" in done.stdout and took < 10)
    return out


# name -> (the check that must fail, what it must say, the Dockerfile lines that break the image)
MUTANTS = {
    "root_user": ("user", "0", "USER 0:0"),
    "no_release_tree": ("tree", "cannot download", f"USER 0\nRUN rm -rf {TREE}\nUSER {UID}"),
    "edited_release_tree": (
        "tree",
        "changed after download",
        f"USER 0\nRUN chmod u+w {TREE}/VERSION && echo >> {TREE}/VERSION\nUSER {UID}",
    ),
    "no_git": ("git", "git", "USER 0\nRUN rm -f /usr/bin/git\nUSER " + str(UID)),
    "no_safe_directory": (
        "git",
        "dubious ownership",
        f"USER 0\nRUN git config --system --unset-all safe.directory\nUSER {UID}",
    ),
    "wildcard_safe_directory": (
        "foreign_mount_refused",
        "",
        f"USER 0\nRUN git config --system --add safe.directory '*'\nUSER {UID}",
    ),
    "ignored_stop": (
        "stop",
        "exit 137",
        "USER 0\nRUN sed -i 's/os.getpid() == 1/False/' /opt/headron/lib/python3*/site-packages/atlas_cli.py\n"
        f"USER {UID}",
    ),
}


def mutants(image: str, platform: str, repo: Path, head: str) -> int:
    survived = 0
    for name, (target, says, lines) in MUTANTS.items():
        tag = f"headron-oci-mutant-{name.replace('_', '-')}-{uuid.uuid4().hex[:8]}"
        with tempfile.TemporaryDirectory() as empty:
            flags = ["--platform", platform] if platform else []
            built = docker(
                "build", *flags, "--tag", tag, "--file", "-", empty, stdin=f"FROM {image}\n{lines}\n", timeout=600
            )
        if built.returncode:
            print(f"SURVIVED {name}: the mutant did not build\n{built.stderr[-800:]}")
            survived += 1
            continue
        try:
            passed, code, said = checks(tag, platform, repo, head)[target]
        finally:
            docker("image", "rm", tag)
        caught = not passed and says in said
        survived += not caught
        print(f"{'CAUGHT  ' if caught else 'SURVIVED'} {name}: check {target} exit {code}")
    return survived


def tree_checks(image: str, platform: str, repo: Path, tree: Path) -> dict[str, tuple[bool, int, str]]:
    """What the checkout at `tree` does inside the image, over repositories the container may only read."""
    mounts = ["--mount", f"type=bind,source={tree},target=/headron,readonly", "--env", "HEADRON_ROOT=/headron"]
    flags = ["--rm", "--network", "none", "--read-only", "--cap-drop", "ALL", "--tmpfs", "/tmp"]
    flags += ["--platform", platform] if platform else []
    out: dict[str, tuple[bool, int, str]] = {}

    def check(name: str, at: Path, args: list[str], code: int, says: str) -> None:
        work = ["--mount", f"type=bind,source={at},target=/work,readonly"]
        done = docker("run", *flags, *mounts, *work, image, *args)
        said = (done.stdout + done.stderr).strip()
        out[name] = (done.returncode == code and says in said and "Traceback" not in said, done.returncode, said)

    check("tree_is_the_checkout", repo, ["--where"], 0, "/headron")
    check("read_only_verify", repo, ["verify", "--plain", "--base", "HEAD"], 2, "not recorded: ")
    check("run_keeps_exit_code", repo, ["run", "--", "sh", "-c", "exit 7"], 7, "")
    with tempfile.TemporaryDirectory(prefix="headron-oci-") as held:
        lone = Path(held).resolve() / "lone"
        git = ["git", "-C", str(repo), "worktree", "add", "-q", "--detach", str(lone)]
        subprocess.run(git, check=True, timeout=30)
        lone.parent.chmod(0o755)
        check("lone_worktree_refused", lone, ["verify", "--plain"], 2, "fatal: not a git repository")
        subprocess.run(["git", "-C", str(repo), "worktree", "remove", "--force", str(lone)], check=True, timeout=30)
    work = ["--mount", f"type=bind,source={repo},target=/work,readonly", image, "run", "--", "sleep", "60"]
    # alone it is process 1; an agent's container has a terminal; under --init another process is first
    for name, flag in (("run_stops", []), ("run_stops_at_a_terminal", ["--tty"]), ("run_stops_under_init", ["--init"])):
        took, done = stopped(platform, *flag, *mounts, *work)
        out[name] = ("exit 143" in done.stdout and took < 10, done.returncode, (done.stdout + done.stderr).strip())
    return out


def main() -> int:
    ask = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    ask.add_argument("--image", required=True, help="tag of an image already built")
    ask.add_argument("--platform", default="", help="for example linux/arm64")
    ask.add_argument("--mutants", action="store_true", help="also break the image and require each break to fail")
    ask.add_argument("--tree", type=Path, help="a checkout whose code to run inside the image as well")
    args = ask.parse_args()
    if why := unusable():
        print(f"NOT RUN: {why}")
        return NOT_RUN
    if docker("image", "inspect", args.image).returncode:
        print(f"FAIL: no local image {args.image}")
        return 1
    with tempfile.TemporaryDirectory(prefix="headron-oci-") as held:
        repo = Path(held).resolve()
        head = fixture(repo)
        results = checks(args.image, args.platform, repo, head)
        if args.tree:
            results |= tree_checks(args.image, args.platform, repo, args.tree.resolve())
        for name, (passed, code, said) in results.items():
            print(f"{'PASS' if passed else 'FAIL'} {name}: exit {code}")
            if not passed:
                print(said[-800:])
        failed = sum(not passed for passed, _, _ in results.values())
        print(f"{len(results) - failed}/{len(results)} checks passed")
        if failed:  # a mutant scored on a broken image proves nothing
            return 1
        if args.mutants:
            survived = mutants(args.image, args.platform, repo, head)
            print(f"{len(MUTANTS) - survived}/{len(MUTANTS)} mutants caught")
            return int(survived > 0)
    return 0


if __name__ == "__main__":
    sys.exit(main())
