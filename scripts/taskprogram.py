"""The two microprograms of an opened task: may it be worked from now, and does its bundle prove it done.

proves: a task that is not intact, moved, or answered by another bundle is refused or unknown, never ok
does_not_prove: who packed a bundle; `python scripts/ronbundle.py verify --signed-by` reads the signature
closed_by: taskproof_test.py
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import replace
from pathlib import Path
from typing import Any

import agentpolicy
import effects
import ronformat
import ronprogram
import taskproof
from microresult import MicroResult


class RonVerify(ronprogram.RonVerify):
    """The open ron.verify, which also refuses a bundle that does not answer the .head it carries (scripts/taskentry.py).
    An ok answer names the contract that was asked, or None for a bundle with no .head."""

    def run(self, context: Mapping[str, Any]) -> MicroResult:
        said = super().run(context)
        bundle = Path(str(context.get("bundle") or next(iter(context.get("args") or ()), "")).strip())
        contract = ronformat.verify(bundle)[1] if said.evidence_refs != ("no bundle named",) else None
        if contract is None:
            return said
        answer, unanswered = taskproof.answers(bundle, contract)
        if unanswered:
            return MicroResult(
                self.name,
                self.version,
                "refused",
                evidence_refs=tuple(unanswered),
                next="close the .head again with `headron ron <file>.head --run`; this bundle does not answer it",
            )
        asked = agentpolicy.contract_id(answer["head"]["contract"]) if answer else None
        return replace(said, output={**said.output, "contract_id": asked}) if said.status == "ok" else said


class HeadVerify:
    """Whether an opened task (.head, scripts/taskentry.py) may be worked from now. context: {"head": path} (or the CLI's
    first arg). The output is what to work from: gates, checks, files to read, lessons and the Mind route.

    refused when it is not intact; unknown when a guide it names changed since it was opened, naming each.
    It reads files only, so a policy that moved is found by `headron head <file>.head`, which stands in the repository."""

    name = "head.verify"
    version = "1"
    declared = effects.Declared({"read"})
    timeout_s = 30.0  # one file, and a digest per guide it names

    def run(self, context: Mapping[str, Any]) -> MicroResult:
        path = str(context.get("head") or next(iter(context.get("args") or ()), "")).strip()
        if not path or not Path(path).is_file():
            why = f"no .head at {path!r}"
            return MicroResult(self.name, self.version, "refused", evidence_refs=(why,), next="pass a .head path")
        head, findings = taskproof.parse_head(Path(path).read_bytes())
        reopen = "open the task again: `headron head <program>.headron`"
        if findings:
            return MicroResult(self.name, self.version, "refused", evidence_refs=tuple(findings), next=reopen)
        if stale := taskproof.moved(head):
            refs = tuple(f"changed since it was opened: {name}" for name in stale)
            return MicroResult(self.name, self.version, "unknown", evidence_refs=refs, next=reopen)
        output = {key: head[key] for key in ("task", "owes", "context", "lessons", "mind")}
        return MicroResult(self.name, self.version, "ok", output, evidence_refs=(f"head {head['head_id']}",))
