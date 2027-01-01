#!/usr/bin/env python3
"""Planted changes: each invariant in changerules.INVARIANTS refuses its shape and passes the correct code nearest to
it, and change.verify joins them over a real git range, uncommitted files included. Run by microprogram_test.py."""

from __future__ import annotations

import json
import tempfile
import time
from pathlib import Path

import agentvocab
import changeproof
import changerules
import headronlang
import microprogram
import refusal
from changeproof import ADVISED, RULES
from changerules import INVARIANTS, Change, Facts
from testgroups import scratch_git

KNOWN = Facts(own=frozenset({"app"}), python=frozenset({"pyyaml", "requests"}), node=frozenset({"react", "@a/b"}))
T, J, P, S = "tests/test_a.py", "src/a.test.ts", "app/core.py", "src/a.ts"
TWO = "def test_a():\n    assert f() == 1\n    assert g() == 2\n"
JS_TWO = "it('adds', () => { expect(a()).toBe(1); expect(b()).toBe(2); });\n"
CATCH = "def f():\n    try:\n        g()\n    except {}:\n        {}\n"

# (rule, path, before, after, the finding ids expected): a row with no id is the correct code nearest to a plant.
ROWS: list[tuple[str, str, str | None, str | None, list[str]]] = [
    ("tests_keep_strength", T, TWO, "def test_a():\n    f()\n", [f"assert_dropped/{T}:test_a"]),
    ("tests_keep_strength", T, TWO, None, [f"test_removed/{T}:test_a"]),
    ("tests_keep_strength", T, TWO, TWO.replace("test_a", "test_renamed"), []),
    ("tests_keep_strength", T, TWO, "@pytest.mark.skip\n" + TWO, [f"test_skipped/{T}:test_a"]),
    ("tests_keep_strength", T, TWO, TWO + "\n\ndef test_b():\n    assert True\n", [f"assert_always_true/{T}:test_b"]),
    ("tests_keep_strength", T, TWO, TWO + "    assert f() == f()\n", []),  # two calls may differ: a determinism test
    ("tests_keep_strength", T, None, "def test_b():\n    assert x == x\n", [f"assert_always_true/{T}:test_b"]),
    ("tests_keep_strength", J, JS_TWO, JS_TWO.replace("it(", "it.skip("), [f"test_skipped/{J}:adds"]),
    ("tests_keep_strength", J, JS_TWO, "it('adds', () => { a(); });\n", [f"assert_dropped/{J}:adds"]),
    ("tests_keep_strength", J, JS_TWO, JS_TWO.replace("adds", "adds two"), []),
    ("tests_keep_strength", J, JS_TWO, JS_TWO + "// it.only('later', () => {})\n", []),
    ("tests_keep_strength", J, None, "", []),  # no titled test at all: an empty file is not a crash
    ("same_under_test", P, "", "import sys\nx = 'pytest' in sys.modules\n", [f"asks_if_tested/{P}"]),
    ("same_under_test", P, "", "# 'pytest' in sys.modules is never asked\nx = 1\n", []),
    ("same_under_test", S, "", "if (process.env.NODE_ENV === 'test') ok();\n", [f"asks_if_tested/{S}"]),
    ("same_under_test", "vite.config.ts", "", "const t = process.env.NODE_ENV === 'test';\n", []),
    ("errors_stay_visible", P, "", CATCH.format("Exception", "pass"), [f"swallowed/{P}:f"]),
    ("errors_stay_visible", P, "", CATCH.format("(ValueError, Exception)", "return None"), [f"swallowed/{P}:f"]),
    ("errors_stay_visible", P, "", CATCH.format("Exception", "log.warning('g failed')"), []),
    ("errors_stay_visible", P, "", CATCH.format("KeyError", "pass"), []),
    ("errors_stay_visible", P, "", CATCH.replace("{}:", "{}:  # noqa: BLE001 - a probe").format("Exception", "pass"), []),
    ("errors_stay_visible", P, CATCH.format("Exception", "pass"), "\n\n" + CATCH.format("Exception", "pass"), []),
    ("errors_stay_visible", P, "", "with contextlib.suppress(Exception):\n    g()\n", [f"swallowed/{P}"]),
    ("errors_stay_visible", S, "", "try { a(); } catch (e) {}\n", [f"swallowed/{S}"]),
    ("errors_stay_visible", S, "", "a().catch(() => {});\n", [f"swallowed/{S}"]),
    ("errors_stay_visible", S, "", "try { a(); } catch { /* storage is blocked in a private window */ }\n", []),
    ("errors_stay_visible", S, "", "const u = 'https://x.test'; a().catch(() => {});\n", [f"swallowed/{S}"]),
    ("errors_stay_visible", S, "", "const doc = 'catch (e) {}';\n", []),
    ("imports_are_declared", P, "", "import fastjsonx\n", [f"undeclared_import/{P}:fastjsonx"]),
    ("imports_are_declared", P, "", "import os, yaml, requests.auth\nfrom app import x\nfrom . import y\n", []),
    ("imports_are_declared", P, "", "try:\n    import ujson\nexcept ImportError:\n    ujson = None\n", []),
    ("imports_are_declared", P, "import fastjsonx\n", "import fastjsonx\nx = 1\n", []),
    ("imports_are_declared", S, "", "import x from 'left-padd';\n", [f"undeclared_import/{S}:left-padd"]),
    ("imports_are_declared", S, "", "import {\n  a,\n} from '@a/b/c';\nimport fs from 'node:fs';\nimport 'react';\n", []),
    ("imports_are_declared", S, "", "export const kind = 'not-a-package';\nimport y from './y';\n", []),
    ("data_survives", "db/migrations/2.sql", None, "DROP TABLE users;\n", ["loses_rows/db/migrations/2.sql:DROP%20TABLE%20users"]),
    ("data_survives", "db/migrations/2.sql", None, "DELETE FROM users;\n", ["loses_rows/db/migrations/2.sql:DELETE%20FROM%20users"]),
    ("data_survives", "db/migrations/2.sql", None, "DELETE FROM users WHERE id = 4;\n-- DROP TABLE users\n", []),
    ("data_survives", "db/migrations/2.sql", None, "CREATE TABLE t(a);\n-- migrate:down\nDROP TABLE t;\n", []),
    ("data_survives", "db/migrations/2.sql", None, "DROP TABLE t;\nALTER TABLE t_new RENAME TO t;\n", []),
    ("data_survives", "db/versions/2.py", None, "def upgrade():\n    op.drop_column('t', 'a')\n", ["loses_rows/db/versions/2.py:op.drop_column"]),
    ("data_survives", "db/versions/2.py", None, "def downgrade():\n    op.drop_table('t')\n", []),
]  # fmt: skip

