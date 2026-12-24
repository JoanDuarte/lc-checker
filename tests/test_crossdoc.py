"""Full-set cross-checks added on day 3 (seals, marks, packages, references, notify, on board, charter party, concentrate math)."""
import unittest
from pathlib import Path

from lc_checker import check

SAMPLE = Path(__file__).resolve().parent.parent / "examples" / "lead-silver-ore"
FILES = sorted(SAMPLE.glob("*.txt"))
LC = FILES[0].read_text()
DOCS = {p.name: p.read_text() for p in FILES[1:]}
INV, BL, COW, PL = "01_commercial_invoice.txt", "02_bill_of_lading.txt", "04_certificate_of_weight.txt", "05_packing_list.txt"


def edit(name, old, new, lc=LC):
    docs = dict(DOCS)
    assert old in docs[name], (name, old)
    docs[name] = docs[name].replace(old, new)
    return check(lc, list(docs.items()), use_llm=False)


def hits(report, rule, severity="discrepancy"):
    return [f for f in report["findings"] if f["rule"] == rule and f["severity"] == severity]


class CrossDocument(unittest.TestCase):
    def test_sample_still_has_only_the_four_planted_discrepancies(self):
        r = check(LC, list(DOCS.items()), use_llm=False)
        self.assertEqual(r["counts"]["discrepancy"], 4)
        self.assertEqual([f["rule"] for f in r["findings"] if f["severity"] == "review"], ["signature_mention"])

    def test_seal_numbers_conflict(self):
        f = hits(edit(PL, "KRS0045105", "KRS0045150"), "consistency")
        self.assertEqual(len(f), 1)
        self.assertIn("Seal numbers", f[0]["found"])
        self.assertEqual(f[0]["document"], "Packing list")

    def test_packages_conflict(self):
        self.assertTrue(hits(edit(COW, "Bags: 125 big bags", "Bags: 124 big bags"), "consistency"))

    def test_dry_weight_conflict_between_documents(self):
        self.assertTrue(hits(edit(COW, "Net dry weight: 118.168 DMT", "Net dry weight: 118.468 DMT"), "consistency"))

    def test_marks_may_be_shortened_but_not_conflict(self):
        self.assertFalse(hits(edit(PL, "Marks: KRR/OFM/2026-014 LC-SAMPLE-260914 SHANGHAI", "Marks: KRR/OFM/2026-014"), "consistency"))
        self.assertTrue(hits(edit(PL, "Marks: KRR/OFM/2026-014 LC-SAMPLE-260914 SHANGHAI", "Marks: KRR/OFM/2026-041"), "consistency"))

    def test_credit_number_missing_on_a_document(self):
        f = hits(edit(COW, "L/C No: LC-SAMPLE-260914\n", ""), "credit_number")
        self.assertEqual(f[0]["document"], "Certificate of weight")

    def test_invoice_must_show_contract_number_and_bl_date(self):
        r = edit(INV, "Contract No: KRR-OFM-2026-014\nB/L No: MBLU-DUR-0714522 dated 2026-10-22\n", "")
        self.assertEqual(len(hits(r, "invoice_references")), 2)

    def test_notify_party(self):
        self.assertTrue(hits(edit(BL, "Notify party: ORIENT FICTIVE METALS CO., LTD., Shanghai", "Notify party: SAME AS CONSIGNEE"), "notify_party"))

    def test_received_for_shipment_without_on_board_notation(self):
        r = edit(BL, "Shipped on board date: 2026-10-22", "Received for shipment: 2026-10-22")
        self.assertTrue(hits(r, "on_board"))

    def test_charter_party_bl_not_allowed(self):
        self.assertTrue(hits(edit(BL, "Clean on board.", "Clean on board. Freight payable as per charter party dated 2026-09-01."), "charter_party"))

    def test_dry_weight_arithmetic_is_review(self):
        f = hits(edit(INV, "Moisture: 5.20%", "Moisture: 6.20%"), "dry_weight", "review")
        self.assertEqual(f[0]["document"], "Commercial invoice")

    def test_provisional_percentage(self):
        r = edit(INV, "Amount payable: USD 281,830.68", "Amount payable: USD 290,000.00")
        self.assertTrue(hits(r, "provisional_invoice"))

    def test_provisional_value_arithmetic_is_review(self):
        r = edit(INV, "Provisional price: USD 2,650.00", "Provisional price: USD 2,600.00")
        self.assertTrue(hits(r, "provisional_invoice", "review"))


if __name__ == "__main__":
    unittest.main()
