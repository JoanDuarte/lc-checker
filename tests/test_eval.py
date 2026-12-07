"""The evaluation in eval/ as a regression gate: every planted error caught, no trap or clean case flagged."""
import importlib.util
import unittest
from pathlib import Path

RUN = Path(__file__).resolve().parent.parent / "eval" / "run.py"


class Evaluation(unittest.TestCase):
    def test_no_regressions(self):
        spec = importlib.util.spec_from_file_location("eval_run", RUN)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        result = mod.main(write=False)
        self.assertEqual(result["failures"], [])
        self.assertGreaterEqual(result["cases"], 60)


if __name__ == "__main__":
    unittest.main()