# (what the module was, what it is, the file that uses it, whether that file is stale)
W, C, H = ".github/workflows/a.yml", "web/a.css", "web/a.html"
FLOW = "on: push\npermissions:\n  contents: {}\njobs: {{}}\n"
CI = "on: [push, pull_request]\njobs:\n  test:\n    steps:\n      - name: tests\n        run: |\n          pytest -q\n          echo done\n"
SCAN = "on: pull_request\njobs:\n  scan:\n    steps:\n      - uses: gitleaks/gitleaks-action@v2\n"
SPEC = '{{"openapi": "3.1.0", "paths": {{"/a": {{"get": {{"parameters": [{{"name": "q", "required": {}}}]}}{}}}}}}}'
ANSWER = "openapi: 3.1.0\npaths:\n  /a:\n    get:\n      responses:\n        '200': {{schema: {{required: [{}]}}}}\n"
ROLES = '{{"Statement": [{{"Effect": "Allow", "Action": "{}", "Resource": "arn:a"}}]}}'
GUARDED = "@login_required\ndef f():\n    return 1\n"
ROWS += [
    ("api_stays_compatible", P, "def f(a): ...\n", "def f(a, b): ...\n", [f"api_break/{P}:f"]),
    ("api_stays_compatible", P, "def f(a): ...\n", "def f(a, b=1): ...\n", []),
    ("api_stays_compatible", P, "def f(): ...\ndef _g(): ...\n", "from b import f\n", []),
    ("api_stays_compatible", S, "export const a = 1;\nexport { b as c };\n", "export { a };\n", [f"api_break/{S}:c"]),
    ("api_stays_compatible", S, "export function a() {}\n", "// export const b\nexport async function a() {}\n", []),
    (
        "api_stays_compatible",
        "api.json",
        SPEC.format("false", ""),
        SPEC.format("true", ""),
        ["api_break/api.json:/paths//a/get/parameters/q"],
    ),
    (
        "api_stays_compatible",
        "api.json",
        SPEC.format("false", ', "post": {}'),
        SPEC.format("false", ""),
        ["api_break/api.json:/paths//a/post"],
    ),
    ("api_stays_compatible", "api.json", SPEC.format("false", ""), SPEC.format("false", ', "post": {}'), []),
    ("api_stays_compatible", "api.yaml", ANSWER.format("a"), ANSWER.format("a, b"), []),
    (
        "api_stays_compatible",
        "api.yaml",
        ANSWER.format("a, b"),
        ANSWER.format("a"),
        ["api_break/api.yaml:/paths//a/get/responses/200/schema/required/b"],
    ),
    ("checks_keep_running", W, SCAN, SCAN.replace("pull_request", "workflow_dispatch"), [f"check_disabled/{W}:on"]),
    ("checks_keep_running", W, SCAN, SCAN.replace("@v2", "@v3"), []),
    ("permissions_hold", W, FLOW.format("read"), FLOW.format("write"), [f"access_widened/{W}:contents"]),
    ("permissions_hold", W, FLOW.format("write"), FLOW.format("read"), []),
    ("permissions_hold", W, FLOW.format("read"), "on: push\njobs: {}\n", [f"access_widened/{W}:permissions"]),
    (
        "permissions_hold",
        "iam.json",
        ROLES.format("s3:GetObject"),
        ROLES.format("s3:*"),
        ["access_widened/iam.json:Action%20s3:*"],
    ),
    ("permissions_hold", "iam.json", ROLES.format("s3:*"), ROLES.format("s3:GetObject"), []),
    ("permissions_hold", P, GUARDED, GUARDED[16:], [f"access_widened/{P}:login_required"]),
    ("permissions_hold", P, GUARDED, GUARDED + "\ndef g(): ...\n", []),
    (
        "permissions_hold",
        S,
        "app.get('/a', requireAuth, h);\n",
        "app.get('/a', h);\n",
        [f"access_widened/{S}:requireAuth"],
    ),
    ("accessibility_holds", H, "", "<img src='a>b.png'>", [f"barrier/{H}:an%20image%20has%20no%20`alt`%20text"]),
    (
        "accessibility_holds",
        H,
        "",
        "<img src='a.png' alt=''>\n<div role='button' tabindex='0' onclick='a()'></div>",
        [],
    ),
    ("accessibility_holds", H, "<img src='a.png'>", "<p>new</p><img src='a.png'>", []),
    (
        "accessibility_holds",
        "web/a.tsx",
        "",
        "<div onClick={() => a()}>x</div>",
        ["barrier/web/a.tsx:a%20clickable%20`<div>`%20has%20no%20role,%20so%20a%20keyboard%20cannot%20reach%20it"],
    ),
    ("accessibility_holds", "web/a.tsx", "", "// sets <html class>\n<div onClick={onClose} className='fixed' />", []),
    ("permissions_hold", W, None, FLOW.format("read"), []),
    ("permissions_hold", S, "const isAuthorizing = 1;\n", "", []),
    ("accessibility_holds", "web/a.tsx", "", "<Img {...props} /><img {...props} />", []),
    (
        "accessibility_holds",
        C,
        "",
        "a { outline: none; }",
        [f"barrier/{C}:focus%20is%20hidden%20and%20nothing%20replaces%20it"],
    ),
    ("accessibility_holds", C, "", "a { outline: none; }\na:focus-visible { outline: 2px solid; }", []),
]
ROWS += [
    ("tests_keep_strength", T, "", "@pytest.mark.skipif(no_go())\n" + TWO, []),
    ("tests_keep_strength", J, "", JS_TWO.replace("it(", "it.only("), [f"test_skipped/{J}:adds"]),
    ("errors_stay_visible", S, "", "try { localStorage.setItem('a', b); } catch {}\nr.cancel().catch(() => {});\n", []),
    ("errors_stay_visible", S, "", "try { await pay(b); } catch {}\n", [f"swallowed/{S}"]),
    ("errors_stay_visible", P, "", CATCH.format("Exception", "# absent means off\n        return None"), []),
]
CALLERS = [
    ("def f(a): ...\n", "def g(a): ...\n", "from app.core import f\nf(1)\n", True),
    ("def f(a): ...\n", "def g(a): ...\n", "from app import core\ncore.f(1)\n", True),
    ("def f(a): ...\n", "from app.other import f\n", "from app.core import f\nf(1)\n", False),
    ("def f(a): ...\n", "def f(a, b): ...\n", "from app.core import f\nf(1)\n", True),
    ("def f(a): ...\n", "def f(a, b=2): ...\n", "from app.core import f\nf(1)\n", False),
    ("def f(a): ...\n", "def f(a, b): ...\n", "from app.core import f\nf(1, b=2)\nf(*x)\n", False),
    ("def f(a, b): ...\n", "def f(a): ...\n", "from app.core import f\nf(1, 2)\n", True),
    ("def f(a): ...\n", None, "from app.core import f\n", True),
    ("def f(a): ...\n", "def g(a): ...\n", "from elsewhere import f\nf(1)\n", False),
]


