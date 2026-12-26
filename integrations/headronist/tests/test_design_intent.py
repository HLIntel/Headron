import contextlib
import copy
import io
import json
import tempfile
import unittest
from pathlib import Path

from headronist import design_intent

try:
    import jsonschema
except ImportError:  # CI installs it; the stdlib validator tests still run without it.
    jsonschema = None

ROOT = Path(__file__).resolve().parent.parent
SCHEMA = json.loads((ROOT / "contracts/design-intent.v1.schema.json").read_text(encoding="utf-8"))
VALID = {
    "version": "1",
    "brief": {
        "purpose": "Explain the product to a first-time visitor",
        "audience": "Developers evaluating a tool",
        "constraints": {"theme": "dark", "offline": True},
        "references": [{"sourceId": "ref-1", "type": "screenshot", "location": "supplied by user"}],
    },
    "decisions": [
        {
            "dimension": "layout",
            "claim": "Single column",
            "classification": "observed",
            "sourceId": "ref-1",
            "confidence": "high",
            "checks": ["no-horizontal-overflow"],
        },
        {
            "dimension": "hierarchy",
            "claim": "One headline",
            "classification": "inferred",
            "checks": ["headline-length"],
        },
        {"dimension": "color", "claim": "Use the brand teal", "classification": "user-specified"},
    ],
}


def changed(edit):
    payload = copy.deepcopy(VALID)
    edit(payload)
    return payload


class DesignIntentTests(unittest.TestCase):
    def refused(self, edit, message, schema_refuses=True):
        payload = changed(edit)
        with self.assertRaisesRegex(ValueError, message):
            design_intent.validate(payload)
        if jsonschema:
            errors = list(jsonschema.Draft202012Validator(SCHEMA).iter_errors(payload))
            self.assertEqual(bool(errors), schema_refuses, errors)

    def test_valid_record_is_accepted_and_summarised(self):
        result = design_intent.validate(VALID)
        self.assertEqual(result["decisions"], {"observed": 1, "inferred": 1, "user-specified": 1})
        self.assertEqual(result["linkedChecks"], ["headline-length", "no-horizontal-overflow"])
        self.assertEqual(result["unlinkedDecisions"], 1)
        if jsonschema:
            jsonschema.Draft202012Validator.check_schema(SCHEMA)
            jsonschema.Draft202012Validator(SCHEMA).validate(VALID)

    def test_unknown_field_is_refused_at_every_level(self):
        for target in (
            lambda p: p,
            lambda p: p["brief"],
            lambda p: p["brief"]["references"][0],
            lambda p: p["decisions"][0],
        ):
            self.refused(lambda p: target(p).update(extra=1), "Unknown fields")
        self.refused(lambda p: p["brief"]["constraints"].update(extra=1), "Invalid constraints")

    def test_unknown_check_id_is_refused(self):
        self.refused(lambda p: p["decisions"][0].update(checks=["looks-good"]), "Unknown check id")

    def test_provenance_rules(self):
        self.refused(lambda p: p["decisions"][0].pop("sourceId"), "needs a sourceId")
        self.refused(lambda p: p["decisions"][2].update(sourceId="ref-1"), "cites no sourceId")
        self.refused(lambda p: p["decisions"][0].update(classification="verified"), "Invalid classification")
        # JSON Schema cannot express these two cross-object rules.
        self.refused(lambda p: p["decisions"][0].update(sourceId="ref-9"), "Unknown sourceId", schema_refuses=False)
        self.refused(
            lambda p: p["brief"]["references"].append({"sourceId": "ref-1", "type": "url"}),
            "Duplicate sourceId",
            schema_refuses=False,
        )

    def test_wrong_types_raise_value_error(self):
        self.refused(lambda p: p["decisions"][0].update(dimension=[]), "Invalid dimension")
        self.refused(lambda p: p["decisions"][0].update(checks=[{}]), "Unknown check id")
        self.refused(lambda p: p["brief"]["references"][0].update(type={}), "Invalid reference type")

    def test_schema_matches_the_code_vocabulary(self):
        properties = SCHEMA["properties"]
        decision = properties["decisions"]["items"]["properties"]
        self.assertEqual(decision["checks"]["items"]["enum"], list(design_intent.CHECK_IDS))
        self.assertEqual(decision["classification"]["enum"], list(design_intent.CLASSIFICATIONS))
        self.assertEqual(decision["dimension"]["enum"], list(design_intent.DIMENSIONS))
        brief = properties["brief"]["properties"]
        self.assertEqual(
            brief["references"]["items"]["properties"]["type"]["enum"], list(design_intent.REFERENCE_TYPES)
        )
        intake_schema = json.loads((ROOT / "contracts/intake.v1.schema.json").read_text(encoding="utf-8"))
        self.assertEqual(brief["constraints"], intake_schema["properties"]["constraints"])

    def test_cli_exit_codes(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "intent.json"
            for body, code in (
                (json.dumps(VALID), 0),
                ("{}", 2),
                ("[" * 20000, 2),
                (" " * (design_intent.MAX_BYTES + 1), 2),
            ):
                path.write_text(body, encoding="utf-8")
                with contextlib.redirect_stdout(io.StringIO()) as out:
                    self.assertEqual(design_intent.main(["--input", str(path)]), code)
                self.assertEqual(json.loads(out.getvalue())["ok"], code == 0)


if __name__ == "__main__":
    unittest.main()
