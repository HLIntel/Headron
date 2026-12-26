"""MCP stdio adapter for agent runtimes. Stdout is protocol-only.

Every request line gets an answer: an oversized or unparseable line is a
JSON-RPC error with id null, never silence the client has to time out on.
"""

import json
import sys

from .mcp import dispatch

MAX_LINE = 65536


def _error(code, message, ident=None):
    return {"jsonrpc": "2.0", "id": ident, "error": {"code": code, "message": message}}


def _write(payload):
    sys.stdout.write(json.dumps(payload, separators=(",", ":")) + "\n")
    sys.stdout.flush()


def _read(stream):
    """One line capped at MAX_LINE bytes; the rest of an oversized line is drained, not buffered."""
    line = stream.readline(MAX_LINE + 1)
    if len(line) <= MAX_LINE or line.endswith(b"\n"):
        return line, False
    while True:
        rest = stream.readline(MAX_LINE)
        if not rest or rest.endswith(b"\n"):
            return b"", True


def main():
    stream = sys.stdin.buffer
    while True:
        line, oversized = _read(stream)
        if oversized:
            _write(_error(-32600, f"Request line exceeds {MAX_LINE} bytes"))
            continue
        if not line:
            return
        if not line.strip():
            continue
        try:
            message = json.loads(line)
        except (ValueError, UnicodeError, RecursionError):
            _write(_error(-32700, "Parse error"))
            continue
        try:
            result = dispatch(message)
        except Exception:
            result = _error(-32603, "Internal error", message.get("id") if isinstance(message, dict) else None)
        if result is not None:
            _write(result)


if __name__ == "__main__":
    main()