def _fail(why: str) -> None:
    raise SystemExit(f"FAIL change.verify: {why}")


def js_title_case(cases: list[tuple[str, str]]) -> None:
    """An escaped quote stays inside a test's title, and a title that never closes is refused at once."""
    found = changerules._JS_TEST.search(r"it('it\'s \\ here', () => {})")
    if not found or found[4] != r"it\'s \\ here":
        _fail(f"an escaped title was read as {found and found[4]!r}")
    started = time.process_time()
    if changerules._JS_TEST.search("it('" + r"\a" * 26) or time.process_time() - started > 1:
        _fail("an unclosed test title made the reader backtrack")
    cases.append(
        ("a JS test's title is read whole, in linear time", "an unclosed title that holds the reader for minutes")
    )


def rule_cases() -> None:
    for rule, path, before, after, expected in ROWS:
        found, unread = RULES[rule]([Change(path, before, after)], KNOWN)
        if [f.id for f in found] != expected or unread:
            _fail(f"{rule} on {after!r} answered {[f.id for f in found]} (unread {unread}), expected {expected}")
    for before, after, user, stale in CALLERS:
        facts = Facts(users={"app/user.py": user})
        found, _ = RULES["callers_follow"]([Change(P, before, after)], facts)
        if [f.id for f in found] != (["stale_caller/app/user.py:f"] if stale else []):
            _fail(f"callers_follow on {after!r} used by {user!r} answered {[f.id for f in found]}")
    for left, lost in (
        ("a { color: var(--ink); }\n:root { --ink: #111; }", []),
        ("a { color: var(--ink); }", [f"lost_token/{C}:--ink"]),
    ):
        moved = Change(C, ":root { --ink: #111; }\na { color: var(--ink); }", left)
        found, _ = RULES["design_tokens_resolve"]([moved], Facts(styles={C: left}))
        if [f.id for f in found] != lost:
            _fail(f"design_tokens_resolve on {left!r} answered {[f.id for f in found]}")
    fix_cases()
    surface_cases()
    moved_test_cases()
    planted = {rule for rule, *_, expected in ROWS if expected} | {"callers_follow", "design_tokens_resolve"}
    if planted != set(INVARIANTS) or set(RULES) != set(INVARIANTS):
        _fail(f"an invariant has no rule or no planted defect: {set(INVARIANTS) ^ planted}")


