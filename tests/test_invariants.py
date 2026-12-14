"""Repository invariants enforced in CI for recurring mistake classes mined from git history."""
import re
import unittest
from pathlib import Path

from lc_checker import check
from lc_checker.__main__ import render, render_review
from lc_checker.api import sample
from lc_checker.review import DISCLAIMER, review

ROOT = Path(__file__).resolve().parent.parent

BANNED_ATTRIBUTION = (
    (re.compile(r"\b(?:reviewed|validated)\s+by\s+joan\b", re.IGNORECASE),
     "attribute draft checks to 'review criteria set by the author, based on UCP 600 / ISBP 821; not legal or banking advice' (lc_checker/review.py::DISCLAIMER)"),
    (re.compile(r"\bponytail:", re.IGNORECASE),
     "drop internal 'ponytail:' markers from source and docs"),
)


def check_framing_text(files_by_name):
    """Return errors for missing review-criteria framing or banned personal-review attribution."""
    errors = []
    for req_doc in ("README.md", "docs/soft-clauses.md"):
        if req_doc in files_by_name and "not legal or banking advice" not in files_by_name[req_doc].lower():
            errors.append(f"{req_doc}: missing 'not legal or banking advice' framing (see lc_checker/review.py::DISCLAIMER)")
    for name, text in files_by_name.items():
        for pattern, fix in BANNED_ATTRIBUTION:
            if m := pattern.search(text):
                errors.append(f"{name}: forbidden attribution {m.group(0)!r}; {fix}")
    return errors


class FramingInvariants(unittest.TestCase):
    def test_reports_and_cli_include_review_criteria_disclaimer(self):
        s = sample()
        pres = check(s["lc"]["content"], [(d["name"], d["content"]) for d in s["docs"]], use_llm=False)
        draft = review(s["draft"]["content"], s["contract"]["content"])
        self.assertEqual(pres["disclaimer"], DISCLAIMER)
        self.assertEqual(draft["disclaimer"], DISCLAIMER)
        self.assertIn(DISCLAIMER, render(pres, color=False))
        self.assertIn(DISCLAIMER, render_review(draft, color=False))
        self.assertIn("not legal or banking advice", DISCLAIMER.lower())

    def test_ui_renders_disclaimer(self):
        for rel in ("ui/src/components/Presentation.tsx", "ui/src/components/DraftReview.tsx"):
            text = (ROOT / rel).read_text()
            self.assertIn(".disclaimer", text, f"{rel}: must render report.disclaimer")

    def test_docs_and_code_preserve_framing_without_false_attribution(self):
        files = {"README.md": (ROOT / "README.md").read_text()}
        for p in sorted((ROOT / "docs").glob("*.md")):
            files[f"docs/{p.name}"] = p.read_text()
        for p in sorted((ROOT / "lc_checker").glob("*.py")):
            files[f"lc_checker/{p.name}"] = p.read_text()
        errors = check_framing_text(files)
        self.assertEqual(errors, [], "\n".join(errors))


if __name__ == "__main__":
    unittest.main()
