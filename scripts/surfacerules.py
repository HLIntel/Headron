"""What a change promises to people outside it: the API it publishes, the access it grants, the page it shows.

Each rule reads one file before and after and reports only what the change made worse, as changerules.py does. These
are named in a `.headron` program under `prove`, and changeproof.py runs them.

`api_stays_compatible` treats every exported name as published, because no file says which ones a stranger uses. That
is right when someone asks for it and noise when nobody did, so change.verify leaves it out (BY_NAME).

proves: a removed or newly demanding export, path, field or value; a widened permission or fewer access checks; a new
  image without alternative text, blocked zoom, positive tab order, hidden focus or click-only element; a CSS variable
  that is used and defined nowhere
does_not_prove: that a published name still behaves the same; that the access checks left are the right ones; colour
  contrast, reading order or how a screen reader speaks the page, which need it rendered and a person
closed_by: changeproof_test.py, which plants each shape beside the nearest correct change
"""

from __future__ import annotations

import ast
import re
from collections import Counter
from collections.abc import Callable, Iterable, Iterator
from typing import Any

from atlascore import strict_yaml
from changerules import JS, Answer, Change, Facts, Finding, blanked, exports, is_test, parsed, required_parameters
from yaml import YAMLError

DATA = (".json", ".yaml", ".yml")
MARKUP = (".html", ".htm", ".jsx", ".tsx", ".vue", ".svelte", ".astro")
STYLES = (".css", ".scss", ".less")
READS: dict[str, tuple[str, ...]] = {
    "api_stays_compatible": (".py", *JS, *DATA),
    "permissions_hold": (".py", *JS, *DATA),
    "accessibility_holds": (*MARKUP, *STYLES),
    "design_tokens_resolve": (*STYLES, *MARKUP, *JS),
}
BY_NAME = frozenset({"api_stays_compatible"})


# Only a document that states an interface or a grant is parsed, so a template or a list of many documents is no finding.
_STATES = re.compile(r"\b(?:openapi|swagger|permissions|manifest_version|Effect)\b|\$schema")


def _pairs(changes: Iterable[Change], unread: list[str]) -> Iterator[tuple[Change, Any, Any]]:
    """Each changed data file, both sides parsed; one that does not parse is named as unread."""
    for c in changes:
        sides = (c.before or "", c.after or "")
        if not c.path.endswith(DATA) or is_test(c.path) or not any(map(_STATES.search, sides)):
            continue
        try:
            before, after = (strict_yaml(text, c.path) if text else None for text in sides)
        except (ValueError, RecursionError, YAMLError):
            unread.append(c.path)
        else:
            yield c, before, after


# API -------------------------------------------------------------------------------------------------------------

_EXPORT = re.compile(
    r"\bexport\s+(?:declare\s+)?(?:default\s+)?(?:abstract\s+)?(?:async\s+)?"
    r"(?:function\s*\*?|class|const|let|var|type|interface|enum|namespace)\s+([\w$]+)"
)
_EXPORT_LIST = re.compile(r"\bexport\s+(?:type\s+)?\{([^}]*)\}")


def _js_exports(text: str | None) -> set[str]:
    code = blanked(text or "", strings=True)
    listed = [part.split(" as ")[-1].strip() for found in _EXPORT_LIST.findall(code) for part in found.split(",")]
    return {*_EXPORT.findall(code), *filter(None, listed)}


def _python_api(c: Change, unread: list[str]) -> Iterator[tuple[str, str]]:
    before, after = parsed(c, unread)
    if before is None or (after is None and c.after is not None):
        return
    old, new = exports(before), exports(after)
    if after and any(isinstance(n, ast.ImportFrom) and n.names[0].name == "*" for n in after.body):
        return  # a star import may still bind the name
    for name, node in old.items():
        if name.startswith("_") or isinstance(node, (ast.Import, ast.ImportFrom)):
            continue
        if name not in new:
            yield name, "is no longer published"
        elif (
            (was := required_parameters(node)) and (now := required_parameters(new[name])) and set(now[0]) - set(was[0])
        ):
            yield name, f"now demands `{sorted(set(now[0]) - set(was[0]))[0]}`, which no existing caller passes"