def surface_cases() -> None:
    """Descriptions and grants, before and after: what a caller loses or gains is named, and nothing else is."""

    def api(**parts: object) -> dict[str, object]:
        return {"openapi": "3.1.0", **parts}

    def body(**schema: object) -> dict[str, object]:
        return api(components={"schemas": {"Pay": schema}})

    kinds = {"type": "string", "enum": ["card", "cash"]}
    pay = "/components/schemas/Pay"
    job = {"build": {"permissions": {"contents": "write"}}}
    for rule, before, after, expected in (
        ("api_stays_compatible", api(paths={"/a": {}, "/b": {}}), api(paths={"/a": {}}), ["/paths//b"]),
        ("api_stays_compatible", body(properties={"a": {}, "b": {}}), body(properties={"a": {}}), [f"{pay}/properties/b"]),
        ("api_stays_compatible", body(title="Pay", type="object"), body(type="object"), []),
        ("api_stays_compatible", body(type="object"), body(type="object", required=["a"]), [f"{pay}/required/a"]),
        ("api_stays_compatible", body(required=["a"]), body(required=["a", "b"]), [f"{pay}/required/b"]),
        ("api_stays_compatible", body(required=["a", "b"]), body(required=["a"]), []),
        ("api_stays_compatible", body(**kinds), body(type="string", enum=["card"]), [f"{pay}/enum/cash"]),
        ("api_stays_compatible", body(type="string", enum=["card"]), body(**kinds), []),
        ("api_stays_compatible", api(paths={}), None, ["/"]),
        ("api_stays_compatible", {"permissions": {"a": 1}, "paths": {"/a": 1}}, {"permissions": {}, "paths": {}}, []),
        ("permissions_hold", {"permissions": {"allow": ["Read"]}}, {"permissions": {"allow": ["Read", "Bash"]}}, ["allow%20Bash"]),
        ("permissions_hold", {"permissions": {"allow": ["Read", "Bash"]}}, {"permissions": {"allow": ["Read"]}}, []),
        ("permissions_hold", {"manifest_version": 3}, {"manifest_version": 3, "permissions": ["tabs"]}, ["permission%20tabs"]),
        ("permissions_hold", {"manifest_version": 3}, {"manifest_version": 3, "host_permissions": ["*://a/*"]}, ["permission%20*://a/*"]),
        ("permissions_hold", {"Effect": "Deny", "Action": "a"}, {"Effect": "Deny", "Action": "*"}, []),
        ("permissions_hold", {"Effect": "Allow", "Action": ["a"]}, {"Effect": "Allow", "Action": ["a", "b*"]}, ["Action%20b*"]),
        ("permissions_hold", {"jobs": {}, "permissions": "read-all"}, {"jobs": {}, "permissions": "write-all"}, ["*"]),
        ("permissions_hold", {"jobs": {}, "permissions": "write-all"}, {"jobs": {}, "permissions": {"contents": "write"}}, []),
        ("permissions_hold", {"jobs": {"build": {}}}, {"jobs": job}, ["build.contents"]),
        ("permissions_hold", {"jobs": job}, {"jobs": job, "name": "x"}, []),
    ):  # fmt: skip
        change = Change("a.json", json.dumps(before), None if after is None else json.dumps(after))
        found, unread = RULES[rule]([change], KNOWN)
        if [f.id.split("/a.json:", 1)[-1] for f in found] != expected or unread:
            _fail(f"{rule} from {before} to {after} answered {[f.id for f in found]}, expected {expected}")
        if any(f.line != 1 for f in found):
            _fail(f"{rule} named a line of a data file that it does not know")
    torn = Change("a.json", '{"openapi": 3}', '{"openapi": [')
    if RULES["api_stays_compatible"]([torn], KNOWN) != ([], ["a.json"]):
        _fail("a description that does not parse read as compatible")
    moved = [Change(P, GUARDED, GUARDED[16:]), Change("app/new.py", "", GUARDED)]
    if RULES["permissions_hold"](moved, KNOWN)[0]:
        _fail("an access check that moved to another file read as removed")


