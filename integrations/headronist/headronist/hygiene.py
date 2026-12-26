"""Offline checks for local Markdown links, personal paths, email addresses and secret patterns."""

import json
import re
from pathlib import Path
from urllib.parse import unquote, urlsplit

ROOT = Path(__file__).resolve().parents[1]
LINK = re.compile(r"\]\(([^)]+)\)")
PERSONAL_PATH = re.compile(r"(?:/Users/|/home/)[A-Za-z0-9._-]+/")
EMAIL = re.compile(
    r"\b[A-Za-z0-9._%+-]+@(?!example\.(?:com|org|net)\b)[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}\b"
)
SECRET_PREFIX = re.compile(
    r"(?:sk_live_[0-9a-zA-Z]{16,}|ghp_[0-9a-zA-Z]{20,}|AIza[0-9A-Za-z_-]{20,}|-----BEGIN [A-Z ]*PRIVATE KEY-----)"
)


def audit(root=ROOT):
    md_files = []
    for candidate in (
        root / "README.md",
        root / "AGENTS.md",
        root / "CLAUDE.md",
        root / "llms.txt",
        root / "llms-full.txt",
        root / "CITATION.cff",
    ):
        if candidate.is_file():
            md_files.append(candidate)
    md_files += sorted((root / "docs").glob("*.md"))
    md_files += sorted((root / "assets").rglob("*.md"))
    scan_dirs = ("contracts", "foundations", "components", "engines", "examples", "headronist", "adapters", "worker")
    source_files = []
    for folder in scan_dirs:
        base = root / folder
        if base.is_dir():
            for ext in ("*.json", "*.jsonc", "*.css", "*.js", "*.html", "*.py", "*.md"):
                source_files += sorted(base.rglob(ext))
    all_files = sorted(set(md_files + source_files))
    md_set = set(md_files)
    errors = []
    for path in all_files:
        text = path.read_text(encoding="utf-8")
        rel = path.relative_to(root).as_posix()
        if PERSONAL_PATH.search(text):
            errors.append({"file": rel, "kind": "personal-path"})
        if path.name != "hygiene.py" and EMAIL.search(text):
            errors.append({"file": rel, "kind": "email-address"})
        if path.name != "hygiene.py" and SECRET_PREFIX.search(text):
            errors.append({"file": rel, "kind": "secret-pattern"})
        if path not in md_set or path.suffix != ".md":
            continue
        for raw in LINK.findall(text):
            target = raw.strip().split()[0].strip("<>")
            parsed = urlsplit(target)
            if parsed.scheme or parsed.netloc or not parsed.path:
                continue
            destination = (path.parent / unquote(parsed.path)).resolve()
            if not destination.is_relative_to(root.resolve()) or not destination.exists():
                errors.append({"file": rel, "kind": "invalid-local-link", "target": target})
    return {
        "ok": not errors,
        "filesChecked": len(all_files),
        "errors": errors,
        "scope": "selected documentation and source files; not all tracked files, git history, or binary metadata",
    }


def main():
    result = audit()
    print(json.dumps(result, sort_keys=True, separators=(",", ":")))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
