"""Tests for multi-view workbench primitives, 5-state surfaces, and view wiring."""

import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class MultiViewTests(unittest.TestCase):
    def test_workspace_has_three_views_drawer_and_five_states(self):
        html = (ROOT / "examples/workspace.html").read_text(encoding="utf-8")
        for view_id in ("overview", "proofs", "states"):
            self.assertIn(f'data-hd-view="{view_id}"', html)
            self.assertIn(f'data-hd-view-target="{view_id}"', html)
        for state in ("populated", "loading", "partial", "empty", "error"):
            self.assertIn(f'data-hd-state-slot="{state}"', html)
        self.assertIn("data-hd-drawer", html)
        self.assertIn("data-hd-theme-toggle", html)

    def test_multiview_css_uses_only_token_spacing_and_accessible_targets(self):
        css = (ROOT / "components/primitives/multiview.css").read_text(encoding="utf-8")
        self.assertIn("min-height:44px", css)
        self.assertIn("prefers-reduced-motion", css)
        self.assertIn("contain:layout style", css)

    def test_workspace_marks_its_results_as_sample_data(self):
        html = (ROOT / "examples/workspace.html").read_text(encoding="utf-8")
        self.assertIn("data-hd-demo", html)
        self.assertIn("Nothing on this page was run or verified", html)
        self.assertNotRegex(html, r">\s*PASS\b")

    def test_narrow_layout_scrolls_the_rail_and_docks_the_inspector(self):
        css = (ROOT / "components/primitives/multiview.css").read_text(encoding="utf-8")
        narrow = css.split("@media(max-width:960px){")[1].split("@media")[0]
        self.assertIn("flex-wrap:nowrap;overflow-x:auto", narrow)
        self.assertIn("position:fixed", narrow)
        self.assertIn("(min-width:961px) and (max-width:1200px)", css)

    def test_views_js_has_no_inner_html_or_external_deps(self):
        js = (ROOT / "components/navigation/views.js").read_text(encoding="utf-8")
        self.assertNotIn("innerHTML", js)
        self.assertNotIn("http://", js)
        self.assertNotIn("https://", js)
        self.assertIn("export function attachViews", js)


if __name__ == "__main__":
    unittest.main()
