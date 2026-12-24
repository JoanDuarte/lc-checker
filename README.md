# lc-checker

> **Durban → Shanghai, USD 300,000 of lead/silver ore.** The bank would refuse this presentation for 4 reasons, and presenting it as-is would cost you about **USD 737**.

lc-checker reads a letter of credit the way an operations desk does: verdict first, then the reasons. It reviews the draft MT700 before you accept it, applies the MT707s in order, checks the shipping documents under UCP 600 / ISBP 821, and prices presenting as-is against fixing first.

[![CI](https://github.com/JoanDuarte/lc-checker/actions/workflows/ci.yml/badge.svg)](https://github.com/JoanDuarte/lc-checker/actions/workflows/ci.yml)
[![Live demo](https://img.shields.io/badge/demo-live-2ea44f)](https://lc-checker.joanduarte.workers.dev)

[![Case file for the sample credit: verdict DISCREPANT with 4 reasons. Field 48, the cover letter is presented 25 days after shipment where 21 are allowed. Field 44F, line 13 of the bill of lading says Tianjin Xingang where the credit says Shanghai. Field 45A, the invoice describes the goods differently. Field 46A, insurance is under 110% of CIF. Present as-is about USD 737, fix first about USD 1,211.](docs/case-file.png)](https://lc-checker.joanduarte.workers.dev)

**[Watch the 70-second walkthrough](docs/demo.mp4)**: the verdict, the exact line that fails, the draft, the amendments and the cost table. Narrated by Joan Duarte (AI voice clone).

**[Try the live demo](https://lc-checker.joanduarte.workers.dev)**: click "Load sample case", or open the "Draft review" tab. The demo runs the rules only; AI extraction of PDFs is off there.

**MCP:** the public demo's `/mcp` is off (it answers 503) until the app is registered in Microsoft Entra ID. MCP works today on your own machine with the stdio server: `claude mcp add lc-checker -- python3 -m lc_checker.mcp`.

> **Review criteria, not legal or banking advice.** The issuing bank's examiner and your own counsel decide. Check every finding against the original documents.

## 1. The verdict

The sample is one trade, followed from the draft credit to the bank's counter. A trader ships 125 WMT of lead/silver ore from Durban to Shanghai on a USD 300,000 CIF credit. The bank pays only if every document matches the credit, and here four don't:

| Field | Document | What it says | What the credit says | Rule | Remedy |
|---|---|---|---|---|---|
| `48` | Cover letter | presented 25 days after shipment | 21 days | Art. 14(c) | Not curable: waiver |
| `44F` | Bill of lading, line 13 | `Port of discharge: Tianjin Xingang, China` | `PORT OF SHANGHAI, CHINA` | Art. 20(a)(iii) | Carrier, ~5 days |
| `45A` | Commercial invoice | `LEAD CONCENTRATE WITH SILVER CONTENT` | `HIGH GRADE LEAD/SILVER ORE` | Art. 18(c); ISBP 821 C | Beneficiary, ~1 day |
| `46A` | Insurance certificate | insured USD 281,830.68 | ≥110% of CIF = USD 344,459.72 | Art. 28(f)(ii) | Insurer, ~2 days |

Each one is a discrepancy, a fee and days of waiting. Together they turn the bank's promise to pay into the buyer's option, and on a falling market buyers refuse. lc-checker finds all four in a fraction of a second.

The paperwork moves like this, and lc-checker has a check at each step:

```mermaid
flowchart LR
  draft["MT700 draft<br/>46A · 47A · 48"] -- "2 · review" --> lc["MT700 + MT707s<br/>applied in order<br/>Art. 10"]
  lc --> check["3 · presentation<br/>check"]
  docs["Document set<br/>invoice · B/L<br/>insurance · cover letter"] --> check
  check --> verdict["DISCREPANT<br/>4 reasons"]
  verdict -- "4 · cost" --> cost["as-is ~USD 737<br/>fix first ~USD 1,211"]
  classDef paper fill:#fbf8f1,stroke:#7a6f5c,color:#1c1a17
  classDef bad fill:#fdf1f1,stroke:#a3141c,color:#a3141c
  classDef warn fill:#fff7e6,stroke:#c27c0e,color:#1c1a17
  class draft,lc,docs,check paper
  class verdict bad
  class cost warn
```

## 2. Review the draft before you accept it

Most of these problems are cheaper to stop at the draft. `lc-checker review` reads the draft MT700 (and the sales contract, if you have it) and returns `DO NOT ACCEPT AS DRAFTED`, `NEGOTIATE` or `ACCEPTABLE`. Each risk comes with the SWIFT-style amendment to request.

![Draft review in the web app: the verdict "Do not accept as drafted" appears, the 46A clause requiring a quality certificate countersigned by the applicant is underlined in red, then the amendment text to ask for is underlined in amber](docs/gif-draft-amendment.gif)

The draft of the same deal returns 6 risks to amend, 5 to negotiate and 3 notes. Among them:

- `46A` a quality certificate countersigned by the applicant: if the buyer doesn't sign, the credit can't be drawn;
- `47A` a vessel "to be nominated by amendment";
- `48` a 7-day presentation period;
- `31D` an expiry in China, the buyer's country.

All 30 draft checks are in [docs/soft-clauses.md](docs/soft-clauses.md).

## 3. Check the presentation

After shipment, lc-checker reads the MT700, any MT707s and the documents, and returns `COMPLIANT`, `REVIEW` or `DISCREPANT`. For each discrepancy it gives the field, the article, the fix, who re-issues what, and how long that takes.

**Amendments first.** MT707s apply in order (UCP 600 Art. 10). An accepted one changes the credit, a pending one is shown with what accepting it would change, and a "deemed accepted unless rejected" clause is disregarded.

![MT707 log in the web app: amendment 1 accepted changes 44F from Shanghai to Tianjin Xingang, amendment 2 pending shows what accepting it would change, amendment 3 rejected with its deemed-acceptance clause disregarded](docs/gif-mt707-order.gif)

**Every value has a source line.** Open a document to see each value the checks used and the line it was read from. The line behind a finding is marked in red.

![The bill of lading opens in the web app: the port_of_discharge field is flagged with UCP 600 Art. 20(a)(iii); 44F, and line 13, "Port of discharge: Tianjin Xingang, China", is marked in red](docs/gif-document-trace.gif)

With PDFs and scans, the optional AI extraction quotes the page, and anything it can't verify against the text is marked amber ([docs/ai-extraction.md](docs/ai-extraction.md)).

**An AI reading always needs a person.** When an AI extracted the values of any document, the result is at most `REVIEW` and a person confirms those values against the original. A discrepancy in the extracted values still comes out `DISCREPANT`. Text hidden in a PDF can hide one, and the result is then `REVIEW`. With text documents only the goods comparison uses AI, so that result can be `COMPLIANT`, with a note that a person should confirm the comparison ([limits](docs/ai-extraction.md#limits)).

Reading one document took a median of 11.0 seconds and about USD 0.029. The cost is an estimate from list prices. Both come from 11 runs on 7 synthetic documents with `claude-sonnet-5-5` through headless Claude Code on 2026-12-21 ([eval/results-claude-code.md](eval/results-claude-code.md)).

## 4. Fix first, or present as-is?

Each verdict comes with the cost of both options: bank fees, couriers, and the cost of funds for the days the money is late.

![Cost table in the web app: present as-is totals USD 737.15, underlined in red; fix first totals USD 1,210.72, underlined in amber, with one waiver still needed](docs/gif-cost-table.gif)

| Sample case | Present as-is | Fix first |
|---|---|---|
| Fees and courier | USD 150 | USD 330 |
| Days of payment delay | 10 | 15 |
| Total | **~USD 737** | **~USD 1,211** |
| Left for the buyer to waive | 4 discrepancies | 1 (the late presentation) |

Fixing first is dearer and still needs a waiver, because re-issuing a document can't make a late presentation timely. It does leave the buyer one reason to refuse instead of four. The fee comes from 47A when the credit states it. Replace the other defaults with your bank's using `--costs my-bank.json`.

## Engineering

`python eval/run.py` gets **72 of 73** synthetic cases exactly right (12 of 12 traps with no false alarm); the miss is a hard case, an unsigned invoice, which the tool sends to a person and does not flag.
The public demo was attacked deliberately after it went live: nested JSON that killed the Worker, quadratic parsing, `Infinity`, impossible dates, no rate limit; each is fixed and has a test.
Python 3.10+, standard library only; it runs as a CLI, a web app, an MCP server, a Cloudflare Worker or a Docker image.
Evaluation, security, setup, MCP sign-in (OAuth with Entra ID), architecture and observability: [docs/engineering.md](docs/engineering.md).

```sh
python3 -m lc_checker examples/lead-silver-ore          # check the sample presentation
python3 -m lc_checker review examples/lead-silver-ore-draft
```

## How this was built

Built with Claude Code: nearly every commit carries a `Co-Authored-By: Claude` trailer. The history is compressed and left as it is: "Day 1" to "Day 7" are the phases of a 7-day plan (commit `b856fc4`), not calendar days, and all were committed on 7 December 2026 between 11:57 and 12:27.

- **Review criteria:** the 30 draft checks follow criteria set by the author, based on UCP 600 / ISBP 821; not legal or banking advice ([docs/soft-clauses.md](docs/soft-clauses.md#review-decisions-2026-12-07)).
- **Validated** with 12 trap cases written before the evaluation harness, the 73-case evaluation, a PDF run against a live model, and a deliberate attack on the public demo after launch; each finding has a test.

## Honest limits

- **A pre-check, not a legal opinion.** The examiner decides; check every finding against the originals.
- **20 presentation rules, not all of UCP 600**, MT700/MT707 only (no ISP98, URR 725 or eUCP), and clauses are recognised by keyword.
- **Text input is semi-structured** (`Label: value`); scans need the optional AI path. The samples are synthetic and the cost figures are defaults to replace with your bank's.
- **Port typos:** only a one-letter difference in a name of 5 or more letters goes to `review`, and the port list behind it is not complete.
- **Signatures are never judged.** When 46A or 47A mentions one, the result is at least `REVIEW`: it shows the clause, the document to look at when the clause makes it clear, and the lines on it about a signature. A person decides. The words it knows are a [closed list](docs/engineering.md#signature-words), in English. "SGD" counts as "signed", so a clause that writes Singapore dollars as "SGD" gets an extra review. **Known gap:** a signature word run together with another word can be missed (SIGN!STAMP, SGD$150, CONSIGNEE|SIGNED, CONSIGNEESIGNED; not a complete list), so the credit can come out `COMPLIANT`.
- **Insurance document type:** only cover notes are looked for. One in the title is a discrepancy, one mentioned elsewhere in the document is `review`.
- Full list in [docs/engineering.md](docs/engineering.md#honest-limits).

## Reference: the 20 presentation checks

Each check returns `discrepancy`, `review`, `not_checked` (input missing; it never silently passes) or `ok`.

Fields 32B and 33B take the SWIFT form only (`USD300000,00`). `USD300,000` is refused with a message, because it could be 300 or 300,000.

In the documents, a number that can be read in more than one way, such as `USD 281.830`, is shown for `review` and no check uses it. In 45A, 47A and the contract it is refused with a message.

| # | Check | What it compares | Reference |
|---|---|---|---|
| 1 | Required documents | Every document listed in 46A is presented. A clause that mentions a signature is shown for `review` | Art. 3, 14(a); 46A, 47A |
| 2 | Originals | Number of originals vs. what 46A asks for (e.g. full set 3/3 B/L) | Art. 17; ISBP 821 A |
| 3 | Expiry | Presentation date on or before the expiry date (31D) | Art. 6(d)–(e) |
| 4 | Presentation period | Days from shipment to presentation vs. field 48 (21 days by default) | Art. 14(c); 48 |
| 5 | Latest shipment | B/L on-board date vs. 44C | Art. 20(a)(ii); 44C |
| 6 | Ports | Loading / discharge port on every document that states one vs. 44E / 44F; a likely one-letter typo is `review` | Art. 20(a)(iii); ISBP 821 A23 |
| 7 | Transhipment | B/L transhipment vs. 43T (containers on one B/L allowed) | Art. 20(c) |
| 8 | Invoice parties & currency | Issued by the beneficiary, made out to the applicant, in the credit currency | Art. 18(a) |
| 9 | Amount | Invoice amount within 32B plus the 39A tolerance | Art. 18(b), 30(a) |
| 10 | Quantity | Quantities within the 45A quantity ± its tolerance | Art. 30(a)–(b) |
| 11 | Invoice description | Invoice goods description corresponds to 45A | Art. 18(c); ISBP 821 C |
| 12 | Data consistency | Weights (wet and dry), packages, containers, seals and marks agree across documents | Art. 14(d); ISBP 821 A |
| 13 | Bill of lading | To order and freight prepaid when 46A requires it; no clause on the goods' condition | Art. 20, 27; ISBP 821 E |
| 14 | Insurance | Not a cover note; credit currency, ≥110% of CIF value (or the 46A %), dated by shipment, endorsed, ICC (A) | Art. 28 |
| 15 | Credit number | Every document shows the credit number when 47A asks | 47A; Art. 14(d) |
| 16 | Invoice references | Contract number and B/L date on the invoice when 46A asks | 46A; Art. 14(d) |
| 17 | Notify party | B/L notify party matches the credit | 46A; Art. 14(d) |
| 18 | On board & charter party | Shipped-on-board notation; no charter party B/L unless the credit allows it | Art. 20(a)(ii), (vi); Art. 22 |
| 19 | Concentrate maths | DMT = WMT × (1 − moisture); provisional invoice = 46A % × price × DMT | 46A; Art. 18(b) |
| 20 | Impossible dates | No document date that no calendar has (31 Feb, month 13, year 0) | Art. 14(d); ISBP 821 A |

The draft review has its own 30 checks: soft clauses A1–A8, dates B1–B6 (B5, the laycan, runs as D5 when a contract is given), internal consistency C1–C12, and against the contract D1–D5. They are listed in [docs/soft-clauses.md](docs/soft-clauses.md). Thresholds are constants at the top of `lc_checker/review.py`.
