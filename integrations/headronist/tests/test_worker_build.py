import json
import pathlib
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "worker"))
import build  # noqa: E402


class WorkerBuildTest(unittest.TestCase):
    def test_bundle_dispatches_tools_list(self):
        with tempfile.TemporaryDirectory() as tmp:
            dist = build.build(pathlib.Path(tmp) / "dist")
            self.assertTrue((dist / "entry.py").is_file())
            probe = "import json;from headronist import mcp;print(json.dumps(mcp.dispatch({'jsonrpc':'2.0','id':1,'method':'tools/list'})))"
            out = subprocess.run([sys.executable, "-c", probe], cwd=dist, capture_output=True, text=True, check=True)
            names = [tool["name"] for tool in json.loads(out.stdout)["result"]["tools"]]
            self.assertEqual(len(names), 9)
            self.assertIn("design_quality_check", names)
            self.assertIn("design_verify_receipt", names)
            self.assertTrue(all(name.startswith("design_") for name in names))
            check = """from headronist.mcp import dispatch
def call(arguments):
    return dispatch({"jsonrpc": "2.0", "id": 2, "method": "tools/call",
                     "params": {"name": "design_quality_check", "arguments": arguments}})["result"]
import json
empty = call({})
assert empty["isError"] and "full checkout" in empty["content"][0]["text"]
pair = call({"foreground": "#ffffff", "background": "#000000"})
assert not pair["isError"] and json.loads(pair["content"][0]["text"])["contrast"] == 21
"""
            subprocess.run([sys.executable, "-c", check], cwd=dist, check=True)


if __name__ == "__main__":
    unittest.main()
