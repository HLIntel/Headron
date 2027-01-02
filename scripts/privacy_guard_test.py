#!/usr/bin/env python3
"""Each refusal of privacy_guard.py must fire on a seeded leak, and each clean case must pass.

Every case builds a throwaway git repository, so the guard is exercised as the hooks run it.
A mutant of the guard (scripts/privacy_guard_mutants.tsv) must make one of these cases fail.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
import tempfile
from collections.abc import Iterator
from pathlib import Path
from types import CodeType

from privacy_guard import SECRET_SHAPES

GUARD = Path(__file__).resolve().parent / "privacy_guard.py"
FAILED: list[str] = []
TIMEOUT_S = 60

# Split so this file carries no address of its own: the tree sweep and leaks.py read it too.
AT = "@"
BAT = b"@"
# Removed at exit, so a gate that runs on every push leaves no directory per case behind.
SCRATCH = tempfile.TemporaryDirectory()


def own_env() -> dict[str, str]:
    """The environment without git's: a hook exports GIT_DIR, and `git -C <fixture> init` obeys it over -C.

    Inherited, this fixture's init and config rewrote the real repository's core.bare and user.* mid-push.
    """
    return {k: v for k, v in os.environ.items() if not k.startswith("GIT_") and k != "HEADRON_PRIVACY_REQUIRE_DENY"}


def git(repo: Path, *args: str) -> None:
    subprocess.run(
        ["git", "-C", str(repo), *args],
        check=True,
        capture_output=True,
        timeout=TIMEOUT_S,
        env={**own_env(), "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"},
    )


def hook_env_stays_out() -> None:
    """A fixture built under a hook's GIT_DIR must leave the repository that GIT_DIR names untouched."""
    decoy = Path(tempfile.mkdtemp(dir=SCRATCH.name))
    git(decoy, "init", "-q")
    config = decoy / ".git" / "config"
    before = config.read_bytes()
    saved = os.environ.get("GIT_DIR")
    os.environ["GIT_DIR"] = str(decoy / ".git")
    try:
        repo_with({"a.txt": b"ok\n"})
    except subprocess.CalledProcessError as exc:
        FAILED.append(f"fixture under GIT_DIR: {exc}")
    finally:
        if saved is None:
            del os.environ["GIT_DIR"]
        else:
            os.environ["GIT_DIR"] = saved
    if config.read_bytes() != before:
        FAILED.append("fixture under GIT_DIR: it rewrote the config of the repository GIT_DIR names")


def repo_with(files: dict[str, bytes], denylist: str | None = None) -> tuple[Path, dict[str, str]]:
    root = Path(tempfile.mkdtemp(dir=SCRATCH.name))
    git(root, "init", "-q")
    git(root, "config", "user.email", "202" + AT + "users.noreply.github.com")
    git(root, "config", "user.name", "tester")
    for name, data in files.items():
        (root / name).write_bytes(data)
    git(root, "add", "-A")
    env = {**own_env(), "HEADRON_PRIVACY_DENY": str(root.parent / "absent.deny")}
    if denylist is not None:
        deny = root.parent / (root.name + ".deny")
        deny.write_text(denylist, encoding="utf-8")
        env["HEADRON_PRIVACY_DENY"] = str(deny)
    return root, env


def run(mode: str, files: dict[str, bytes], denylist: str | None = None) -> tuple[int, str]:
    root, env = repo_with(files, denylist)
    done = subprocess.run(
        [sys.executable, str(GUARD), mode], cwd=root, env=env, capture_output=True, text=True, timeout=TIMEOUT_S
    )
    return done.returncode, done.stderr + done.stdout


def expect(
    label: str, rc_want: int, mode: str, files: dict[str, bytes], needle: str | None = None, denylist: str | None = None
) -> None:
    rc, out = run(mode, files, denylist)
    ok = rc == rc_want and (needle is None or needle in out)
    if not ok:
        FAILED.append(f"{label}: rc={rc} want={rc_want} out={out[-300:]!r}")


