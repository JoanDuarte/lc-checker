"""Remedies and cost of presenting as-is (lc_checker/remedy.py)."""
import unittest
from pathlib import Path

from lc_checker import check
from lc_checker.__main__ import render

SAMPLE = Path(__file__).resolve().parent.parent / "examples" / "lead-silver-ore"
FILES = sorted(SAMPLE.glob("*.txt"))
LC = FILES[0].read_text()
DOCS = {p.name: p.read_text() for p in FILES[1:]}


def run(docs=DOCS, **kw):
    return check(LC, list(docs.items()), use_llm=False, **kw)


class Remedies(unittest.TestCase):
    def setUp(self):
        self.r = run()
        self.by_rule = {f["rule"]: f["remedy"] for f in self.r["findings"] if "remedy" in f}

    def test_every_discrepancy_has_a_remedy(self):
        bad = [f for f in self.r["findings"] if f["severity"] == "discrepancy"]
        self.assertTrue(all("remedy" in f for f in bad))
        self.assertFalse(any("remedy" in f for f in self.r["findings"] if f["severity"] != "discrepancy"))

    def test_stale_documents_need_a_waiver(self):
        self.assertEqual(self.by_rule["presentation_period"]["action"], "waiver")

    def test_reissue_goes_to_the_right_issuer(self):
        self.assertEqual(self.by_rule["ports"]["who"], "carrier")
        self.assertEqual(self.by_rule["invoice_description"]["who"], "beneficiary")
        self.assertEqual(self.by_rule["insurance_amount"]["who"], "insurer")

    def test_fee_comes_from_47A(self):
        self.assertEqual(self.r["cost"]["assumptions"]["discrepancy_fee"], 150.0)

    def test_cost_scenarios(self):
        c = self.r["cost"]
        self.assertEqual(c["as_is"]["discrepancies"], 4)
        self.assertEqual(c["fix_first"]["fixed"], 3)
        self.assertEqual(c["fix_first"]["still_discrepant"], 1)
        self.assertEqual(c["fix_first"]["days_late"], 15)
        self.assertAlmostEqual(c["as_is"]["funding"], 281830.68 * 0.075 / 360 * 10, places=2)
        self.assertEqual(c["last_day"], "2026-11-12")

    def test_overrides(self):
        c = run(costs={"cost_of_funds": 0.0, "waiver_days": 3})["cost"]
        self.assertEqual(c["as_is"]["funding"], 0)
        self.assertEqual(c["as_is"]["days_late"], 3)

    def test_fix_that_does_not_fit_the_deadline_becomes_a_waiver(self):
        docs = dict(DOCS)
        docs["07_cover_letter.txt"] = docs["07_cover_letter.txt"].replace("Presentation date: 2026-11-16", "Presentation date: 2026-11-10")
        rem = {f["rule"]: f["remedy"] for f in run(docs)["findings"] if "remedy" in f}
        self.assertNotIn("presentation_period", rem)
        self.assertEqual(rem["ports"]["action"], "waiver")
        self.assertEqual(rem["invoice_description"]["action"], "re-issue")

    def test_cli_prices_the_remedy_in_the_currency_of_the_credit(self):
        out = render(check(LC.replace(":32B:USD", ":32B:EUR"), list(DOCS.items()), use_llm=False), color=False)
        self.assertIn("carrier · ~5 days · EUR 60", out)
        self.assertNotIn("USD 60", out)

    def test_compliant_presentation_has_no_cost(self):
        from tests.test_rules import FIXES
        docs = {k: v.replace(*FIXES[k]) if k in FIXES else v for k, v in DOCS.items()}
        c = run(docs)["cost"]
        self.assertIsNone(c["as_is"])
        self.assertIsNone(c["fix_first"])

if __name__ == "__main__":
    unittest.main()
