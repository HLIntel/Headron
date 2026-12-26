"""Seeded-defect and cryptographic integrity tests for Headronist verification receipts."""

import copy
import unittest

from headronist import receipt, verify
from headronist.mcp import dispatch
from headronist.quality_gate import check_html_surface


class ReceiptAndVerificationTests(unittest.TestCase):
    def test_malformed_checks_and_boolean_integers_fail_closed(self):
        original = receipt.build_receipt("a" * 64, "b" * 64, [{"id": "c1", "state": "PASS"}])
        for row in (None, 1, [], {"id": "x", "state": []}, {"id": True, "state": "PASS"}):
            rec = copy.deepcopy(original)
            rec["checks"] = [row]
            self.assertFalse(receipt.verify_receipt(rec)["ok"], row)
        rec = copy.deepcopy(original)
        rec["checks"][0]["id"] = True
        rec["checks"][0]["evidence_digest"] = receipt.check_evidence_digest(
            0, rec["input_digest"], rec["policy_digest"], rec["checks"][0]
        )
        rec["receipt_id"] = receipt.digest_json({k: v for k, v in rec.items() if k != "receipt_id"})
        self.assertFalse(receipt.verify_receipt(rec)["ok"])
        for field in ("schema", "counts"):
            rec = copy.deepcopy(original)
            if field == "schema":
                rec[field] = True
            else:
                rec[field]["PASS"] = True
            rec["receipt_id"] = receipt.digest_json({k: v for k, v in rec.items() if k != "receipt_id"})
            self.assertFalse(receipt.verify_receipt(rec)["ok"], field)

    def test_static_verify_emits_valid_not_run_receipt_when_rendered_omitted(self):
        rec = verify.run_verify(include_rendered=False)
        self.assertEqual(rec["kind"], "headronist.receipt")
        self.assertEqual(rec["verdict"], "NOT RUN")
        self.assertGreater(rec["counts"]["NOT RUN"], 0)
        verified = receipt.verify_receipt(rec)
        self.assertTrue(verified["ok"], verified["findings"])

    def test_tampered_receipt_id_rejected(self):
        rec = receipt.build_receipt("a" * 64, "b" * 64, [{"id": "c1", "state": "PASS"}])
        self.assertTrue(receipt.verify_receipt(rec)["ok"])
        tampered = copy.deepcopy(rec)
        tampered["verdict"] = "FAIL"
        res = receipt.verify_receipt(tampered)
        self.assertFalse(res["ok"])
        self.assertTrue(res["findings"])

    def test_moved_check_fails_evidence_digest(self):
        rec = receipt.build_receipt(
            "a" * 64, "b" * 64, [{"id": "first", "state": "PASS"}, {"id": "second", "state": "PASS"}]
        )
        swapped = copy.deepcopy(rec)
        swapped["checks"] = [swapped["checks"][1], swapped["checks"][0]]
        res = receipt.verify_receipt(swapped)
        self.assertFalse(res["ok"])
        self.assertTrue(any("evidence_digest mismatch" in f for f in res["findings"]))

    def test_malformed_check_rows_are_findings_not_crashes(self):
        for rows in ([None], [None, {"id": "c1", "state": "PASS"}], ["PASS"], [[]], [{"id": "c1", "state": ["PASS"]}]):
            with self.subTest(rows=rows):
                res = receipt.verify_receipt({"checks": rows})
                self.assertFalse(res["ok"])
                self.assertTrue(any("malformed" in f for f in res["findings"]), res["findings"])

    def test_bool_cannot_stand_in_for_an_integer_or_an_id(self):
        def reseal(rec):
            for idx, check in enumerate(rec["checks"]):
                check["evidence_digest"] = receipt.check_evidence_digest(
                    idx, rec["input_digest"], rec["policy_digest"], check
                )
            rec["receipt_id"] = receipt.digest_json({k: v for k, v in rec.items() if k != "receipt_id"})
            return rec

        base = receipt.build_receipt("a" * 64, "b" * 64, [{"id": "c1", "state": "PASS"}])
        self.assertTrue(receipt.verify_receipt(reseal(copy.deepcopy(base)))["ok"])
        forgeries = {
            "schema": lambda r: r.update(schema=True),
            "check id": lambda r: r["checks"][0].update(id=True),
            "count": lambda r: r["counts"].update(PASS=True),
        }
        for name, forge in forgeries.items():
            with self.subTest(field=name):
                rec = copy.deepcopy(base)
                forge(rec)
                res = receipt.verify_receipt(reseal(rec))
                self.assertFalse(res["ok"], f"{name}: {res}")

    def test_null_policy_cannot_pass(self):
        rec = receipt.build_receipt("a" * 64, None, [{"id": "c1", "state": "PASS"}])
        self.assertEqual(rec["verdict"], "NOT RUN")

    def test_seeded_surface_defects_fail_closed(self):
        # 1. Missing viewport meta
        res = check_html_surface("defect.html", "<html><body><h1>Hi</h1></body></html>", "body{line-height:1.5}")
        self.assertTrue(any("viewport" in e for e in res["errors"]))
        # 2. Sub-44px touch target in CSS
        res = check_html_surface(
            "defect.html",
            '<meta name="viewport" content="width=device-width"><h1>Ok</h1>',
            "button { min-height: 28px; } body { line-height: 1.5; }",
        )
        self.assertTrue(any("below 44px floor" in e for e in res["errors"]))
        # 3. Fixed width > 320px
        res = check_html_surface(
            "defect.html",
            '<meta name="viewport" content="width=device-width"><h1>Ok</h1><div style="width: 600px">x</div>',
            "body { line-height: 1.5; }",
        )
        self.assertTrue(any("600" in e for e in res["errors"]))
        # 4. Low line-height
        res = check_html_surface(
            "defect.html",
            '<meta name="viewport" content="width=device-width"><h1>Ok</h1>',
            "body { line-height: 1.1; }",
        )
        self.assertTrue(any("line-height" in e for e in res["errors"]))

    def test_mcp_new_quality_and_receipt_tools(self):
        rec = receipt.build_receipt("a" * 64, "b" * 64, [{"id": "c1", "state": "PASS"}])
        v_resp = dispatch(
            {
                "jsonrpc": "2.0",
                "id": 11,
                "method": "tools/call",
                "params": {"name": "design_verify_receipt", "arguments": {"receipt": rec}},
            }
        )
        self.assertFalse(v_resp["result"]["isError"])
        import json

        v_data = json.loads(v_resp["result"]["content"][0]["text"])
        self.assertTrue(v_data["ok"])

        q_resp = dispatch(
            {
                "jsonrpc": "2.0",
                "id": 12,
                "method": "tools/call",
                "params": {
                    "name": "design_quality_check",
                    "arguments": {"foreground": "#000000", "background": "#ffffff"},
                },
            }
        )
        self.assertFalse(q_resp["result"]["isError"])
        q_data = json.loads(q_resp["result"]["content"][0]["text"])
        self.assertEqual(q_data["contrast"], 21.0)


if __name__ == "__main__":
    unittest.main()
