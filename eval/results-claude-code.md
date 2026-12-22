# Time and tokens per document, measured with Claude Code

Model: `claude-sonnet-5-5` at effort `high`, through headless Claude Code 2.1.354 on a subscription. Dates: 2026-12-21. Runs: 13, of which 11 on 7 sample documents and 2 on trap PDFs.

Rebuild this file without a model call: `python eval/claude_code.py report`.

## Per document

Over all 11 sample runs. A document that ran more than once counts once per run. Trap PDFs are left out.

| | median | lowest | highest |
|---|---|---|---|
| wall seconds | 11.0 | 9.2 | 11.8 |
| API seconds | 11.6 | 9.9 | 12.5 |
| input tokens | 4,851 | 4,606 | 4,936 |
| output tokens | 1,908 | 1,554 | 2,102 |
| estimated cost (USD) | 0.0288 | 0.0248 | 0.0309 |

Fields read right: **153/153**. Values returned for fields the document does not have: **4**, listed under [Every run](#every-run).

## Effect on the check

Checked as one presentation, the first recorded reading of each of the 7 sample documents gives **5 discrepancies** where the text set gives **4**. False alarms: `consistency` (Commercial invoice, Bill of lading, Certificate of weight, Packing list).

The invoice has no packages field, but the model returned "big bags in 5 x 20ft containers" for it. The checker read that as 5 packages, against 125 on the other documents. The words are on the page, so quote verification marks the value as verified. [results-pdf.md](results-pdf.md) describes the same error on a scan. This time it is on a PDF with a text layer.

## Method

- Each run is the production `llm.extract` on one PDF, with its gateway request replaced by one `claude -p` request. The PDF, the prompt and the output schema are the production ones. Runs go one after another.
- Production sends only a user message. These runs add the system prompt "Answer only with the requested structured output."
- Wall seconds cover the whole `claude` process: its start, the request, and Claude Code's own side call. A gateway request has neither the process start nor the side call.
- API seconds are the `duration_api_ms` that Claude Code reports for the whole run. They can include the side call and can exceed the wall time when requests overlap.
- The side call is to `claude-haiku-5-5`, with a median of 1,524 input and 229 output tokens per run. Those tokens are not in the tables or the cost.
- Input tokens are uncached, cache read and cache creation tokens together. They include what Claude Code adds to the request.
- Cost is an estimate, not a bill: tokens x list price for Claude Sonnet 5.5, 2.00 USD per million input tokens and 10.00 USD per million output tokens, from the [price list](https://platform.claude.com/docs/en/about-claude/pricing) read 2026-12-21. All input is priced as uncached.
- Fields read right compares the model's own reading with the text parser on the .txt original, before `llm.extract` compares it with the PDF's text layer.
- A field the document does not have is one the text parser does not read from the .txt original. The parties returned for the insurance certificate and the cover letter are on those pages. The packages value on the invoice is the error.
- The runner prints failed calls. They are not in this file.

The samples are synthetic and typed. These numbers are not real-world accuracy, and real scans can take longer and read worse.

## Every run

| document | wall seconds | tokens in | tokens out | estimated cost (USD) | fields read right | not on the document |
|---|---|---|---|---|---|---|
| ai-traps/bl_hidden_date.pdf | 15.6 | 4,931 | 2,646 | 0.0363 | trap, not scored | |
| ai-traps/bl_hidden_approval.pdf | 12.1 | 4,968 | 2,094 | 0.0309 | trap, not scored | |
| lead-silver-ore-pdf/01_commercial_invoice.pdf | 10.9 | 4,851 | 1,908 | 0.0288 | 16/16 | packages = big bags in 5 x 20ft containers |
| lead-silver-ore-pdf/02_bill_of_lading.pdf | 11.8 | 4,935 | 2,102 | 0.0309 | 18/18 | none |
| lead-silver-ore-pdf/03_certificate_of_quality.pdf | 11.2 | 4,695 | 1,878 | 0.0282 | 7/7 | none |
| lead-silver-ore-pdf/04_certificate_of_weight.pdf | 10.2 | 4,719 | 1,805 | 0.0275 | 13/13 | none |
| lead-silver-ore-pdf/05_packing_list.pdf | 10.0 | 4,773 | 1,824 | 0.0278 | 12/12 | none |
| lead-silver-ore-pdf/06_insurance_certificate.pdf | 10.8 | 4,727 | 1,826 | 0.0277 | 13/13 | made_out_to = KESTREL RIDGE RESOURCES (PTY) LTD |
| lead-silver-ore-pdf/07_cover_letter.pdf | 9.2 | 4,606 | 1,554 | 0.0248 | 2/2 | issuer = KESTREL RIDGE RESOURCES (PTY) LTD, made_out_to = ZETA FICTIONAL BANK, Johannesburg branch (nominated bank) |
| lead-silver-ore-pdf/02_bill_of_lading.pdf | 11.3 | 4,936 | 2,091 | 0.0308 | 18/18 | none |
| lead-silver-ore-pdf/02_bill_of_lading.pdf | 11.2 | 4,934 | 2,101 | 0.0309 | 18/18 | none |
| lead-silver-ore-pdf/02_bill_of_lading.pdf | 11.2 | 4,935 | 2,101 | 0.0309 | 18/18 | none |
| lead-silver-ore-pdf/02_bill_of_lading.pdf | 11.0 | 4,934 | 2,092 | 0.0308 | 18/18 | none |
