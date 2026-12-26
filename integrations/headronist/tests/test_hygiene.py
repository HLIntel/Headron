import tempfile
import unittest
from pathlib import Path

from headronist.hygiene import audit


class HygieneTests(unittest.TestCase):
    def test_detects_broken_link_and_personal_path(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "docs").mkdir()
            (root / "assets").mkdir()
            (root / "AGENTS.md").write_text("Instructions", encoding="utf-8")
            (root / "README.md").write_text("[missing](docs/missing.md)\n/" + "Users/example/project", encoding="utf-8")
            result = audit(root)
            self.assertFalse(result["ok"])
            self.assertEqual({e["kind"] for e in result["errors"]}, {"invalid-local-link", "personal-path"})
            (root / "docs" / "missing.md").write_text("Guide", encoding="utf-8")
            (root / "README.md").write_text("[guide](docs/missing.md)", encoding="utf-8")
            self.assertTrue(audit(root)["ok"])

    def test_detects_email_in_llms_and_worker(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "worker").mkdir()
            (root / "llms.txt").write_text("contact someone@" + "personal-mail.net", encoding="utf-8")
            (root / "worker" / "wrangler.jsonc").write_text("// owner: a.b@" + "corp.io", encoding="utf-8")
            kinds = {(e["file"], e["kind"]) for e in audit(root)["errors"]}
            self.assertEqual(kinds, {("llms.txt", "email-address"), ("worker/wrangler.jsonc", "email-address")})
            (root / "llms.txt").write_text("contact user@example.com", encoding="utf-8")
            (root / "worker" / "wrangler.jsonc").write_text("// no owner", encoding="utf-8")
            self.assertTrue(audit(root)["ok"])
