# lc-checker

**Live demo: [lc-checker.joanduarte.workers.dev](https://lc-checker.joanduarte.workers.dev)**. Click "Load sample case" or open the "Draft review" tab. The demo runs the rules only; AI extraction of PDFs is turned off there.

**Catch letter-of-credit problems before the bank does.** lc-checker covers three jobs on the seller's side of a documentary credit. It reviews the **draft MT700** before you accept it. It applies **MT707 amendments** in order. It checks the **presentation** (invoice, B/L, certificates, insurance, cover letter) against the credit with 20 UCP 600 / ISBP 821 rules. Each problem comes with the field, the article, the fix, who re-issues the document and how long that takes, and what presenting as-is would cost. It's built for trade finance and operations teams at commodity traders.

> **Review criteria, not legal or banking advice.** The issuing bank's examiner and your own counsel decide. Check every finding against the original documents. The same line closes every report.

**Try it in one command** (Python 3.10+, no install, no dependencies, from a checkout of this repo):

```sh
python3 -m lc_checker examples/lead-silver-ore
```

![Presentation check: 4 discrepancies, remedy and cost](docs/web-report.png)

## The problem

A commodity trader sells a cargo under a documentary credit. The bank pays only if the documents comply with the credit under UCP 600. A large share of first presentations are rejected as discrepant. Each discrepancy means a fee and a delay in getting paid, and it gives the buyer the option to refuse the documents. Often that happens on a falling market.

The trouble starts before shipment. A draft credit can carry clauses that put payment in the buyer's hands, such as a certificate countersigned by the applicant or a vessel "to be nominated by amendment". It can also carry dates that cannot work. Most discrepancies at presentation are mechanical: a port that doesn't match 44F, insurance below 110% of CIF, documents presented on day 25 of a 21-day window. lc-checker catches both kinds with deterministic rules and cites the article each time.

## Quickstart

```sh
pip install -e .                                   # stdlib only; or run with python3 -m lc_checker
lc-checker review examples/lead-silver-ore-draft   # 1. review the draft MT700 (+ contract.txt) before accepting it
lc-checker examples/lead-silver-ore \
  --amend examples/lead-silver-ore-amendments      # 2+3. apply the MT707s, then check the presentation
lc-checker examples/lead-silver-ore --costs my-bank.json   # your own fee, courier, cost of funds, waiver days
lc-checker-web                                     # the web app on http://127.0.0.1:8700
```

The samples are synthetic: 125 WMT of high-grade lead/silver ore, Durban to Shanghai, on a USD 300,000 CIF credit. All parties are fictional.

**Draft review** (`examples/lead-silver-ore-draft`): verdict `DO NOT ACCEPT AS DRAFTED`, with 6 risks to amend, 5 to negotiate and 3 notes. Among them: the quality certificate is countersigned by the applicant, the vessel is nominated by amendment, the weight certificate comes from the discharge port, one original B/L goes straight to the buyer, the presentation period is 7 days, the credit expires in China, and the amount and laycan don't match the contract. Each risk carries the amendment text to send, in SWIFT style. The full list, its thresholds and the answers from the desk are in [docs/soft-clauses.md](docs/soft-clauses.md).

**Amendments** (`examples/lead-silver-ore-amendments`): #1 is accepted (new expiry, port moved to Tianjin), #2 is pending (48 days to 30, plus an applicant-countersigned certificate) and #3 is rejected. The credit in force is the original plus the accepted amendments only (UCP 600 Art. 10). The report shows:

- what accepting the pending amendment would change, since presenting under it counts as acceptance (Art. 10(c));
- the risks it adds;
- warnings for a missing sequence number, partial acceptance (Art. 10(e)) or "deemed accepted" wording (Art. 10(f)).

**Presentation** (`examples/lead-silver-ore`): four planted discrepancies.

| # | Document | Problem | Rule | Remedy |
|---|---|---|---|---|
| 1 | Cover letter | Presented 25 days after shipment; the credit allows 21 | Art. 14(c); 48 | Not curable: waiver |
| 2 | Bill of lading | Discharge port Tianjin Xingang; the credit says Shanghai | Art. 20(a)(iii); 44F | Carrier, ~5 days |
| 3 | Commercial invoice | "Lead concentrate with silver content" ≠ 45A "High grade lead/silver ore" | Art. 18(c); ISBP 821 C | Beneficiary, ~1 day |
| 4 | Insurance certificate | Insured USD 281,830.68; minimum is 110% of CIF = USD 344,459.72 | Art. 28(f)(ii) | Insurer, ~2 days |

Verdict: `DISCREPANT`, with 15 checks passed. Two costs follow. Presenting as-is costs about USD 737 (the 47A fee plus 10 days of funding while the buyer decides on a waiver). Fixing first costs about USD 1,211 (15 days, waiting for the carrier) and still leaves one discrepancy, because stale documents cannot be re-issued. Every figure is an assumption you can override with `--costs`.

![CLI demo](docs/cli-demo.gif)

```sh
lc-checker examples/lead-silver-ore --all     # also list passed checks
lc-checker examples/lead-silver-ore --json    # machine-readable report
lc-checker path/to/mt700.txt invoice.txt bl.txt ...   # explicit files (MT700 first)
```

The exit code is 1 when the verdict is DISCREPANT, so the tool can gate a script. Tests: `python -m unittest` (92 tests, no network, no key).

## Web app

`lc-checker-web` serves a shadcn/ui app (React, Tailwind) with two tabs, **Presentation check** and **Draft review**. Drop in an MT700, any MT707s and the documents, or load the sample. Open a document to see each value the checks used and the line it came from. A value cited by a discrepancy is highlighted in red. A PDF value the model read but that cannot be verified is highlighted in amber.

![Document view: every value and its source](docs/web-document.png)

- The built app ships inside the package (`lc_checker/static/`), so the server needs only the standard library.
- Its source is in `ui/` (`cd ui && npm install && npm run build`; `npm run dev` proxies `/api` to the Python server).
- The server binds to localhost. API: `POST /api/check` with `{lc, docs, amendments?}` and `POST /api/review` with `{draft, contract?}`.

The same app deploys to Cloudflare Workers. The engine runs unchanged as a Python Worker, in rules-only mode. Local preview: `npx wrangler dev`. Deploy steps are in [docs/deploy.md](docs/deploy.md). Media is regenerated with `uv run --with playwright python scripts/record_demo.py`; it needs Chrome and ffmpeg.

## MCP server

```sh
claude mcp add lc-checker -- python3 -m lc_checker.mcp     # or the lc-checker-mcp script after pip install
```

It exposes three tools over stdio: `review_lc_draft`, `apply_amendments` and `check_presentation`. Documents are passed as text and the server runs rules only. The server is standard library only and is tested over a real stdio session (`tests/test_mcp.py`).

## Evaluation

`python eval/run.py` writes [eval/results.md](eval/results.md). It runs 35 mutations applied to two base cases (CIF containers, and FOB bulk under a charter party), 12 hand-written traps where a careless checker would raise a false alarm, the two clean bases, and 3 hard cases written after the first run to show where the rules stop.

| | rules only |
|---|---|
| **Cases exactly right** | **70 of 73**, including the 3 hard cases |
| Precision / recall, all 73 | 98.4% / 96.8% |
| Without the 3 hard cases | 70 of 70, 100% / 100% (and 12 of 12 traps with no false alarm) |
| First run, before fixes | 68 of 70: two real bugs, both fixed |

What it gets wrong, and why: it flags a misspelt port ("Shangai") that ISBP 821 A23 tolerates, because it matches names literally. It also lets an insurance cover note and an unsigned invoice through, because no rule checks the type of document or signatures.

The cases are synthetic and written by the author of the rules. The numbers measure coverage and catch regressions; they are not an accuracy figure on real presentations.

## Optional: PDF extraction with AI (Vercel AI Gateway)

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

**Results** ([eval/results-pdf.md](eval/results-pdf.md), `anthropic/claude-sonnet-5.5`, 7 synthetic documents as text-layer PDFs and as rotated, noisy scans):

| | text-layer PDF | scanned PDF |
|---|---|---|
| Fields read correctly | 81 / 81, all verified against the page | 81 / 81, none verifiable (no text layer) |
| Discrepancies vs the text run | identical (4) | 1 false alarm |

The false alarm is instructive. On the scanned invoice, the model put the container count ("5 x 20ft containers") in a packages field the invoice doesn't have. The cross-document check then flagged it. Quote verification would not catch that kind of error even with a text layer: it proves a value is on the page, not that it belongs in that field. A first run also exposed a bug, now fixed: rules searching a scan's empty page text reported "not on the document" instead of "not checked". The model's extractions are saved, so `python eval/run_pdf.py --cached` rescores them without a key. The PDFs come from `scripts/make_pdfs.py`.

## The 20 presentation checks

Each check returns `discrepancy`, `review`, `not_checked` (input missing; it never silently passes) or `ok`.

| # | Check | What it compares | Reference |
|---|---|---|---|
| 1 | Required documents | Every document listed in 46A is presented | Art. 14(a); 46A |
| 2 | Originals | Number of originals vs. what 46A asks for (e.g. full set 3/3 B/L) | Art. 17; ISBP 821 A |
| 3 | Expiry | Presentation date on or before the expiry date (31D) | Art. 6(d)–(e) |
| 4 | Presentation period | Days from shipment to presentation vs. field 48 (21 days by default) | Art. 14(c); 48 |
| 5 | Latest shipment | B/L on-board date vs. 44C | Art. 20(a)(ii); 44C |
| 6 | Ports | Loading / discharge port on every document that states one vs. 44E / 44F | Art. 20(a)(iii) |
| 7 | Transhipment | B/L transhipment vs. 43T (containers on one B/L allowed) | Art. 20(c) |
| 8 | Invoice parties & currency | Issued by the beneficiary, made out to the applicant, in the credit currency | Art. 18(a) |
| 9 | Amount | Invoice amount within 32B plus the 39A tolerance | Art. 18(b), 30(a) |
| 10 | Quantity | Quantities within the 45A quantity ± its tolerance | Art. 30(a)–(b) |
| 11 | Invoice description | Invoice goods description corresponds to 45A | Art. 18(c); ISBP 821 C |
| 12 | Data consistency | Weights (wet and dry), packages, containers, seals and marks agree across documents | Art. 14(d); ISBP 821 A |
| 13 | Bill of lading | To order and freight prepaid when 46A requires it; no clause on the goods' condition | Art. 20, 27; ISBP 821 E |
| 14 | Insurance | Credit currency, ≥110% of CIF value (or the 46A %), dated by shipment, endorsed, ICC (A) | Art. 28 |
| 15 | Credit number | Every document shows the credit number when 47A asks | 47A; Art. 14(d) |
| 16 | Invoice references | Contract number and B/L date on the invoice when 46A asks | 46A; Art. 14(d) |
| 17 | Notify party | B/L notify party matches the credit | 46A; Art. 14(d) |
| 18 | On board & charter party | Shipped-on-board notation; no charter party B/L unless the credit allows it | Art. 20(a)(ii), (vi); Art. 22 |
| 19 | Concentrate maths | DMT = WMT × (1 − moisture); provisional invoice = 46A % × price × DMT | 46A; Art. 18(b) |
| 20 | Impossible dates | No document date that no calendar has (31 Feb, month 13, year 0) | Art. 14(d); ISBP 821 A |

The draft review has its own 30 checks: soft clauses A1–A8, dates B1–B6 (B5, the laycan, runs as D5 when a contract is given), internal consistency C1–C12, and against the contract D1–D5. They are listed in [docs/soft-clauses.md](docs/soft-clauses.md). Thresholds are constants at the top of `lc_checker/review.py`.

## Honest limits

- **It's a pre-check and gives no legal opinion.** The examiner decides.
- **Text input is semi-structured.** The parser expects `Label: value` lines like the samples. Real scans need the AI path, and extraction can misread a field: the document view shows what was read and from where.
- **MT700 and MT707 only.** Standby credits (ISP98), URR 725 reimbursement and eUCP aren't handled. An LOI for missing documents is a commercial arrangement outside the credit, so it isn't a check.
- **20 presentation rules, not all of UCP 600.** Gaps include signatures and authentication, other transport documents (Art. 19, 21, 23–25), the content of certificates of origin and inspection certificates, instalments, and most 47A conditions.
- **Clauses are recognised by keyword.** A clean B/L is detected by the absence of known clausing words, and a soft clause by its wording. Unusual drafting can slip through (see the hard cases).
- **Cost figures are assumptions.** The fee comes from 47A when stated. The courier cost, cost of funds and waiver days are defaults to replace with your bank's.
- **The samples are synthetic.** They were built to exercise the rules, not taken from real trades.