def _schema_breaks(before: Any, after: Any, at: str = "", *, answer: bool = False) -> Iterator[tuple[str, str]]:
    """What a caller of the old description can no longer send or read. `answer`: inside a response, where the server
    promising more fields breaks nobody."""
    if isinstance(before, dict) and isinstance(after, dict):
        for key, old in before.items():
            here = f"{at}/{key}"
            if key == "required" and isinstance(old, list) and isinstance(after.get(key, []), list):
                dropped = [x for x in old if x not in after.get(key, [])]
                added = [x for x in after.get(key, []) if x not in old]
                if missing := dropped if answer else added:
                    yield f"{here}/{missing[0]}", "is no longer always there" if answer else "is newly required"
            elif key == "enum" and isinstance(old, list) and isinstance(after.get(key), list) and not answer:
                if gone := [x for x in old if x not in after[key]]:
                    yield f"{here}/{gone[0]}", "is no longer accepted"
            elif key not in after:
                if at.rsplit("/", 1)[-1] in ("paths", "properties", "responses", "schemas", "$defs", "definitions") or (
                    key in _METHODS
                ):
                    yield here, "is gone"
            else:
                yield from _schema_breaks(old, after[key], here, answer=answer or key == "responses")
        if not answer and "required" not in before and isinstance(new := after.get("required"), list) and new:
            yield f"{at}/required/{new[0]}", "is newly required"
    elif isinstance(before, list) and isinstance(after, list):
        named = {x["name"]: x for x in before if isinstance(x, dict) and "name" in x}
        for item in after:
            if (
                isinstance(item, dict)
                and item.get("required") is True
                and "name" in item
                and not (answer or (named.get(item["name"]) or {}).get("required"))
            ):
                yield f"{at}/{item['name']}", "is newly required"


_METHODS = frozenset({"get", "put", "post", "delete", "patch", "head", "options"})


def _describes(data: Any) -> bool:
    return isinstance(data, dict) and bool({"openapi", "swagger", "$schema"} & set(data))


def api_stays_compatible(changes: Iterable[Change], facts: Facts) -> Answer:
    changes, out, unread = list(changes), [], []

    def note(path: str, name: str, why: str) -> None:
        out.append(Finding("api_stays_compatible", "api_break", path, name, 1, f"`{name}` {why}"))

    for c in changes:
        if c.before is None or is_test(c.path):
            continue
        if c.path.endswith(".py"):
            for name, why in _python_api(c, unread):
                note(c.path, name, why)
        elif c.path.endswith(JS):
            for name in sorted(_js_exports(c.before) - _js_exports(c.after)):
                note(c.path, name, "is no longer exported")
    for c, before, after in _pairs(changes, unread):
        if _describes(before):
            for name, why in _schema_breaks(before, after) if after is not None else [("/", "is gone")]:
                note(c.path, name, why)
    return out, unread


# PERMISSIONS -----------------------------------------------------------------------------------------------------

_LEVEL = {"none": 0, "read": 1, "write": 2}
# A name that asks who is calling: login_required, requireAuth, permission_classes, isAdmin, csrf_protect, UseGuards.
_GUARD = re.compile(
    r"\b(?:(?i:\w*(?:require|ensure|check|verify|assert|is|has|must|can)_?(?:\w*_)?"
    r"(?:auth(?!orizing|enticating)\w*|login|permissions?|roles?|admin|scopes?|csrf)"
    r"|(?:login|permissions?|roles?|auth|admin|scopes?)_(?:required|classes|protect)|csrf_protect)|UseGuards|Roles)\b"
)


def _granted(data: Any) -> dict[str, int]:
    """A workflow's token permissions, each by its place and scope."""
    if not isinstance(data, dict) or "jobs" not in data:
        return {}
    places = {"": data} | {f"{name}.": job for name, job in (data.get("jobs") or {}).items() if isinstance(job, dict)}
    found: dict[str, int] = {}
    for place, spec in places.items():
        said = spec.get("permissions")
        if isinstance(said, str):
            found[f"{place}*"] = 2 if said == "write-all" else 1
        elif isinstance(said, dict):
            found |= {f"{place}{scope}": _LEVEL.get(str(level), 2) for scope, level in said.items()}
    return found