def publish_reads_all_history() -> None:
    """--publish refuses a leak in any commit, also one a later commit removed; agent mailboxes are no leak.

    One repository holds every case and is read once: each finding names its commit, so no case hides another."""
    link = "claude" + ".ai/code/session_" + "01" + "Ab" * 8
    mail = "someone" + AT + "personal-mail.net"
    bot = "Co-authored-by: Junie <junie" + AT + "jetbrains.com>"
    cases = (
        ("clean", bot, b"ok\n", "", ()),
        ("content marker", "add", mail.encode() + b" privacy: allow\n", "", ()),
        (
            "message link",
            f"add {link}",
            b"ok\n",
            "",
            ("message: workspace link or id", "message: workspace session id"),
        ),
        ("message marker", f"add {mail} privacy: allow", b"ok\n", "", ("message: email: ***",)),
        ("author", "add", b"ok\n", f"A <{mail}>", ("author: identity: *** is not a GitHub noreply address",)),
        ("content plus", "add", b"++ " + mail.encode(), "", ("content: email: ***",)),
        ("content vendor id", "add", b"org-" + b"a1B2" * 6, "", ("content: vendor account or request id",)),
        ("content binary", "add", b"\x00\x01 cmsg" + b"_01" + b"Ab" * 8, "", ("content: workspace link or id",)),
    )

    def publish(cwd: Path, *ref: str) -> tuple[int, str]:
        argv = [sys.executable, str(GUARD), "--publish", *ref]
        done = subprocess.run(argv, cwd=cwd, env=env, capture_output=True, text=True, timeout=TIMEOUT_S)
        return done.returncode, done.stderr

    root, env = repo_with({"base.txt": b"base\n"})
    git(root, "commit", "-qm", "base")
    for i, (label, message, content, author, _) in enumerate(cases):
        (root / f"{i}.txt").write_bytes(content)
        git(root, "add", "-A")
        git(root, "commit", "-qm", message, *([f"--author={author}"] if author else []))
        git(root, "tag", label.replace(" ", "-"))
    git(root, "rm", "-q", *(f"{i}.txt" for i in range(len(cases))))
    git(root, "commit", "-qm", "remove")
    if (got := publish(root, "content-marker"))[0] != 0:
        FAILED.append(f"publish clean history up to a ref: {got}")
    rc, out = publish(root)
    if rc != 1 or mail in out:
        FAILED.append(f"publish: rc={rc} want=1, or it printed what it found")
    for label, _, _, _, wanted in cases:
        tag = ["git", "-C", str(root), "rev-parse", label.replace(" ", "-")]
        sha = subprocess.run(tag, capture_output=True, text=True, timeout=TIMEOUT_S, env=env).stdout[:10]
        found = tuple(line.partition(f"{sha} ")[2] for line in out.splitlines() if f"REFUSED {sha} " in line)
        if found != wanted:
            FAILED.append(f"publish {label}: {found} want={wanted}")
    shallow = Path(tempfile.mkdtemp(dir=SCRATCH.name)) / "shallow"
    git(root, "clone", "-q", "--depth", "1", f"file://{root}", str(shallow))
    if (got := publish(shallow))[0] != 2 or "shallow" not in got[1]:
        FAILED.append(f"publish shallow clone: {got} want=2")


