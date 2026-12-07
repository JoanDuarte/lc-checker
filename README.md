# lc-checker

**Catch letter-of-credit discrepancies before the bank does.** lc-checker reads an MT700 and the shipping documents (invoice, B/L, certificates, insurance, cover letter) and runs 14 UCP 600 / ISBP 821 checks. Each discrepancy comes with the article it breaks and the fix. It's built for trade finance and operations teams at commodity traders, so they can fix documents before presentation instead of paying refusal fees and waiting to get paid.

**Try it in one command** (Python 3.10+, no install, no dependencies, from a checkout of this repo):

```sh
python3 -m lc_checker examples/lead-silver-ore
```

<!-- LIVE DEMO: add the workers.dev link here after `npx wrangler deploy` (see docs/deploy.md) -->

![Web demo: 4 discrepancies found in the lead/silver ore sample](docs/web-report.png)

## The problem

A commodity trader sells a cargo under a documentary credit. The bank pays only if the documents (invoice, bill of lading, certificates, insurance) comply with the credit under UCP 600. A large share of first presentations are rejected as discrepant. Each discrepancy means a fee, a delay in getting paid, and the buyer gets the option to refuse the documents. Often that happens on a falling market.

Most discrepancies are mechanical: a port that doesn't match field 44F, insurance cover below 110%, documents presented on day 25 of a 21-day window, an invoice that paraphrases the goods description. lc-checker reads the MT700 and the documents and reports each problem with the UCP 600 / ISBP 821 article it breaks and what to fix. It runs before the documents go to the bank.

## Quickstart

Python 3.10+, no runtime dependencies.

```sh
pip install -e .
lc-checker examples/lead-silver-ore          # or: python -m lc_checker examples/lead-silver-ore
```

The sample is a synthetic shipment of 125 WMT of high-grade lead/silver ore, Durban to Shanghai, on a USD 300,000 CIF credit. All parties are fictional. It has four planted discrepancies:

| # | Document | Problem | Rule |
|---|---|---|---|
| 1 | Cover letter | Presented 25 days after shipment; the credit allows 21 | UCP 600 Art. 14(c); 48 |
| 2 | Bill of lading | Discharge port Tianjin Xingang; the credit says Shanghai | UCP 600 Art. 20(a)(iii); 44F |
| 3 | Commercial invoice | "Lead concentrate with silver content" ≠ 45A "High grade lead/silver ore" | UCP 600 Art. 18(c); ISBP 821 C |
| 4 | Insurance certificate | Insured USD 281,830.68; the minimum is 110% of CIF = USD 344,459.72 | UCP 600 Art. 28(f)(ii) |

Verdict: `DISCREPANT`. The other 10 checks pass.

![CLI demo](docs/cli-demo.gif)

Options:

```sh
lc-checker examples/lead-silver-ore --all     # also list passed checks
lc-checker examples/lead-silver-ore --json    # machine-readable report
lc-checker path/to/mt700.txt invoice.txt bl.txt ...   # explicit files (MT700 first)
```

A folder works if one file has `mt700` in its name. The exit code is 1 when the verdict is DISCREPANT, so the tool can gate a script.

Tests: `python -m unittest` (24 tests).

## Web demo

```sh
lc-checker-web            # or: python -m lc_checker.web [port]
# open http://127.0.0.1:8700 → "Load sample case" → "Check documents"
```

It runs on the standard library only (no `web` extra needed) and binds to localhost. Run it from the repo checkout: the sample case is read from `examples/`. Drop in your own MT700 and documents (.txt, or .pdf with Claude enabled).

The same page is set up to deploy as a public link on Cloudflare Workers. The engine runs unchanged as a Python Worker, in rules-only mode with no API key. Local preview: `npx wrangler dev`. Deploy steps are in [docs/deploy.md](docs/deploy.md).

A short screen recording is in [docs/demo.mp4](docs/demo.mp4). To regenerate all media: `uv run --with playwright python scripts/record_demo.py` (needs Google Chrome and ffmpeg).

