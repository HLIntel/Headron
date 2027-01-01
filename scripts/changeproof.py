"""`headron mind --micro change.verify [base]`: does this change keep every invariant in changerules.INVARIANTS?

`read` turns a git range into plain data: each changed file's text at the merge base and in the working tree, and
the facts the rules need. The microprogram runs one pure rule per invariant over that data and JOINS the answers: refused when any rule found a new break nobody declared, unknown when a file could not be read
or nothing changed, ok only when every rule read everything and found nothing.

A BREAK CAN BE DELIBERATE, SO IT IS DECLARED, NEVER SILENT: the commit trailer weakening.py already reads,
`Weakens: <finding id> — <reason>`, moves a finding to `declared`. It is visibility for the reviewer, not permission.

proves: the changed files, uncommitted ones included, were each judged by every rule, and the verdict fails closed
does_not_prove: more than each rule does (changerules.py), or that a declared reason is a good one
closed_by: changeproof_test.py, which plants every shape in a scratch repository and reads the verdict
"""

from __future__ import annotations

import re
import tomllib
from collections.abc import Iterable, Mapping
from pathlib import Path, PurePosixPath
from typing import Any

import changerules
import checkrules
import chiplet
import effects
import surfacerules
import weakening
from atlascore import diff_names, git_run, ls_files, text_of
from changerules import INVARIANTS, Change, Facts, normal
from microresult import MicroResult

MAX_BYTES = 1 << 20  # a larger file is generated or data; it is named as unread, not judged
RULES = {**changerules.RULES, **surfacerules.RULES, **checkrules.RULES}
# What each rule opens. A file is read, and counts as unread when it is too large, only for a rule that reads its kind.
READS = dict.fromkeys(changerules.RULES, (".py", ".sql", *changerules.JS, "package.json")) | surfacerules.READS
READS[checkrules.NAME] = checkrules.READS
ADVISED = tuple(name for name in RULES if name not in surfacerules.BY_NAME)  # what change.verify judges unasked
LOCKS = ("package-lock.json", "npm-shrinkwrap.json", "yarn.lock", "pnpm-lock.yaml", "bun.lock")


def base_of(root: Path, named: str | None) -> str:
    """The merge base with the named ref, or with the remote's default branch. No base raises: nothing is guessed."""
    for ref in (named,) if named else ("origin/HEAD", "origin/main", "origin/master"):
        found = git_run(root, "merge-base", str(ref), "HEAD")
        if not found.returncode:
            return found.stdout.strip()
    raise ValueError(f"no merge base with {named or 'origin/HEAD, origin/main or origin/master'}")


def _requirement(line: str) -> str:
    found = re.match(r"\s*([A-Za-z0-9][\w.-]*)", line)
    return normal(found[1]) if found else ""


def python_declared(texts: Mapping[str, str]) -> frozenset[str] | None:
    """Every distribution the tree's pyproject.toml and requirements files name; None when it has neither."""
    if not texts:
        return None
    names: set[str] = set()
    for path, text in texts.items():
        if not path.endswith(".toml"):
            names |= {_requirement(line) for line in text.splitlines() if not line.lstrip().startswith(("#", "-"))}
            continue
        data = tomllib.loads(text)
        project, poetry = data.get("project") or {}, (data.get("tool") or {}).get("poetry") or {}
        groups = [
            *(project.get("optional-dependencies") or {}).values(),
            *(data.get("dependency-groups") or {}).values(),
        ]
        listed = [project.get("dependencies") or [], (data.get("build-system") or {}).get("requires") or [], *groups]
        names |= {_requirement(item) for items in listed for item in items if isinstance(item, str)}
        tables = [poetry.get("dependencies"), poetry.get("dev-dependencies")]
        tables += [group.get("dependencies") for group in (poetry.get("group") or {}).values()]
        names |= {normal(name) for table in tables for name in table or {}}
        names.add(normal(str(project.get("name") or poetry.get("name") or "")))
    return frozenset(names - {""})


def _users(root: Path, changes: Iterable[Change], listed: Iterable[str]) -> dict[str, str]:
    """The Python files that hold any name the change removed or narrowed, so only those are parsed."""
    gone = {name for c in changes if c.path.endswith(".py") and c.before for name in changerules.moved_names(c)[0]}
    if not gone:
        return {}
    word = re.compile(rf"\b(?:{'|'.join(map(re.escape, sorted(gone)))})\b")
    texts = {p: text_of(root / p, errors="replace") for p in listed if p.endswith(".py")}
    return {path: text for path, text in texts.items() if word.search(text)}


