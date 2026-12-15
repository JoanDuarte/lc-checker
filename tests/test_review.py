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
        self.assertEqual(ids(r, "negotiate"), ["B2", "B3", "C1", "C10", "C11"])
        self.assertEqual(ids(r, "note"), ["A7", "C8", "C9"])

    def test_issued_credit_only_needs_negotiating(self):
        r = review(FINAL)
        self.assertEqual(r["verdict"], "NEGOTIATE")
        self.assertEqual(ids(r), ["C10", "C11", "C8", "C9"])

    def test_issued_credit_matches_contract(self):
        self.assertEqual(ids(review(FINAL, CONTRACT)), ["C10", "C11", "C8", "C9"])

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

    def test_presentation_period_thresholds(self):
        sev = lambda d: {r["id"][:2]: r["severity"] for r in review(with_tag(FINAL, "48", f"DOCUMENTS TO BE PRESENTED WITHIN {d} DAYS AFTER THE DATE OF SHIPMENT"))["risks"]}.get("B2")
        self.assertEqual([sev(5), sev(7), sev(13), sev(14)], ["amend", "negotiate", "negotiate", None])

    def test_destination_documents_with_a_balance_drawing_are_a_note(self):
        text = add_47a(FINAL, "CERTIFICATE OF WEIGHT ISSUED AT THE DISCHARGE PORT FOR THE FINAL INVOICE.")
        self.assertEqual([r["severity"] for r in review(text)["risks"] if r["id"].startswith("B4")], ["amend"])
        text = add_47a(text, "BALANCE DRAWING AGAINST FINAL INVOICE, TO BE PRESENTED WITHIN 25 DAYS AFTER DISCHARGE.")
        self.assertEqual([r["severity"] for r in review(text)["risks"] if r["id"].startswith("B4")], ["note"])
        self.assertEqual([r["severity"] for r in review(text.replace("WITHIN 25 DAYS", "WITHIN 90 DAYS"))["risks"] if r["id"].startswith("B4")], ["amend"])

    def test_copy_set_deadline(self):
        clause = "BENEFICIARY'S CERTIFICATE THAT ONE SET OF NON-NEGOTIABLE DOCUMENTS HAS BEEN SENT TO THE APPLICANT WITHIN {} AFTER SHIPMENT."
        self.assertTrue(self.flagged(add_47a(FINAL, clause.format("48 HOURS")), "B6"))
        self.assertTrue(self.flagged(add_47a(FINAL, clause.format("2 BANKING DAYS")), "B6"))
        self.assertFalse(self.flagged(add_47a(FINAL, clause.format("5 BANKING DAYS")), "B6"))
        self.assertTrue(self.flagged(add_47a(FINAL, clause.format("4 DAYS")), "B6"))
        self.assertFalse(self.flagged(add_47a(FINAL, clause.format("10 CALENDAR DAYS")), "B6"))

    def test_sanctions_discretion(self):
        self.assertTrue(self.flagged(add_47a(FINAL, "THE BANK RESERVES THE RIGHT TO REFUSE ANY TRANSACTION IN ACCORDANCE WITH ITS INTERNAL SANCTIONS POLICY."), "A8"))
        self.assertFalse(self.flagged(add_47a(FINAL, "SANCTIONS LAWS BINDING ON THE ISSUING BANK APPLY."), "A8"))

    def test_partial_shipment_and_transhipment(self):
        bulk = FINAL.replace("PACKED IN BIG BAGS IN 20FT CONTAINERS", "IN BULK")
        self.assertFalse(self.flagged(bulk, "C11"))
        self.assertFalse(self.flagged(bulk, "C10"))
        self.assertTrue(self.flagged(bulk.replace("125 WMT", "80,000 WMT"), "C10"))
        self.assertFalse(self.flagged(with_tag(FINAL, "43P", "ALLOWED"), "C10"))

    def test_origin_issuer(self):
        coo = lambda body: FINAL.replace("+PACKING LIST", f"+CERTIFICATE OF ORIGIN ISSUED BY {body}.\n+PACKING LIST")
        self.assertFalse(self.flagged(coo("THE CHAMBER OF COMMERCE OF MALAWI"), "C12"))
        self.assertTrue(self.flagged(coo("THE CHAMBER OF COMMERCE OF ZAMBIA"), "C12"))
        self.assertFalse(self.flagged(FINAL.replace("+PACKING LIST", "+CERTIFICATE OF ORIGIN ISSUED BY THE CHAMBER OF COMMERCE OF SOUTH AFRICA.\n+PACKING LIST"), "C12"))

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
        for contract_port, credit_port in [("Port Said, Egypt", "PORT OF ROTTERDAM, NETHERLANDS"),
                                           ("San Antonio, Chile", "PORT OF SANTOS, BRAZIL")]:
            c2 = CONTRACT.replace("Durban, South Africa", contract_port)
            lc2 = FINAL.replace("PORT OF DURBAN, SOUTH AFRICA", credit_port)
            self.assertIn("D2", ids(review(lc2, c2)))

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