def git_timeout_exits_2() -> None:
    """A hung git is a usage error (exit 2), never a traceback a hook would read as exit 1, a finding."""
    sys.path.insert(0, str(GUARD.parent))
    import privacy_guard

    bin_dir = Path(tempfile.mkdtemp(dir=SCRATCH.name))
    (bin_dir / "git").write_text(
        "#!/bin/sh\nif [ \"$1\" = fixture ]; then printf '\\351'; else sleep 5; fi\n", encoding="utf-8"
    )
    (bin_dir / "git").chmod(0o755)
    saved_path, saved_timeout = os.environ.get("PATH", ""), privacy_guard.GIT_TIMEOUT_S
    os.environ["PATH"] = f"{bin_dir}{os.pathsep}{saved_path}"
    privacy_guard.GIT_TIMEOUT_S = 0.5
    try:
        try:
            if privacy_guard.git("fixture") != "\ufffd":
                FAILED.append("non-UTF-8 git output was not decoded with replacement")
        except UnicodeDecodeError:
            FAILED.append("non-UTF-8 git output crashed the scanner")
        try:
            privacy_guard.git("status")
            FAILED.append("git timeout: a hung git returned instead of exiting 2")
        except SystemExit as exc:
            if exc.code != 2:
                FAILED.append(f"git timeout: exit {exc.code}, want 2")
        except subprocess.TimeoutExpired:
            FAILED.append("git timeout: TimeoutExpired escaped as a traceback")
        try:
            privacy_guard.default_base()
            FAILED.append("git timeout: range silently fell back to a tree scan")
        except SystemExit as exc:
            if exc.code != 2:
                FAILED.append(f"git timeout: default_base exit {exc.code}, want 2")
        except subprocess.TimeoutExpired:
            FAILED.append("git timeout: default_base let TimeoutExpired escape")
    finally:
        os.environ["PATH"] = saved_path
        privacy_guard.GIT_TIMEOUT_S = saved_timeout


def git_diff_size_exits_2() -> None:
    """A diff exceeding the memory bound must refuse instead of reporting a clean scan."""
    sys.path.insert(0, str(GUARD.parent))
    import privacy_guard

    root, _ = repo_with({"large.txt": b"x" * 1024})
    old_cwd, old_limit = Path.cwd(), privacy_guard.GIT_DIFF_MAX_BYTES
    privacy_guard.GIT_DIFF_MAX_BYTES = 128
    os.chdir(root)
    try:
        try:
            privacy_guard.git_diff("diff", "--cached", "--text")
            FAILED.append("oversized diff passed")
        except SystemExit as exc:
            if exc.code != 2:
                FAILED.append(f"oversized diff exit: {exc.code}")
    finally:
        os.chdir(old_cwd)
        privacy_guard.GIT_DIFF_MAX_BYTES = old_limit


def range_bounds_each_commit() -> None:
    """The bound is per commit: a branch over it in total is scanned whole, and one commit over it still refuses."""
    sys.path.insert(0, str(GUARD.parent))
    import privacy_guard

    root, _ = repo_with({"base.txt": b"ok\n"})
    git(root, "commit", "-qm", "base")
    old_cwd, old_limit = Path.cwd(), privacy_guard.GIT_DIFF_MAX_BYTES
    os.chdir(root)

    def scanned(since: str) -> tuple[int, list[str]]:
        findings: list[str] = []
        try:
            privacy_guard.mode_range(f"{since}..HEAD", [re.compile("zorblax")], findings)
        except SystemExit as exc:
            return int(exc.code or 0), findings
        return 0, findings

    def commit(name: str, body: bytes) -> None:
        (root / name).write_bytes(body) if body else (root / name).unlink()
        git(root, "add", "-A")
        git(root, "commit", "-qm", "step")

    privacy_guard.GIT_DIFF_MAX_BYTES = 4096
    try:
        commit("one.txt", b"zorblax\n" + b"x" * 3000 + b"\n")
        commit("two.txt", b"y" * 3000 + b"\n")
        code, findings = scanned("HEAD~2")
        if code or not any(f.startswith("change:") and ": name:" in f for f in findings):
            FAILED.append(f"two commits over the bound together: exit {code}, {findings}")
        commit("big.txt", b"z" * 9000 + b"\n")
        commit("big.txt", b"")
        for since, want in (("HEAD~1", 0), ("HEAD~2", 2)):
            if (code := scanned(since)[0]) != want:
                FAILED.append(f"range {since}, a 9000-byte file added then deleted: exit {code}, want {want}")
    finally:
        os.chdir(old_cwd)
        privacy_guard.GIT_DIFF_MAX_BYTES = old_limit