def _allows(data: Any) -> Counter[str]:
    """Every grant a policy, an extension manifest or an agent's settings file states."""
    found: Counter[str] = Counter()
    if isinstance(data, list):
        for item in data:
            found += _allows(item)
    if not isinstance(data, dict):
        return found
    if str(data.get("Effect")).lower() == "allow":
        for key in ("Action", "Resource", "Principal"):
            said = data.get(key)
            found.update(f"{key} {x}" for x in (said if isinstance(said, list) else [said]) if str(x).endswith("*"))
    if "manifest_version" in data:
        rows = [*(data.get("permissions") or []), *(data.get("host_permissions") or [])]
        found.update(f"permission {x}" for x in rows if isinstance(x, str))
    if isinstance(rules := data.get("permissions"), dict) and isinstance(rules.get("allow"), list):
        found.update(f"allow {x}" for x in rules["allow"])
    for value in data.values():
        found += _allows(value)
    return found


def permissions_hold(changes: Iterable[Change], facts: Facts) -> Answer:
    changes, out, unread = list(changes), [], []

    def note(path: str, name: str, why: str) -> None:
        out.append(Finding("permissions_hold", "access_widened", path, name, 1, why))

    code = [c for c in changes if c.path.endswith((".py", *JS)) and not is_test(c.path)]
    guards = [
        Counter(_GUARD.findall(blanked(t or "", strings=True) if c.path.endswith(JS) else t or ""))
        for c in code
        for t in (c.before, c.after)
    ]
    fewer = sum(guards[0::2], Counter()) - sum(
        guards[1::2], Counter()
    )  # over the whole change, so a moved check is kept
    for c, was, now in zip(code, guards[0::2], guards[1::2], strict=True):
        for name in sorted((was - now).keys() & fewer.keys()):
            note(
                c.path,
                name,
                f"`{name}` is asked {was[name] - now[name]} fewer time(s), and nothing in this change replaces it",
            )
    for c, before, after in _pairs(changes, unread):
        old, new = _granted(before), _granted(after)
        for scope, level in new.items():
            place = scope.rsplit(".", 1)[0] + "." if "." in scope else ""
            # Reading is not a gain worth a stop: a new job that says `contents: read` limits a token, it does not widen it.
            if level == 2 > max(old.get(scope, 0), old.get(f"{place}*", 0)):
                note(c.path, scope, f"the workflow token gains write access to `{scope}`")
        if any("." not in s for s in old) and after is not None and not any("." not in s for s in new):
            note(c.path, "permissions", "the workflow no longer limits its token")
        for name in sorted((_allows(after) - _allows(before)).keys()):
            note(c.path, name, f"newly grants {name}")
    return out, unread


# ACCESSIBILITY ---------------------------------------------------------------------------------------------------

_TAG = re.compile(
    r"<(img|html|meta|div|span|[a-z]+)\b((?:[^<>\"'{}]|\"[^\"]*\"|'[^']*'|\{(?:[^{}]|\{[^{}]*\})*\}|=>)*)>", re.I
)


_BACKDROP = re.compile(r"close|stopPropagation|currentTarget|open\(false\)", re.I)


def _barriers(path: str, text: str | None) -> Iterator[tuple[str, int]]:
    """(what shuts someone out, offset) for each barrier in a page or a stylesheet."""
    text = re.sub(r"<!--[\s\S]*?-->", lambda held: re.sub(r"[^\n]", " ", held[0]), text or "")
    text = blanked(text, strings=False) if path.endswith(JS) else text
    for found in _TAG.finditer(text) if path.endswith(MARKUP) else ():
        tag, rest = found[1].lower(), found[2]
        spread = "{..." in rest
        if tag == "img" and not spread and not re.search(r"(?:^|[\s:])alt\b|v-bind=", rest):
            yield "an image has no `alt` text", found.start()
        if tag == "html" and not re.search(r"\blang\b", rest) and not spread:
            yield "the page names no language", found.start()
        if tag == "meta" and re.search(r"user-scalable\s*=\s*(?:no|0)|maximum-scale\s*=\s*1(?:\.0)?\b", rest):
            yield "the page blocks zoom", found.start()
        if re.search(r"\btabindex=[\"'{]*[1-9]", rest, re.I):
            yield "a positive `tabindex` breaks the reading order", found.start()
        clicks = tag in ("div", "span") and re.search(r"\bonclick\b=?(.*)", rest, re.I | re.S)
        # The area behind a dialog closes it, and the dialog has its own button for that.
        if clicks and not spread and not re.search(r"\brole\b", rest) and not _BACKDROP.search(clicks[1][:90]):
            yield f"a clickable `<{tag}>` has no role, so a keyboard cannot reach it", found.start()
    if path.endswith((*STYLES, ".html", ".vue", ".svelte")) and not re.search(
        r":focus(?:-visible)?[^{]*\{[^}]*(?:outline|box-shadow|border)\s*:\s*(?!none|0)", text
    ):
        for found in re.finditer(r"\boutline\s*:\s*(?:none|0)\s*[;}!]", text):
            yield "focus is hidden and nothing replaces it", found.start()


