import unittest

from headronist.discover import discover


class DiscoveryTests(unittest.TestCase):
    def test_search(self):
        results = discover("typography")
        self.assertTrue(any(x["id"] == "typography" for x in results["results"]))

    def test_group(self):
        results = discover(group="quality")
        self.assertTrue(all(x["group"] == "quality" for x in results["results"]))

    def test_limit(self):
        results = discover(limit=1)
        self.assertLessEqual(len(results["results"]), 1)

    def test_alias_and_documentation_group(self):
        self.assertIn("web", [r["id"] for r in discover("website")["results"]])
        self.assertIn("docs", [r["id"] for r in discover(group="documentation")["results"]])

    def test_role_phrases_find_their_route(self):
        phrases = {
            "web": ("web dev",),
            "motion": ("page transition", "view transition"),
            "responsive": ("mobile ui", "keyboard", "safe area", "touch"),
            "mcp": ("mcp dev", "mcp server", "tool schema"),
            "tokens": ("design system", "design dev", "dark mode"),
        }
        for route, queries in phrases.items():
            for query in queries:
                with self.subTest(query=query):
                    self.assertIn(route, [r["id"] for r in discover(query)["results"]])

    def test_invalid(self):
        with self.assertRaises(ValueError):
            discover(group="unknown")


if __name__ == "__main__":
    unittest.main()
