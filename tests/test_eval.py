"""The evaluation in eval/ as a regression gate: every planted error caught, no trap or clean case flagged,
and published counts in eval/results.md, README.md, and docs/engineering.md match live engine output.
The time, cost and misread numbers published for the recorded AI readings match eval/claude-code-runs.json."""
import importlib.util
import json
import re
import unittest
from fractions import Fraction
from pathlib import Path

from lc_checker import check
from lc_checker.api import sample
from lc_checker.rules import RULES

ROOT = Path(__file__).resolve().parent.parent
HARDCODED_TEST_COUNT = re.compile(r"\b\d+\s+tests\b", re.IGNORECASE)

# All cases, hard ones included. Set by hand, never read from eval/results.md: a PR can regenerate that file.
PRECISION_FLOOR = Fraction(61, 62)
RECALL_FLOOR = Fraction(61, 63)
MIN_CASES = 73


def _load(name):
    spec = importlib.util.spec_from_file_location(f"eval_{name}", ROOT / "eval" / f"{name}.py")
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def check_published_counts(result, docs_by_name, sample_report):
    """Return a list of drift errors between live eval/sample output and doc text."""
    errors = []
    stats = result["all"]
    exact_phrase = f"{stats['exact']} of {stats['cases']}"
    traps_phrase = f"{stats['traps_exact']} of {stats['traps_cases']}"
    for name in ("README.md", "docs/engineering.md"):
        text = docs_by_name[name]
        if exact_phrase not in text:
            errors.append(f"{name}: missing live eval headline {exact_phrase!r} (from eval/run.py)")
        if m := HARDCODED_TEST_COUNT.search(text):
            errors.append(f"{name}: remove hardcoded test count {m.group(0)!r}; point to `python -m unittest` instead")
    if traps_phrase not in docs_by_name["README.md"]:
        errors.append(f"README.md: missing live trap count {traps_phrase!r} (from eval/run.py)")
    as_is = f"USD {round(sample_report['cost']['as_is']['total']):,}"
    fix_first = f"USD {round(sample_report['cost']['fix_first']['total']):,}"
    for figure in (as_is, fix_first):
        if figure not in docs_by_name["README.md"]:
            errors.append(f"README.md: missing live sample cost {figure!r} (from examples/lead-silver-ore)")
    return errors


def check_ai_reading_numbers(s, runs, replayed, docs_by_name):
    """Return a list of drift errors between the recorded AI readings and doc text. s: claude_code.summary(runs)."""
    row = lambda label, key, fmt: "| " + " | ".join([label, *(fmt.format(v) for v in s[key])]) + " |"
    basis = [f"{s['runs']} runs on {s['documents']} synthetic documents",
             *(", ".join(sorted({r[key] for r in runs})) for key in ("model", "date"))]
    read = [f"{s['fields_right']} of {s['fields']} fields", "{} discrepancies where the text set gives {}".format(*map(len, replayed))]
    expected = {
        "README.md": [f"median of {s['seconds'][0]:.1f} seconds", f"USD {s['cost_usd'][0]:.3f}", *basis],
        "docs/ai-extraction.md": [row("Wall seconds", "seconds", "{:.1f}"), row("Input tokens", "input_tokens", "{:,.0f}"),
                                  row("Output tokens", "output_tokens", "{:,.0f}"),
                                  row("Estimated cost (USD)", "cost_usd", "{:.4f}"), *basis, *read],
        "docs/engineering.md": read,
    }
    return [f"{name}: missing {phrase!r} (from eval/claude-code-runs.json)"
            for name, phrases in expected.items() for phrase in phrases if phrase not in docs_by_name[name]]


class RecordedAiReadings(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.claude_code = _load("claude_code")
        cls.runs = json.loads(cls.claude_code.RUNS.read_text())

    def test_results_file_matches_report(self):
        self.assertEqual(self.claude_code.RESULTS.read_text(), self.claude_code.report_text(self.runs),
                         "eval/results-claude-code.md is stale; regenerate with: python eval/claude_code.py report")

    def test_recorded_readings_give_one_false_alarm(self):
        from_pdfs, from_text = self.claude_code.replay(self.runs)
        self.assertEqual((len(from_pdfs), len(from_text)), (5, 4))
        self.assertEqual([d for d in from_text if d not in from_pdfs], [])
        self.assertEqual([d for d in from_pdfs if d not in from_text],
                         [("consistency", "Commercial invoice, Bill of lading, Certificate of weight, Packing list")])

    def test_docs_match_recorded_runs(self):
        docs = {p: (ROOT / p).read_text() for p in ("README.md", "docs/ai-extraction.md", "docs/engineering.md")}
        errors = check_ai_reading_numbers(self.claude_code.summary(self.runs), self.runs, self.claude_code.replay(self.runs), docs)
        self.assertEqual(errors, [], "\n".join(errors))


class Evaluation(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.result = _load("run").main(write=False)

    def test_no_regressions(self):
        self.assertEqual(self.result["failures"], [])
        self.assertGreaterEqual(self.result["cases"], 60)

    def test_all_case_scores_stay_at_or_above_floor(self):
        stats = self.result["all"]
        tp, decide = stats["tp"], "a person must decide to lower it"
        for label, total, floor in (
            ("precision", tp + stats["fp"], PRECISION_FLOOR),
            ("recall", tp + stats["fn"], RECALL_FLOOR),
        ):
            with self.subTest(label):
                self.assertGreaterEqual(
                    Fraction(tp, total), floor, f"all-case {label} {tp}/{total} is below the floor {floor}; {decide}"
                )
        with self.subTest("cases"):
            self.assertGreaterEqual(
                stats["cases"], MIN_CASES, f"{stats['cases']} eval cases is below the floor {MIN_CASES}; {decide}"
            )

    def test_results_md_matches_eval_run(self):
        saved = (ROOT / "eval" / "results.md").read_text()
        self.assertEqual(saved, self.result["markdown"], "eval/results.md is stale; regenerate with: python eval/run.py")

    def test_docs_match_live_eval_and_sample_numbers(self):
        s = sample()
        report = check(s["lc"]["content"], [(d["name"], d["content"]) for d in s["docs"]], use_llm=False)
        self.assertEqual(
            sum(report["counts"].values()),
            len(RULES),
            "sample presentation verdict counts must sum to len(RULES) in lc_checker/rules.py",
        )
        docs = {p: (ROOT / p).read_text() for p in ("README.md", "docs/engineering.md")}
        errors = check_published_counts(self.result, docs, report)
        self.assertEqual(errors, [], "\n".join(errors))


if __name__ == "__main__":
    unittest.main()
