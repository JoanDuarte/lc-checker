"""AI extraction with provenance (lc_checker/llm.py), with the gateway call stubbed: no key, no network."""
import unittest
from pathlib import Path
from unittest import mock

from lc_checker import check, llm

SAMPLE = Path(__file__).resolve().parent.parent / "examples" / "lead-silver-ore"
BL_TEXT = (SAMPLE / "02_bill_of_lading.txt").read_text()


def cell(value=None, quote=None, page=1):
    return {"value": value, "quote": quote, "page": page if value else None}


def answer(**cells):
    out = {k: cell() for k in llm.FIELD_LABELS}
    out.update(cells)
    out["kind"] = "bill_of_lading"
    return out


class Verify(unittest.TestCase):
    LAYER = "Port of discharge: Tianjin Xingang, China\nGross weight (kg): 124,800"

    def test_verified_when_quote_in_text_and_value_in_quote(self):
        self.assertEqual(llm.verify("Tianjin Xingang, China", "Port of discharge: Tianjin Xingang, China", self.LAYER), "verified")

    def test_numbers_match_on_digits(self):
        self.assertEqual(llm.verify("124800", "Gross weight (kg): 124,800", self.LAYER), "verified")

    def test_number_does_not_match_inside_a_longer_number(self):
        layer = "Amount: USD 11,000\nWeight: 2100 kg"
        self.assertEqual(llm.verify("1,000", "Amount: USD 11,000", layer), "value not in quote")
        self.assertEqual(llm.verify("100", "Weight: 2100 kg", layer), "value not in quote")
        self.assertEqual(llm.verify("USD 11,000", "Amount: USD 11,000", layer), "verified")
        self.assertEqual(llm.verify("11000", "Amount: USD 11,000.00", "Amount: USD 11,000.00"), "verified")

    def test_quote_the_document_does_not_contain(self):
        self.assertEqual(llm.verify("Shanghai, China", "Port of discharge: Shanghai, China", self.LAYER), "quote not found")

    def test_value_not_supported_by_its_quote(self):
        self.assertEqual(llm.verify("Shanghai", "Port of discharge: Tianjin Xingang, China", self.LAYER), "value not in quote")

    def test_scan_cannot_be_verified(self):
        self.assertEqual(llm.verify("Shanghai", "Port of discharge: Shanghai", ""), "no text layer")


class Extract(unittest.TestCase):
    def test_fields_and_provenance_from_text(self):
        reply = answer(port_of_discharge=cell("Tianjin Xingang, China", "Port of discharge: Tianjin Xingang, China"),
                       gross_weight_kg=cell("124,800", "Gross weight (kg): 124,800"),
                       vessel=cell("MV OCEAN STAR", "Vessel: MV OCEAN STAR"))   # hallucinated: not in the document
        with mock.patch.object(llm, "_ask", return_value=reply):
            doc = llm.extract(text=BL_TEXT)
        self.assertEqual(doc["gross_weight_kg"], 124800)
        self.assertEqual(doc["provenance"]["port_of_discharge"]["status"], "verified")
        # the page's own "Vessel:" line wins over the hallucination (prompt-injection guard, llm.page_wins)
        self.assertEqual(doc["vessel"], "MV CORAL PROMISE  Voyage 07E")
        self.assertTrue(doc["provenance"]["vessel"]["status"].startswith("page value used: the model read 'MV OCEAN STAR'"))
        self.assertNotIn("insured_amount", doc["provenance"])  # fields absent from the model and the page carry no provenance

    def test_pdf_without_text_layer_is_unverified(self):
        reply = answer(port_of_discharge=cell("Shanghai, China", "Port of discharge: Shanghai, China"))
        with mock.patch.object(llm, "_ask", return_value=reply), mock.patch.object(llm, "text_layer", return_value=""):
            doc = llm.extract(pdf_bytes=b"%PDF-1.4 scan")
        self.assertEqual(doc["provenance"]["port_of_discharge"]["status"], "no text layer")

    def test_provenance_reaches_the_report(self):
        lc = (SAMPLE / "00_mt700.txt").read_text()
        docs = [(p.name, p.read_text()) for p in sorted(SAMPLE.glob("0[1-9]_*.txt")) if "bill" not in p.name]
        reply = answer(port_of_discharge=cell("Tianjin Xingang, China", "Port of discharge: Tianjin Xingang, China"))
        with mock.patch.object(llm, "_ask", side_effect=[reply, {"conflicts": []}]), \
                mock.patch.object(llm, "text_layer", return_value=BL_TEXT):
            r = check(lc, docs + [("bl.pdf", b"%PDF-1.4")], use_llm=True)
        bl = next(d for d in r["documents"] if d["name"] == "bl.pdf")
        self.assertEqual(bl["provenance"]["port_of_discharge"]["status"], "verified")
        self.assertTrue(r["mode"].startswith("rules + AI"))

    def test_scan_is_not_checked_for_missing_text(self):
        """No page text on a scan: 'B/L date not on the invoice' must be not_checked, never a discrepancy."""
        lc = (SAMPLE / "00_mt700.txt").read_text()
        docs = [(p.name, p.read_text()) for p in sorted(SAMPLE.glob("0[1-9]_*.txt")) if "invoice" not in p.name]
        inv = {k: cell() for k in llm.FIELD_LABELS}
        inv.update(kind="commercial_invoice", lc_number=cell("LC-SAMPLE-260914", "L/C No: LC-SAMPLE-260914"))
        with mock.patch.object(llm, "_ask", side_effect=[inv, {"conflicts": []}]), mock.patch.object(llm, "text_layer", return_value=""):
            r = check(lc, docs + [("inv.pdf", b"%PDF-1.4 scan")], use_llm=True)
        refs = [f["severity"] for f in r["findings"] if f["rule"] == "invoice_references"]
        self.assertEqual(refs, ["not_checked"])

    def test_available_needs_the_gateway_key(self):
        with mock.patch.dict("os.environ", {}, clear=True):
            self.assertFalse(llm.available())


if __name__ == "__main__":
    unittest.main()
