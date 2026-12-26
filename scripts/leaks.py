#!/usr/bin/env python3
"""The public-repository rule, ENFORCED: no private path, address, internal host or runtime store is tracked.

WHY (3.18.0). README and SECURITY state one absolute rule — no secret, credential, private-project path or
internal hostname enters this repository — and nothing checked it. Secrets have their own scanners (the
platform's secret scanning, the commit hook); the details that leak around them do not: an absolute home
path in a doc, a personal address in an example, a LAN address in a config, a log or shell history
committed by accident. Those identify a machine and a person as surely as a key identifies an account.

Each finding is refused unless it is a declared placeholder (atlas.yaml/public_surface/placeholders).

See also: privacy_guard.py (pre-commit secret and PII detection), importgraph.py (network library tracking).
"""

from __future__ import annotations

import hashlib
import os
import re
import subprocess
import sys
from functools import lru_cache

from atlascore import ROOT, atlas, git_run, text_of, tracked
from importgraph import NETWORK_IMPORTS, network_among
from syntaxfacts import facts, imported

PATTERNS = {
    "home path": r"/(?:Users|home)/[A-Za-z0-9._-]+/",
    # A domain ending in a file extension is a path (`@AGENTS.md`), not an address.
    "email address": r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.(?!(?:md|py|json|ya?ml|txt|toml|sh)\b)[A-Za-z]{2,}\b",
    "private network address": r"\b(?:10|192\.168|172\.(?:1[6-9]|2\d|3[01]))(?:\.\d{1,3}){2,3}\b",
    # Followed by another dot it is a file name (`settings.local.json`), not a host.
    "internal hostname": r"\b[a-z0-9-]+\.(?:internal|local|lan|corp)\b(?!\.)",
    # Pricing and plan names belong to the owner's business records, never to this public tree (the
    # commercial boundary, ABOUT.md). A seat or month price, or a paid tier's name, is the leak.
    # A link into the private workspace a change was made in, or one of its ids: it opens for nobody else.
    "workspace link or id": r"\bclaude\.ai/(?:code/)?(?:session|project|chat)[/_][\w-]+|\b(?:chan|cmsg|cse)_01[A-Za-z0-9]{10,}",
    # A model vendor names the caller's organization, or a request of theirs, in an error a benchmark records.
    "vendor account or request id": r"\borg[-_](?=[A-Za-z]*\d)[A-Za-z0-9]{20,}|\bchatcmpl-[A-Za-z0-9-]{12,}",
    "pricing or plan term": r"\$\s?\d[\d,.]*\s?[KkMm]?\s*(?:/|per\s)\s*(?:user|seat|month|mo|year|yr)\b|\bHeadron (?:Developer|Teams|Enterprise)\b",
}
# What each pattern cannot match without: one `in` per file, where most files name none of them. Every pattern
# above is case-sensitive, so a literal it requires is required as spelled. `leak_anchor_cases` plants a hit per row.
ANCHORS = {
    "home path": ("/Users/", "/home/"),
    "email address": ("@",),
    "private network address": ("10.", "192.168.", "172."),
    "internal hostname": (".internal", ".local", ".lan", ".corp"),
    "workspace link or id": ("claude.ai/", "chan_01", "cmsg_01", "cse_01"),
    "vendor account or request id": ("org_", "org-", "chatcmpl-"),
    "pricing or plan term": ("$", "Headron "),
}
# Names of private sibling projects, refused in every spelling. Kept as short digests because a readable list
# would be the mention it refuses; a digest hides a name from a reader, not from someone who guesses it.
WITHHELD = frozenset({"639d67922c22b640", "a50d2ba843258f19"})
WITHHELD_LENGTHS = frozenset({5, 10})
WORD = re.compile(r"[A-Za-z]{5,}|[A-Z][a-z]+")


# A three-part number in these is a package version, never an address; four parts still are one.
NPM_MANIFESTS = {"package.json", "package-lock.json"}


def _npm_version(name: str, kind: str, hit: str) -> bool:
    return name in NPM_MANIFESTS and kind == "private network address" and hit.count(".") == 2