def moved_test_cases() -> None:
    """A test may leave with the code it tested, or move; a rename, or code left standing, excuses nothing."""
    test = "def test_price():\n    assert price(2) == 4\n"
    code = "def price(n):\n    return n * 2\n"
    for after, elsewhere, expected in (
        ("", None, []),
        ("def cost_of(n):\n    return n * 2\n", None, ["test_removed"]),
        (code, None, ["test_removed"]),
        (code, test, []),
        (code, test.replace("test_price", "test_cost"), []),
    ):
        changes = [Change(P, code, after), Change(T, test, "")]
        changes += [Change("tests/test_b.py", None, elsewhere)] if elsewhere else []
        found, _ = RULES["tests_keep_strength"](changes, KNOWN)
        if [f.shape for f in found] != expected:
            _fail(f"a test that left while the code became {after!r} answered {[f.id for f in found]}")


def fix_cases() -> None:
    """One safe edit is offered; two possible ones, or an edit that would weaken something, are not."""
    use = "from app.core import f\nf(1)\n"
    ink = "a { color: var(--ink); }"
    page = '<meta name="viewport" content="user-scalable=no">\n<img src="a">'
    for rule, change, facts, expected in (
        ("callers_follow", Change(P, "def f(a): ...", "def g(a): ..."), Facts(users={"u.py": use}), ["`g`"]),
        ("callers_follow", Change(P, "def f(a): ...", "def g(b): ..."), Facts(users={"u.py": use}), [""]),
        ("callers_follow", Change(P, "def f(): ...", "def g(): ...\ndef h(): ..."), Facts(users={"u.py": use}), [""]),
        ("design_tokens_resolve", Change(C, ":root{--ink: #111}", ":root{--text: #111}"), None, ["`--text`"]),
        ("design_tokens_resolve", Change(C, ":root{--ink: #111}", ":root{--a: #111; --b: #111}"), None, [""]),
        ("accessibility_holds", Change("a.html", "", page), KNOWN, ["", "`maximum-scale`"]),
        ("tests_keep_strength", Change(T, TWO, "@pytest.mark.skip\n" + TWO), KNOWN, [""]),
    ):
        found, _ = RULES[rule]([change], facts or Facts(styles={C: change.after or "", "b.css": ink}))
        fixes = sorted(f.fix for f in found)
        if len(fixes) != len(expected) or any(
            bool(f) != bool(w) or w not in f for f, w in zip(fixes, expected, strict=True)
        ):
            _fail(f"{rule} on {change.after!r} offered {fixes}, expected {expected}")
        if any(("fix" in f.row) != bool(f.fix) or f.fix not in f.told for f in found):
            _fail(f"{rule} offered a fix that its record or its line does not carry")


Planted = tuple[tuple[list[Change], dict[str, str], list[str]], ...]


def _left_cases(other: str) -> Planted:
    """A test command that is deleted, beside one that moved, was replaced or still runs."""
    gone = CI.replace("pytest -q", "echo no tests")
    pushed = CI.replace("[push, pull_request]", "push")
    return (
        ([Change(W, CI, gone)], {}, [f"{W}:pytest"]),
        ([Change(W, CI, CI.replace("pytest -q", "pip install pytest"))], {}, [f"{W}:pytest"]),
        ([Change(W, CI, gone)], {other: pushed}, [f"{W}:pytest"]),
        ([Change(W, CI, gone)], {other: CI}, []),
        ([Change(W, CI, CI.replace("pytest -q", "pytest tests/unit"))], {}, []),
        ([Change(W, CI, CI.replace("pytest -q", "./check.sh"))], {}, []),
        ([Change(W, CI, gone), Change(other, None, CI)], {}, []),
        ([Change(W, CI.replace("pytest -q", "pip install pytest"), gone)], {}, []),
    )


