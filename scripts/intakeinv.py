#!/usr/bin/env python3
"""GitHub intake invariant: what GitHub reads from .github/ is well formed and uses the declared labels.

proves: every issue form parses, asks at least one labelled question with unique ids, and applies only labels
declared in config/github-labels.json; dependabot.yml names each (ecosystem, directory) once.
does_not_prove: that the live repository carries those labels, or that GitHub renders the form.
closed_by: edge_cases_test's planted forms; the live label list is `gh api repos/{owner}/{repo}/labels`.
"""

from __future__ import annotations

from collections import Counter

from atlascore import ROOT, known_labels, rel, strict_yaml, text_of

ANSWERED = {"input", "textarea", "dropdown", "checkboxes"}


def _repeated(values: list) -> list:
    return sorted(value for value, count in Counter(values).items() if count > 1)


def _form_error(form: object, labels: set[str]) -> str | None:
    """GitHub hides a form it cannot read and drops a label it does not know, both without a word."""
    if not isinstance(form, dict) or not all(form.get(key) for key in ("name", "description", "body")):
        return "needs name, description and body"
    fields = [f for f in form["body"] if isinstance(f, dict)] if isinstance(form["body"], list) else []
    if len(fields) != len(form["body"]) or {str(f.get("type")) for f in fields} - ANSWERED - {"markdown"}:
        return f"has a field that is not one of {sorted(ANSWERED | {'markdown'})}"
    asked = [f for f in fields if f["type"] in ANSWERED]
    if not asked or not all((f.get("attributes") or {}).get("label") and f.get("id") for f in asked):
        return "needs an id and a label on every question, and at least one question"
    if repeated := _repeated([str(f["id"]) for f in asked]):
        return f"repeats the id {repeated}"
    applied = form.get("labels") or []
    applied = applied.split(",") if isinstance(applied, str) else applied
    unknown = sorted({str(name).strip() for name in applied} - labels)
    return f"applies {unknown}, not in config/github-labels.json" if unknown else None


def _inv_github_intake_is_routable() -> str | None:
    """An issue form asks for evidence and files it under a declared label; an update rule is stated once."""
    labels = known_labels()
    for path in sorted((ROOT / ".github/ISSUE_TEMPLATE").glob("*.y*ml")):
        if path.stem != "config" and (problem := _form_error(strict_yaml(text_of(path), rel(path)), labels)):
            return f"{rel(path)} {problem}"
    updates = ROOT / ".github/dependabot.yml"
    rows = (strict_yaml(text_of(updates), rel(updates)) or {}).get("updates") or [] if updates.exists() else []
    if repeated := _repeated([(str(r.get("package-ecosystem")), str(r.get("directory"))) for r in rows]):
        return f"{rel(updates)} repeats {repeated}"
    return None
