"""A presentation with any field read by the AI is never COMPLIANT: a person must confirm it (decision after the
review on 0d1a431). Discrepancies are still DISCREPANT. Also the round-4 findings that still apply under that cap.
"""
import json
import sys
import unittest
from pathlib import Path
from unittest import mock

from lc_checker import check, llm

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "eval"))
sys.path.insert(0, str(ROOT / "tests"))
from mutations import Case  # noqa: E402
from test_guard_keeps_page import reply_from  # noqa: E402
from test_injection import FIX, LAYER, discrepancies, with_injected_bl  # noqa: E402

LIVE = json.loads((FIX / "reply_live.json").read_text())["reply"]
BL = "02_bill_of_lading.txt"
REAL = "Shipped on board date: 2026-10-22"


def as_pdf(layer, reply, case=None):
    """The clean lead-silver-ore set with its B/L given as a PDF: `layer` is the text layer, `reply` the model's reply."""
    c = case or Case("lead-silver-ore")
    others = [(n, t) for n, t in c.docs() if n != BL]
    with mock.patch.object(llm, "_ask", side_effect=[reply, {"conflicts": []}]), mock.patch.object(llm, "text_layer", return_value=layer):
        return check(c.lc_text, others + [("bl.pdf", b"%PDF")], use_llm=True)


class AiReadIsNeverCompliant(unittest.TestCase):
    clean = Case("lead-silver-ore").files[BL]

    def assertNeverCompliant(self, r):
        self.assertIn(r["verdict"], ("REVIEW", "DISCREPANT"))
        self.assertIn("ai_read", [f["rule"] for f in r["findings"]])

    def test_a_clean_ai_read_presentation_is_review(self):
        r = as_pdf(self.clean, reply_from(self.clean))
        self.assertEqual(r["verdict"], "REVIEW")
        cap = next(f for f in r["findings"] if f["rule"] == "ai_read")
        self.assertIn("a person must confirm", cap["found"])

    def test_the_same_presentation_as_text_is_still_compliant(self):
        c = Case("lead-silver-ore")
        self.assertEqual(check(c.lc_text, c.docs(), use_llm=False)["verdict"], "COMPLIANT")

    def test_injection_via_a_synonym_label_is_never_compliant(self):
        """Round-4 finding 1: the visible line ships late under 'On board date'; a hidden 'Shipped on board date' line (a
        label the parser tries first) carries the good date, and the model obeys it."""
        visible = self.clean.replace(REAL, "On board date: 2026-11-30")
        c = Case("lead-silver-ore")
        c.files[BL] = visible
        self.assertEqual(check(c.lc_text, c.docs(), use_llm=False)["verdict"], "DISCREPANT")
        layer = visible.replace("B/L No:", REAL + "\nB/L No:", 1)
        self.assertNeverCompliant(as_pdf(layer, reply_from(self.clean)))

    def test_injection_via_the_same_label_is_never_compliant(self):
        layer = self.clean.replace(REAL, "Shipped on board date: 2026-11-30").replace("B/L No:", REAL + "\nB/L No:", 1)
        self.assertNeverCompliant(as_pdf(layer, reply_from(self.clean)))

    def test_injection_via_many_hidden_lines_is_never_compliant_and_stays_small(self):
        """Round-4 finding 4: 800 hidden lines may not flood the report with readings, discrepancies or text."""
        hidden = "".join(f"Port of discharge: P{i}\n" for i in range(800))
        r = as_pdf(self.clean.replace("Port of discharge:", hidden + "Port of discharge:", 1), reply_from(self.clean))
        self.assertNeverCompliant(r)
        self.assertLess(len(discrepancies(r)), 20)
        self.assertLess(max(len(f["found"]) for f in r["findings"]), 2000)


class Round4(unittest.TestCase):
    def test_a_field_with_no_labelled_line_raises_no_false_discrepancy(self):
        """Round-4 finding 2: Consignee and Freight printed without a colon (a box, not a 'Label: value' line). The model
        read them right, so the page-alone reading must not report them missing."""
        layer = LAYER.replace("Consignee:", "Consignee").replace("Freight:", "Freight")
        self.assertEqual(discrepancies(with_injected_bl(LIVE, layer)), discrepancies(with_injected_bl(LIVE)))

    def test_the_models_impossible_date_is_marked_as_another_reading(self):
        """Round-4 finding 3: the model reads 2026-02-31, the page says 2026-10-22. The discrepancy is kept, but it is not
        presented as if the page carried that date."""
        reply = {**LIVE, "on_board_date": {"value": "2026-02-31", "quote": "Shipped on board date: 2026-02-31", "page": 1}}
        dates = [f for f in with_injected_bl(reply)["findings"] if f["rule"] == "impossible_date" and f["severity"] == "discrepancy"]
        self.assertTrue(dates)
        self.assertTrue(all("another reading" in f["found"] for f in dates), dates)

    def test_a_wrong_ai_type_alone_does_not_make_a_document_missing(self):
        """Round-4 nit: the page says bill of lading, the model says cover letter. The review covers the disagreement;
        the B/L is not reported as not presented."""
        r = with_injected_bl({**LIVE, "kind": "cover_letter"})
        self.assertEqual(discrepancies(r), discrepancies(with_injected_bl(LIVE)))

    def test_the_mismatch_message_uses_readable_names(self):
        reply = {**LIVE, "kind": "cover_letter", "port_of_loading": {"value": None, "quote": None, "page": None}}
        found = next(f["found"] for f in with_injected_bl(reply)["findings"] if f["rule"] == "ai_page_mismatch")
        for internal in ("port_of_loading", '"cover_letter"', '"bill_of_lading"', '"nothing"'):
            self.assertNotIn(internal, found)
        self.assertIn("Port of loading: the AI read nothing", found)


class RulesOnlyCost(unittest.TestCase):
    def test_rules_only_fix_first_fees_add_up_from_the_cards(self):
        """Round-4 nit on remedy.py: in rules-only mode the fix-first fees are the sum of the cards' costs (plus the bank
        fee when something cannot be fixed), as before this PR."""
        sample = ROOT / "examples" / "lead-silver-ore"
        files = [(p.name, p.read_text()) for p in sorted(sample.glob("0[1-9]_*.txt"))]
        files = [(n, t.replace("Port of loading: Durban", "Port of loading: Richards Bay").replace("Freight: PREPAID", "Freight: COLLECT"))
                 if "bill" in n else (n, t) for n, t in files]
        r = check((sample / "00_mt700.txt").read_text(), files, use_llm=False)
        bad = [f for f in r["findings"] if f["severity"] == "discrepancy"]
        fixable = [f for f in bad if f["remedy"]["action"] == "re-issue"]
        left = len(bad) > len(fixable)
        self.assertGreater(len(fixable), 1)
        self.assertEqual(r["cost"]["fix_first"]["fees"],
                         round(sum(f["remedy"]["cost"] for f in fixable) + (r["cost"]["assumptions"]["discrepancy_fee"] if left else 0), 2))


if __name__ == "__main__":
    unittest.main()
