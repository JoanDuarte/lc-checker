"""The evaluation in eval/ as a regression gate: every planted error caught, no trap or clean case flagged, and the
headline precision and recall (every case, the hard ones included) never below the values published in eval/results.md."""
import importlib.util
import unittest
from fractions import Fraction
from pathlib import Path

RUN = Path(__file__).resolve().parent.parent / "eval" / "run.py"

# Published on 2026-12-13 (eval/results.md): precision 98.4% = 61/62, recall 96.8% = 61/63. Raise these when the rules
# improve; never lower them to let a change through.
PRECISION_FLOOR = Fraction(61, 62)
RECALL_FLOOR = Fraction(61, 63)


class Evaluation(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        spec = importlib.util.spec_from_file_location("eval_run", RUN)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        cls.result = mod.main(write=False)

    def test_no_regressions(self):
        self.assertEqual(self.result["failures"], [])
        self.assertGreaterEqual(self.result["cases"], 60)

    def test_precision_and_recall_not_below_published(self):
        n = self.result["all"]
        precision = Fraction(n["tp"], n["tp"] + n["fp"])
        recall = Fraction(n["tp"], n["tp"] + n["fn"])
        self.assertGreaterEqual(precision, PRECISION_FLOOR, f"precision {float(precision):.1%} < {float(PRECISION_FLOOR):.1%}")
        self.assertGreaterEqual(recall, RECALL_FLOOR, f"recall {float(recall):.1%} < {float(RECALL_FLOOR):.1%}")


if __name__ == "__main__":
    unittest.main()
