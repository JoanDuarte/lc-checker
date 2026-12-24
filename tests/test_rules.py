"""Run with: python -m unittest -v"""
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

from lc_checker import check, llm
from lc_checker.parse import parse_mt700, parse_swift_amount, parse_swift_date, originals_required, classify

SAMPLE = Path(__file__).resolve().parent.parent / "examples" / "lead-silver-ore"


def load():
    files = sorted(SAMPLE.glob("*.txt"))
    return files[0].read_text(), {p.name: p.read_text() for p in files[1:]}


def run(lc_text, docs, **kw):
    return check(lc_text, list(docs.items()), use_llm=False, **kw)


def discrepancies(report):
    return sorted((f["rule"], f["document"]) for f in report["findings"] if f["severity"] == "discrepancy")


FIXES = {
    "07_cover_letter.txt": ("Presentation date: 2026-11-16", "Presentation date: 2026-11-10"),
    "02_bill_of_lading.txt": ("Port of discharge: Tianjin Xingang, China", "Port of discharge: Shanghai, China"),
    "01_commercial_invoice.txt": ("LEAD CONCENTRATE WITH SILVER CONTENT", "HIGH GRADE LEAD/SILVER ORE"),
    "06_insurance_certificate.txt": ("Insured amount: USD 281,830.68", "Insured amount: USD 344,460.00"),
}


def corrected():
    """The sample with its planted errors fixed and a 46A that mentions no signature: a mention always asks for a person (test_signatures.py)."""
    lc, docs = load()
    assert "+SIGNED PROVISIONAL" in lc
    lc = lc.replace("+SIGNED PROVISIONAL", "+PROVISIONAL")
    for fname, (old, new) in FIXES.items():
        assert old in docs[fname], (fname, old)
        docs[fname] = docs[fname].replace(old, new)
    return lc, docs


def tweak(fname, old, new):
    lc, docs = corrected()
    assert old in docs[fname], (fname, old)
    docs[fname] = docs[fname].replace(old, new)
    return run(lc, docs)


class ParseMT700(unittest.TestCase):
    def test_fields(self):
        lc = parse_mt700(load()[0])
        self.assertEqual(lc["amount"], 300000.0)
        self.assertEqual(lc["tolerance"], (0.10, 0.10))
        self.assertEqual(lc["expiry_date"], date(2026, 11, 30))
        self.assertEqual(lc["latest_shipment"], date(2026, 10, 31))
        self.assertEqual(lc["presentation_days"], 21)
        self.assertEqual((lc["quantity"], lc["quantity_unit"], lc["quantity_tol"]), (125, "WMT", 0.10))
        self.assertEqual(lc["incoterm"], "CIF")
        self.assertEqual(lc["goods_core"], "HIGH GRADE LEAD/SILVER ORE")
        self.assertEqual({k: v["originals"] for k, v in lc["required_docs"].items()}, {
            "commercial_invoice": 3, "bill_of_lading": 3, "certificate_of_quality": 1,
            "certificate_of_weight": 1, "packing_list": 1, "insurance": 2})

    def test_helpers(self):
        self.assertEqual(parse_swift_amount("EUR1234,5"), ("EUR", 1234.5))
        self.assertEqual(parse_swift_date("261031"), date(2026, 10, 31))
        self.assertEqual(originals_required("FULL SET (3/3) ORIGINAL CLEAN ON BOARD"), 3)
        self.assertEqual(originals_required("INSURANCE CERTIFICATE IN DUPLICATE"), 2)
        self.assertEqual(classify("SIGNED COMMERCIAL INVOICE SHOWING B/L DATE"), "commercial_invoice")


class Sample(unittest.TestCase):
    def test_finds_exactly_the_planted_discrepancies(self):
        self.assertEqual(discrepancies(run(*load())), [
            ("insurance_amount", "Insurance certificate"),
            ("invoice_description", "Commercial invoice"),
            ("ports", "Bill of lading"),
            ("presentation_period", "Cover letter"),
        ])

    def test_every_rule_is_counted(self):
        from lc_checker.rules import RULES
        c = run(*load())["counts"]
        self.assertEqual(c, {"discrepancy": 4, "review": 1, "not_checked": 0, "ok": len(RULES) - 4})  # the review is the SIGNED invoice of 46A

    def test_corrected_set_is_compliant(self):
        r = run(*corrected())
        self.assertEqual(discrepancies(r), [])
        self.assertEqual(r["verdict"], "COMPLIANT")


