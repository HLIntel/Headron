"""The README's sample is what the check returns, so the page cannot promise a result the tool no longer gives."""

import json
import re
import unittest
from pathlib import Path

from headronist import mcp

README = Path(__file__).resolve().parents[1] / "README.md"


class ReadmeSampleTests(unittest.TestCase):
    def test_sample_errors_are_the_ones_returned(self):
        text = README.read_text(encoding="utf-8")
        args = json.loads(re.search(r"quality_check --args '(\{.*\})'", text).group(1))
        shown = json.loads(re.search(r'"errors": (\[.*?\n\])', text, re.S).group(1))
        params = {"name": "design_quality_check", "arguments": args}
        answer = mcp.dispatch({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": params})
        result = json.loads(answer["result"]["content"][0]["text"])
        self.assertFalse(result["ok"])
        self.assertEqual(shown, result["errors"])