@lru_cache(maxsize=1024)  # keyed on whole texts: unbounded in a long-lived MCP process
def _scan(text: str, placeholders: tuple) -> tuple:
    """Every (kind, hit) in one file's TEXT — keyed on the text, never on the path.

    CONTENT-KEYED FOR THE SAME REASON `atlascore.parsed_python` IS: a mutation test plants a defect
    and re-runs this check, so a cache keyed on a NAME would answer from before the plant and the
    case would pass over a defect that was never scanned. Keyed on the bytes, a plant changes the
    key and the planted file is always re-read. MEASURED at 3.38.0: 0.095 s to 0.010 s when the
    tree is unchanged, and 0.020 s when one file moved — ~11 s off a suite.
    """
    found = []
    for kind, pattern in PATTERNS.items():
        if not any(anchor in text for anchor in ANCHORS[kind]):
            continue
        for hit in sorted({m.group(0) for m in re.finditer(pattern, text)}):
            if not any(p in hit for p in placeholders):
                found.append((kind, hit))
    return tuple(found)


def private_terms(home: str | None = None) -> tuple[str, ...] | None:
    """Names only the owner knows — their projects, routers, fleet — read from the file HEADRON_PRIVATE_TERMS
    names, one per line (3.45.0). The LIST is never tracked here: a public list of private names would be
    the leak it exists to stop. Unset is `()` — no private check ran, and `main` prints NOT RUN. Set but
    unreadable or empty is `None`, refused by `leak_errors`: a list the owner declared and the check could
    not read used to pass as clean, and the tree carried four of the owner's names past it.

    DECLARED ONCE PER CLONE (3.53.0). The variable lived in one agent's settings, so a terminal, another
    agent or the commit hook ran with it unset and passed blind while the keys-file name and three host
    names reached the tree. `git config headron.privateTerms <path>` sits in the clone's untracked config,
    shared by every worktree and every shell; the variable still wins. A declared list also takes in
    `host_secret_names`: a list typed by hand is short by the names nobody thought to type."""
    path = os.environ.get("HEADRON_PRIVATE_TERMS", "") or _git_config("headron.privateTerms")
    if not path:
        return ()
    try:
        lines = open(os.path.expanduser(path), encoding="utf-8").read().splitlines()  # noqa: SIM115
    except OSError:
        return None
    terms = tuple(t.strip() for t in lines if t.strip() and not t.lstrip().startswith("#"))
    return terms + tuple(n for n in host_secret_names(home) if n not in terms) if terms else None


def _git_config(key: str) -> str:
    """Read a git config value through atlascore's centralized git_run()."""
    done = git_run(ROOT, "config", "--get", key)
    return done.stdout.strip()


SECRET_WORDS = re.compile(r"(?i)key|secret|token|cred|passw")


def host_secret_names(home: str | None = None) -> tuple[str, ...]:
    """Names of the files in the home directory that hold or index credentials (`.x-keys.env`), DERIVED
    from the disk. A name of three or more parts is specific enough to be the owner's; a bare
    `.secrets` or `.secrets.env` is the generic example every guide writes, and stays allowed."""
    try:
        names = os.listdir(home or os.path.expanduser("~"))
    except OSError:
        return ()
    return tuple(
        sorted(n for n in names if n.startswith(".") and SECRET_WORDS.search(n) and len(re.split(r"[.-]", n[1:])) >= 3)
    )


@lru_cache(maxsize=1 << 16)
def _withheld(word: str) -> bool:
    return hashlib.sha256(word.encode()).hexdigest()[:16] in WITHHELD


@lru_cache(maxsize=1024)
def withheld_names(text: str) -> int:
    """How many withheld names `text` spells, whole or as one part of a camel-case word. The name is not returned."""
    words = set(WORD.findall(text))
    words |= {part for w in words for part in re.findall(r"[A-Z][a-z]+", w)}
    return sum(_withheld(w) for w in {w.lower() for w in words if len(w) in WITHHELD_LENGTHS})


