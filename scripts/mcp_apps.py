#!/usr/bin/env python3
"""Connected Harness apps offered as MCP tools, read through this machine's paired Connect device.

Split out of headron_mcp.py so that server stays under MAX_CODE_LINES. A device paired with
`mind_verifier.py connect --apps` holds the `apps_read` scope; the hosted /mcp then lists the user's
connected apps as read-only tools named `<app>__<tool>`. This module appends those names to the local
tools/list and forwards a call for one of them to the hosted /mcp under the device's DPoP-bound token.

THE LOCAL LIST IS THE ROUTE; THE REMOTE ONE IS AN ADDITION. No paired device, a narrowed grant
(HEADRON_MCP_VERBS), an unreachable site, a refused token or an unreadable reply all leave the local list
exactly as it was. A remote name that is not app-shaped, or that a local tool already uses, is dropped:
the hosted /mcp also lists its own tools, and those are not this server's to offer.
"""

from __future__ import annotations

import os
import re
from typing import Any

from mind_verifier import device_mcp, paired_device

APP_TOOL = re.compile(r"[a-z0-9]+__.+")  # `<app>__<tool>`; matched whole, never searched
LIST_TIMEOUT = 4  # seconds: tools/list is on every client's start path
CALL_TIMEOUT = 30  # seconds: a forwarded call reads a third-party app
LIST_LIMIT = 1 << 20  # bytes of a remote tools/list read before it counts as unreadable


def _offered() -> bool:
    # A NARROWED GRANT HIDES APP TOOLS: HEADRON_MCP_VERBS names local verbs only, so an agent given a
    # narrowed set was not given the user's apps either.
    return os.environ.get("HEADRON_MCP_VERBS") is None and paired_device() is not None


def _remote_tools(local: list[dict]) -> list[dict]:
    if not _offered():
        return []
    reply = device_mcp({"jsonrpc": "2.0", "id": 1, "method": "tools/list"}, timeout=LIST_TIMEOUT, limit=LIST_LIMIT)
    tools = ((reply or {}).get("result") or {}).get("tools")
    if not isinstance(tools, list):
        return []
    taken = {tool["name"] for tool in local}
    added = []
    for tool in tools:
        name = tool.get("name") if isinstance(tool, dict) else None
        if isinstance(name, str) and APP_TOOL.fullmatch(name) and name not in taken:
            taken.add(name)
            added.append(tool)
    return added


def listed(local: list[dict]) -> list[dict]:
    """The local tools, then every connected-app tool the paired site lists; the local list on any failure."""
    try:
        return [*local, *_remote_tools(local)]
    except Exception:  # noqa: BLE001 — the remote list is an addition; the local one is the route
        return local


def routes(name: str) -> bool:
    """True when `name` is a connected-app tool this server forwards rather than refuses."""
    return bool(APP_TOOL.fullmatch(name)) and _offered()


def call(name: str, arguments: dict) -> dict[str, Any]:
    """tools/call forwarded to the paired site's /mcp; its result as sent, or an isError result."""
    rpc = {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": name, "arguments": arguments}}
    reply = device_mcp(rpc, timeout=CALL_TIMEOUT, limit=LIST_LIMIT) or {}
    result = reply.get("result")
    if isinstance(result, dict) and isinstance(result.get("content"), list):
        return result
    error = reply.get("error")
    message = error.get("message") if isinstance(error, dict) else None
    text = f"the connected-app call failed: {message or 'the paired site did not answer'}"
    return {"content": [{"type": "text", "text": text}], "isError": True}
