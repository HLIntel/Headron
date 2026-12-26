import contextlib
import io
import json
import unittest

from headronist import mcp, receipt, verify

# Ceiling, never raised to fit growth: tools/list ships into every agent session.
TOOLS_LIST_MAX_BYTES = 8600


def _call(method, params=None):
    message = {"jsonrpc": "2.0", "id": 1, "method": method}
    if params is not None:
        message["params"] = params
    return mcp.dispatch(message)


class CoreHandoffTests(unittest.TestCase):
    def test_handoff_names_real_core_commands(self):
        for needle in ("pip install headron", "headron verify --receipt", "github.com/HLIntel/Headron"):
            self.assertIn(needle, receipt.CORE_HANDOFF)

    def test_initialize_carries_handoff_once(self):
        result = _call("initialize")["result"]
        self.assertEqual(result["instructions"], receipt.CORE_HANDOFF)

    def test_tool_replies_do_not_repeat_handoff(self):
        reply = _call("tools/call", {"name": "design_discover", "arguments": {"query": "dashboard"}})
        self.assertNotIn("pip install headron", json.dumps(reply))

    def test_verify_stdout_stays_pure_json(self):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = verify.main(["--json"])
        self.assertIn(code, (0, 1, 2))
        self.assertEqual(json.loads(out.getvalue())["kind"], receipt.KIND)
        self.assertIn("pip install headron", err.getvalue())


class ContextBudgetTests(unittest.TestCase):
    def test_tools_list_stays_under_ceiling(self):
        size = len(json.dumps(_call("tools/list")))
        self.assertLessEqual(size, TOOLS_LIST_MAX_BYTES)

    def test_intake_still_rejects_unknown_fields(self):
        reply = _call(
            "tools/call",
            {"name": "design_intake", "arguments": {"version": "1", "task": "web", "target": "x", "bogus": 1}},
        )
        self.assertTrue(reply["result"]["isError"])


if __name__ == "__main__":
    unittest.main()