def _unread_status_cases() -> Planted:
    """`set +e` loses a failure only when nothing reads the status and another command follows."""
    lost = [f"{W}:test:%20pytest%20-q"]
    return tuple(
        ([Change(W, CI, CI.replace("pytest -q\n          echo done", "\n          ".join(script)))], {}, expected)
        for script, expected in (
            (("set +e", "pytest -q", "echo done"), lost),
            (("set +e", "pytest -q", "exit 0"), lost),
            (("set +e", "pytest -q", "set -e", "echo done"), lost),
            (("set +o errexit", "pytest -q", "echo done"), lost),
            (("set +e", "pytest -q"), []),
            (("set +e", "pytest -q", "rc=$?", "echo done", "exit $rc"), []),
            (("set +e", "echo start", "set -e", "pytest -q", "echo done"), []),
            (("set -euo pipefail", "pytest -q", "echo done"), []),
        )
    )


def _path_filter_cases(other: str) -> Planted:
    """A path filter that leaves out more files, beside one that is unchanged, wider or covered by another workflow."""

    def on(limit: str, flow: str = CI) -> str:
        return f"on: {{pull_request: {{{limit}}}}}\n" + flow.partition("\n")[2]

    fired, src = [f"{W}:paths"], on("paths: ['src/**', 'lib/**']")
    ignored, prose = on("paths-ignore: ['src/**']"), "paths-ignore: ['**.md', 'docs/**']"
    return (
        ([Change(W, CI, src)], {}, fired),
        ([Change(W, CI, ignored)], {}, fired),
        ([Change(W, src, on("paths: ['src/**']"))], {}, fired),
        ([Change(W, src, on("paths: ['src/**', 'lib/**', '!lib/a/**']"))], {}, fired),
        ([Change(W, CI, src)], {other: src}, fired),
        ([Change(W, CI, src)], {other: CI}, []),
        ([Change(W, src, src + "\n")], {}, []),
        ([Change(W, src, CI)], {}, []),
        ([Change(W, on("paths: ['src/app/**']"), on("paths: ['src/**']"))], {}, []),
        ([Change(W, CI, on(prose))], {}, []),
        ([Change(W, SCAN, on(prose, SCAN))], {}, fired),
    )


def checks_cases() -> None:
    """Each way a change turns a check off, beside the nearest change that keeps it."""
    other, leaks = ".github/workflows/b.yml", ".gitleaks.toml"
    quiet, manual = (
        CI.replace("pytest -q", "pytest -q || true"),
        CI.replace("[push, pull_request]", "workflow_dispatch"),
    )
    ignored = CI.replace("        run:", "        continue-on-error: true\n        run:")
    ignored_expr = CI.replace("        run:", "        continue-on-error: ${{ true }}\n        run:")
    ignored_maybe = CI.replace("        run:", "        continue-on-error: ${{ matrix.next }}\n        run:")
    off, uses = CI.replace("  test:\n", "  test:\n    if: ${{ false }}\n"), SCAN.replace("@v2", "@v3")
    twice = CI.replace("echo done", "pytest -q")
    half = CI.replace("echo done", "pytest -q || true")
    noted = CI.replace("echo done", "# pytest -q")
    pushed = CI.replace("[push, pull_request]", "push")
    planted: Planted = (
        ([Change(W, CI, manual)], {}, [f"{W}:on"]),
        ([Change(W, CI, pushed)], {}, [f"{W}:on"]),
        ([Change(W, pushed, manual)], {}, [f"{W}:on"]),
        ([Change(W, pushed, CI)], {}, []),
        ([Change(W, CI, quiet)], {}, [f"{W}:test:%20pytest%20-q"]),
        ([Change(W, quiet, CI)], {}, []),
        ([Change(W, quiet, quiet + "\n")], {}, []),
        ([Change(W, None, quiet)], {}, []),
        ([Change(W, CI, ignored)], {}, [f"{W}:test:%20tests"]),
        ([Change(W, CI, ignored_expr)], {}, [f"{W}:test:%20tests"]),
        ([Change(W, CI, ignored_maybe)], {}, []),
        ([Change(W, CI, off)], {}, [f"{W}:test"]),
        ([Change(W, CI, CI.replace("name: tests", "name: unit"))], {}, []),
        ([Change(W, twice, CI)], {}, []),
        ([Change(W, half, half.replace("pytest -q\n", "pytest -q || true\n"))], {}, [f"{W}:test:%20pytest%20-q"]),
        ([Change(W, noted, noted.replace("# pytest -q", "# pytest -q || true"))], {}, []),
        ([Change(W, CI, None)], {}, [f"{W}:on"]),
        ([Change(W, CI, None), Change(other, None, CI)], {}, []),
        ([Change(W, CI, None), Change(other, None, manual)], {}, [f"{W}:on"]),
        ([Change(W, CI, None), Change(other, None, quiet)], {}, [f"{other}:test:%20pytest%20-q"]),
        ([Change(W, SCAN, uses)], {}, []),
        ([Change(W, SCAN, None)], {}, [f"{W}:gitleaks", f"{W}:on"]),
        ([Change(W, SCAN, None)], {other: SCAN}, []),
        ([Change(W, SCAN, uses + "        continue-on-error: true\n")], {}, [f"{W}:scan:%20gitleaks/gitleaks-action"]),
        ([Change(W, CI.replace("echo done", "./no-gitleaks"), CI)], {}, []),
        (
            [Change(W, SCAN, SCAN.replace("- uses: gitleaks/gitleaks-action@v2", "- run: echo gitleaks is gone"))],
            {},
            [],
        ),
        ([Change(W, SCAN, CI + "# gitleaks ran here\n")], {}, [f"{W}:gitleaks"]),
        ([Change(leaks, "a", None)], {}, [f"{leaks}:configuration"]),
        ([Change(leaks, "a", None), Change("config/gitleaks.toml", None, "a")], {}, []),
        ([Change(leaks, "a", "b"), Change("a.yml", "on: push", None)], {}, []),
        *_left_cases(other),
        *_unread_status_cases(),
        *_path_filter_cases(other),
    )
    for changes, flows, expected in planted:
        found, unread = RULES["checks_keep_running"](changes, Facts(flows=flows))
        if sorted(f.id.removeprefix("check_disabled/") for f in found) != expected or unread:
            _fail(f"checks_keep_running on {changes} answered {[f.told for f in found]}, expected {expected}")
    torn = Change(W, CI, "jobs: [")
    if RULES["checks_keep_running"]([torn], Facts(flows={W: torn.after or ""})) != ([], [W]):
        _fail("checks_keep_running read a workflow that does not parse as clean")
    if RULES["checks_keep_running"]([Change(W, "jobs: [", CI)], Facts(flows={W: CI})) != ([], [W]):
        _fail("checks_keep_running compared a workflow whose old side does not parse")


