"""Whether a change stops a check from running: a workflow that no longer starts, a step that can no longer fail, a
scanner that is gone.

A change that turns off the check reads green everywhere else, because what would have refused it did not run.

proves: a GitHub workflow in the change still starts on pull requests, and on as many files when it tests or scans; no
  step or job that could fail it was silenced; no known scanner, and no known test runner without a new command beside
  it, left every workflow; no scanner configuration was deleted with nothing in its place
does_not_prove: that the checks left are enough, or that a new command replaces the test it stands beside; that a workflow
  another file calls is still called; a `set +e` that shares its line with the command; anything about branch protection,
  a branch filter, or a CI service other than GitHub Actions
closed_by: changeproof_test.py, which plants each shape beside the nearest correct change
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Callable, Iterable, Iterator
from pathlib import PurePosixPath
from typing import Any

from atlascore import strict_yaml
from changerules import Answer, Change, Facts, Finding
from yaml import YAMLError

NAME = "checks_keep_running"
# What a workflow runs under this name, and the files that configure it. A lost file is replaced by any other of its row.
SCANNERS: dict[str, tuple[str, ...]] = {
    "bandit": (".bandit",),
    "checkov": (".checkov.yml", ".checkov.yaml"),
    "codeql": ("codeql-config.yml", "codeql-config.yaml"),
    "dependabot": ("dependabot.yml", "dependabot.yaml", "renovate.json", ".renovaterc", ".renovaterc.json"),
    "dependency-review": ("dependency-review-config.yml",),
    "gitleaks": (".gitleaks.toml", "gitleaks.toml"),
    "grype": (".grype.yaml", ".grype.yml"),
    "osv-scanner": ("osv-scanner.toml",),
    "pip-audit": (),
    "semgrep": (".semgrep.yml", ".semgrep.yaml"),
    "snyk": (".snyk",),
    "trivy": ("trivy.yaml", "trivy.yml"),
    "trufflehog": (),
    "zizmor": ("zizmor.yml", ".zizmor.yml"),
}
_CONFIGS = {config: name for name, configs in SCANNERS.items() for config in configs}
_SCANNER = re.compile(rf"(?<![\w-])({'|'.join(SCANNERS)})(?![\w])", re.IGNORECASE)
READS = (".yml", ".yaml", *(c for c in _CONFIGS if not c.endswith((".yml", ".yaml"))))
_AUTOMATIC = frozenset({"push", "schedule", "workflow_run", "release", "create", "status", "check_suite"})
_PROPOSED = frozenset({"pull_request", "pull_request_target", "merge_group", "workflow_call"})
_IGNORED = re.compile(r"\s*\|\|\s*(?:true|:|exit 0)\s*$")
# What runs tests. A runner that is installed or printed ran nothing.
_RUNNER = re.compile(
    r"(?:(?<![\w./-])|(?<=bin/))(pytest|unittest|tox|nox|vitest|jest|mocha|ava|rspec|phpunit|ctest|bats|playwright test|"
    r"cypress run|node --test|deno test|bun test|(?:npm|pnpm|yarn)(?: run)? test|go test|cargo (?:test|nextest)|"
    r"dotnet test|swift test|mix test|make (?:test|check)|(?:mvnw?|gradlew?) (?:test|verify|check))(?![\w./-])"
)
_IDLE = re.compile(r"(?:echo|printf|true|:|exit|cd|set)\b|:$|.*\s(?:install|add)\s")
_SAYS = re.compile(
    r"(?:echo|printf)\b(?!.*(?:&&|\||;))"
)  # printing judges nothing, so losing its failure loses nothing
_ERREXIT = re.compile(r"set\s+([+-])(?:\w*e\w*|o\s+errexit)\b")
_READ = re.compile(r"\$\?|PIPESTATUS")
# A pull request that changes only these files has no code for a test to judge. A scanner still reads them.
_PROSE = re.compile(r"(?:.*\.(?:md|mdx|rst|txt|png|jpe?g|gif|svg)|(?:\*\*/)?docs/.*|(?:.*/)?LICENSE\*?)")
Workflow = dict[Any, Any]  # a YAML key is not always text: a bare `on` reads as True


def is_workflow(path: str) -> bool:
    return path.startswith(".github/workflows/") and path.endswith((".yml", ".yaml"))


def _loaded(text: str | None, path: str) -> Workflow:
    held = strict_yaml(text, path) if text else None
    return held if isinstance(held, dict) else {}


def _starts(flow: Workflow) -> set[str]:
    """The events that start a workflow. YAML reads the bare key `on` as true."""
    on = flow.get("on", flow.get(True))
    return {on} if isinstance(on, str) else {str(event) for event in on} if isinstance(on, (dict, list)) else set()


def _jobs(flow: Workflow) -> dict[str, Workflow]:
    jobs = flow.get("jobs")
    return {str(k): v for k, v in jobs.items() if isinstance(v, dict)} if isinstance(jobs, dict) else {}


def _steps(job: Workflow) -> list[Workflow]:
    held = job.get("steps")
    return [step for step in held if isinstance(step, dict)] if isinstance(held, list) else []


def _lines(step: Workflow) -> list[str]:
    lines = [line.strip() for line in str(step.get("run") or "").splitlines()]
    return [line for line in lines if line and not line.startswith("#")]


def _does(step: Workflow) -> str:
    """What a step runs, the same before and after it is renamed, repinned or silenced."""
    used = str(step.get("uses") or "").partition("@")[0]
    return used or "\n".join(_IGNORED.sub("", line) for line in _lines(step))


def _silenced(held: Workflow) -> str:
    """Why this job or step can no longer fail the workflow, or "" when it can. Only a constant expression is judged."""
    if re.fullmatch(r"(?:\$\{\{\s*)?true(?:\s*\}\})?", str(held.get("continue-on-error")).strip(), re.IGNORECASE):
        return "its failure is ignored (`continue-on-error`)"
    if "if" in held and re.fullmatch(r"(?:\$\{\{\s*)?false(?:\s*\}\})?", str(held["if"]).strip(), re.IGNORECASE):
        return "it never runs (`if: false`)"
    return ""


def _dropped(lines: list[str]) -> set[int]:
    """The commands whose failure is lost: `set +e` is on, another command follows, and it does not read the status."""
    off, out = False, set[int]()
    for at, line in enumerate(lines):
        if held := _ERREXIT.match(line):
            off = held[1] == "+"
            continue
        end = at
        while end + 1 < len(lines) and lines[end].endswith(("\\", "|", "&&")):
            end += 1
        after = [text for text in lines[end + 1 :] if not re.match(r"(?:fi|done|esac|\})(?!\w)", text)]
        if off and after and not _READ.search(" ".join([*lines[at : end + 1], after[0]])):
            out.add(at)
    return out


def _parts(path: str, flow: Workflow) -> Iterator[tuple[str, str, str]]:
    """(what it is, where it is named, why it cannot fail) for each job, each step and each command of a step."""
    for name, job in _jobs(flow).items():
        yield f"{path} job {name}", name, _silenced(job)
        for step in _steps(job):
            if not (does := _does(step)):
                continue
            where = f"{name}: {step.get('name') or does.splitlines()[0][:60]}"
            yield does, where, _silenced(step)
            lost = _dropped(lines := _lines(step))
            for at, line in enumerate(lines):
                bare = _IGNORED.sub("", line)
                how = "" if _SAYS.match(bare) else "`|| true`" if bare != line else "`set +e`" if at in lost else ""
                yield f"$ {bare}", f"{name}: {bare[:60]}", how and f"its failure is ignored ({how})"


def _scans(flow: Workflow) -> set[str]:
    """The scanners a workflow's jobs and steps really run; a name in a comment or a title runs nothing."""
    ran = [str(job.get("uses") or "") for job in _jobs(flow).values()]
    ran += [_does(step) for job in _jobs(flow).values() for step in _steps(job)]
    return {found.lower() for text in ran for found in _SCANNER.findall(text)}


