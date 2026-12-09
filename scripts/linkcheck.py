"""Offline local Markdown link and anchor checks."""

from __future__ import annotations

import re
from pathlib import Path

from atlascore import ROOT, rel, resolved_once, text_of, tracked

LINK_RE = re.compile(r"!?\[[^\]]*\]\((?:<([^>]+)>|([^\s)]+))(?:\s+[^)]*)?\)")

# THE README'S ENTIRE HEADER IS HTML — banner, badges and navigation — and none of it was link-checked. The banner file
# was renamed twice at v2.0.0 and the contract said nothing, which is the silent break this repository exists to
# prevent: a Markdown checker that only understands Markdown reports a clean pass over every anchor and image in the
# page a reader sees first.
HTML_LINK_RE = re.compile(r"(?:href|src)=\"([^\"]+)\"")


def link_target(source: Path, raw: str, root: Path = ROOT) -> Path | None:
    raw = raw.strip().strip("<>")
    if not raw or raw.startswith("#") or re.match(r"^[A-Za-z][A-Za-z0-9+.-]*:", raw):
        return None
    raw = raw.split("#", 1)[0].split("?", 1)[0]
    if not raw:
        return None
    from urllib.parse import unquote  # noqa: PLC0415

    target = (source.parent / unquote(raw)).resolve()
    try:
        target.relative_to(resolved_once(root))
    except ValueError:
        raise ValueError(f"link escapes repository: {rel(source, root)} -> {raw}")
    return target


def md_anchors(text: str) -> set[str]:
    """The fragment ids a Markdown page renders, by GitHub's rule: headings outside code fences, lower-cased,
    punctuation dropped, spaces to hyphens, repeats suffixed -1, -2; plus explicit `id=`/`name=` anchors."""
    counts: dict[str, int] = {}
    slugs: set[str] = set()
    fenced = False
    for line in text.splitlines():
        if line.startswith("```"):
            fenced = not fenced
        heading = None if fenced else re.match(r"#{1,6}\s+(.*?)\s*#*\s*$", line)
        if heading:
            words = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", heading[1])
            slug = re.sub(r"[^\w\- ]", "", words.lower()).replace(" ", "-")
            slugs.add(f"{slug}-{counts[slug]}" if slug in counts else slug)
            counts[slug] = counts.get(slug, 0) + 1
    return slugs | set(re.findall(r"""<a\s[^>]*?(?:id|name)=["']([^"']+)["']""", text))


def anchor_error(source: Path, raw: str, root: Path = ROOT) -> str | None:
    """A `#fragment` link into a Markdown page names a heading that page renders (3.50.0): the path
    check passed a renamed heading, and the reader lands at the top of the page with no error."""
    raw = raw.strip().strip("<>")
    if "#" not in raw or re.match(r"^[A-Za-z][A-Za-z0-9+.-]*:", raw):
        return None
    path, fragment = raw.split("#", 1)
    from urllib.parse import unquote  # noqa: PLC0415

    target = (source.parent / unquote(path.split("?", 1)[0])).resolve() if path else source
    if target.suffix.lower() != ".md" or not target.is_file() or not fragment:
        return None
    if unquote(fragment).lower() in md_anchors(text_of(target, errors="replace")):
        return None
    return f"broken anchor: {rel(source, root)} -> {raw} (no such heading in {rel(target, root)})"


def _outside_fences(content: str) -> str:
    """Ignore Markdown code fences when interpreting links."""
    lines, fence = [], None
    source_lines = content.splitlines(keepends=True)
    for index, line in enumerate(source_lines):
        marker = re.match(r"^ {0,3}(?:(?:[-+*]|\d{1,9}[.)])[ \t]+)?(`{3,}|~{3,})", line)
        if marker and fence is None:
            lines.append("\n\n")
            fence = marker.group(1)
        elif (
            marker
            and fence
            and marker.group(1)[0] == fence[0]
            and len(marker.group(1)) >= len(fence)
            and not line[marker.end() :].strip()
        ):
            fence = None
            lines.append("\n\n")
        elif fence is None:
            item = re.match(r"^ {0,3}(?:[-+*]|\d{1,9}[.)])[ \t]+", line)
            block = re.match(r"^ {0,3}(?:#{1,6}(?:[ \t]|$)|>|(?:[-*_][ \t]*){3,}$)", line)
            setext = index + 1 < len(source_lines) and re.match(r"^ {0,3}(?:=+|-+)[ \t]*$", source_lines[index + 1])
            if block or item or setext:
                lines.append("\n\n")
            lines.append(line)
            if block or setext:
                lines.append("\n\n")
    text = "".join(lines)
    markers = list(re.finditer(r"`+", text))
    spans, opening = [], None
    for marker in markers:
        if opening is not None and re.search(r"\n[ \t]*\n", text[opening.end() : marker.start()]):
            opening = None
        if opening is None:
            before = text[: marker.start()]
            if (len(before) - len(before.rstrip("\\"))) % 2:
                continue
            opening = marker
        elif len(marker.group()) == len(opening.group()):
            spans.append((opening.start(), marker.end()))
            opening = None
    for start, end in reversed(spans):
        text = text[:start] + text[end:]
    return text


def link_errors(sources: list[Path] | None = None, root: Path = ROOT) -> tuple[list[str], dict[str, list[str]], int]:
    """Every local Markdown and HTML link resolves; also returns who links to what, and how many were read."""
    errors: list[str] = []
    inbound: dict[str, list[str]] = {}
    links_checked = 0
    for source in tracked() if sources is None else sources:
        if source.suffix.lower() != ".md" or source.is_symlink():
            continue
        if not source.is_file():
            errors.append(f"missing markdown: {rel(source, root)}")
            continue
        try:
            content = text_of(source)
        except UnicodeDecodeError:
            errors.append(f"non-UTF-8 markdown: {rel(source, root)}")
            continue
        content = _outside_fences(content)
        for match in list(LINK_RE.finditer(content)) + list(HTML_LINK_RE.finditer(content)):
            raw = (match.group(1) if match.re is HTML_LINK_RE else (match.group(1) or match.group(2))) or ""
            try:
                target = link_target(source, raw, root)
            except ValueError as exc:
                errors.append(str(exc))
                continue
            if missing_anchor := anchor_error(source, raw, root):
                errors.append(missing_anchor)
            if target is None:
                continue
            links_checked += 1
            key = rel(target, root)
            inbound.setdefault(key, []).append(rel(source, root))
            if target.is_dir():  # a link to a directory reaches its README
                inbound.setdefault(key + "/README.md", []).append(rel(source, root))
            if not target.exists():
                errors.append(f"broken local link: {rel(source, root)} -> {raw}")
    return errors, inbound, links_checked


def edited_link_errors(source: Path, root: Path) -> list[str]:
    """Check only an existing edited Markdown file inside the caller's tree."""
    if source.suffix.lower() != ".md" or source.is_symlink() or not source.is_file():
        return []
    try:
        source.resolve().relative_to(root.resolve())
    except ValueError:
        return []
    return link_errors([source], root)[0]