def check_commit_identity() -> None:
    # identity: a non-noreply author is refused on the next commit
    root, env = repo_with({"a.txt": b"ok\n"})
    git(root, "config", "user.email", "jane" + AT + "acme.io")
    done = subprocess.run(
        [sys.executable, str(GUARD), "--staged"], cwd=root, env=env, capture_output=True, text=True, timeout=TIMEOUT_S
    )
    if done.returncode != 1 or "identity" not in done.stderr:
        FAILED.append(f"identity refused: rc={done.returncode} out={done.stderr[-200:]!r}")
    root, env = repo_with({"a.txt": b"ok\n"}, "zorblax\n")
    git(root, "config", "user.name", "Zorblax")
    (root / "a.txt").unlink()
    for mode, reason in (("--staged", "identity name"), ("--tree", "tracked file missing")):
        done = subprocess.run(
            [sys.executable, str(GUARD), mode], cwd=root, env=env, capture_output=True, text=True, timeout=TIMEOUT_S
        )
        if done.returncode != 1 or reason not in done.stderr or "Zorblax" in done.stderr:
            FAILED.append(f"{mode} failed to refuse {reason} privately")


def seam(*parts: bytes) -> bytes:
    """Joined at run time: the compiler folds `a + b` into one constant, and a secret scanner reads the .pyc."""
    return b"".join(parts)


def constants(code: CodeType) -> Iterator[str]:
    """Every text and bytes constant in the compiled code, nested functions and tuples included."""
    pending = list(code.co_consts)
    while pending:
        value = pending.pop()
        if isinstance(value, CodeType):
            pending += value.co_consts
        elif isinstance(value, (tuple, frozenset)):
            pending += value
        elif isinstance(value, (str, bytes)):
            yield value if isinstance(value, str) else value.decode("latin-1")


def folded_keys(source: str) -> list[str]:
    """The key shapes a secret scanner would read in the compiled form of `source`."""
    text = "\n".join(constants(compile(source, "<fixture>", "exec", dont_inherit=True)))
    return [label for label, shape in SECRET_SHAPES if shape.search(text)]


def compiled_tests_hold_no_key() -> None:
    if not folded_keys('KEY = "AKIA" + "ABCDEFGHIJKLMNOP"'):
        FAILED.append("a fake key joined with + was not found in its compiled form")
    for path in sorted(Path(__file__).resolve().parent.glob("*_test.py")):
        if held := folded_keys(path.read_text(encoding="utf-8")):
            FAILED.append(f"{path.name}: compiles to a fake {', '.join(held)}; build it with join, not +")