def facts(root: Path, changes: list[Change]) -> Facts:
    listed = [p for p in ls_files(root, flags=("--cached", "--others", "--exclude-standard")) if (root / p).is_file()]
    held = {p: PurePosixPath(p) for p in listed}
    python = [
        p for p, q in held.items() if q.name == "pyproject.toml" or re.fullmatch(r"requirements.*\.(txt|in)", q.name)
    ]
    node = [p for p, q in held.items() if q.name == "package.json"]
    locks = [p for p, q in held.items() if q.name in LOCKS]

    def texts(paths: Iterable[str]) -> dict[str, str]:
        return {p: text_of(root / p, errors="replace") for p in paths}

    styled = READS["design_tokens_resolve"]
    manifests = [changerules.packages(text) for text in texts(node).values()]
    own = {part for p, q in held.items() if p.endswith(".py") for part in (*q.parts[:-1], q.stem)}
    return Facts(
        own=frozenset(own),
        python=python_declared(texts(python)),
        node=frozenset().union(*manifests) if node else None,
        locked="\n".join(texts(locks).values()) if locks else None,
        users=_users(root, changes, listed),
        styles=texts(p for p in listed if p.endswith(styled)) if any(map(surfacerules.tells_style, changes)) else {},
        flows=texts(filter(checkrules.is_workflow, listed))
        if any(checkrules.is_workflow(c.path) for c in changes)
        else {},
    )


def changed(root: Path, base: str) -> list[str]:
    """Every path that differs from `base`, deleted, uncommitted and untracked ones included."""
    return sorted({*diff_names(root, base), *ls_files(root, flags=("--others", "--exclude-standard"))})


def read(root: Path, base: str, paths: Iterable[str], kinds: tuple[str, ...]) -> tuple[list[Change], list[str]]:
    """Every judged file among the `changed` paths, and what was not read."""
    changes, unread = [], []
    for path in paths:
        if not path.endswith(kinds):
            continue
        now, held = root / path, git_run(root, "show", f"{base}:{path}", errors="replace")
        if now.is_symlink():
            continue
        if now.is_file() and now.stat().st_size > MAX_BYTES:
            unread.append(f"{path} is over {MAX_BYTES} bytes")
            continue
        after = text_of(now, errors="replace") if now.is_file() else None
        changes.append(Change(path, None if held.returncode else held.stdout, after))
    return changes, unread


def asked(context: Mapping[str, Any]) -> tuple[Path, str]:
    """The repository's top directory and the merge base a context asks about."""
    root = Path(str(context.get("root") or ".")).resolve()
    named = str(context.get("base") or next(iter(context.get("args") or ()), "")) or None
    top = git_run(root, "rev-parse", "--show-toplevel")
    root = Path(top.stdout.strip()) if not top.returncode else root
    return root, base_of(root, named)


FAULTS = (ValueError, OSError, SystemExit, weakening.NotRun)  # a git or a manifest that cannot answer
NO_BASE = "name a base this repository holds: "


def judge(
    changes: list[Change], known: Facts, declared: Mapping[str, str], names: Iterable[str] = ADVISED
) -> tuple[dict[str, Any], list[str]]:
    """One row per invariant, and every file a rule could not read."""
    rows: dict[str, Any] = {}
    unread: list[str] = []
    for name in names:
        found, missed = RULES[name](changes, known)
        unread += [m for m in missed if m not in unread]
        broken = [f for f in found if f.id not in declared]
        rows[name] = {
            "holds": not broken,
            "broken": [f.row for f in broken],
            "declared": [{**f.row, "reason": declared[f.id]} for f in found if f.id in declared],
        }
    return rows, unread


class Judge:
    name = ""
    version = "1"
    timeout_s = 120.0  # one `git show` per changed file and one parse per caller of a moved name
    declared = effects.Declared({"read", "spawn"}, {"git"})

    def _answer(self, status: str, output: Any, refs: Iterable[str], next_step: str | None) -> MicroResult:
        return MicroResult(self.name, self.version, status, output, evidence_refs=tuple(refs), next=next_step)