@lru_cache(maxsize=1024)
def _named(text: str, terms: tuple[str, ...]) -> tuple[str, ...]:
    """The private terms `text` names, bounded and case-blind. A casefolded SUBSTRING test first: a regex per
    term per file cost ~1.0 s a check, and almost every file names none. Content-keyed, like `_scan`."""
    folded = text.casefold()
    return tuple(
        t for t in terms if t.casefold() in folded and re.search(rf"(?i)(?<![\w-]){re.escape(t)}(?![\w-])", text)
    )


def network_imports(text: str) -> tuple[str, ...]:
    """The network libraries a Python source imports. A substring test first: almost no file names one."""
    if not any(m.split(".")[-1] in text for m in NETWORK_IMPORTS):
        return ()
    if facts(text)["refusal"] is not None:
        return ("(unparsed)",)  # refuse rather than pass a file the scan could not read
    return network_among(imported(text, relative=True))


def leak_errors() -> list[str]:
    spec = atlas().get("public_surface") or {}
    placeholders = [str(p) for p in spec.get("placeholders") or []]
    errors, terms = [], private_terms()
    if terms is None:
        errors.append(
            "HEADRON_PRIVATE_TERMS names a file that is unreadable or lists no term — the private-term check would pass blind"
        )
        terms = ()
    allowed = {str(m) for m in spec.get("network_modules") or []}
    errors += [
        f"atlas.yaml/public_surface/network_modules names {m}, which imports no network library — a stale exemption"
        for m in sorted(allowed)
        if (ROOT / m).is_file() and not network_imports(text_of(ROOT / m))
    ]
    for path in tracked():
        if not path.is_file() or path.suffix in {".webp", ".png", ".jpg", ".gz", ".lock"}:
            continue
        text = text_of(path, errors="ignore")
        for kind, hit in _scan(text, tuple(placeholders)):
            if _npm_version(path.name, kind, hit):
                continue
            errors.append(f"{path.relative_to(ROOT)} carries a {kind} ({hit}) — the public tree may not")
        errors += [
            f"{path.relative_to(ROOT)} names the private term '{term}' — the owner's fleet stays in the "
            "owner's config, never in this tree"
            for term in _named(text, terms)
        ]
        rel = path.relative_to(ROOT).as_posix()
        if withheld_names(f"{rel}\n{text}"):
            errors.append(f"{rel} names a private sibling project — say what the code does, not where it came from")
        if path.suffix == ".py" and rel not in allowed:
            errors += [
                f"{rel} imports {name} — only atlas.yaml/public_surface/network_modules may open a connection"
                for name in network_imports(text)
            ]
    # ONE SPAWN, NOT ONE PER ROW. MEASURED at 3.38.0: six `git check-ignore -q` calls cost 0.122 s of
    # a 2.18 s check, and this check runs once per planted case — ~17 s a suite spent starting the
    # same program six times. `--stdin` answers the whole list in one process and prints the paths
    # that ARE ignored, so the rows missing from its output are the findings.
    stores = [str(s) for s in spec.get("never_tracked") or []]
    if stores:
        done = subprocess.run(
            ["git", "check-ignore", "--stdin"],
            cwd=ROOT,
            timeout=600,  # noqa: S603, S607
            input="\n".join(stores).encode(),
            capture_output=True,
            check=False,
        )
        ignored = {line for line in done.stdout.decode().splitlines() if line.strip()}
        for store in stores:
            if store not in ignored:
                errors.append(f"{store} is not gitignored — a runtime store would be committed with what it recorded")
    return sorted(errors)


if __name__ == "__main__":
    if {"-h", "--help"} & set(sys.argv[1:]):  # a script with no parser would RUN on --help
        print((__doc__ or sys.argv[0]).strip())
        sys.exit(0)
    found = leak_errors()
    named = private_terms()
    print(
        f"private terms: {len(named)} checked"
        if named
        else "private terms: NOT RUN (neither HEADRON_PRIVATE_TERMS nor git config headron.privateTerms is set)",
        file=sys.stderr,
    )
    print("\n".join(found) or "no private detail in the public tree")
    sys.exit(1 if found else 0)