def _runs(flow: Workflow) -> set[str]:
    """Every action, called workflow and command a workflow runs that could judge something."""
    ran = {
        str(held.get("uses") or "").partition("@")[0] for job in _jobs(flow).values() for held in (job, *_steps(job))
    }
    ran |= {_IGNORED.sub("", line) for job in _jobs(flow).values() for step in _steps(job) for line in _lines(step)}
    return {text for text in ran if text and not _IDLE.match(text)}


def _tests(flow: Workflow) -> dict[str, str]:
    """Each command that runs tests, with its runner."""
    out: dict[str, str] = {}
    for line in (line for job in _jobs(flow).values() for step in _steps(job) for line in _lines(step)):
        for part in re.split(r"&&|\|\|?|;", line):
            if (found := _RUNNER.search(part)) and not _IDLE.match(part.strip()):
                out[_IGNORED.sub("", line)] = found[1]
    return out


def _reach(flow: Workflow) -> tuple[set[str], set[str]] | None:
    """(the files that start a workflow on a pull request, the files that do not), or None when no filter limits it."""
    on = flow.get("on", flow.get(True))
    if not isinstance(on, dict) or "merge_group" in on:
        return None
    limits: list[tuple[set[str], set[str]]] = []
    for event in {"pull_request", "pull_request_target"} & set(on):
        held = on[event] if isinstance(on[event], dict) else {}
        listed, ignored = ([v] if isinstance(v := held.get(k) or [], str) else v for k in ("paths", "paths-ignore"))
        kept = {str(p) for p in listed if not str(p).startswith("!")} or {"**"}
        left = {str(p)[1:] for p in listed if str(p).startswith("!")} | {str(p) for p in ignored}
        limits.append((kept, left))
    return None if not limits or ({"**"}, set[str]()) in limits else limits[0]