class ChangeVerify(Judge):
    """Whether a change keeps every invariant. context: {"base": ref} (or the CLI's first arg), optional "root"."""

    name = "change.verify"

    def run(self, context: Mapping[str, Any]) -> MicroResult:
        try:
            root, base = asked(context)
            changes, unread = read(
                root, base, changed(root, base), tuple({kind for name in ADVISED for kind in READS[name]})
            )
            rows, missed = judge(changes, facts(root, changes), weakening.declared(root, base, "HEAD"))
        except FAULTS as error:
            return self._answer("unknown", None, (str(error),), f"{NO_BASE}{self.name} <ref>")
        output = {"base": base, "files": len(changes), "invariants": rows, "unread": [*unread, *missed]}
        broken = [f for row in rows.values() for f in row["broken"]]
        if broken:
            refs = (
                f"{f['id']} (line {f['line']}): {f['says']}" + (f"; to fix: {f['fix']}" if "fix" in f else "")
                for f in broken
            )
            fix = "repair it, or declare it in a commit trailer: `Weakens: <id> — <reason>`"
            return self._answer("refused", output, refs, fix)
        if output["unread"]:
            return self._answer(
                "unknown", output, output["unread"], "make each listed file readable, or review it by hand"
            )
        if not changes:
            return self._answer("unknown", output, (f"no judged file differs from {base[:12]}",), "name an older base")
        return self._answer("ok", output, (f"{name}: {INVARIANTS[name]}" for name in rows), None)


class ChangeInvariant(Judge):
    """One invariant a program names under `prove`: `change.<invariant>`. The context is change.verify's.

    STRICTER THAN change.verify, because someone asked for it. A `Weakens:` trailer does not satisfy it: whoever makes
    the change writes the trailer. Changed code in a language its rule does not read is unknown, never ok. The output
    is what a .ron keeps as evidence: the base, the files read, and each finding by id."""

    def __init__(self, invariant: str) -> None:
        self.invariant, self.name = invariant, changerules.PREFIX + invariant

    def run(self, context: Mapping[str, Any]) -> MicroResult:
        says = INVARIANTS[self.invariant]
        try:
            root, base = asked(context)
            paths = changed(root, base)
            changes, unread = read(root, base, paths, READS[self.invariant])
            found, missed = RULES[self.invariant](changes, facts(root, changes))
        except FAULTS as error:
            return self._answer("unknown", None, (str(error),), f"{NO_BASE}{self.name} <ref>")
        blind = [f"{path} is code this rule does not read" for path in paths if changerules.blind(self.invariant, path)]
        output = {
            "invariant": self.invariant,
            "says": says,
            "base": base,
            "changed": len(paths),
            "read": [change.path for change in changes],
            "broken": [f.row for f in found],
            "unread": [*unread, *missed, *blind],
        }
        if found:
            return self._answer("refused", output, (f.told for f in found), "repair each finding")
        if output["unread"]:
            return self._answer("unknown", output, output["unread"], "have a person review what was not read")
        if not paths:
            return self._answer("unknown", output, (f"nothing differs from {base[:12]}",), "name an older base")
        return self._answer("ok", output, (says, f"{len(changes)} of {len(paths)} changed files read"), None)


def units(ref: str, root: Path | None = None) -> chiplet.Unit | None:
    """The graph steps `change.<invariant>` and `change.verify`, by their registered names.

    A named invariant that does not hold, or that it could not judge, is no answer, as a failed gate is none.
    change.verify only advises: it always answers, and hands on its findings for a reader."""
    advises = ref == ChangeVerify.name
    if not advises and changerules.name_errors([ref]):
        return None
    program = ChangeVerify() if advises else ChangeInvariant(ref.removeprefix(changerules.PREFIX))

    def run(given: dict[str, Any], _seconds: float) -> chiplet.Answer:
        held = program.run({"root": str(root or Path.cwd()), "base": given.get("base")})
        said = [str(line) for line in held.evidence_refs]
        output = {"holds": held.status == "ok", "status": held.status, "said": said}
        return chiplet.Answer(advises or held.status == "ok", output, f"{held.status}: {said[0]}")

    shape = {"holds": "boolean", "status": "text", "said": "list"}
    return chiplet.Unit({"base": "text"}, shape, run, frozenset({"base"}), timeout_s=program.timeout_s)
