#!/usr/bin/env python3
"""An in-toto Statement signed with an SSH key in a DSSE envelope.

WHY. A `.ron` verifies from its own bytes, but only Headron reads one. An in-toto Statement with the public test-result
predicate names the commit that was tested, what it was tested against and what passed, so another tool can read it.
And a signature on a bundle says only who packed it. Someone else who runs the checks again (`--reproduce`) signs what
they saw as a file of its own, so the bundle never changes and the second word rests on a second key.

proves: a listed, unrevoked key signed exactly this Statement, and the Statement is the one this bundle makes, with
  nothing more marked reproduced than checks the bundle says ran
does_not_prove: that the signer ran anything. On one machine an agent that can reach a key can sign what it likes, so
  a signature is worth what keeping its key from the work's author is worth. That two keys belong to two people; or
  that a stock DSSE verifier reads the signature, which is an SSH one (`ssh-keygen -Y verify`) over the DSSE encoding
closed_by: receiptexport_test.py
"""

from __future__ import annotations

import base64
import hashlib
import json
import tempfile
from pathlib import Path
from typing import Any

import receiptsign
from receipt import MAX_RECEIPT_BYTES, canonical

MAX_ENVELOPE_BYTES = 4 * ((MAX_RECEIPT_BYTES + 2) // 3) + 65536
STATEMENT_TYPE = "https://in-toto.io/Statement/v1"
TEST_RESULT = "https://in-toto.io/attestation/test-result/v0.1"
DSSE_PAYLOAD_TYPE = "application/vnd.in-toto+json"
NAMESPACE = "headron-attestation"


def _encoded(payload: bytes) -> bytes:
    """DSSE's pre-authentication encoding: the type and the payload are signed together."""
    return f"DSSEv1 {len(DSSE_PAYLOAD_TYPE)} {DSSE_PAYLOAD_TYPE} {len(payload)} ".encode("ascii") + payload


def key_id(signature: bytes) -> str:
    """The sha256 of the public key an SSH signature carries, or "" when these bytes are not one."""
    try:
        wire = base64.b64decode(b"".join(signature.splitlines()[1:-1]), validate=True)
    except ValueError:
        return ""
    size = int.from_bytes(wire[10:14], "big")  # SSHSIG v1 carries the key as its first length-prefixed string
    if not wire.startswith(b"SSHSIG\x00\x00\x00\x01") or not 0 < size <= len(wire) - 14:
        return ""
    return hashlib.sha256(wire[14 : 14 + size]).hexdigest()


def seal(statement: Any, key: Path) -> tuple[dict[str, Any] | None, list[str]]:
    """The Statement in a DSSE envelope signed with this SSH key, or None and why not."""
    payload = canonical(statement)
    with tempfile.TemporaryDirectory() as folder:
        out = Path(folder) / "statement.sig"
        if findings := receiptsign.sign_detached(_encoded(payload), key, out, NAMESPACE):
            return None, findings
        signature = out.read_bytes()
    if not (named := key_id(signature)):
        return None, ["invalid SSH signature"]
    signed = {"keyid": named, "sig": base64.b64encode(signature).decode("ascii")}
    payload_text = base64.b64encode(payload).decode("ascii")
    return {"payloadType": DSSE_PAYLOAD_TYPE, "payload": payload_text, "signatures": [signed]}, []


def unseal(raw: bytes, signed_by: str, trust: Path, revoked: Path | None = None) -> tuple[Any, str, list[str]]:
    """(the Statement, the key that signed it, findings): the first two hold only when there are no findings."""
    try:
        if len(raw) > MAX_ENVELOPE_BYTES:
            return None, "", ["DSSE envelope exceeds size limit"]
        envelope = json.loads(raw)
        payload, signatures = base64.b64decode(envelope["payload"], validate=True), envelope["signatures"]
        if envelope.get("payloadType") != DSSE_PAYLOAD_TYPE or not isinstance(signatures, list) or len(signatures) != 1:
            return None, "", ["invalid DSSE envelope shape"]
        signature = base64.b64decode(signatures[0]["sig"], validate=True)
    except (KeyError, TypeError, ValueError, RecursionError):
        return None, "", ["malformed DSSE envelope"]
    with tempfile.TemporaryDirectory() as folder:
        held = Path(folder) / "statement.sig"
        held.write_bytes(signature)
        if findings := receiptsign.verify_detached(_encoded(payload), held, signed_by, trust, revoked, NAMESPACE):
            return None, "", findings
    try:
        return json.loads(payload), key_id(signature), []
    except (ValueError, RecursionError):
        return None, "", ["malformed in-toto Statement in envelope"]
