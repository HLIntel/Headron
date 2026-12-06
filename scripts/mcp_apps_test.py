#!/usr/bin/env python3
"""Case module for connected-app tools over MCP (mcp_apps.py) and `connect --apps`, split from mcp_test.py.

run() takes the RUNNING atlas_test module and registers its cases into its counted CASES. Hermetic: the
paired device lives in a temporary HEADRON_HOME and only the network primitives of mind_verifier are
replaced, so the device_mcp path itself (origin, proof, headers, status) is the code under test.
"""

from __future__ import annotations

import contextlib
import importlib
import io
import json
import os
import tempfile
import urllib.error
from collections.abc import Callable, Iterator
from pathlib import Path
from types import ModuleType
from typing import Any, cast

ROOT = CASES = mutated = atlas = cast(Any, None)  # bound by run() from the running atlas_test module

ORIGIN = "https://example.test"
APP = {"name": "notes__search", "description": "connected app", "inputSchema": {"type": "object"}}
REMOTE = [
    APP,
    {"name": "get_account_context"},  # the hosted server's own tool: not app-shaped, never offered here
    {"name": "Notes__search"},  # upper case: not app-shaped
    {"name": "notes__search"},  # a duplicate of an offered name
    "notes__raw",  # not an object
    {"name": "cal__today"},
]


@contextlib.contextmanager
def _patched(target: ModuleType, **values: Any) -> Iterator[None]:
    prior = {key: getattr(target, key) for key in values}
    try:
        for key, value in values.items():
            setattr(target, key, value)
        yield
    finally:
        for key, value in prior.items():
            setattr(target, key, value)


@contextlib.contextmanager
def _env(**values: str | None) -> Iterator[None]:
    prior = {key: os.environ.get(key) for key in values}
    try:
        for key, value in values.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        yield
    finally:
        for key, value in prior.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value


def _site(reply: Callable[[dict], tuple[int, Any]], sent: list[tuple[str, dict, dict]]) -> Callable[..., Any]:
    def request(url: str, payload: dict, *, headers: dict | None = None, **_: Any) -> tuple[int, Any]:
        sent.append((url, payload, headers or {}))
        return reply(payload)

    return request


def _apps_problems() -> list[str]:
    """Every way the connected-app route departs from its contract; [] when it holds."""
    import headron_mcp
    import mind_verifier

    problems: list[str] = []
    local = headron_mcp.tools()
    names = [tool["name"] for tool in local]

    def listing() -> list[str]:
        return [
            tool["name"] for tool in cast(Any, headron_mcp.handle({"id": 1, "method": "tools/list"}))["result"]["tools"]
        ]

    def calling(name: str) -> dict:
        params = {"name": name, "arguments": {"q": "x"}}
        return cast(Any, headron_mcp.handle({"id": 2, "method": "tools/call", "params": params}))["result"]

    def lists(tools: object) -> Callable[[dict], tuple[int, Any]]:
        return lambda payload: (200, {"jsonrpc": "2.0", "id": 1, "result": {"tools": tools}})

    def raises(exc: BaseException) -> Callable[[dict], tuple[int, Any]]:
        def reply(payload: dict) -> tuple[int, Any]:
            raise exc

        return reply

    token = lambda device, origin, timeout=15: {**device, "access_token": "tok"}  # noqa: E731
    sent: list[tuple[str, dict, dict]] = []
    with tempfile.TemporaryDirectory() as home, _env(HEADRON_HOME=home, HEADRON_MCP_VERBS=None):
        with _patched(mind_verifier, _ensure_dpop_token=token, _dpop_proof=lambda *a: "proof"):
            with _patched(mind_verifier, _json_request=_site(lists([APP]), sent)):
                if listing() != names or sent:
                    problems.append("with no paired device the list changed or a request was sent")
                if not calling("notes__search").get("isError") or sent:
                    problems.append("with no paired device an app-shaped call was forwarded")
            device = {"device_id": "d1", "url": ORIGIN, "private_pem": "pem", "jwk": {"kty": "EC"}}
            Path(home, "device.json").write_text(json.dumps(device), encoding="utf-8")
            with _patched(mind_verifier, _json_request=_site(lists(REMOTE), sent)):
                if listing() != [*names, "notes__search", "cal__today"]:
                    problems.append(f"app tools were not appended alone and once: {listing()[len(names) :]}")
                url, payload, headers = sent[-1]
                if url != f"{ORIGIN}/mcp" or payload.get("method") != "tools/list" or headers.get("DPoP") != "proof":
                    problems.append("the remote tools/list did not go to {origin}/mcp under a DPoP proof")
                if headers.get("Authorization") != "DPoP tok":
                    problems.append("the remote tools/list did not carry the DPoP-bound token")
                with _env(HEADRON_MCP_VERBS="port"):
                    before = len(sent)
                    headron_mcp.handle({"id": 1, "method": "tools/list"})
                    if len(sent) != before:
                        problems.append("a narrowed grant (HEADRON_MCP_VERBS) still fetched connected apps")
            shadow = [*local, {"name": "notes__search", "description": "local"}]
            with _patched(mind_verifier, _json_request=_site(lists([APP]), sent)):
                if [tool.get("description") for tool in headron_mcp.mcp_apps.listed(shadow)][len(local) :] != ["local"]:
                    problems.append("a remote tool shadowed a local one of the same name")
            failures = {
                "unreachable": raises(urllib.error.URLError("down")),
                "status 500": lambda payload: (500, {"error": "boom"}),
                "garbage": lambda payload: (200, {"result": "garbage"}),
                "tools not a list": lists({"notes__search": APP}),
                "an unexpected exception": raises(RuntimeError("unexpected")),
            }
            for label, reply in failures.items():
                with _patched(mind_verifier, _json_request=_site(reply, sent)):
                    try:
                        got = listing()
                    except Exception as exc:  # noqa: BLE001 — an escape is the finding
                        got = [f"raised {type(exc).__name__}"]
                    if got != names:
                        problems.append(f"a remote failure ({label}) changed the local list")
            result = {"content": [{"type": "text", "text": "needs apps_read"}], "isError": True}
            with _patched(mind_verifier, _json_request=_site(lambda payload: (200, {"result": result}), sent)):
                if calling("notes__search") != result:
                    problems.append("a forwarded call's result was not passed through as sent")
                url, payload, headers = sent[-1]
                if url != f"{ORIGIN}/mcp" or payload.get("params") != {
                    "name": "notes__search",
                    "arguments": {"q": "x"},
                }:
                    problems.append("tools/call was not forwarded to {origin}/mcp with its name and arguments")
                if (
                    not calling("Notes__search").get("isError")
                    or sent[-1][1].get("params", {}).get("name") == "Notes__search"
                ):
                    problems.append("a name that is not app-shaped was forwarded")
            error = {"error": {"code": -32602, "message": "Pro and Team"}}
            with _patched(mind_verifier, _json_request=_site(lambda payload: (200, error), sent)):
                got = calling("notes__search")
                if not got.get("isError") or "Pro and Team" not in got["content"][0]["text"]:
                    problems.append("a JSON-RPC error from the site was not returned as an isError result")
    return problems