## Optional: extraction with Claude

```sh
pip install -e ".[ai]"                        # Python 3.12+ (AI SDK for Python + pypdf)
export AI_GATEWAY_API_KEY=...                 # Vercel AI Gateway; model: AI_GATEWAY_MODEL, default anthropic/claude-sonnet-5.5
lc-checker examples/lead-silver-ore-pdf       # mode: "rules + AI (...)"; --no-llm forces rules only
```

With a key set, Claude does two things only:

1. **Extraction.** It reads PDFs and text documents the deterministic parser can't classify. It fills the same field dict the parser produces, so the same rules run on the result.
2. **Goods-description review (UCP 600 Art. 14(e)).** It flags certificates, B/L or packing list descriptions that *conflict* with 45A. These come back as `REVIEW` findings, never as discrepancies.

The LLM never decides a date, amount, quantity or port check. Those stay in plain Python, are reproducible, and carry an article citation. The model defaults to `claude-opus-5-5` (override with `LC_CHECKER_MODEL`).

## The 14 checks

Each check returns `discrepancy`, `review`, `not_checked` (input missing; it never silently passes) or `ok`.

| # | Check | What it compares | Reference |
|---|---|---|---|
| 1 | Required documents | Every document listed in 46A is presented | Art. 14(a); 46A |
| 2 | Originals | Number of originals vs. what 46A asks for (e.g. full set 3/3 B/L) | Art. 17; ISBP 821 A |
| 3 | Expiry | Presentation date on or before the expiry date (31D) | Art. 6(d)–(e) |
| 4 | Presentation period | Days from shipment to presentation vs. field 48 (21 days by default) | Art. 14(c); 48 |
| 5 | Latest shipment | B/L on-board date vs. 44C | Art. 20(a)(ii); 44C |
| 6 | Ports | Loading / discharge port on every document that states one vs. 44E / 44F (matched on the port name) | Art. 20(a)(iii) |
| 7 | Transhipment | B/L transhipment vs. 43T | Art. 20(c) |
| 8 | Invoice parties & currency | Issued by the beneficiary, made out to the applicant, in the credit currency | Art. 18(a) |
| 9 | Amount | Invoice amount within 32B plus the 39A tolerance | Art. 18(b), 30(a) |
| 10 | Quantity | Quantities within the 45A quantity ± the tolerance stated in 45A | Art. 30(a)–(b) |
| 11 | Invoice description | Invoice goods description corresponds to 45A | Art. 18(c); ISBP 821 C |
| 12 | Data consistency | Weights and container numbers agree across documents | Art. 14(d); ISBP 821 A |
| 13 | Bill of lading | Consigned to order and freight prepaid when 46A requires it; no clause on the goods' condition | Art. 20, 27; ISBP 821 E |
| 14 | Insurance | Credit currency, ≥110% of CIF value (or the % in 46A), dated no later than shipment, endorsed in blank and ICC (A) when 46A asks | Art. 28 |

## Honest limits

- **It's a pre-check and gives no legal opinion.** The issuing bank's examiner decides. Use this to catch the mechanical errors before they do.
- **Text input is semi-structured.** The deterministic parser expects `Label: value` lines like the sample documents. Real scanned documents need the Claude extraction path, and extraction can misread a field. Check what it extracted.
- **It handles MT700 only.** Amendments (MT707), standby credits (ISP98), URR 725 reimbursement and eUCP aren't handled.
- **It covers 14 rules, not all of UCP 600.** Notable gaps: signatures and authentication, the requirements for other transport documents (Art. 19, 21–25: multimodal, charter party, air), the content of certificates of origin and inspection certificates, partial shipments and instalments, and 47A additional conditions, which are parsed but not checked. Non-invoice goods descriptions are compared only with Claude enabled.
- **Clauses are recognised by keyword.** A clean B/L is detected by the absence of known clausing words, ICC (A) by its literal mention. Unusual wording can slip through.
- **The sample is synthetic.** All parties, vessels and container numbers are fictional. It was built to exercise the rules, not taken from a real trade.