class Rules(unittest.TestCase):
    def assertFlags(self, report, rule):
        self.assertIn(rule, [r for r, _ in discrepancies(report)])

    def test_expiry(self):
        self.assertFlags(tweak("07_cover_letter.txt", "2026-11-10", "2026-12-02"), "expiry")

    def test_late_shipment(self):
        r = tweak("02_bill_of_lading.txt", "Shipped on board date: 2026-10-22", "Shipped on board date: 2026-11-02")
        self.assertFlags(r, "latest_shipment")

    def test_ports_reject_shared_first_word_or_prefix(self):
        lc, docs = corrected()
        mismatches = [
            ("PORT SAID, EGYPT", "Port of Rotterdam, Netherlands"),
            ("PORT OF SAN ANTONIO, CHILE", "Santos, Brazil"),
            ("PORT OF NEW ORLEANS, USA", "Newcastle, Australia"),
            ("PORT OF BAR, MONTENEGRO", "Barcelona, Spain"),
        ]
        for credit_port, doc_port in mismatches:
            with self.subTest(credit_port=credit_port, doc_port=doc_port):
                lc_mod = lc.replace("PORT OF DURBAN, SOUTH AFRICA", credit_port)
                docs_mod = {k: v.replace("Durban, South Africa", doc_port) for k, v in docs.items()}
                self.assertFlags(run(lc_mod, docs_mod), "ports")
        matches = [
            ("PORT SAID, EGYPT", "Port Said, Egypt"),
            ("PORT OF SAN ANTONIO, CHILE", "San Antonio, Chile"),
            ("PORT OF NEW ORLEANS, USA", "New Orleans, LA, USA"),
            ("SHANGHAI PORT, CHINA", "Shanghai, China"),
        ]
        for credit_port, doc_port in matches:
            with self.subTest(match=credit_port, doc_port=doc_port):
                lc_mod = lc.replace("PORT OF DURBAN, SOUTH AFRICA", credit_port)
                docs_mod = {k: v.replace("Durban, South Africa", doc_port) for k, v in docs.items()}
                self.assertNotIn("ports", [x for x, _ in discrepancies(run(lc_mod, docs_mod))])

    def bl_ports(self, credit, shown, field="Port of discharge"):
        """The B/L's ports findings when the credit names one port and the B/L shows another."""
        lc, docs = corrected()
        tag, old, bl_old = {"Port of discharge": (":44F:", "PORT OF SHANGHAI, CHINA", "Shanghai, China"),
                            "Port of loading": (":44E:", "PORT OF DURBAN, SOUTH AFRICA", "Durban, South Africa")}[field]
        for text, line in ((lc, tag + old), (docs["02_bill_of_lading.txt"], f"{field}: {bl_old}")):
            self.assertIn(line, text)
        lc = lc.replace(tag + old, tag + credit)
        docs["02_bill_of_lading.txt"] = docs["02_bill_of_lading.txt"].replace(f"{field}: {bl_old}", f"{field}: {shown}")
        report = run(lc, docs)
        return report, [f for f in report["findings"] if f["rule"] == "ports" and f["document"] == "Bill of lading"]

    def test_port_typo_is_for_review_not_a_discrepancy(self):
        shanghai, durban = "PORT OF SHANGHAI, CHINA", "PORT OF DURBAN, SOUTH AFRICA"
        for credit, shown, field in [
            (shanghai, "Shangai, China", "Port of discharge"),
            (shanghai, "Shnaghai, China", "Port of discharge"),
            (shanghai, "Shang hai, China", "Port of discharge"),
            (shanghai, "Shangai China", "Port of discharge"),
            (shanghai, "Shangai", "Port of discharge"),
            (shanghai, "Port of Shangai, P.R. China", "Port of discharge"),
            (durban, "Durben, South Africa", "Port of loading"),
            ("SHANGHAI CHINA", "Shangai China", "Port of discharge"),
            (shanghai, "Shangai/China", "Port of discharge"),
            (shanghai, "Shang Hai, China", "Port of discharge"),
        ]:
            with self.subTest(credit=credit, shown=shown):
                report, _ = self.bl_ports(credit, shown, field)
                found = [f for f in report["findings"] if f["rule"] == "ports"]
                self.assertEqual([(f["severity"], f["document"]) for f in found], [("review", "Bill of lading")])
                self.assertIn(shown, found[0]["found"])
                self.assertIn(credit, found[0]["found"])
                self.assertIn("ISBP 821 A23", found[0]["reference"])
                self.assertEqual(report["verdict"], "REVIEW")

    def test_port_typo_keeps_a_shared_first_word_that_is_itself_a_port(self):
        _, found = self.bl_ports("NEW ORLEANS, USA", "New Orleens, USA")
        self.assertEqual([f["severity"] for f in found], ["review"])

    def test_a_different_port_stays_a_discrepancy(self):
        for credit, shown in [
            ("YANTAI, CHINA", "Yantian, China"),
            ("YANTAI CHINA", "Yantian China"),
            ("YANTIAN, CHINA", "Yantai, China"),
            ("ZHENJIANG, CHINA", "Zhanjiang, China"),
            ("ZHENJIANG, CHINA", "Zhanjiang China"),
            ("ZHENJIANG CHINA", "Zhanjiang China"),
            ("ZHANJIANG, CHINA", "Zhenjiang, China"),
            ("PORT ZHENJIANG, CHINA", "Port Zhanjiang, China"),
            ("ZHENJIANG/CHINA", "Zhanjiang/China"),
            ("ZHENJIANG - CHINA", "Zhanjiang/China"),
            ("KOBE/JAPAN", "Kose/Japan"),
            ("BASSETERRE, ST KITTS", "Basse-Terre"),
            ("NEW HAVEN, USA", "Newhaven"),
            ("GUANG ZHOU, CHINA", "Huang Zhou, China"),
            ("SEAPORT OF YANTAI, CHINA", "Seaport of Yantian, China"),
            ("SAINT JOHNS, CANADA", "Saint John, Canada"),
            ("SAINT JOHN, CANADA", "St. John's, Canada"),
            ("SAINT JOHN, CANADA", "Saint Johns, Canada"),
            ("NANJING, CHINA", "Nanning, China"),
            ("FUZHOU, CHINA", "Suzhou, China"),
            ("HAMBURG, GERMANY", "Harburg, Germany"),
            ("TRIPOLI, LIBYA", "Tripoly, Lebanon"),
            ("KOBE, JAPAN", "Kose, Japan"),
            ("KOBE JAPAN", "Kose Japan"),
            ("RICHMOND CA", "Richmond VA"),
            ("SHANGHAI TERMINAL A, CHINA", "Shanghai Terminal B, China"),
            ("SHANGHAI BERTH 1, CHINA", "Shanghai Berth 2, China"),
            ("PORT OF SHANGHAI, CHINA", "Ningbo, China"),
        ]:
            with self.subTest(credit=credit, shown=shown):
                _, found = self.bl_ports(credit, shown)
                self.assertEqual([f["severity"] for f in found], ["discrepancy"])

    def test_amount_over_tolerance(self):
        r = tweak("01_commercial_invoice.txt", "Amount payable: USD 281,830.68", "Amount payable: USD 330,000.01")
        self.assertFlags(r, "amount")

    def test_amount_at_tolerance_edge_is_ok(self):
        r = tweak("01_commercial_invoice.txt", "Amount payable: USD 281,830.68", "Amount payable: USD 330,000.00")
        self.assertNotIn("amount", [x for x, _ in discrepancies(r)])

    def test_negative_and_zero_invoice_amounts_are_discrepant(self):
        for bad in ("USD -999,999.00", "USD 0.00"):
            r = tweak("01_commercial_invoice.txt", "Amount payable: USD 281,830.68", f"Amount payable: {bad}")
            self.assertFlags(r, "amount")
            self.assertGreater(r["cost"]["payable"], 0)
            self.assertGreater(r["cost"]["as_is"]["total"], 0)

    def test_quantity_out_of_tolerance(self):
        r = tweak("01_commercial_invoice.txt", "Quantity (WMT): 124.650", "Quantity (WMT): 140.000")
        self.assertFlags(r, "quantity")

    def test_weights_conflict_between_documents(self):
        r = tweak("05_packing_list.txt", "Net wet weight: 124.650 WMT", "Net wet weight: 124.560 WMT")
        self.assertFlags(r, "consistency")

    def test_container_numbers_conflict(self):
        r = tweak("05_packing_list.txt", "Container nos: ZZZU1000017", "Container nos: ZZZU1000099")
        self.assertFlags(r, "consistency")

    def test_too_few_originals(self):
        self.assertFlags(tweak("02_bill_of_lading.txt", "Originals: 3", "Originals: 2"), "originals")

    def test_missing_document(self):
        lc, docs = corrected()
        del docs["05_packing_list.txt"]
        self.assertFlags(run(lc, docs), "required_document")

    def test_duplicate_documents_of_same_kind_are_all_checked(self):
        lc, docs = corrected()
        bad_inv = docs["01_commercial_invoice.txt"].replace("281,830.68", "999,999.00").replace(
            "HIGH GRADE LEAD/SILVER ORE", "SCRAP IRON"
        )
        r = run(lc, {**docs, "99_second_invoice.txt": bad_inv})
        self.assertEqual(r["verdict"], "DISCREPANT")
        self.assertFlags(r, "amount")
        self.assertFlags(r, "invoice_description")

        split_inv = docs["01_commercial_invoice.txt"].replace("281,830.68", "100,000.00")
        r_sum = run(lc, {**docs, "99_second_invoice.txt": split_inv})
        self.assertFlags(r_sum, "amount")

        bad_bl = docs["02_bill_of_lading.txt"].replace("Shipped on board date: 2026-10-22", "Shipped on board date: 2026-11-05").replace(
            "Clean on board.", "2 bags torn on loading."
        )
        r_bl = run(lc, {**docs, "99_second_bl.txt": bad_bl})
        self.assertFlags(r_bl, "latest_shipment")
        self.assertFlags(r_bl, "bl_clean")

        bad_weight_inv = docs["01_commercial_invoice.txt"].replace("124.650", "130.000")
        r_wt = run(lc, {**docs, "99_second_invoice.txt": bad_weight_inv})
        self.assertFlags(r_wt, "consistency")

    def test_insurance_not_endorsed(self):
        r = tweak("06_insurance_certificate.txt", "Endorsement: Endorsed in blank by the assured", "Endorsement: none")
        self.assertFlags(r, "insurance_endorsement")

    def test_insurance_dated_after_shipment(self):
        r = tweak("06_insurance_certificate.txt", "Date of issue: 2026-10-20", "Date of issue: 2026-10-25")
        self.assertFlags(r, "insurance_date")

    def test_insurance_wrong_currency(self):
        r = tweak("06_insurance_certificate.txt", "Insured currency: USD", "Insured currency: EUR")
        self.assertFlags(r, "insurance_currency")

    def test_invoice_to_wrong_party(self):
        r = tweak("01_commercial_invoice.txt", "Buyer: ORIENT FICTIVE METALS CO., LTD.", "Buyer: GREYSTONE ALLOYS LTD")
        self.assertFlags(r, "invoice_party")

    def test_bl_freight_collect(self):
        self.assertFlags(tweak("02_bill_of_lading.txt", "Freight: PREPAID", "Freight: COLLECT"), "bl_freight")

    def test_claused_bl(self):
        self.assertFlags(tweak("02_bill_of_lading.txt", "Clean on board.", "2 bags torn on loading."), "bl_clean")

    def test_container_transhipment_is_review_not_discrepancy(self):
        r = tweak("02_bill_of_lading.txt", "Port of transhipment: None", "Port of transhipment: Singapore")
        self.assertEqual(discrepancies(r), [])
        self.assertEqual([f["rule"] for f in r["findings"] if f["severity"] == "review"], ["transhipment"])

    def test_missing_cover_letter_is_not_checked_not_passed(self):
        lc, docs = corrected()
        del docs["07_cover_letter.txt"]
        r = run(lc, docs)
        self.assertIn("presentation_period", [f["rule"] for f in r["findings"] if f["severity"] == "not_checked"])

    def test_pdf_without_key_is_reported(self):
        lc, docs = corrected()
        r = check(lc, list(docs.items()) + [("scan.pdf", b"%PDF-1.4")], use_llm=False)
        self.assertTrue(any("scan.pdf" in n for n in r["notes"]))


