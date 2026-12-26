import json
import re
import shutil
import tempfile
import unittest
from pathlib import Path

from headronist import designmd

ROOT = Path(__file__).resolve().parent.parent


class DesignMdExportTests(unittest.TestCase):
    def test_committed_views_match_tokens_css(self):
        self.assertEqual(designmd.check(ROOT), [])

    def test_drift_in_tokens_css_is_caught(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for rel in (designmd.TOKENS, designmd.DESIGN_MD, designmd.DTCG):
                (root / rel).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy(ROOT / rel, root / rel)
            self.assertEqual(designmd.check(root), [])
            css = (root / designmd.TOKENS).read_text(encoding="utf-8")
            (root / designmd.TOKENS).write_text(
                css.replace("--hd-color-accent: #a9c9ff", "--hd-color-accent: #ff0000", 1), encoding="utf-8"
            )
            self.assertEqual(len(designmd.check(root)), 2)

    def test_design_md_keeps_spec_section_order(self):
        order = [
            "Overview",
            "Colors",
            "Typography",
            "Layout",
            "Elevation & Depth",
            "Shapes",
            "Motion & Micro-interaction",
            "Voice & Content Strategy",
            "Components",
            "Do's and Don'ts",
        ]
        text = (ROOT / designmd.DESIGN_MD).read_text(encoding="utf-8")
        found = [h for h in re.findall(r"^## (.+)$", text, re.M) if h in order]
        self.assertEqual(found, [h for h in order if h in found])
        self.assertGreaterEqual(len(found), 8)

    def test_every_color_and_component_reference_resolves(self):
        tokens = designmd.design_tokens(designmd.load(ROOT))
        for component in tokens["components"].values():
            for ref in component.values():
                group, name = ref.strip("{}").split(".")
                self.assertIn(name, tokens[group], ref)

    def test_dtcg_aliases_resolve(self):
        data = json.loads((ROOT / designmd.DTCG).read_text(encoding="utf-8"))
        refs = re.findall(r"\{([a-z]+)\.([a-z0-9-]+)\}", json.dumps(data))
        self.assertTrue(refs)
        for group, name in refs:
            self.assertIn(name, data[group])


class FontRoleHomeTests(unittest.TestCase):
    def test_font_roles_are_defined_only_in_tokens_css(self):
        for rel in (
            "engines/typography/type.css",
            "components/primitives/web.css",
            "components/primitives/multiview.css",
        ):
            text = (ROOT / rel).read_text(encoding="utf-8")
            self.assertIsNone(re.search(r"--hd-font-[a-z-]+\s*:", text), rel)
        tokens = (ROOT / designmd.TOKENS).read_text(encoding="utf-8")
        for role in ("ui", "display", "editorial", "readable", "humanist", "geometric", "mono", "code"):
            self.assertRegex(tokens, r"--hd-font-%s\s*:" % role)


if __name__ == "__main__":
    unittest.main()
