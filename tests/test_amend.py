"""MT707 amendments (lc_checker/amend.py and check(amendments=...)). Run with: python -m unittest -v"""
import unittest
from pathlib import Path

from lc_checker import check
from lc_checker.amend import apply_amendments, narrative_ops, apply_narrative
from lc_checker.parse import parse_mt700

EX = Path(__file__).resolve().parent.parent / "examples"
LC = (EX / "lead-silver-ore" / "00_mt700.txt").read_text()
DOCS = [(p.name, p.read_text()) for p in sorted((EX / "lead-silver-ore").glob("*.txt"))[1:]]
AMENDS = [p.read_text() for p in sorted((EX / "lead-silver-ore-amendments").glob("*.txt"))]


def mt707(number, body, status="ACCEPTED"):
    return f"BENEFICIARY RESPONSE: {status}\n:20:LC-SAMPLE-260914\n:26E:{number}\n:30:261001\n{body}\n"


class Apply(unittest.TestCase):
    def test_only_accepted_amendments_are_in_force(self):
        r = apply_amendments(LC, AMENDS)
        lc = parse_mt700(r["in_force"])
        self.assertEqual(str(lc["expiry_date"]), "2026-12-15")
        self.assertIn("TIANJIN", lc["port_of_discharge"])
        self.assertEqual(lc["presentation_days"], 21)
        self.assertEqual(lc["amount"], 300000)
        self.assertEqual(parse_mt700(r["with_pending"])["presentation_days"], 30)

    def test_order_follows_26E_not_file_order(self):
        a1 = mt707(1, ":44C:261020")
        a2 = mt707(2, ":44C:261025")
        self.assertEqual(str(parse_mt700(apply_amendments(LC, [a2, a1])["in_force"])["latest_shipment"]), "2026-10-25")

    def test_missing_amendment_number_is_warned(self):
        r = apply_amendments(LC, [mt707(1, ":44C:261020"), mt707(3, ":44C:261025")])
        self.assertTrue(any("amendment 2 is missing" in w for w in r["warnings"]))

    def test_partial_acceptance_counts_as_rejection(self):
        r = apply_amendments(LC, [mt707(1, ":44C:261020", status="PARTIALLY ACCEPTED")])
        self.assertTrue(any("Art. 10(e)" in w for w in r["warnings"]))
        self.assertEqual(str(parse_mt700(r["in_force"])["latest_shipment"]), "2026-10-31")

    def test_deemed_acceptance_is_disregarded(self):
        self.assertTrue(any("Art. 10(f)" in w for w in apply_amendments(LC, AMENDS)["warnings"]))

    def test_amount_increase_and_decrease(self):
        r = apply_amendments(LC, [mt707(1, ":32B:USD10000,00"), mt707(2, ":33B:USD2500,50")])
        self.assertAlmostEqual(parse_mt700(r["in_force"])["amount"], 307499.50)

    def test_amount_currency_mismatch_is_warned_and_not_applied(self):
        for body in (":32B:EUR50000,00", ":33B:EUR50000,00"):
            r = apply_amendments(LC, [mt707(1, body)])
            self.assertAlmostEqual(parse_mt700(r["in_force"])["amount"], 300000.0)
            self.assertTrue(any("EUR" in w and "USD" in w for w in r["warnings"]), r["warnings"])
            self.assertTrue(any("EUR" in c for c in r["log"][0]["changes"]), r["log"][0]["changes"])

    def test_amount_over_decrease_is_warned_and_does_not_crash(self):
        for body in (":33B:USD400000,00", ":33B:USD300000,00"):
            a = mt707(1, body)
            r = check(LC, DOCS, use_llm=False, amendments=[a])
            self.assertEqual(r["lc"]["amount"], "300000.0")
            self.assertTrue(any("33B" in w for w in r["amendments"]["warnings"]), r["amendments"]["warnings"])
        r_mixed = check(LC, DOCS, use_llm=False, amendments=[mt707(1, ":32B:USD100000,00", status="PENDING"), mt707(2, ":33B:USD350000,00")])
        self.assertEqual(r_mixed["lc"]["amount"], "300000.0")
        self.assertTrue(any("33B" in w for w in r_mixed["amendments"]["warnings"]))

    def test_narrative_codes(self):
        ops = narrative_ops("/DELETE/+PACKING LIST IN 1 ORIGINAL\n/ADD/+CERTIFICATE OF ORIGIN ISSUED BY CHAMBER OF COMMERCE.")
        new, notes = apply_narrative("+INVOICE IN 3 ORIGINALS\n+PACKING LIST IN 1 ORIGINAL AND 2 COPIES.", ops, is_list=True)
        self.assertEqual(new, "+INVOICE IN 3 ORIGINALS\n+CERTIFICATE OF ORIGIN ISSUED BY CHAMBER OF COMMERCE.")
        self.assertEqual(notes, [])
        new, _ = apply_narrative("+A\n+B", narrative_ops("/REPALL/+C"), is_list=True)
        self.assertEqual(new, "+C")

    def test_delete_of_unknown_item_is_reported(self):
        _, notes = apply_narrative("+A ITEM", narrative_ops("/DELETE/+SOMETHING ELSE"), is_list=True)
        self.assertEqual(len(notes), 1)


class CheckWithAmendments(unittest.TestCase):
    def setUp(self):
        self.r = check(LC, DOCS, use_llm=False, amendments=AMENDS)

    def test_bl_port_fixed_but_insurance_now_conflicts(self):
        bad = {(f["rule"], f["document"]) for f in self.r["findings"] if f["severity"] == "discrepancy"}
        self.assertNotIn(("ports", "Bill of lading"), bad)
        self.assertIn(("ports", "Insurance certificate"), bad)

    def test_accepting_pending_clears_late_presentation_and_asks_for_the_applicants_signature(self):
        p = self.r["amendments"]["if_pending_accepted"]
        self.assertEqual([f["rule"] for f in p["resolved"]], ["presentation_period"])
        self.assertEqual([(f["rule"], f["document"]) for f in p["introduced"]], [("certificate_of_quality_signature", "Certificate of quality")])
        self.assertEqual(p["counts"]["discrepancy"], 4)

    def test_pending_amendment_brings_a_soft_clause(self):
        new = self.r["amendments"]["new_risks"]
        self.assertEqual([(x["id"], x["source"]) for x in new], [("A1 applicant-document", "pending amendments")])

    def test_no_amendments_no_section(self):
        self.assertNotIn("amendments", check(LC, DOCS, use_llm=False))


if __name__ == "__main__":
    unittest.main()