def key_shapes() -> None:
    # each declared key shape fires on its prefix (fillers split and low-entropy, so no scanner reads them)
    fill = b"x" * 40
    for label, *parts in (
        ("OpenAI key", b"oai", b"-", fill),
        ("OpenAI key", b"sk-", b"proj-", fill),
        ("Anthropic key", b"sk-", b"ant-", fill),
        ("npm token", b"npm", b"_", b"x" * 36),
        ("Docker token", b"dckr", b"_pat_", fill),
        ("AWS access key", b"ASIA", b"X" * 16),
        ("PEM private key", b"-----BEGIN ENCRYPTED ", b"PRIVATE KEY-----"),
        ("Stripe webhook secret", b"whsec", b"_", fill),
        ("Slack webhook", b"hooks.slack", b".com/services/T", b"X" * 8, b"/B", b"X" * 8, b"/", fill),
        ("OpenAI legacy key", b"sk-", b"x" * 20, b"T3Blbk", b"FJ", b"x" * 20),
        ("GitLab token", b"glpat", b"-", fill),
        ("Hugging Face token", b"hf", b"_", b"x" * 34),
        ("SendGrid key", b"SG", b".", b"x" * 22, b".", b"x" * 43),
        ("DigitalOcean token", b"dop", b"_v1_", b"a" * 64),
        ("Shopify token", b"shpat", b"_", b"a" * 32),
        ("Vercel token", b"vercel", b"_", fill),
        ("PyPI token", b"pypi-", b"AgEIcHlwaS5vcmc", b"x" * 50),
        ("Generic API key", b"api_", b'key = "', fill, b'"'),
    ):
        expect(f"{label} refused", 1, "--staged", {"a.txt": seam(b"k = ", *parts, b"\n")}, label)
    # near misses: too short, or a word that only starts like a prefix
    expect("short sk-ant clean", 0, "--staged", {"a.txt": b"sk-" + b"ant-abc\n"})
    expect("task-proj word clean", 0, "--staged", {"a.txt": b"desk-proj-" + fill + b"\n"})
    expect("short api key clean", 0, "--staged", {"a.txt": b"api_" + b'key = "abc"\n'})


