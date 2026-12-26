import unittest

from headronist.intake import route as route_task


class IntakeTests(unittest.TestCase):
    def test_constraints_add_relevant_guidance_without_duplicates(self):
        result = route_task(
            {
                "version": "1",
                "task": "web",
                "target": "site",
                "constraints": {"theme": "dark", "motion": "off", "offline": True},
            }
        )
        self.assertTrue({"palette", "motion", "assetSourcing"}.issubset(result["routes"]))
        self.assertEqual(len(result["routes"]), len(set(result["routes"])))
        self.assertIn("contracts/asset-sources.v1.json", result["paths"])

    def test_compact_landing(self):
        result = route_task({"version": "1", "task": "landing", "target": "home"})
        self.assertIn("contracts/quality.v1.json", result["paths"])
        self.assertIn("navigation", result["routes"])

    def test_new_design_workflows(self):
        for task, expected_route in (
            ("reference", "referenceProfile"),
            ("visual_review", "visualInspection"),
            ("repair", "repair"),
            ("design_memory", "designMemory"),
        ):
            result = route_task({"version": "1", "task": task, "target": "brand-site"})
            self.assertIn(expected_route, result["routes"])

    def test_asset_sourcing(self):
        result = route_task({"version": "1", "task": "asset_sourcing", "target": "hero-background"})
        self.assertIn("assetSourcing", result["routes"])
        self.assertIn("contracts/asset-sources.v1.json", result["paths"])

    def test_quick_create_routes_and_schema_agree(self):
        import json
        from pathlib import Path

        from headronist.intake import TASK_ROUTES

        schema = json.loads((Path(__file__).resolve().parents[1] / "contracts/intake.v1.schema.json").read_text())
        self.assertEqual(set(schema["properties"]["task"]["enum"]), set(TASK_ROUTES))
        for task in (
            "dashboard_quick_create",
            "slides",
            "pdf",
            "document",
            "diagram",
            "graph",
            "chart",
            "logo",
            "website",
            "landing_page",
        ):
            result = route_task({"version": "1", "task": task, "target": "example"})
            self.assertIn("docs/QUICK-CREATE.md", result["paths"])
            self.assertTrue(result["checks"])
        self.assertIn("data-and-units", route_task({"version": "1", "task": "chart", "target": "sales"})["checks"])
        self.assertNotIn(
            "semantic-navigation", route_task({"version": "1", "task": "pdf", "target": "report"})["checks"]
        )

    def test_motion(self):
        result = route_task({"version": "1", "task": "motion", "target": "intro"})
        self.assertIn("contracts/motion.v1.json", result["paths"])

    def test_role_tasks_route_to_their_guidance(self):
        for task, expected in (("mcp_server", {"mcp"}), ("design_system", {"tokens", "qualityGate"})):
            with self.subTest(task=task):
                self.assertTrue(expected.issubset(route_task({"version": "1", "task": task, "target": "x"})["routes"]))

    def test_mobile_viewport_adds_phone_checks_once(self):
        from headronist.intake import PHONE_CHECKS

        for task in ("web", "mobile", "dashboard"):
            with self.subTest(task=task):
                plain = route_task({"version": "1", "task": task, "target": "x"})
                phone = route_task({"version": "1", "task": task, "target": "x", "constraints": {"viewport": "mobile"}})
                self.assertIn("responsive", phone["routes"])
                self.assertTrue({*plain["checks"], *PHONE_CHECKS}.issubset(phone["checks"]))
                self.assertEqual(len(phone["checks"]), len(set(phone["checks"])))
        self.assertFalse(set(PHONE_CHECKS) & set(route_task({"version": "1", "task": "web", "target": "x"})["checks"]))

    def test_check_ids_are_explained_in_their_doc(self):
        from pathlib import Path

        from headronist.intake import CHECKS, PHONE_CHECKS

        docs = Path(__file__).resolve().parent.parent / "docs"
        for doc, ids in (
            ("PLATFORM-ADAPTATION.md", ("whole-page-swap", *PHONE_CHECKS)),
            ("CLOUD-MCP.md", CHECKS["mcp_server"]),
            ("REUSE.md", CHECKS["design_system"]),
        ):
            text = (docs / doc).read_text(encoding="utf-8")
            for check in ids:
                with self.subTest(doc=doc, check=check):
                    self.assertIn(f"| `{check}` |", text)

    def test_refuses_unknown(self):
        with self.assertRaises(ValueError):
            route_task({"version": "1", "task": "web", "target": "x", "secret": "x"})

    def test_refuses_invalid_constraints(self):
        with self.assertRaises(ValueError):
            route_task({"version": "1", "task": "web", "target": "x", "constraints": {"motion": "chaotic"}})

    def test_refuses_wrong_types_in_every_field(self):
        base = {"version": "1", "task": "web", "target": "x"}
        for field, values in (
            ("version", ([], {})),
            ("task", ([], {}, 5, None)),
            ("target", ([], {})),
            ("intent", ([], {})),
            ("content", ({}, [{}])),
            ("evidence", ({}, [[]])),
            (
                "constraints",
                ([], {"viewport": []}, {"theme": {}}, {"motion": []}, {"offline": []}, {"noExternalAssets": {}}),
            ),
        ):
            for value in values:
                with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                    route_task({**base, field: value})

    def test_cli_refuses_with_exit_2(self):
        import contextlib
        import io
        import json
        import tempfile
        from pathlib import Path

        from headronist.intake import main

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "task.json"
            for body in (
                '{"version":"1","task":[],"target":"x"}',
                '{"version":"1","task":{},"target":"x"}',
                "[" * 20000,
            ):
                with self.subTest(body=body[:40]):
                    path.write_text(body, encoding="utf-8")
                    with contextlib.redirect_stdout(io.StringIO()) as out:
                        self.assertEqual(main(["--input", str(path)]), 2)
                    self.assertFalse(json.loads(out.getvalue())["ok"])


if __name__ == "__main__":
    unittest.main()
