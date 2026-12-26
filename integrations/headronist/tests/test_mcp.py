import json
import subprocess
import sys
import unittest
from pathlib import Path

from headronist.mcp import dispatch

ROOT = Path(__file__).resolve().parents[1]


class MCPTests(unittest.TestCase):
    def test_stdio_reports_bad_json_and_recovers(self):
        ping = json.dumps({"jsonrpc": "2.0", "id": 2, "method": "ping"})
        result = subprocess.run(
            [sys.executable, "-m", "headronist.mcp_stdio"],
            cwd=ROOT,
            input="{broken\n" + ping + "\n",
            capture_output=True,
            text=True,
            timeout=10,
            check=True,
        )
        responses = [json.loads(line) for line in result.stdout.splitlines()]
        self.assertEqual(responses[0]["error"]["code"], -32700)
        self.assertEqual(responses[1]["id"], 2)

    def test_stdio_reports_oversized_request(self):
        result = subprocess.run(
            [sys.executable, "-m", "headronist.mcp_stdio"],
            cwd=ROOT,
            input="x" * 65537 + "\n",
            capture_output=True,
            text=True,
            timeout=10,
            check=True,
        )
        self.assertEqual(json.loads(result.stdout)["error"]["code"], -32600)

    def test_stdio_survives_malformed_receipt(self):
        requests = [
            {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "tools/call",
                "params": {"name": "design_verify_receipt", "arguments": {"receipt": {"checks": [None]}}},
            },
            {"jsonrpc": "2.0", "id": 2, "method": "ping"},
        ]
        result = subprocess.run(
            [sys.executable, "-m", "headronist.mcp_stdio"],
            cwd=ROOT,
            input="".join(json.dumps(r) + "\n" for r in requests),
            capture_output=True,
            text=True,
            timeout=10,
            check=True,
        )
        responses = [json.loads(line) for line in result.stdout.splitlines()]
        self.assertFalse(responses[0]["result"]["structuredContent"]["ok"])
        self.assertEqual(responses[1]["id"], 2)

    def test_initialize(self):
        r = dispatch({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})
        self.assertEqual(r["result"]["serverInfo"]["name"], "headronist-design")

    def test_list(self):
        r = dispatch({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
        for tool in r["result"]["tools"]:
            self.assertEqual(
                tool["annotations"],
                {"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True, "openWorldHint": False},
            )
            for field, schema in tool["inputSchema"]["properties"].items():
                self.assertTrue(schema.get("description"), (tool["name"], field))
        names = [x["name"] for x in r["result"]["tools"]]
        self.assertIn("design_intake", names)
        self.assertIn("design_discover", names)
        self.assertIn("design_inspect", names)
        self.assertIn("design_recommend_assets", names)
        self.assertIn("design_visual_prompt", names)
        self.assertIn("design_graph_guidance", names)
        self.assertIn("design_composition_check", names)

    def test_quality_rejects_css_without_html(self):
        for extra in ({}, {"foreground": "#ffffff", "background": "#000000"}):
            result = dispatch(
                {
                    "jsonrpc": "2.0",
                    "id": 1,
                    "method": "tools/call",
                    "params": {"name": "design_quality_check", "arguments": {"css": "body{line-height:0.1}", **extra}},
                }
            )["result"]
            self.assertTrue(result["isError"])
            self.assertIn("css requires html", result["content"][0]["text"])

    def test_discover(self):
        r = dispatch(
            {
                "jsonrpc": "2.0",
                "id": 3,
                "method": "tools/call",
                "params": {"name": "design_discover", "arguments": {"query": "landing"}},
            }
        )
        self.assertFalse(r["result"]["isError"])

    def test_recommend_assets(self):
        r = dispatch(
            {
                "jsonrpc": "2.0",
                "id": 4,
                "method": "tools/call",
                "params": {"name": "design_recommend_assets", "arguments": {"intent": "security network"}},
            }
        )
        self.assertFalse(r["result"]["isError"])
        data = json.loads(r["result"]["content"][0]["text"])
        self.assertEqual(data["kind"], "abstract")

    def test_visual_prompt(self):
        r = dispatch(
            {
                "jsonrpc": "2.0",
                "id": 5,
                "method": "tools/call",
                "params": {
                    "name": "design_visual_prompt",
                    "arguments": {"kind": "hero", "intent": "AI safety platform launch"},
                },
            }
        )
        self.assertFalse(r["result"]["isError"])
        data = json.loads(r["result"]["content"][0]["text"])
        self.assertEqual(data["kind"], "hero")

    def test_visual_prompt_preserves_explicit_context(self):
        response = dispatch(
            {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "tools/call",
                "params": {
                    "name": "design_visual_prompt",
                    "arguments": {
                        "kind": "hero",
                        "intent": "A useful hero",
                        "text": ["Exact words"],
                        "references": ["Product screenshot"],
                        "constraints": ["Mobile crop"],
                    },
                },
            }
        )
        data = json.loads(response["result"]["content"][0]["text"])
        self.assertEqual(data["exactText"], ["Exact words"])
        self.assertEqual(data["referenceContext"], ["Product screenshot"])
        self.assertEqual(data["constraints"], ["Mobile crop"])

    def test_graph_guidance(self):
        r = dispatch(
            {
                "jsonrpc": "2.0",
                "id": 6,
                "method": "tools/call",
                "params": {
                    "name": "design_graph_guidance",
                    "arguments": {"data_shape": "time-series", "purpose": "trend"},
                },
            }
        )
        self.assertFalse(r["result"]["isError"])
        data = json.loads(r["result"]["content"][0]["text"])
        self.assertTrue(len(data["recommendations"]) > 0)

    def test_composition_check(self):
        r = dispatch(
            {
                "jsonrpc": "2.0",
                "id": 7,
                "method": "tools/call",
                "params": {
                    "name": "design_composition_check",
                    "arguments": {"html": "<main><h1>Clear Headline</h1><p>Body copy.</p></main>"},
                },
            }
        )
        self.assertFalse(r["result"]["isError"])
        data = json.loads(r["result"]["content"][0]["text"])
        self.assertEqual(data["status"], "advisory")
        self.assertEqual(data["warnings"], [])

    def _quality(self, arguments):
        return dispatch(
            {
                "jsonrpc": "2.0",
                "id": 9,
                "method": "tools/call",
                "params": {"name": "design_quality_check", "arguments": arguments},
            }
        )["result"]

    def test_contrast_verdict_is_separate_from_the_ratio(self):
        low = self._quality({"foreground": "#9a9a9a", "background": "#bbbbbb"})
        self.assertFalse(low["isError"])
        self.assertEqual(low["structuredContent"]["contrast"], 1.466)
        self.assertFalse(low["structuredContent"]["ok"], "a 1.466:1 pair reported as a pass")
        self.assertEqual(set(low["structuredContent"]["wcag"].values()), {False})
        self.assertIn("4.5:1", low["structuredContent"]["errors"][0])
        large = self._quality({"foreground": "#767676", "background": "#ffffff"})["structuredContent"]
        self.assertTrue(large["ok"] and large["wcag"]["aa_normal"] and not large["wcag"]["aaa_normal"])
        mid = self._quality({"foreground": "#949494", "background": "#ffffff"})["structuredContent"]
        self.assertFalse(mid["ok"])
        self.assertTrue(mid["wcag"]["aa_large"] and not mid["wcag"]["aa_normal"])
        self.assertTrue(self._quality({"foreground": "#000000", "background": "#ffffff"})["structuredContent"]["ok"])

    def test_structured_content_equals_the_text_block(self):
        r = self._quality({"foreground": "#000000", "background": "#ffffff"})
        self.assertEqual(json.loads(r["content"][0]["text"]), r["structuredContent"])

    def test_graph_purpose_schema_is_the_runtime_enum(self):
        from headronist import visuals

        tools = dispatch({"jsonrpc": "2.0", "id": 3, "method": "tools/list"})["result"]["tools"]
        schema = next(x for x in tools if x["name"] == "design_graph_guidance")["inputSchema"]["properties"]["purpose"]
        self.assertEqual(schema["enum"], visuals.graph_purposes())
        for purpose in schema["enum"]:
            visuals.recommend_graph("categories", purpose=purpose)  # every advertised value is accepted
        with self.assertRaises(ValueError):
            visuals.recommend_graph("categories", purpose="show growth over quarters")

    def test_unknown(self):
        r = dispatch(
            {"jsonrpc": "2.0", "id": 8, "method": "tools/call", "params": {"name": "missing", "arguments": {}}}
        )
        self.assertTrue(r["result"]["isError"])

    def test_notification(self):
        self.assertIsNone(dispatch({"jsonrpc": "2.0", "method": "notifications/initialized"}))

    def test_advertised_intake_schema_is_canonical(self):
        schema = json.loads((Path(__file__).resolve().parents[1] / "contracts/intake.v1.schema.json").read_text())
        tools = dispatch({"jsonrpc": "2.0", "id": 1, "method": "tools/list"})["result"]["tools"]
        self.assertEqual(next(tool["inputSchema"] for tool in tools if tool["name"] == "design_intake"), schema)

    def test_tool_schema_rejects_invalid_and_unknown_arguments(self):
        cases = [
            ("design_recommend_assets", {"intent": "hero", "offline": "false"}),
            ("design_composition_check", {"html": "<p>x</p>", "typo": True}),
            ("design_discover", {"limit": True}),
            ("design_visual_prompt", {"kind": "hero", "intent": "a useful hero", "audience": []}),
            ("design_visual_prompt", {"kind": "hero", "intent": "a useful hero", "text": [42]}),
            ("design_intake", {"version": "1", "task": "web", "target": "x", "constraints": {"motion": "fast"}}),
        ]
        for name, arguments in cases:
            with self.subTest(name=name):
                response = dispatch(
                    {
                        "jsonrpc": "2.0",
                        "id": 1,
                        "method": "tools/call",
                        "params": {"name": name, "arguments": arguments},
                    }
                )
                self.assertTrue(response["result"]["isError"])

    def test_stdio_survives_invalid_tool_request(self):
        requests = [
            {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "tools/call",
                "params": {"name": "design_recommend_assets", "arguments": {"intent": "hero", "offline": "false"}},
            },
            {"jsonrpc": "2.0", "id": 2, "method": "ping"},
        ]
        result = subprocess.run(
            [sys.executable, "-m", "headronist.mcp_stdio"],
            cwd=ROOT,
            input="".join(json.dumps(r) + "\n" for r in requests),
            capture_output=True,
            text=True,
            timeout=10,
            check=True,
        )
        responses = [json.loads(line) for line in result.stdout.splitlines()]
        self.assertEqual([response["id"] for response in responses], [1, 2])
        self.assertTrue(responses[0]["result"]["isError"])
        self.assertEqual(responses[1]["result"], {})

    def _stdio(self, raw):
        result = subprocess.run(
            [sys.executable, "-m", "headronist.mcp_stdio"],
            cwd=ROOT,
            input=raw,
            capture_output=True,
            timeout=20,
            check=True,
        )
        return [json.loads(line) for line in result.stdout.decode().splitlines()]

    def test_stdio_answers_every_bad_line_and_keeps_serving(self):
        from headronist.mcp_stdio import MAX_LINE

        ping = json.dumps({"jsonrpc": "2.0", "id": 9, "method": "ping"}).encode() + b"\n"
        oversized = (
            json.dumps({"jsonrpc": "2.0", "id": 1, "method": "ping", "pad": "x" * (MAX_LINE * 3)}).encode() + b"\n"
        )
        verify_null_row = (
            json.dumps(
                {
                    "jsonrpc": "2.0",
                    "id": 2,
                    "method": "tools/call",
                    "params": {"name": "design_verify_receipt", "arguments": {"receipt": {"checks": [None]}}},
                }
            ).encode()
            + b"\n"
        )
        responses = self._stdio(oversized + b"{not json\n" + b"\xff\xfe\n" + verify_null_row + ping)
        self.assertEqual(
            [(r["id"], r.get("error", {}).get("code")) for r in responses],
            [(None, -32600), (None, -32700), (None, -32700), (2, None), (9, None)],
        )
        self.assertFalse(json.loads(responses[3]["result"]["content"][0]["text"])["ok"])

    def test_tool_exception_answers_the_request(self):
        from unittest.mock import patch

        with patch("headronist.receipt.verify_receipt", side_effect=AttributeError("boom")):
            response = dispatch(
                {
                    "jsonrpc": "2.0",
                    "id": 7,
                    "method": "tools/call",
                    "params": {"name": "design_verify_receipt", "arguments": {"receipt": {}}},
                }
            )
        self.assertEqual(response, {"jsonrpc": "2.0", "id": 7, "error": {"code": -32603, "message": "Internal error"}})


if __name__ == "__main__":
    unittest.main()
