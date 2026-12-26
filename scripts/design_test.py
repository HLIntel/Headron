#!/usr/bin/env python3
"""`headron design` answers as the design module does, and refuses what the module's own schema refuses."""

from __future__ import annotations

import contextlib
import io
import json
import sys
import tempfile
from collections.abc import Callable
from pathlib import Path
from unittest import mock

import design
import receipt


def _said(command: Callable[[list[str]], int], *argv: str) -> tuple[int, str]:
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
        return command(list(argv)), out.getvalue()


def test_every_published_tool_is_listed_and_called_by_its_short_name() -> None:
    listed = {row["tool"] for row in design.tools()}
    assert listed == {tool["name"].removeprefix("design_") for tool in design.module("mcp").TOOLS}
    found = design.call("discover", {"query": "", "limit": 50})["answer"]
    route = found["results"][0]["id"]
    assert design.call("inspect", {"route": route}) == design.call("design_inspect", {"route": route}) | {
        "tool": "inspect"
    }


def test_a_refusal_is_the_modules_own_and_exits_1() -> None:
    for argv in (
        ["no-such-tool"],
        ["inspect"],
        ["inspect", "--args", '{"route":"multiview","extra":1}'],
        ["inspect", "--args", "[]"],
        ["inspect", "--args", "{"],
    ):
        code, said = _said(design.main, *argv, "--json")
        assert code == 1 and json.loads(said)["mode"] == "refused", argv


def test_verify_reports_every_check_and_fails_on_one() -> None:
    code, said = _said(design.main, "--verify")
    assert code == 0 and "NOT RUN  rendered_dom" in said and "FAIL" not in said, said
    planted = {"ok": False, "errors": ["planted"]}
    with mock.patch.object(design.module("hygiene"), "audit", lambda root: planted):
        code, said = _said(design.main, "--verify", "--json")
    assert code == 1 and json.loads(said)["failed"] == ["hygiene"], said


def test_the_receipt_command_reads_a_design_receipt() -> None:
    body = design.module("verify").run_verify()
    with tempfile.TemporaryDirectory() as scratch:
        path = Path(scratch) / "design.json"
        path.write_text(json.dumps(body))
        code, said = _said(receipt.main, "verify", str(path))
        assert code == 0 and f"ok    {body['receipt_id']}  verdict NOT RUN" in said, said
        assert _said(receipt.main, "verify", str(path), "--expect-verdict", "PASS")[0] == 1
        body["checks"][0]["state"] = "FAIL"
        path.write_text(json.dumps(body))
        assert _said(receipt.main, "verify", str(path))[0] == 1
        path.write_text(json.dumps(body)[:-1] + ', "verdict": "PASS"}')  # json.loads alone keeps the last of the two
        code, said = _said(receipt.main, "verify", str(path))
        assert code == 1 and "not a JSON receipt" in said, said


def test_a_module_kind_with_no_verifier_file_is_a_finding() -> None:
    planted = {"kind": "planted.receipt"}
    with mock.patch.dict(receipt.MODULE_VERIFIERS, {"planted.receipt": "integrations/none/receipt.py"}):
        assert "does not have" in receipt.verify_any(json.dumps(planted).encode())[0]
    for kind in ("planted.receipt", ["headronist.receipt"], None):  # unregistered, or not a name at all
        assert receipt.verify_any(json.dumps({"kind": kind}).encode())


def main() -> int:
    for case in (
        test_every_published_tool_is_listed_and_called_by_its_short_name,
        test_a_refusal_is_the_modules_own_and_exits_1,
        test_verify_reports_every_check_and_fails_on_one,
        test_the_receipt_command_reads_a_design_receipt,
        test_a_module_kind_with_no_verifier_file_is_a_finding,
    ):
        case()
        print(f"  ok    {case.__name__}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