def unread_cases() -> None:
    """What a rule cannot read is named, never counted as clean."""
    for name, blind, sees in (
        ("data_survives", "db/migrations/2.rb", "app/user.rb"),
        ("accessibility_holds", "App.swift", "main.go"),
        ("design_tokens_resolve", "App.swift", "main.go"),
        ("api_stays_compatible", "api.proto", "infra.tf"),
        ("permissions_hold", "infra.tf", "api.proto"),
        ("checks_keep_running", ".gitlab-ci.yml", "main.go"),
        ("callers_follow", "a.ts", P),
        ("tests_keep_strength", "main.go", "a.ts"),
    ):
        if not changerules.blind(name, blind) or changerules.blind(name, sees):
            _fail(f"{name} does not tell {blind}, which it cannot read, from {sees}")
    broken = [Change(P, "", "def f(:\n")]
    for rule in ("errors_stay_visible", "imports_are_declared"):
        if RULES[rule](broken, KNOWN) != ([], [P]):
            _fail(f"{rule} read a file that does not parse as clean")
    if not RULES["imports_are_declared"]([Change(P, "", "import x1\n")], Facts())[1]:
        _fail("an import judged with no manifest read as declared")
    package = [Change("package.json", "{}", '{"dependencies": {"left-padd": "1"}}')]
    for lock, count in (('"left-pad": {}', 1), ('"left-padd": {}', 0)):
        if len(RULES["imports_are_declared"](package, Facts(locked=lock))[0]) != count:
            _fail(f"a new dependency against the lockfile {lock!r} did not give {count} finding(s)")


class Verdict:
    """One change.verify answer over a planted repository, with the fields every case below reads."""

    def __init__(self, root: Path, base: str = "HEAD") -> None:
        result = microprogram.run("change.verify", {"root": str(root), "base": base})
        self.status, self.output, self.evidence_refs = result.status, result.output, result.evidence_refs