def _beyond(paths: set[str], held: set[str]) -> set[str]:
    """The path patterns that no held pattern covers."""
    return {p for p in paths if not any(p == h or (h.endswith("**") and p.startswith(h[:-2])) for h in held)}


def _unwatched(old: Workflow, new: Workflow) -> set[str]:
    """The tests and scanners that a new path filter keeps from some pull requests they used to judge."""
    if not (now := _reach(new)):
        return set()
    was = _reach(old) or ({"**"}, set[str]())
    gone = _beyond(was[0], now[0]) | _beyond(now[1], was[1])
    code = {p for p in gone if not _PROSE.fullmatch(p)}
    return (_scans(old) & _scans(new) if gone else set[str]()) | (
        set(_tests(old)) & set(_tests(new)) if code else set[str]()
    )


def _line(text: str | None, word: str) -> int:
    at = (text or "").lower().find(word.lower())
    return (text or "").count("\n", 0, at) + 1 if at >= 0 else 1


def checks_keep_running(changes: Iterable[Change], facts: Facts) -> Answer:
    out: list[Finding] = []
    unread: list[str] = []
    flows: list[tuple[Change, Workflow, Workflow]] = []
    changes = list(changes)

    def note(c: Change, where: str, word: str, says: str) -> None:
        out.append(Finding(NAME, "check_disabled", c.path, where, _line(c.after, word), says))

    for c in changes:
        if is_workflow(c.path):
            try:
                flows.append((c, _loaded(c.before, c.path), _loaded(c.after, c.path)))
            except (ValueError, RecursionError, YAMLError):
                unread.append(c.path)
    held_now = [new for _, _, new in flows]
    for path, text in facts.flows.items():
        try:
            held_now.append(_loaded(text, path))
        except (ValueError, RecursionError, YAMLError):
            unread.append(path)
    # OVER THE WHOLE CHANGE, so a step, a scanner or a workflow that only moved is kept.
    parts = [(c, list(_parts(c.path, old)), list(_parts(c.path, new))) for c, old, new in flows]
    could_fail = Counter(does for _, old, _ in parts for does, _, why in old if not why)
    can_fail = Counter(does for _, _, new in parts for does, _, why in new if not why)
    lost = could_fail - can_fail
    still = {does for flow in held_now if _starts(flow) & _PROPOSED for does, _, _ in _parts("", flow)}
    for c, _, new in parts:
        for does, where, why in new:
            if why and lost[does] > 0:
                lost[does] -= 1
                note(c, where, where.rpartition(": ")[2], f"`{where}` could fail this workflow, and now {why}")
    for c, old, new in flows:
        before, after = _starts(old), _starts(new)
        moved = c.after is None and any(does in still for does, _, _ in _parts(c.path, old) if does[:2] != "$ ")
        if before & _PROPOSED and not after & _PROPOSED and not moved:
            gone = "is deleted, and no step of it moved to one that does" if c.after is None else "no longer does"
            note(c, "on", "on:", f"a workflow that ran on pull requests {gone}")
        elif c.after is not None and before & _AUTOMATIC and not after & (_AUTOMATIC | _PROPOSED):
            note(c, "on", "on:", "the workflow no longer starts on its own")
    proposed = [flow for flow in held_now if _starts(flow) & _PROPOSED]
    tests_now = {runner for flow in proposed for runner in _tests(flow).values()}
    added = {does for _, _, new in flows for does in _runs(new)} - {does for _, old, _ in flows for does in _runs(old)}
    everywhere = {does for flow in proposed if not _reach(flow) for does in (*_tests(flow), *_scans(flow))}
    for c, old, new in flows:
        if not (_starts(old) & _PROPOSED and _starts(new) & _PROPOSED):
            continue
        for runner in sorted(set(_tests(old).values()) - tests_now if not added else ()):
            says = "no longer runs in any workflow that starts on pull requests, and no new command replaces it"
            note(c, runner, runner, f"`{runner}` {says}")
        if skipped := sorted(_unwatched(old, new) - everywhere):
            says = f"a pull request that changes only the files left out no longer runs `{skipped[0][:60]}`"
            note(c, "paths", "paths", f"the path filter leaves out more files: {says}")
    scans_now = {name for flow in held_now for name in _scans(flow)}
    for c, old, _ in flows:
        for name in sorted(_scans(old) - scans_now):
            note(c, name, name, f"`{name}` no longer runs in any workflow")
    configs = [(c, _CONFIGS.get(PurePosixPath(c.path).name)) for c in changes]
    held = {name for c, name in configs if c.after is not None}
    for c, name in configs:
        if name and c.before is not None and name not in held:
            note(
                c,
                "configuration",
                "",
                f"the configuration of `{name}` is deleted, and nothing in this change replaces it",
            )
    return out, sorted(set(unread))


RULES: dict[str, Callable[[Iterable[Change], Facts], Answer]] = {NAME: checks_keep_running}
