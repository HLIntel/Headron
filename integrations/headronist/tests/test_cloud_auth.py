import io
import os
import unittest
from unittest.mock import patch

from headronist.cloud import application


class CloudAuthTests(unittest.TestCase):
    def test_non_ascii_authorization_fails_closed(self):
        status = []
        env = {
            "PATH_INFO": "/mcp",
            "REQUEST_METHOD": "POST",
            "HTTP_AUTHORIZATION": "Bearer é",
            "wsgi.input": io.BytesIO(),
        }
        with patch.dict(os.environ, {"HEADRONIST_API_TOKEN": "a" * 24}):
            application(env, lambda code, headers: status.append(code))
        self.assertEqual(status, ["401 Unauthorized"])

    def test_dispatch_exception_is_a_jsonrpc_error_not_a_crash(self):
        import json

        body = json.dumps({"jsonrpc": "2.0", "id": 5, "method": "ping"}).encode()
        status = []
        env = {
            "PATH_INFO": "/mcp",
            "REQUEST_METHOD": "POST",
            "HTTP_AUTHORIZATION": "Bearer " + "a" * 24,
            "CONTENT_LENGTH": str(len(body)),
            "wsgi.input": io.BytesIO(body),
        }
        with (
            patch.dict(os.environ, {"HEADRONIST_API_TOKEN": "a" * 24}),
            patch("headronist.cloud.dispatch", side_effect=RuntimeError("boom")),
        ):
            out = application(env, lambda code, headers: status.append(code))
        self.assertEqual(status, ["200 OK"])
        self.assertEqual(json.loads(b"".join(out))["error"]["code"], -32603)
        self.assertEqual(json.loads(b"".join(out))["id"], 5)
