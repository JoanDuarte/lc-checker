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
FENCE_RE = re.compile(r"(?ms)^```.*?^```[ \t]*$")
LINK_RE = re.compile(r"!?\[[^\]]*\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)")
HTML_COMMENT_RE = re.compile(r"<!--.*?-->", re.DOTALL)


def _strip_fences(text):
    return FENCE_RE.sub("", text)


def _heading_slugs(text):
    slugs, seen = set(), {}
    for line in _strip_fences(text).splitlines():
        if m := re.match(r"^#{1,6}\s+(.*)$", line):
            raw = re.sub(r"`([^`]*)`", r"\1", m.group(1).strip())
            slug = re.sub(r"[^\w\s-]", "", raw.lower()).strip()
            slug = re.sub(r"\s+", "-", slug)
            n = seen.get(slug, 0)
            seen[slug] = n + 1
            slugs.add(slug if n == 0 else f"{slug}-{n}")
    return slugs


def check_doc_links_and_placeholders(docs_by_rel, root=ROOT):
    """Return errors for broken relative markdown links/anchors or leftover HTML comments."""
    errors = []
    slug_cache = {}
    for rel, text in docs_by_rel.items():
        clean = _strip_fences(text)
        if rel == "README.md" or rel.startswith("docs/"):
            for m in HTML_COMMENT_RE.finditer(clean):
                snippet = " ".join(m.group(0).split())[:60]
                errors.append(f"{rel}: remove leftover HTML comment {snippet!r}")
        base_dir = (root / rel).parent
        for m in LINK_RE.finditer(clean):
            raw_target = m.group(1)
            if raw_target.startswith(("http://", "https://", "mailto:")):
                continue
            path_part, _, frag = raw_target.partition("#")
            target_path = (root / rel) if not path_part else (base_dir / path_part).resolve()
            if not target_path.exists():
                errors.append(f"{rel}: broken link target {raw_target!r} (missing {target_path})")
                continue
            if frag and target_path.suffix.lower() == ".md":
                if target_path not in slug_cache:
                    slug_cache[target_path] = _heading_slugs(target_path.read_text())
                if frag not in slug_cache[target_path]:
                    errors.append(f"{rel}: broken heading anchor {raw_target!r} in {target_path.relative_to(root)}")
    return errors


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

    def test_demo_text_does_not_predict_the_banks_decision(self):
        for p in [*(ROOT / "ui/src").rglob("*.tsx"), *(ROOT / "lc_checker").glob("*.py")]:
            self.assertNotRegex(p.read_text(), r"(?i)\bbank (will|would) (refuse|reject|accept|pay)\b|\bbank disregards\b|\"Complying:",
                                f"{p.relative_to(ROOT)}: the bank's examiner decides; say what a bank could do")

    def test_docs_and_code_preserve_framing_without_false_attribution(self):
        files = {"README.md": (ROOT / "README.md").read_text()}
        for p in sorted((ROOT / "docs").glob("*.md")):
            files[f"docs/{p.name}"] = p.read_text()
        for p in sorted((ROOT / "lc_checker").glob("*.py")):
            files[f"lc_checker/{p.name}"] = p.read_text()
        errors = check_framing_text(files)
        self.assertEqual(errors, [], "\n".join(errors))


class DocLinkInvariants(unittest.TestCase):
    def test_relative_markdown_links_anchors_and_no_placeholders(self):
        docs = {rel: (ROOT / rel).read_text() for rel in ("README.md", "AGENTS.md", "REVIEW.md")}
        for p in sorted((ROOT / "docs").glob("*.md")):
            docs[f"docs/{p.name}"] = p.read_text()
        errors = check_doc_links_and_placeholders(docs)
        self.assertEqual(errors, [], "\n".join(errors))


if __name__ == "__main__":
    unittest.main()
