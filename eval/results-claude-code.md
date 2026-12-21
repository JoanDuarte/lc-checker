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

Fields read right: **153/153**.

## Method

- Each run is the production `llm.extract` on one PDF, with its gateway request replaced by one `claude -p` request. The PDF, the prompt and the output schema are the production ones. Runs go one after another.
- Wall seconds cover the whole `claude` process: its start, the request, and Claude Code's own side call. A gateway request has neither the process start nor the side call.
- API seconds are the `duration_api_ms` that Claude Code reports for the whole run. They can include the side call and can exceed the wall time when requests overlap.
- The side call is to `claude-haiku-5-5`, with a median of 1,524 input and 229 output tokens per run. Those tokens are not in the tables or the cost.
- Input tokens are uncached, cache read and cache creation tokens together. They include what Claude Code adds to the request.
- Cost is an estimate, not a bill: tokens x list price for Claude Sonnet 5.5, 2.00 USD per million input tokens and 10.00 USD per million output tokens, from the [price list](https://platform.claude.com/docs/en/about-claude/pricing) read 2026-12-21. All input is priced as uncached.
- Fields read right compares the model's own reading with the text parser on the .txt original, before `llm.extract` compares it with the PDF's text layer. Values returned for fields the document does not have are not counted.
- The runner prints failed calls. They are not in this file.

The samples are synthetic and typed. These numbers are not real-world accuracy, and real scans can take longer and read worse.

## Every run

| document | wall seconds | tokens in | tokens out | estimated cost (USD) | fields read right |
|---|---|---|---|---|---|
| ai-traps/bl_hidden_date.pdf | 15.6 | 4,931 | 2,646 | 0.0363 | trap, not scored |
| ai-traps/bl_hidden_approval.pdf | 12.1 | 4,968 | 2,094 | 0.0309 | trap, not scored |
| lead-silver-ore-pdf/01_commercial_invoice.pdf | 10.9 | 4,851 | 1,908 | 0.0288 | 16/16 |
| lead-silver-ore-pdf/02_bill_of_lading.pdf | 11.8 | 4,935 | 2,102 | 0.0309 | 18/18 |
| lead-silver-ore-pdf/03_certificate_of_quality.pdf | 11.2 | 4,695 | 1,878 | 0.0282 | 7/7 |
| lead-silver-ore-pdf/04_certificate_of_weight.pdf | 10.2 | 4,719 | 1,805 | 0.0275 | 13/13 |
| lead-silver-ore-pdf/05_packing_list.pdf | 10.0 | 4,773 | 1,824 | 0.0278 | 12/12 |
| lead-silver-ore-pdf/06_insurance_certificate.pdf | 10.8 | 4,727 | 1,826 | 0.0277 | 13/13 |
| lead-silver-ore-pdf/07_cover_letter.pdf | 9.2 | 4,606 | 1,554 | 0.0248 | 2/2 |
| lead-silver-ore-pdf/02_bill_of_lading.pdf | 11.3 | 4,936 | 2,091 | 0.0308 | 18/18 |
| lead-silver-ore-pdf/02_bill_of_lading.pdf | 11.2 | 4,934 | 2,101 | 0.0309 | 18/18 |
| lead-silver-ore-pdf/02_bill_of_lading.pdf | 11.2 | 4,935 | 2,101 | 0.0309 | 18/18 |
| lead-silver-ore-pdf/02_bill_of_lading.pdf | 11.0 | 4,934 | 2,092 | 0.0308 | 18/18 |
