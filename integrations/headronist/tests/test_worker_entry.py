"""The Worker's fetch handler, driven with a stub `workers` runtime module."""

import asyncio
import json
import pathlib
import sys
import types
import unittest


class _Response:
    def __init__(self, body, status=200, headers=None):
        self.body, self.status, self.headers = body, status, headers or {}


class _Request:
    method = "POST"

    def __init__(self, body):
        self._body = body

    async def text(self):
        return self._body


def _fetch(body):
    stub = types.ModuleType("workers")
    stub.Response, stub.WorkerEntrypoint = _Response, object
    sys.modules["workers"] = stub
    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "worker"))
    try:
        import entry

        return asyncio.run(entry.Default().fetch(_Request(body)))
    finally:
        sys.path.pop(0)
        sys.modules.pop("workers", None)
        sys.modules.pop("entry", None)


class WorkerEntryTests(unittest.TestCase):
    def test_parse_errors_are_jsonrpc_400s(self):
        for body in ("{not json", "[" * 100000):
            with self.subTest(body=body[:12]):
                response = _fetch(body)
                self.assertEqual(response.status, 400)
                self.assertEqual(json.loads(response.body)["error"]["code"], -32700)

    def test_ping_is_answered(self):
        response = _fetch(json.dumps({"jsonrpc": "2.0", "id": 3, "method": "ping"}))
        self.assertEqual(json.loads(response.body), {"jsonrpc": "2.0", "id": 3, "result": {}})


if __name__ == "__main__":
    unittest.main()