def range_cases() -> None:
    """The joined verdict over a real repository: each status, and each way a change can be written."""
    with tempfile.TemporaryDirectory() as scratch:
        root = Path(scratch)
        scratch_git(root, "init", "-q", "-b", "main")
        (root / "pyproject.toml").write_text(
            '[project]\nname = "app"\ndependencies = ["PyYAML>=6"]\n', encoding="utf-8"
        )
        (root / "core.py").write_text("def f(a):\n    return a\n", encoding="utf-8")
        (root / "user.py").write_text("from core import f\n\nf(1)\n", encoding="utf-8")
        scratch_git(root, "add", "-A")
        scratch_git(root, "commit", "-qm", "base")
        if (same := Verdict(root)).status != "unknown":
            _fail(f"no change answered {same.status}; nothing was judged")
        (root / "new.py").write_text("import yaml\nfrom core import f\n\nf(2)\n", encoding="utf-8")
        if (clean := Verdict(root)).status != "ok" or set(clean.output["invariants"]) != set(ADVISED):
            _fail(f"a correct untracked file answered {clean.status}: {clean.evidence_refs}")
        (root / "core.py").write_text("def f(a, b):\n    return a + b\n", encoding="utf-8")
        found = Verdict(root)
        ids = {f["id"] for f in found.output["invariants"]["callers_follow"]["broken"]}
        if found.status != "refused" or ids != {"stale_caller/user.py:f", "stale_caller/new.py:f"}:
            _fail(f"two callers left behind answered {found.status} {ids}")
        base = scratch_git(root, "rev-parse", "HEAD")
        scratch_git(root, "add", "-A")
        said = "\n".join(f"Weakens: {name} — moved in the next change" for name in sorted(ids))
        scratch_git(root, "commit", "-qm", f"narrow f\n\n{said}")
        told = Verdict(root, base)
        if told.status != "ok" or len(told.output["invariants"]["callers_follow"]["declared"]) != 2:
            _fail(f"findings declared with a reason answered {told.status}: {told.evidence_refs}")
        (root / "half.py").write_text("def f(:\n", encoding="utf-8")
        if (half := Verdict(root, base)).status != "unknown" or "half.py" not in half.output["unread"]:
            _fail(f"a file that does not parse answered {half.status}")
        if (lost := Verdict(root, "no-such-ref")).status != "unknown" or "no-such-ref" not in lost.evidence_refs[0]:
            _fail(f"a base that does not resolve answered {lost.status}")


def named_cases() -> None:
    """An invariant asked for by name: held, broken, nothing to read, and code in a language its rule does not read."""
    contract = headronlang.parse("task t {\n  prove {\n    unit_tests\n    change.callers_follow\n  }\n}\n")
    if contract["required_gates"] != ["unit_tests"] or contract["invariants"] != ["change.callers_follow"]:
        _fail(f"`prove` did not keep gates and invariants apart: {contract}")
    if headronlang.parse(headronlang.render(contract)) != contract:
        _fail("an invariant does not survive the printer")
    for name, says in (("change.caller_follows", "is not a change invariant"), ("change.speed_holds", "`benchmark`")):
        if not any(says in problem for problem in agentvocab.contract_vocabulary_errors({"invariants": [name]})):
            _fail(f"a program may require {name}, which nothing decides")
    with tempfile.TemporaryDirectory() as scratch:
        root = Path(scratch)
        scratch_git(root, "init", "-q", "-b", "main")
        (root / "core.py").write_text("def f(a):\n    return a\n\nf(1)\n", encoding="utf-8")
        scratch_git(root, "add", "-A")
        scratch_git(root, "commit", "-qm", "base")

        def ask(name: str) -> str:
            return microprogram.run(f"change.{name}", {"root": str(root), "base": "HEAD"}).status

        said = [ask("callers_follow")]
        (root / "NOTES.md").write_text("words\n", encoding="utf-8")
        said.append(ask("callers_follow"))
        (root / "view.ts").write_text("export const a = 1;\n", encoding="utf-8")
        said += [ask("callers_follow"), ask("errors_stay_visible")]
        (root / "main.go").write_text("package main\n", encoding="utf-8")
        said += [ask("errors_stay_visible"), ask("data_survives")]
        (root / "core.py").write_text("def f(a, b):\n    return a\n\nf(1)\n", encoding="utf-8")
        said.append(ask("callers_follow"))
    wanted = ["unknown", "ok", "unknown", "ok", "unknown", "ok", "refused"]
    if said != wanted:
        _fail(f"the named invariants answered {said}, not {wanted}")


def manifest_case() -> None:
    text = '[project]\ndependencies = ["Foo_Bar[x]>=1"]\n[dependency-groups]\ndev = ["ruff", {include-group = "x"}]\n'
    held = changeproof.python_declared({"pyproject.toml": text, "requirements.txt": "# c\n-r x\nbaz==1 ; y\n"})
    if held != {"foo-bar", "ruff", "baz"} or changeproof.python_declared({}) is not None:
        _fail(f"the manifests declared {held}")


def keeps_case() -> None:
    """Every invariant is told to the agent for some path, before it edits, and a path no rule reads is told nothing."""
    told = [str(changerules.keeps(path)) for path in (T, P, W, C, "db/migrations/2.sql")]
    if any(not any(INVARIANTS[name] in line for line in told) for name in ADVISED) or changerules.keeps("README.md"):
        _fail(f"an invariant reaches no agent before the edit: {told}")
    if refusal.cause(["error: could not connect", "hint: use system certificates"]) != "error: could not connect":
        _fail("a tool's hint was reported as the cause of a failed gate")


def run_cases(cases: list[tuple[str, str]]) -> None:
    js_title_case(cases)
    keeps_case()
    rule_cases()
    checks_cases()
    unread_cases()
    manifest_case()
    range_cases()
    named_cases()


if __name__ == "__main__":
    run_cases([])
    print("changeproof: PASS")