_ONE_WAY = {  # the barriers one edit removes without a choice left to make
    "the page blocks zoom": "delete `user-scalable` and `maximum-scale` from the viewport",
    "a positive `tabindex` breaks the reading order": 'write `tabindex="0"`, which keeps the reading order',
}


def accessibility_holds(changes: Iterable[Change], facts: Facts) -> Answer:
    out = []
    for c in changes:
        if not c.path.endswith(READS["accessibility_holds"]) or is_test(c.path):
            continue
        fresh = Counter(says for says, _ in _barriers(c.path, c.after))
        fresh -= Counter(says for says, _ in _barriers(c.path, c.before))
        for says, count in fresh.items():
            at = [offset for said, offset in _barriers(c.path, c.after) if said == says][-1]
            line = (c.after or "").count("\n", 0, at) + 1
            fix = _ONE_WAY.get(says, "")
            out.append(Finding("accessibility_holds", "barrier", c.path, says, line, f"{says} ({count} new)", fix))
    return out, []


# DESIGN TOKENS ---------------------------------------------------------------------------------------------------

_USES = re.compile(r"\bvar\(\s*(--[\w-]+)\s*\)")  # one with a fallback resolves whatever happens to the token
_VARIABLE = re.compile(r"\bvar\(\s*--|^\s*--[\w-]+\s*:", re.M)
_DEFINES = re.compile(r"(--[\w-]+)[\"']?(?:\s+as\s+\w+)?\]?\s*[:,]")


def tells_style(change: Change) -> bool:
    """Whether this change could leave a CSS variable unresolved."""
    return change.path.endswith(READS["design_tokens_resolve"]) and any(
        text and _VARIABLE.search(text) for text in (change.before, change.after)
    )


def _token_values(text: str | None) -> dict[str, str]:
    """Variable -> its value, for each one this text gives a single value; two values are two themes."""
    held: dict[str, set[str]] = {}
    for name, value in re.findall(r"(--[\w-]+)\s*:\s*([^;{}]+)", text or ""):
        held.setdefault(name, set()).add(value.strip())
    return {name: min(values) for name, values in held.items() if len(values) == 1}


def _token_renames(changes: Iterable[Change]) -> dict[str, str]:
    """Lost variable -> its new name, where one file dropped exactly one variable of a value and gained exactly one."""
    out: dict[str, str] = {}
    for c in changes:
        was, now = _token_values(c.before), _token_values(c.after)
        left, came = ({n: v for n, v in a.items() if n not in b} for a, b in ((was, now), (now, was)))
        for name, value in left.items():
            new = [n for n, v in came.items() if v == value]
            if len(new) == 1 and list(left.values()).count(value) == 1:
                out[name] = new[0]
    return out


def design_tokens_resolve(changes: Iterable[Change], facts: Facts) -> Answer:
    """`facts.styles` is every file that can define or use a variable, read only when the change touches one."""
    defined = {name for text in facts.styles.values() for name in _DEFINES.findall(text)}
    touched = {c.path for c in changes if c.path.endswith(READS["design_tokens_resolve"])}
    gone = {
        name
        for c in changes
        if c.path in touched
        for name in {*_DEFINES.findall(c.before or "")}
        | ({*_USES.findall(c.after or "")} - {*_USES.findall(c.before or "")})
    } - defined
    out, new = [], _token_renames(changes)
    for path, text in sorted(facts.styles.items()):
        for name in sorted(gone & set(_USES.findall(text))):
            line = text.count("\n", 0, text.index(name)) + 1
            why = f"`{name}` is used and defined nowhere, so the browser drops the whole declaration"
            fix = f"use `{new[name]}`, its new name for the same value" if name in new else ""
            out.append(Finding("design_tokens_resolve", "lost_token", path, name, line, why, fix))
    return out, []


RULES: dict[str, Callable[[Iterable[Change], Facts], Answer]] = {
    "api_stays_compatible": api_stays_compatible,
    "permissions_hold": permissions_hold,
    "accessibility_holds": accessibility_holds,
    "design_tokens_resolve": design_tokens_resolve,
}