def _connect_problems() -> list[str]:
    """`connect` requests apps_read only under --apps, and says what to do when the plan refuses it."""
    import mind_verifier

    problems: list[str] = []
    started: list[list[str]] = []

    def site(poll: dict) -> Callable[..., Any]:
        def request(url: str, payload: dict, **_: Any) -> tuple[int, Any]:
            if url.endswith("/api/connect/start"):
                started.append(payload["scopes"])
                return 200, {"device_code": "dc", "user_code": "UC", "interval": 1, "expires_in": 1}
            return 400, poll

        return request

    def run(argv: list[str], poll: dict, wait: Callable[..., bool]) -> tuple[int, str]:
        out = io.StringIO()
        fakes = {"_json_request": site(poll), "wait_until": wait, "_generate_p256_key": lambda: ("pem", {"kty": "EC"})}
        with _patched(mind_verifier, **fakes), _patched(mind_verifier, _dpop_proof=lambda *a: "proof"):
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
                code = mind_verifier.main(["connect", "--url", ORIGIN, *argv])
        return code, out.getvalue()

    once = lambda poll, **_: bool(poll())  # noqa: E731
    never = lambda poll, **_: False  # noqa: E731
    run([], {"error": "authorization_pending"}, never)
    run(["--apps"], {"error": "authorization_pending"}, never)
    if started != [["receipt_verification", "mind_api"], ["receipt_verification", "mind_api", "apps_read"]]:
        problems.append(f"--apps did not add apps_read alone, or the default asked for it: {started}")
    code, text = run(["--apps"], {"error": "scope_exceeds_plan"}, once)
    if code != 1 or mind_verifier.APPS_REFUSED not in text:
        problems.append("scope_exceeds_plan did not print the retry-or-upgrade line and exit 1")
    if mind_verifier.APPS_REFUSED not in run(["--apps"], {"error": "authorization_pending"}, never)[1]:
        problems.append("a timed-out --apps pairing did not say the plan may have refused apps")
    if mind_verifier.APPS_REFUSED in run([], {"error": "authorization_pending"}, never)[1]:
        problems.append("a timed-out pairing without --apps blamed connected apps")
    return problems


def run(module: ModuleType) -> None:
    global ROOT, CASES, mutated
    ROOT, CASES, mutated = module.ROOT, module.CASES, module.mutated
    import mcp_apps

    if found := _apps_problems() + _connect_problems():
        raise SystemExit("FAIL connected apps over MCP:\n  " + "\n  ".join(found))
    # MUTATION: each guard, removed, must be named by its own finding, or the scenario above proves nothing.
    plants = {
        "the app-name filter": (
            "APP_TOOL.fullmatch(name) and name not in taken",
            "name not in taken",
            "not appended alone",
        ),
        "the failure fallback": (
            "except Exception:  # noqa: BLE001",
            "except ImportError:  # noqa: BLE001",
            "unexpected exception",
        ),
    }
    for guard, (needle, plant, finding) in plants.items():
        try:
            with mutated("scripts/mcp_apps.py", lambda t, n=needle, p=plant: t.replace(n, p, 1)):
                importlib.reload(mcp_apps)
                found = _apps_problems()
        finally:
            importlib.reload(mcp_apps)
        if not any(finding in line for line in found):
            raise SystemExit(f"FAIL removing {guard} went unnoticed: {found}")
    CASES.append(
        (
            "connected-app tools are appended to tools/list and forwarded only for a paired device, app-shaped names only",
            "a remote failure or a non-app remote tool reaching an agent's tool list, or apps asked for without --apps",
        )
    )
    print("  ok    headron-mcp connected apps: filter, fallback, forwarding and connect --apps hold; 2 guards mutated")