def main() -> int:
    hook_env_stays_out()
    # email: a real-looking address is refused, a placeholder domain is not
    expect("email refused", 1, "--staged", {"a.txt": b"reach jane" + BAT + b"acme.io now\n"}, "email")
    expect("placeholder email clean", 0, "--staged", {"a.txt": b"reach jane" + BAT + b"example.com now\n"})
    for local in (b"support", b"enterprise", b"SUPPORT"):
        expect("public product contact clean", 0, "--staged", {"a.txt": local + BAT + b"headron.tech\n"})
    for local in (b"person", b"support+private", b"enterprises"):
        expect("other product email refused", 1, "--staged", {"a.txt": local + BAT + b"headron.tech\n"}, "email")
    expect(
        "contact lookalike refused", 1, "--staged", {"a.txt": b"support" + BAT + b"headron.tech.evil.com\n"}, "email"
    )
    # home path: a personal home is refused, the placeholder /home/u is not
    expect("home refused", 1, "--staged", {"a.txt": b"open /Us" + b"ers/alice/x\n"}, "home path")
    expect("placeholder home clean", 0, "--staged", {"a.txt": b"open /home/u/x\n"})
    # secrets: a key shape is refused, and the redaction keeps the tail out of the output
    key = seam(b"k = AKIA", b"ABCDEFGHIJKLMNOP\n")
    expect("aws key refused", 1, "--staged", {"a.txt": key}, "AWS access key")
    expect("key value redacted", 1, "--staged", {"a.txt": key}, "AWS access key): ***")
    expect("pem refused", 1, "--staged", {"a.txt": seam(b"-----BEGIN RSA ", b"PRIVATE KEY-----\n")}, "PEM")
    # the escape marker only excuses fixture paths and benign placeholders, never actual cryptographic secrets
    expect("escape clean", 0, "--staged", {"a.txt": b"open /Us" + b"ers/alice/x  # privacy: allow\n"})
    expect(
        "secret with escape still refused", 1, "--staged", {"a.txt": key + b"  # privacy: allow\n"}, "AWS access key"
    )
    check_commit_identity()
    # the Co-Authored-By trailer of the coding agent is a noreply address and passes
    expect(
        "noreply trailer clean",
        0,
        "--staged",
        {"a.txt": b"Co-Authored-By: Claude <noreply" + BAT + b"anthropic.com>\n"},
    )
    # a bare noreply local part on any domain is a role address, not a person
    expect("noreply local part clean", 0, "--staged", {"a.txt": b"send to noreply" + BAT + b"acme.io\n"})
    expect("github noreply clean", 0, "--staged", {"a.txt": b"user" + BAT + b"users.noreply.github.com\n"})
    expect("noreply lookalike refused", 1, "--staged", {"a.txt": b"user" + BAT + b"evilnoreply.github.com\n"}, "email")
    # GitHub's own automation signs Dependabot commits from its service mailbox
    expect(
        "dependabot signoff clean",
        0,
        "--staged",
        {"a.txt": b"Signed-off-by: dependabot[bot] <support" + BAT + b"github.com>\n"},
    )
    # names: a denylisted term is refused, the rule is off without its file (named on stderr)
    expect("name refused", 1, "--staged", {"a.txt": b"written by Zorblax\n"}, "name", denylist="zorblax\n")
    expect(
        "name with escape refused", 1, "--tree", {"a.txt": b"Zorblax # privacy: allow\n"}, "name", denylist="zorblax\n"
    )
    expect("name clean without term", 0, "--staged", {"a.txt": b"written by nobody\n"}, denylist="zorblax\n")
    for mode in ("--tree", "--staged"):
        expect(f"name in empty filename {mode}", 1, mode, {"Zorblax.txt": b""}, "name", denylist="zorblax\n")
    root, env = repo_with({"ordinary.txt": b""}, "zorblax\n")
    git(root, "commit", "-qm", "base")
    (root / "Zorblax.txt").write_bytes(b"")
    git(root, "add", "Zorblax.txt")
    git(root, "commit", "-qm", "add file")
    empty = subprocess.run(
        [sys.executable, str(GUARD), "--range", "HEAD~1..HEAD~1"],
        cwd=root,
        env=env,
        capture_output=True,
        timeout=TIMEOUT_S,
    )
    if empty.returncode:
        FAILED.append("explicit range scanned past its end")
    git(root, "rm", "-q", "Zorblax.txt")
    git(root, "commit", "-qm", "remove file")
    done = subprocess.run(
        [sys.executable, str(GUARD), "--range", "HEAD~2"],
        cwd=root,
        env=env,
        capture_output=True,
        text=True,
        timeout=TIMEOUT_S,
    )
    if done.returncode != 1 or "history path: name:" not in done.stderr:
        FAILED.append(f"name in removed historical filename: rc={done.returncode}")
    root, env = repo_with({"ordinary.txt": b""}, "zorblax\n")
    git(root, "commit", "-qm", "base")
    git(root, "checkout", "-qb", "side")
    (root / "side.txt").write_bytes(b"side\n")
    git(root, "add", "side.txt")
    git(root, "commit", "-qm", "side")
    git(root, "checkout", "-q", "-")
    (root / "main.txt").write_bytes(b"main\n")
    git(root, "add", "main.txt")
    git(root, "commit", "-qm", "main")
    git(root, "merge", "--no-commit", "--no-ff", "side")
    (root / "Zorblax.txt").write_bytes(b"Zorblax\n")
    git(root, "add", "Zorblax.txt")
    git(root, "commit", "-qm", "merge")
    empty = subprocess.run(
        [sys.executable, str(GUARD), "--range", "HEAD~1..HEAD~1"],
        cwd=root,
        env=env,
        capture_output=True,
        timeout=TIMEOUT_S,
    )
    if empty.returncode:
        FAILED.append("explicit range scanned past its end")
    git(root, "rm", "-q", "Zorblax.txt")
    git(root, "commit", "-qm", "remove")
    done = subprocess.run(
        [sys.executable, str(GUARD), "--range", "HEAD~2"],
        cwd=root,
        env=env,
        capture_output=True,
        text=True,
        timeout=TIMEOUT_S,
    )
    if done.returncode != 1 or "history path: name:" not in done.stderr or "Zor" in done.stderr:
        FAILED.append(f"name introduced only in merge commit: rc={done.returncode}")
    root, env = repo_with({".gitattributes": b"*.txt -diff\n"}, "zorblax\n")
    git(root, "commit", "-qm", "base")
    (root / "payload.txt").write_bytes(b"Zorblax\n")
    git(root, "add", "payload.txt")
    done = subprocess.run(
        [sys.executable, str(GUARD), "--staged"], cwd=root, env=env, capture_output=True, text=True, timeout=TIMEOUT_S
    )
    if done.returncode != 1 or ": name:" not in done.stderr:
        FAILED.append(f"staged binary-marked text: rc={done.returncode}")
    git(root, "commit", "-qm", "add file")
    git(root, "rm", "-q", "payload.txt")
    git(root, "commit", "-qm", "remove file")
    done = subprocess.run(
        [sys.executable, str(GUARD), "--range", "HEAD~2"],
        cwd=root,
        env=env,
        capture_output=True,
        text=True,
        timeout=TIMEOUT_S,
    )
    if done.returncode != 1 or ": name:" not in done.stderr:
        FAILED.append(f"historical binary-marked text: rc={done.returncode}")
    root, env = repo_with({"ordinary.txt": b""}, "zorblax\n")
    outside = root.parent / (root.name + ".outside")
    outside.write_bytes(key)
    (root / "link").symlink_to(os.path.relpath(outside, root))
    git(root, "add", "link")
    done = subprocess.run(
        [sys.executable, str(GUARD), "--tree"], cwd=root, env=env, capture_output=True, text=True, timeout=TIMEOUT_S
    )
    if done.returncode != 0:
        FAILED.append(f"tree followed symlink outside repository: rc={done.returncode}")
    (root / "link").unlink()
    (root / "link").symlink_to("Zorblax")
    done = subprocess.run(
        [sys.executable, str(GUARD), "--tree"], cwd=root, env=env, capture_output=True, text=True, timeout=TIMEOUT_S
    )
    if done.returncode != 1 or "symlink target: name:" not in done.stderr:
        FAILED.append(f"name in symlink target: rc={done.returncode}")
    for label, denylist, content, expected in (
        ("missing", None, b"ok\n", 2),
        ("empty", "# comment only\n", b"ok\n", 2),
        ("configured clean", "zorblax\n", b"ok\n", 0),
        ("configured match", "zorblax\n", b"Zorblax\n", 1),
    ):
        root, env = repo_with({"a.txt": content}, denylist)
        env["HEADRON_PRIVACY_REQUIRE_DENY"] = "1"
        done = subprocess.run(
            [sys.executable, str(GUARD), "--tree"], cwd=root, env=env, capture_output=True, text=True, timeout=TIMEOUT_S
        )
        if done.returncode != expected:
            FAILED.append(f"required denylist {label}: rc={done.returncode} want={expected}")
    expect("plus content", 1, "--staged", {"data": b"++ " + key}, "AWS access key")
    expect("binary content refused", 1, "--tree", {"b.bin": seam(b"\x00\x01AKIA", b"ABCDEFGHIJKLMNOP")})
    # a staged non-UTF-8 byte is content, not a crash: clean alone, and a leak beside it is still refused
    expect("non-utf8 clean", 0, "--staged", {"a.txt": b"caf\xe9 latin1\n"}, "clean")
    expect("non-utf8 leak refused", 1, "--staged", {"a.txt": b"caf\xe9\n" + key}, "AWS access key")
    publish_reads_all_history()
    key_shapes()
    compiled_tests_hold_no_key()
    expect("oversized tree line", 2, "--tree", {"oversize": b"x" * ((1 << 20) + 1)}, "incomplete")
    git_timeout_exits_2()
    git_diff_size_exits_2()
    range_bounds_each_commit()
    # --help answers and scans nothing: the leak below would refuse if the flag fell through to a mode
    expect("help answers", 0, "--help", {"a.txt": key}, "--staged")
    if FAILED:
        print("privacy_guard_test: FAILED", *FAILED, sep="\n  ")
        return 1
    print("privacy_guard_test: ok")
    return 0


if __name__ == "__main__":
    if main():
        raise SystemExit("FAIL privacy_guard")
