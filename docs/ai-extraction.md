# PDF extraction with AI (optional, via Vercel AI Gateway)

The rules never need a model. This optional path reads PDFs and scans into the same fields the text parser produces.

```sh
pip install -e ".[ai]"                        # Python 3.12+ (AI SDK for Python + pypdf)
export AI_GATEWAY_API_KEY=...                 # model: AI_GATEWAY_MODEL, default anthropic/claude-sonnet-5.5
lc-checker examples/lead-silver-ore-pdf       # mode "rules + AI (...)"; --no-llm forces rules only
python eval/run_pdf.py                        # PDF eval: text-layer and scanned samples → eval/results-pdf.md
```

With a key set, the model does two things only:

1. **Extraction.** It reads PDFs, and text the parser can't classify, into the same fields the parser produces. For every value it returns the exact quote and page. The quote is checked against the PDF's own text layer. A value is **verified** when the quote is in the document and the value is in the quote. Otherwise it is marked doubtful: *quote not found*, *value not in quote*, or *no text layer* for a scan, which means check by eye.
2. **Goods descriptions (UCP 600 Art. 14(e)).** It flags non-invoice descriptions that *conflict* with 45A. These come back as `review` findings, never as discrepancies.

The model never decides a date, amount, quantity or port check. Those stay in plain Python, are reproducible, and carry an article citation.

**Results** ([eval/results-pdf.md](../eval/results-pdf.md), `anthropic/claude-sonnet-5.5`, 7 synthetic documents as text-layer PDFs and as rotated, noisy scans):

| | text-layer PDF | scanned PDF |
|---|---|---|
| Fields read correctly | 81 / 81, all verified against the page | 81 / 81, none verifiable (no text layer) |
| Discrepancies vs the text run | identical (4) | 1 false alarm |

The false alarm is instructive. On the scanned invoice, the model put the container count ("5 x 20ft containers") in a packages field the invoice doesn't have. The cross-document check then flagged it. Quote verification would not catch that kind of error even with a text layer: it proves a value is on the page, not that it belongs in that field. A first run also exposed a bug, now fixed: rules searching a scan's empty page text reported "not on the document" instead of "not checked". The model's extractions are saved, so `python eval/run_pdf.py --cached` rescores them without a key. The PDFs come from `scripts/make_pdfs.py`.

A second run on 2026-12-13, through headless Claude Code with the same prompt and schema ([eval/results-pdf-claude-code.md](../eval/results-pdf-claude-code.md)), read 81 of 81 fields on both sets with no false alarm, and measured latency and cost per document ([engineering.md](engineering.md#ai-reading-latency-cost-and-prompt-injection)). When a document has a text layer (a text-layer PDF, or free text the parser could not classify), the page's own `Label: value` lines win. Any AI value that differs beyond case and spacing is a review finding, and a discrepancy found by any reading is kept: this is the prompt-injection guard, tested in [tests/test_injection.py](../tests/test_injection.py). Whatever the guard misses, a presentation with any AI-read document is never COMPLIANT: the best verdict is REVIEW, because a person must confirm it. It flags 2 correct invoice fields of the sample, and it does not cover fields with no labelled line or scans ([engineering.md](engineering.md#ai-reading-latency-cost-and-prompt-injection)).
