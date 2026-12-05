"""Versioned Help output transport; input length has no declared ceiling."""

from __future__ import annotations

import json
from typing import Any, cast

from atlascore import atlas

VERSION = "headron.help/1"


def valid_envelope(value: object) -> bool:
    """Validate the transport envelope; the dispatcher owns the result payload."""
    if not isinstance(value, dict) or value.get("version") != VERSION:
        return False
    if value.get("status") == "ok":
        return set(value) == {"version", "status", "result"} and isinstance(value["result"], dict)
    if value.get("status") == "error":
        return (
            set(value) == {"version", "status", "error"}
            and isinstance(value["error"], str)
            and value["error"] in {"unsupported_version", "output_overflow", "invalid_result"}
        )
    return False


def _strings_fit(value: object, limit: int) -> bool:
    """Reject oversized strings and cyclic containers before the encoder creates chunks."""
    active: set[int] = set()
    stack = [iter((value,))]
    owners: list[int | None] = [None]
    while stack:
        try:
            item = next(stack[-1])
        except StopIteration:
            stack.pop()
            owner = owners.pop()
            if owner is not None:
                active.remove(owner)
            continue
        if isinstance(item, str):
            if len(item) > limit:
                return False
        elif type(item) in (dict, list, tuple):
            identity = id(item)
            if identity in active:
                raise ValueError("cyclic result")
            active.add(identity)
            values = (
                (v for pair in item.items() for v in pair)
                if isinstance(item, dict)
                else iter(cast("list[object] | tuple[object, ...]", item))
            )
            stack.append(iter(values))
            owners.append(identity)
    return True


def _encode_bounded(envelope: dict[str, Any], limit: int) -> bytes | None:
    """Stop collecting UTF-8 chunks as soon as the declared limit is exceeded."""
    if not _strings_fit(envelope, limit):
        return None
    output = bytearray()
    encoder = json.JSONEncoder(ensure_ascii=False, allow_nan=False, separators=(",", ":"))
    for chunk in encoder.iterencode(envelope):
        data = chunk.encode("utf-8")
        if len(output) + len(data) + 1 > limit:
            return None
        output.extend(data)
    output.extend(b"\n")
    return bytes(output)


def encode_response(version: str, result: object) -> tuple[bytes, bool]:
    """Encode a validated envelope, failing explicitly rather than truncating output."""
    limit = atlas()["agent_policy"]["default_budgets"]["output_bytes"]
    if type(limit) is not int or limit <= 0:
        raise ValueError("invalid declared output budget")
    error = None
    if version != VERSION:
        error = "unsupported_version"
    elif not isinstance(result, dict):
        error = "invalid_result"
    envelope: dict[str, Any] = (
        {"version": VERSION, "status": "error", "error": error}
        if error
        else {"version": VERSION, "status": "ok", "result": result}
    )
    if not valid_envelope(envelope):
        raise ValueError("invalid transport envelope")
    try:
        encoded = _encode_bounded(envelope, limit)
    except (TypeError, ValueError, RecursionError):
        envelope = {"version": VERSION, "status": "error", "error": "invalid_result"}
        encoded = _encode_bounded(envelope, limit)
    if encoded is None:
        envelope = {"version": VERSION, "status": "error", "error": "output_overflow"}
        encoded = _encode_bounded(envelope, limit)
    if not valid_envelope(envelope) or encoded is None:
        raise ValueError("declared output budget cannot fit error envelope")
    return encoded, envelope["status"] == "ok"
