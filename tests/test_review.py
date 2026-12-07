"""Draft-credit review (lc_checker/review.py). Run with: python -m unittest -v"""
import re
import unittest
from pathlib import Path

from lc_checker.review import review, parse_contract

EX = Path(__file__).resolve().parent.parent / "examples"
FINAL = (EX / "lead-silver-ore" / "00_mt700.txt").read_text()
DRAFT = (EX / "lead-silver-ore-draft" / "00_mt700_draft.txt").read_text()
CONTRACT = (EX / "lead-silver-ore-draft" / "contract.txt").read_text()


def with_tag(text, tag, value):
    """Replace (or add) one MT700 field, keeping the rest of the message."""
    block = re.compile(rf"^:{tag}:.*?(?=^:\d{{2}}[A-Z]?:|\Z)", re.S | re.M)
    new = f":{tag}:{value}\n"
    return block.sub(new, text) if block.search(text) else text.rstrip() + "\n" + new


def add_47a(text, item):
    return text.replace(":47A:", f":47A:+{item}\n", 1)


def ids(report, severity=None):
    return sorted(r["id"].split()[0] for r in report["risks"] if severity in (None, r["severity"]))


class DraftReview(unittest.TestCase):
    def test_draft_flags_exactly_the_planted_risks(self):
        r = review(DRAFT, CONTRACT)
        self.assertEqual(r["verdict"], "DO NOT ACCEPT AS DRAFTED")
        self.assertEqual(ids(r, "amend"), ["A1", "A4", "B4", "C3", "D4", "D5"])
        self.assertEqual(ids(r, "negotiate"), ["B2", "B3", "C1"])
        self.assertEqual(ids(r, "note"), ["A7", "C8", "C9"])

    def test_issued_credit_is_acceptable(self):
        r = review(FINAL)
        self.assertEqual(r["verdict"], "ACCEPTABLE")
        self.assertEqual(ids(r), ["C8", "C9"])

    def test_issued_credit_matches_contract(self):
        self.assertEqual(ids(review(FINAL, CONTRACT)), ["C8", "C9"])

    def test_every_amend_risk_proposes_an_amendment(self):
        for r in review(DRAFT, CONTRACT)["risks"]:
            if r["severity"] == "amend":
                self.assertTrue(r["amendment"], r["id"])


class SingleChecks(unittest.TestCase):
    def flagged(self, text, check_id, contract=None):
        return check_id in ids(review(text, contract))

    def test_applicant_approval(self):
        self.assertTrue(self.flagged(add_47a(FINAL, "PAYMENT SUBJECT TO APPLICANT'S APPROVAL OF THE GOODS."), "A2"))

    def test_not_operative(self):
        self.assertTrue(self.flagged(add_47a(FINAL, "THIS CREDIT WILL BECOME OPERATIVE UPON RECEIPT OF APPLICANT'S NOTICE."), "A3"))

    def test_import_licence(self):
        self.assertTrue(self.flagged(add_47a(FINAL, "CREDIT SUBJECT TO ISSUANCE OF IMPORT LICENCE."), "A5"))

    def test_payment_on_arrival(self):
        self.assertTrue(self.flagged(with_tag(FINAL, "42P", "PAYMENT 30 DAYS AFTER ARRIVAL OF THE GOODS"), "A6"))

    def test_expiry_gap(self):
        self.assertTrue(self.flagged(with_tag(FINAL, "31D", "261110 JOHANNESBURG SOUTH AFRICA"), "B1"))

    def test_insurance_on_fob(self):
        self.assertTrue(self.flagged(FINAL.replace("CIF PORT OF SHANGHAI", "FOB PORT OF DURBAN"), "C2"))

    def test_straight_bl_to_applicant(self):
        text = FINAL.replace("TO THE ORDER OF ZETA FICTIONAL BANK, SHANGHAI BRANCH", "CONSIGNED TO APPLICANT")
        text = text.replace("MADE OUT\nCONSIGNED", "CONSIGNED")
        self.assertTrue(self.flagged(text, "C3"))

    def test_charter_party_refused_for_bulk(self):
        text = FINAL.replace("PACKED IN BIG BAGS IN 20FT CONTAINERS", "IN BULK")
        self.assertTrue(self.flagged(add_47a(text, "CHARTER PARTY BILLS OF LADING NOT ACCEPTABLE."), "C4"))
        self.assertFalse(self.flagged(add_47a(FINAL, "CHARTER PARTY BILLS OF LADING NOT ACCEPTABLE."), "C4"))

    def test_third_party_documents(self):
        text = FINAL.replace("DOCUMENTS ISSUED BY THIRD PARTIES ACCEPTABLE EXCEPT INVOICE.", "THIRD PARTY DOCUMENTS NOT ACCEPTABLE.")
        self.assertTrue(self.flagged(text, "C5"))

    def test_draft_on_applicant(self):
        self.assertTrue(self.flagged(with_tag(FINAL, "42A", "ORIENT FICTIVE METALS CO., LTD."), "C6"))

    def test_revocable_or_no_ucp(self):
        self.assertTrue(self.flagged(with_tag(FINAL, "40E", "OTHR"), "C7"))

    def test_contract_incoterm_and_ports(self):
        contract = CONTRACT.replace("Incoterm: CIF", "Incoterm: CFR").replace("Port of discharge: Shanghai", "Port of discharge: Ningbo")
        r = review(FINAL, contract)
        self.assertIn("D1", ids(r))
        self.assertIn("D2", ids(r))

    def test_contract_quantity(self):
        self.assertIn("D3", ids(review(FINAL, CONTRACT.replace("+/- 10 PCT", "+/- 5 PCT"))))

    def test_parse_contract(self):
        c = parse_contract(CONTRACT)
        self.assertEqual(c["incoterm"], "CIF")
        self.assertEqual(c["quantity"], 125)
        self.assertAlmostEqual(c["provisional_pct"], 0.9)
        self.assertEqual(str(c["laycan"][1]), "2026-10-31")


if __name__ == "__main__":
    unittest.main()