class LLMPath(unittest.TestCase):
    """The Claude path with a stubbed API (no network, no key needed)."""

    def test_description_review_is_added(self):
        conflict = {"conflicts": [{"document": "Certificate of quality", "reason": "Says zinc ore", "fix": "Reissue"}]}
        lc, docs = corrected()
        with mock.patch.object(llm, "_ask", return_value=conflict):
            r = check(lc, list(docs.items()), use_llm=True)
        review = [f for f in r["findings"] if f["severity"] == "review"]
        self.assertEqual(review[0]["document"], "Certificate of quality")
        self.assertEqual(r["verdict"], "REVIEW")

    def test_pdf_extraction_feeds_rules(self):
        lc, docs = corrected()
        values = dict(on_board_date="2026-11-05", port_of_loading="Durban", port_of_discharge="Shanghai",
                      originals="3", freight="PREPAID", consignee="TO ORDER OF ZETA FICTIONAL BANK")
        bl_fields = {k: {"value": None, "quote": None, "page": None} for k in llm.FIELD_LABELS}
        bl_fields.update({k: {"value": v, "quote": f"{k}: {v}", "page": 1} for k, v in values.items()}, kind="bill_of_lading")
        del docs["02_bill_of_lading.txt"]
        with mock.patch.object(llm, "_ask", side_effect=[bl_fields, {"conflicts": []}]):
            r = check(lc, list(docs.items()) + [("bl.pdf", b"%PDF-1.4 fake")], use_llm=True)
        self.assertIn("latest_shipment", [x for x, _ in discrepancies(r)])


if __name__ == "__main__":
    unittest.main()
