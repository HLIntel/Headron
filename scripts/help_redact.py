"""Headron Help sensitive result redactor (contract v1).

Scrubs API keys, bearer tokens, private keys, passwords, and sensitive credentials
from strings before rendering in Help or serializing receipts.
"""

from __future__ import annotations

import re

# Compiled regex patterns for credential shapes
_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"(?i)(bearer\s+)[a-zA-Z0-9_\-\.]{16,}", re.ASCII),
    re.compile(r"(?i)(api[_\-]?key\s*[:=]\s*['\"]?)[a-zA-Z0-9_\-]{16,}['\"]?", re.ASCII),
    re.compile(r"(?i)(password\s*[:=]\s*['\"]?)[^\s'\"]{6,}['\"]?", re.ASCII),
    re.compile(r"(?i)(secret\s*[:=]\s*['\"]?)[a-zA-Z0-9_\-]{16,}['\"]?", re.ASCII),
    re.compile(r"\bAKIA[0-9A-Z]{16}\b", re.ASCII),
    re.compile(r"\b(?:sk|rk)_(?:live|test)_[0-9A-Za-z]{10,}\b", re.ASCII),
    re.compile(r"\bxox[baprs]-[0-9A-Za-z-]{10,}\b", re.ASCII),
    re.compile(r"\bAIza[0-9A-Za-z_-]{35}\b", re.ASCII),
    re.compile(r"\b(?:oai-|sk-(?:proj|svcacct|admin|ant)-)[A-Za-z0-9_-]{20,}", re.ASCII),
    re.compile(r"\b(?:ak|hd_sess)_[A-Za-z0-9_-]{12,}\b", re.ASCII),
    re.compile(r"\bgh[pousr]_[A-Za-z0-9]{36,}\b", re.ASCII),
    re.compile(r"\bgithub_pat_[A-Za-z0-9_]{60,}\b", re.ASCII),
    re.compile(r"\bglpat-[a-zA-Z0-9_\-]{20,}\b", re.ASCII),
    re.compile(r"\bnpm_[A-Za-z0-9]{36}\b", re.ASCII),
    re.compile(r"\bpypi-AgEIcHlwaS5vcmc[A-Za-z0-9_\-]{50,}\b", re.ASCII),
    re.compile(
        r"-----BEGIN (?:RSA |EC |OPENSSH |DSA |PGP |ENCRYPTED )?PRIVATE KEY-----[\s\S]+?-----END (?:RSA |EC |OPENSSH |DSA |PGP |ENCRYPTED )?PRIVATE KEY-----"
    ),
)


def redact_text(text: str) -> str:
    """Scrub credential and token occurrences from text."""
    if not text:
        return ""
    result = text
    for pattern in _PATTERNS:
        result = pattern.sub(r"\1[REDACTED]" if pattern.groups > 0 else "[REDACTED]", result)
    return result
