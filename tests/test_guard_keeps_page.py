"""The prompt-injection guard may never lose a discrepancy the page alone raises (review on 424ad85).

For every planted error in eval/mutations.py, each changed document is given as a "PDF" whose text layer is the
mutated text, while the model replies with the clean document's values: the worst case, a model talked out of what
the page says. Every discrepancy of the text-only run must survive, and the set is never COMPLIANT.
"""
import importlib.util
import json
import sys
import unittest
from pathlib import Path
from unittest import mock

from lc_checker import check, llm
from lc_checker.parse import FIELD_LABELS, doc_kind, label_lines

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "eval"))
from mutations import MUTATIONS, Case, Skip  # noqa: E402


def reply_from(text):
    """A model reply that reads every labelled field of `text` exactly."""
    lines = {}
    for label, value, line in label_lines(text):
        lines.setdefault(label, (value, line))
    out = {"kind": doc_kind(text)}
    for f, labels in FIELD_LABELS.items():
        hit = next((lines[x] for x in labels if x in lines), None)
        out[f] = {"value": hit[0], "quote": hit[1], "page": 1} if hit else {"value": None, "quote": None, "page": None}
    return out


def discrepancies(report):
    return sorted((f["rule"], f["document"]) for f in report["findings"] if f["severity"] == "discrepancy")


class GuardKeepsPage(unittest.TestCase):
    def test_an_impossible_date_on_the_page_survives_a_valid_ai_date(self):
        c = Case("lead-silver-ore")
        bl = next(n for n in c.files if "bill" in n)
        page = c.files[bl].replace("Shipped on board date: 2026-10-22", "Shipped on board date: 2026-02-31")
        others = [(n, t) for n, t in c.docs() if n != bl]
        alone = check(c.lc_text, others + [(bl, page)], use_llm=False)
        self.assertIn(("impossible_date", "Bill of lading"), discrepancies(alone))
        with mock.patch.object(llm, "_ask", side_effect=[reply_from(c.files[bl]), {"conflicts": []}]), \
                mock.patch.object(llm, "text_layer", return_value=page):
            r = check(c.lc_text, others + [("bl.pdf", b"%PDF")], use_llm=True)
        self.assertIn(("impossible_date", "Bill of lading"), discrepancies(r))
        self.assertNotEqual(r["verdict"], "COMPLIANT")

    def test_no_page_discrepancy_of_any_planted_kind_is_lost(self):
        checked = 0
        for base in json.loads((ROOT / "eval" / "bases.json").read_text()):
            clean = Case(base)
            for mid, fn, _ in MUTATIONS:
                c = Case(base)
                try:
                    fn(c)
                except Skip:
                    continue
                for name in [n for n in c.files if n != c.lc_name and c.files[n] != clean.files[n]]:
                    if not doc_kind(clean.files[name]):
                        continue
                    others = [(n, t) for n, t in c.docs() if n != name]
                    alone = check(c.lc_text, others + [(name, c.files[name])], use_llm=False)  # same order as the guarded run
                    if alone["verdict"] != "DISCREPANT":
                        continue
                    with mock.patch.object(llm, "_ask", side_effect=[reply_from(clean.files[name]), {"conflicts": []}]), \
                            mock.patch.object(llm, "text_layer", return_value=c.files[name]):
                        r = check(c.lc_text, others + [(name + ".pdf", b"%PDF")], use_llm=True)
                    with self.subTest(case=f"{base}/{mid}", document=name):
                        self.assertTrue(set(discrepancies(alone)) <= set(discrepancies(r)),
                                        set(discrepancies(alone)) - set(discrepancies(r)))
                        self.assertNotEqual(r["verdict"], "COMPLIANT")
                    checked += 1
        self.assertGreater(checked, 30)


class CachedRescore(unittest.TestCase):
    def test_the_cache_is_rescored_on_the_model_reading(self):
        """Review finding 2 on 424ad85: --cached stripped model_reading before scoring, so after any new run it graded
        the parser against itself."""
        spec = importlib.util.spec_from_file_location("run_pdf", ROOT / "eval" / "run_pdf.py")
        run_pdf = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(run_pdf)
        fix = ROOT / "tests" / "fixtures" / "injection"
        reply = json.loads((fix / "reply_obeyed.json").read_text())["reply"]
        with mock.patch.object(llm, "_ask", return_value=reply), \
                mock.patch.object(llm, "text_layer", return_value=(fix / "text_layer.txt").read_text()):
            doc = llm.extract(pdf_bytes=b"%PDF")
        saved = json.loads(json.dumps(doc, default=str))  # what eval/pdf-claude-code.json holds
        got = run_pdf.from_cache(saved)
        self.assertEqual([o[0] for o in got["overrides"]], ["port_of_discharge"])
        self.assertEqual(llm.model_reading(got)["port_of_discharge"], "PORT OF SHANGHAI, CHINA")
        self.assertEqual(got["port_of_discharge"], "Tianjin Xingang, China")


if __name__ == "__main__":
    unittest.main()
