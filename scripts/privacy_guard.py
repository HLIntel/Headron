#!/usr/bin/env python3
"""Refuse personal data and secrets before they reach a commit, a push, or the shared history.

WHY (contract 3.61.0). The history of this repository carried personal email addresses, a personal name
and home-directory paths from the machine's own git identity, and a third party's name in messages
and filenames. Nothing refused them: the identity came from a global git config, and no rule read
the text. The rewrite that removed them changed every commit hash after it. This guard is the rule
that reads the text, so the leak is refused where it is made.

MODES
  --staged        added lines in the index, and the identity the next commit will carry
  --range A..B    author and committer, message, and added lines of every commit in A..B
                  (no argument: A is the merge-base of origin/main and HEAD)
  --tree          tracked paths, symlink targets and readable content, including binary-marked files
  --publish [REF] every commit REF reaches (default HEAD), at the bar for a repository about to become public:
                  the --range rules, and links or ids of the private workspace a commit was made in

RULES (findings omit filenames and redact matched values)
  identity  an author or committer email that is not a GitHub noreply address
  email     an email address outside the placeholder domains and noreply addresses
  home      a /Users/<name> or /home/<name> path outside the placeholder names
  secret    a key shape: AWS, GitHub, GitLab, Stripe, Slack, Google, Clerk, OpenAI, Anthropic,
            Hugging Face, npm, PyPI, Docker, Vercel, SendGrid, DigitalOcean, Shopify, generic API keys, or a PEM private key
  name      a term from the personal denylist (see DENYLIST below)

ESCAPE. A line that carries the marker `privacy: allow` excuses benign fixture paths and placeholder
text in tests. It NEVER excuses personal denylist terms or cryptographic secrets, which are always refused.

DENYLIST. The personal terms are NEVER written into this repository, because a list of them is
itself the leak. They live in the file named by $HEADRON_PRIVACY_DENY, or else
~/.config/headron/privacy-deny.txt: one term per line, `#` for comments. When that file is missing
the name rule is off, and the guard says so on stderr. Set HEADRON_PRIVACY_REQUIRE_DENY=1 to
fail closed when the denylist is missing or contains no terms. The other rules always run.

Exit 0 is clean. Exit 1 names every finding. Exit 2 is a usage or git error.

See also: leaks.py (commit-time leak detection), atlascore.py (shared git_run and ls_files).
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
import threading
import time
from pathlib import Path

from atlascore import git_run, ls_files, text_of
from leaks import PATTERNS

PLACEHOLDER_EMAIL_DOMAINS = {
    "example.com",
    "example.org",
    "example.net",
    "example.invalid",
    "example.test",
    "localhost",
}
PUBLIC_CONTACT_EMAILS = {local + "@" + "headron.tech" for local in ("support", "enterprise", "signin")}
# Mailboxes coding agents sign their own commits with: each names a product, never a person.
AGENT_EMAILS = {"@".join(pair) for pair in (("cursoragent", "cursor.com"), ("junie", "jetbrains.com"))}
PLACEHOLDER_HOMES = {"u", "user", "you", "example", "runner", "home", "name"}
ESCAPE = "privacy: allow"

SECRET_SHAPES = [
    ("AWS access key", re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b")),
    ("GitHub token", re.compile(r"\bgh[pousr]_[A-Za-z0-9]{36,}\b")),
    ("GitHub fine-grained token", re.compile(r"\bgithub_pat_[A-Za-z0-9_]{60,}\b")),
    ("Stripe key", re.compile(r"\b(?:sk|rk)_(?:live|test)_[0-9A-Za-z]{10,}\b")),
    ("Slack token", re.compile(r"\bxox[baprs]-[0-9A-Za-z-]{10,}\b")),
    ("Google API key", re.compile(r"\bAIza[0-9A-Za-z_-]{35}\b")),
    ("Clerk secret", re.compile(r"\bsk_(?:live|test)_[0-9A-Za-z]{20,}\b")),
    ("PEM private key", re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH |DSA |PGP |ENCRYPTED )?PRIVATE KEY")),
    ("OpenAI key", re.compile(r"\b(?:oai-|sk-(?:proj|svcacct|admin)-)[A-Za-z0-9_-]{20,}")),
    ("Anthropic key", re.compile(r"\bsk-ant-[A-Za-z0-9_-]{20,}")),
    ("Generic API key", re.compile(r"(?:api[_-]?key|apikey)\s*[=:]\s*['\"][A-Za-z0-9_\-]{20,}['\"]")),
    ("npm token", re.compile(r"\bnpm_[A-Za-z0-9]{36}\b")),
    ("PyPI token", re.compile(r"\bpypi-AgEIcHlwaS5vcmc[A-Za-z0-9_\-]{50,}\b")),
    ("Docker token", re.compile(r"\bdckr_pat_[A-Za-z0-9_-]{20,}")),
    ("Stripe webhook secret", re.compile(r"\bwhsec_[A-Za-z0-9+/]{32,}")),
    ("Slack webhook", re.compile(r"hooks\.slack\.com/services/T[A-Z0-9]{8,}/B[A-Z0-9]{8,}/[A-Za-z0-9]{20,}")),
    ("OpenAI legacy key", re.compile(r"\bsk-[A-Za-z0-9]{20}T3BlbkFJ[A-Za-z0-9]{20}\b")),
    ("GitLab token", re.compile(r"\bglpat-[A-Za-z0-9_-]{20,}")),
    ("Hugging Face token", re.compile(r"\bhf_[A-Za-z]{34}\b")),
    ("SendGrid key", re.compile(r"\bSG\.[A-Za-z0-9_-]{22}\.[A-Za-z0-9_-]{43}")),
    ("DigitalOcean token", re.compile(r"\bdo[opr]_v1_[a-f0-9]{64}\b")),
    ("Shopify token", re.compile(r"\bshp(?:at|ca|pa|ss)_[a-fA-F0-9]{32}\b")),
    ("Vercel token", re.compile(r"\bvercel_[A-Za-z0-9_]{20,}\b")),
]
EMAIL = re.compile(r"(?<![\w.+-])[A-Za-z0-9._%+-]{2,}@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}")
HOME = re.compile(r"/(?:Users|home)/([A-Za-z0-9._-]+)")


GIT_TIMEOUT_S = 60
TREE_MAX_BYTES = 256 << 20
LINE_MAX_BYTES = 1 << 20
GIT_DIFF_MAX_BYTES = 16 * 1024 * 1024


def git(*args: str, check: bool = True) -> str:
    """git through atlascore.git_run, decoded with replacement: a staged non-UTF-8 byte is content, not a crash.

    A hung git is a usage error (exit 2), never a traceback, which a hook would read as exit 1, a finding."""
    try:
        done = git_run(None, *args, errors="replace", timeout=GIT_TIMEOUT_S)
    except subprocess.TimeoutExpired:
        sys.stderr.write(f"privacy_guard: git {' '.join(args)} timed out after {GIT_TIMEOUT_S}s\n")
        raise SystemExit(2) from None
    if check and done.returncode != 0:
        sys.stderr.write(f"privacy_guard: git {' '.join(args)} failed: {done.stderr.strip()}\n")
        raise SystemExit(2)
    return done.stdout


def git_diff(*args: str) -> str:
    """Bound forced-text diffs in memory and time; incomplete scans refuse rather than pass."""
    proc = subprocess.Popen(["git", *args], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)  # noqa: S603, S607
    stream = proc.stdout
    assert stream is not None
    output: list[bytes] = []
    reader = threading.Thread(target=lambda: output.append(stream.read(GIT_DIFF_MAX_BYTES + 1)), daemon=True)
    start = time.monotonic()
    reader.start()
    reader.join(GIT_TIMEOUT_S)
    if reader.is_alive():
        proc.kill()
        reader.join(timeout=1)
        proc.wait()
        sys.stderr.write("privacy_guard: git diff timed out; range not checked\n")
        raise SystemExit(2)
    if not output or len(output[0]) > GIT_DIFF_MAX_BYTES:
        proc.kill()
        proc.wait()
        sys.stderr.write("privacy_guard: git diff exceeds size limit; scan not completed\n")
        raise SystemExit(2)
    try:
        rc = proc.wait(timeout=max(0.01, GIT_TIMEOUT_S - (time.monotonic() - start)))
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait()
        sys.stderr.write("privacy_guard: git diff timed out; range not checked\n")
        raise SystemExit(2) from None
    if rc:
        sys.stderr.write("privacy_guard: git diff failed; scan not completed\n")
        raise SystemExit(2)
    return output[0].decode("utf-8", "replace")


def redact(value: str) -> str:
    return "***"


def is_noreply(email: str) -> bool:
    local, _, domain = email.lower().partition("@")
    return (
        (domain == "noreply.github.com" or domain.endswith(".noreply.github.com"))
        or local == "noreply"
        or email.lower() in AGENT_EMAILS
        or domain in {"github.com", "anthropic.com", "cursor.com"}
        and (
            local.startswith("noreply")
            # GitHub's own automation signs Dependabot commits from its service
            # mailbox; it names a machine, never a person
            or (domain == "github.com" and local == "support")
        )
    )


def email_ok(email: str) -> bool:
    local, _, domain = email.lower().partition("@")
    return (
        is_noreply(email)
        or email.lower() in PUBLIC_CONTACT_EMAILS
        or domain in PLACEHOLDER_EMAIL_DOMAINS
        or domain.endswith(".invalid")
        or domain.endswith(".test")
    )


def load_denylist() -> list[re.Pattern[str]] | None:
    path = Path(os.environ.get("HEADRON_PRIVACY_DENY") or Path.home() / ".config/headron/privacy-deny.txt")
    if not path.is_file():
        return None
    terms = [t.strip() for t in text_of(path).splitlines() if t.strip() and not t.lstrip().startswith("#")]
    return [re.compile(r"(?<![A-Za-z0-9])" + re.escape(t) + r"(?![A-Za-z0-9])", re.IGNORECASE) for t in terms]


def scan_line(where: str, text: str, names: list[re.Pattern[str]] | None, findings: list[str]) -> None:
    # Secrets and denylisted terms cannot be escaped by an inline marker.
    for label, rx in SECRET_SHAPES:
        for m in rx.finditer(text):
            findings.append(f"{where}: secret ({label}): {redact(m.group(0))}")
    for rx in names or []:
        for m in rx.finditer(text):
            findings.append(f"{where}: name: {redact(m.group(0))}")
    if ESCAPE in text and where.startswith("change:"):
        return
    for m in EMAIL.finditer(text):
        if not email_ok(m.group(0)):
            findings.append(f"{where}: email: {redact(m.group(0))}")
    for m in HOME.finditer(text):
        if m.group(1).lower() not in PLACEHOLDER_HOMES:
            findings.append(f"{where}: home path: {redact(m.group(0))}")


def check_identity(where: str, ident: str, findings: list[str]) -> None:
    email = ident.strip()
    if "<" in email:
        email = email.split("<", 1)[1].split(">", 1)[0]
    if email and not is_noreply(email):
        findings.append(f"{where}: identity: {redact(email)} is not a GitHub noreply address")


def added_lines(diff: str):
    """Yield (line_no, text) for each added line of a unified diff with -U0."""
    line_no = 0
    for raw in diff.split("\n"):
        if raw.startswith("diff --git "):
            line_no = 0
        elif raw.startswith("@@"):
            m = re.search(r"\+(\d+)", raw)
            line_no = int(m.group(1)) if m else 0
        elif line_no and raw.startswith("+"):
            yield line_no, raw[1:]
            line_no += 1


def mode_staged(names: list[re.Pattern[str]] | None, findings: list[str]) -> None:
    for role in ("author", "committer"):
        ident = git("var", f"GIT_{role.upper()}_IDENT")
        check_identity(f"next commit {role}", ident, findings)
        scan_line("identity name", ident.partition("<")[0], names, findings)
    for path in git("diff", "--cached", "--name-only", "-z", "--diff-filter=ACMR").split("\0"):
        if path:
            scan_line("staged path", path, names, findings)
    diff = git_diff("diff", "--cached", "--text", "-U0", "--no-color", "--diff-filter=ACMR")
    for n, text in added_lines(diff):
        scan_line(f"change:{n}", text, names, findings)


def mode_range(span: str, names: list[re.Pattern[str]] | None, findings: list[str]) -> None:
    """Scan each commit on its own, so GIT_DIFF_MAX_BYTES bounds one commit's diff and not a whole branch's.

    As one block, images a merge shows again and bytes a commit deletes filled the bound, and the scan refused a clean
    branch. Only added lines are scanned, so `--irreversible-delete` leaves out nothing this reads."""
    fields, commits = "%H%x00%an%x00%ae%x00%cn%x00%ce%x00%B%x1e", list[str]()
    for record in git_diff("log", f"--format={fields}", "--no-color", span).split("\x1e"):
        if not record.strip():
            continue
        sha, an, ae, cn, ce, body = (record.lstrip("\n").split("\x00") + [""] * 6)[:6]
        commits.append(sha)
        check_identity(f"{sha[:7]} author", ae, findings)
        check_identity(f"{sha[:7]} committer", ce, findings)
        for field in (an, cn, *body.splitlines()):
            scan_line(f"{sha[:7]} metadata", field.replace(ESCAPE, ""), names, findings)
    for path in git_diff(
        "log", "--name-only", "-z", "--format=", "--no-renames", "--diff-merges=first-parent", span
    ).split("\0"):
        if path:
            scan_line("history path", path.lstrip("\n"), names, findings)
    shape = ("--text", "-U0", "--no-color", "--format=", "--irreversible-delete", "--diff-merges=first-parent")
    for sha in commits:
        for n, text in added_lines(git_diff("log", "-1", "-p", *shape, sha)):
            scan_line(f"change:{sha[:7]}:{n}", text, names, findings)


def mode_tree(names: list[re.Pattern[str]] | None, findings: list[str]) -> None:
    remaining = TREE_MAX_BYTES
    for path in ls_files(Path.cwd()):
        scan_line("tracked path", path, names, findings)
        if Path(path).is_symlink():
            scan_line("symlink target", os.readlink(path), names, findings)
            continue
        if not Path(path).is_file():
            findings.append("tracked file missing or not regular")
            continue
        budget = min(remaining, GIT_DIFF_MAX_BYTES)
        try:
            with Path(path).open("rb") as source:
                n = 0
                while raw := source.readline(min(budget, LINE_MAX_BYTES) + 1):
                    if len(raw) > min(budget, LINE_MAX_BYTES):
                        raise ValueError("size limit")
                    remaining -= len(raw)
                    budget -= len(raw)
                    for text in raw.decode("utf-8", "replace").splitlines():
                        n += 1
                        scan_line(f"change:{n}", text, names, findings)
                    if len(findings) > 1024:
                        raise ValueError("finding limit")
        except (OSError, ValueError):
            sys.stderr.write("privacy_guard: unreadable file or scan limit exceeded; tree incomplete\n")
            raise SystemExit(2) from None


def publish_shapes() -> list[tuple[str, re.Pattern[str]]]:
    """What a public reader must not find in history, beyond the rules every commit already meets."""
    kinds = ("workspace link or id", "vendor account or request id")
    return [(kind, re.compile(PATTERNS[kind])) for kind in kinds] + [
        ("workspace session id", re.compile(r"\bsession_01[A-Za-z0-9]{10,}"))
    ]


def mode_publish(ref: str, names: list[re.Pattern[str]] | None, findings: list[str]) -> None:
    """Every commit `ref` reaches. Streamed: a whole history is larger than one bounded diff.

    Findings are kept once per commit and kind, so a list of a thousand lines still names each commit to fix."""
    tip = git("rev-parse", "--verify", "--end-of-options", f"{ref}^{{commit}}").strip()
    if git("rev-parse", "--is-shallow-repository").strip() != "false":
        sys.stderr.write("privacy_guard: shallow clone; its older commits cannot be checked\n")
        raise SystemExit(2)
    shapes, kept = publish_shapes(), dict.fromkeys(findings)

    def scan(where: str, text: str) -> None:
        found: list[str] = []
        # The marker excuses a fixture line, never a message; scan_line reads it only under `change:`.
        scan_line("change:" if where.endswith("content") else where, text, names, found)
        kept.update(dict.fromkeys(f"{where}: {f.split(': ', 1)[1]}" for f in found))
        kept.update(dict.fromkeys(f"{where}: {kind}" for kind, rx in shapes if rx.search(text)))

    fields = "%H%x00%an%x00%ae%x00%cn%x00%ce%x00%B%x1e"
    for record in git("log", f"--format={fields}", "--no-color", tip).split("\x1e"):
        if not record.strip():
            continue
        sha, an, ae, cn, ce, body = (record.lstrip("\n").split("\x00") + [""] * 6)[:6]
        found: list[str] = []
        for email in (ae, ce):
            check_identity(f"{sha[:10]} author", email, found)
        kept.update(dict.fromkeys(found))
        for field in (an, cn, *body.splitlines()):
            scan(f"{sha[:10]} message", field)
    # `-c core.quotePath=false` keeps a path readable; `+++ ` before any hunk is the path, after one it is content.
    command = ["git", "-c", "core.quotePath=false", "log", "-p", "--text", "-U0", "--no-color", "--no-ext-diff"]
    command += ["--no-renames", "--diff-merges=first-parent", "--format=%x1e%H", tip]
    proc = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)  # noqa: S603, S607
    assert proc.stdout is not None
    sha, in_hunk = "", False
    for raw in proc.stdout:
        if raw.startswith(b"\x1e"):
            sha, in_hunk = raw[1:11].decode(), False
        elif raw.startswith(b"diff --git "):
            in_hunk = False
            scan(f"{sha} path", raw.decode("utf-8", "replace"))
        elif raw.startswith(b"@@"):
            in_hunk = True
        elif in_hunk and raw.startswith(b"+"):
            scan(f"{sha} content", raw[1:].decode("utf-8", "replace"))
    if proc.wait():
        sys.stderr.write("privacy_guard: git log failed; history not checked\n")
        raise SystemExit(2)
    findings[:] = list(kept)


def default_base() -> str | None:
    """Find the merge base of origin/main and HEAD using centralized git_run()."""
    try:
        done = git_run(None, "merge-base", "origin/main", "HEAD", timeout=GIT_TIMEOUT_S)
    except subprocess.TimeoutExpired:
        sys.stderr.write(f"privacy_guard: git merge-base timed out after {GIT_TIMEOUT_S}s; range not checked\n")
        raise SystemExit(2) from None
    if done.returncode != 0:
        return None
    return done.stdout.strip() or None


def _range_commits(argv: list[str]) -> str | None:
    base = argv[1] if len(argv) > 1 else default_base()
    if len(argv) > 2 or (len(argv) == 2 and not base):
        raise ValueError("usage")
    if not base:
        return None
    left, sep, right = base.partition("..")
    right = right if sep else "HEAD"
    if not left or not right or ".." in right or right.startswith("."):
        sys.stderr.write("privacy_guard: expected A..B\n")
        raise ValueError("expected A..B")
    commits = [git("rev-parse", "--verify", "--end-of-options", f"{ref}^{{commit}}").strip() for ref in (left, right)]
    return "..".join(commits)


def main(argv: list[str]) -> int:
    if {"-h", "--help"} & set(argv):  # a script with no parser would RUN on --help
        print(__doc__)
        return 0
    if not argv or argv[0] not in {"--staged", "--range", "--tree", "--publish"} or argv[2:]:
        sys.stderr.write(__doc__ or "usage: privacy_guard.py --staged | --range [A..B] | --tree | --publish [REF]\n")
        return 2
    names = load_denylist()
    if os.environ.get("HEADRON_PRIVACY_REQUIRE_DENY") == "1" and not names:
        sys.stderr.write("privacy_guard: required denylist missing or empty; name rule not checked\n")
        return 2
    if names is None:
        sys.stderr.write("privacy_guard: COVERAGE: name rule NOT RUN (no denylist file; set HEADRON_PRIVACY_DENY)\n")
    findings: list[str] = []
    if argv[0] == "--staged":
        mode_staged(names, findings)
    elif argv[0] == "--publish":
        mode_publish(argv[1] if len(argv) > 1 else "HEAD", names, findings)
    elif argv[0] == "--range":
        try:
            spec = _range_commits(argv)
        except ValueError:
            return 2
        if spec is None:
            sys.stderr.write("privacy_guard: no origin/main to diff against; range skipped, tree swept\n")
            mode_tree(names, findings)
        else:
            mode_range(spec, names, findings)
    else:
        mode_tree(names, findings)
    for f in findings:
        print(f"privacy_guard: REFUSED {f}", file=sys.stderr)
    if findings:
        print(
            f"privacy_guard: {len(findings)} finding(s). Fix the reported content before publishing.", file=sys.stderr
        )
        return 1
    print(f"privacy_guard: clean ({argv[0]})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
