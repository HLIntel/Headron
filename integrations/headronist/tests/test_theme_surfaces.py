"""Backgrounds must follow the theme: a fixed opaque colour breaks light or dark."""

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DECLARATION = re.compile(r"background(?:-color)?\s*:\s*([^;}]+)")
RGB = re.compile(r"rgba?\(([^)]*)\)")
HEX = re.compile(r"#[0-9a-fA-F]{3,8}\b")


def fixed_surfaces(css: str) -> list[str]:
    found = []
    for value in DECLARATION.findall(css):
        plain = re.sub(r"var\([^()]*\)", "", value)
        alphas = [float(c.split("/")[1]) if "/" in c else 1.0 for c in RGB.findall(plain)]
        if HEX.search(plain) or any(a >= 0.5 for a in alphas):
            found.append(value.strip())
    return found


class ThemeSurfaceTests(unittest.TestCase):
    def test_detects_fixed_colour(self):
        self.assertTrue(fixed_surfaces("a{background:rgb(8 17 31 / .84)}"))
        self.assertTrue(fixed_surfaces("a{background:linear-gradient(90deg,#d8dde5,#fff)}"))
        self.assertFalse(fixed_surfaces("a{background:rgb(1 2 3 / .1)}"))

    def test_shared_surfaces_use_theme_tokens(self):
        for name in (
            "components/navigation/nav.css",
            "engines/composition/responsive.css",
            "examples/hero-workflows.html",
        ):
            with self.subTest(name=name):
                css = (ROOT / name).read_text(encoding="utf-8")
                if name.endswith(".html"):
                    css = "\n".join(line for line in css.splitlines() if line.startswith(".card"))
                self.assertEqual(fixed_surfaces(css), [])


if __name__ == "__main__":
    unittest.main()
