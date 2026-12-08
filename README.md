# lc-checker

> **Durban → Shanghai, USD 300,000 of lead/silver ore.** The bank would refuse this presentation for 4 reasons, and presenting it as-is would cost you about **USD 737**.

lc-checker reads a letter of credit the way an operations desk does: verdict first, then the reasons. It reviews the draft MT700 before you accept it, applies the MT707s in order, checks the shipping documents under UCP 600 / ISBP 821, and prices presenting as-is against fixing first.

[![CI](https://github.com/JoanDuarte/lc-checker/actions/workflows/ci.yml/badge.svg)](https://github.com/JoanDuarte/lc-checker/actions/workflows/ci.yml)
[![Live demo](https://img.shields.io/badge/demo-live-2ea44f)](https://lc-checker.joanduarte.workers.dev)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-3776ab)](pyproject.toml)
[![Dependencies](https://img.shields.io/badge/dependencies-stdlib%20only-informational)](pyproject.toml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue)](LICENSE)

[![Deploy to Cloudflare](https://deploy.workers.cloudflare.com/button)](https://deploy.workers.cloudflare.com/?url=https://github.com/JoanDuarte/lc-checker)

[![Case file for the sample credit: verdict DISCREPANT with 4 reasons. Field 48, the cover letter is presented 25 days after shipment where 21 are allowed. Field 44F, line 13 of the bill of lading says Tianjin Xingang where the credit says Shanghai. Field 45A, the invoice describes the goods differently. Field 46A, insurance is under 110% of CIF. Present as-is about USD 737, fix first about USD 1,211.](docs/case-file.png)](https://lc-checker.joanduarte.workers.dev)

**[Watch the 70-second walkthrough](docs/demo.mp4)**: the verdict, the exact line that fails, the draft, the amendments and the cost table. Narrated by Joan Duarte (AI voice clone).

**[Try the live demo](https://lc-checker.joanduarte.workers.dev)**: click "Load sample case", or open the "Draft review" tab. The demo runs the rules only; AI extraction of PDFs is off there.

> **Review criteria, not legal or banking advice.** The issuing bank's examiner and your own counsel decide. Check every finding against the original documents.

## Contents

1. [The verdict](#1-the-verdict)
2. [Review the draft before you accept it](#2-review-the-draft-before-you-accept-it)
3. [Check the presentation](#3-check-the-presentation)
4. [Fix first, or present as-is?](#4-fix-first-or-present-as-is)
5. [Evaluation](#5-evaluation)
6. [Security](#6-security)
7. [Run it](#7-run-it): [quickstart](#quickstart), [Claude and other MCP clients](#claude-and-other-mcp-clients), [Docker and Cloudflare](#docker-and-cloudflare)
8. [Architecture](#8-architecture)
9. [Observability](#9-observability)
10. [Honest limits](#10-honest-limits)
11. [Reference: the 20 presentation checks](#11-reference-the-20-presentation-checks)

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

## 5. Evaluation

`python eval/run.py` runs 35 mutations of two base cases (CIF containers, and FOB bulk under a charter party), 12 traps where a careless checker would raise a false alarm, the two clean bases, and 3 hard cases written to show where the rules stop. Full results: [eval/results.md](eval/results.md).

| | rules only |
|---|---|
| Cases exactly right | **70 of 73** (70 of 70 without the hard cases) |
| Precision / recall | 98.4% / 96.8% |
| Traps with no false alarm | 12 of 12 |
| First run, before fixes | 68 of 70: two real bugs, both fixed |

It flags a misspelt port ("Shangai") that ISBP 821 A23 tolerates, and it lets an insurance cover note and an unsigned invoice through. The cases are synthetic and were written by the author of the rules, so these numbers measure coverage and catch regressions. They are not an accuracy figure on real presentations.

The optional AI path read 81 of 81 fields correctly from text-layer PDFs, all verified against the page. On scans it raised one false alarm ([docs/ai-extraction.md](docs/ai-extraction.md)).

## 6. Security

The public demo was attacked deliberately after it went live. Each finding has a test in [tests/test_hardening.py](tests/test_hardening.py).

| Found | Effect | Fix |
|---|---|---|
| 10 KB of nested `[` | killed the Python Worker isolate in production (Cloudflare error 1101) | nesting refused past 16 levels before parsing |
| a 2 MB MT700 of short lines | 20 s of Worker CPU | linear tag parsing |
| an unterminated JSON string of 40 KB | 2.5 s of quadratic scanning | linear depth scan |
| numbers that overflow to `Infinity` | the page's `JSON.parse` failed | dropped; field 32B must be finite |
| impossible dates (31 Feb, year 0) | crashed the check | reported as a discrepancy |
| no request limit | one client could flood the API | 30 a minute per IP on `/api/*` and per signed-in user on `/mcp` (Cloudflare's binding: exact locally, approximate in production) |

Also:

- bodies are capped at 2 MB;
- 500s show no internals;
- the pages send CSP, `frame-ancestors 'none'` and `nosniff`;
- the MCP tools validate their arguments against their schemas.

The remote MCP accepts only RS256 tokens from the configured issuer and audience. [tests/test_remote.py](tests/test_remote.py) covers the rejections: forged signature, `alg: none`, HS256 signed with the public key, expired, wrong audience, IdP down, no role, and a cross-site `Origin`.

**Compatibility mode:** without OIDC (`MCP_ISSUER` and `MCP_AUDIENCE`), `/mcp` and its OAuth metadata are disabled and answer 503 with a message pointing to the stdio server; that is how the public demo runs until Entra is registered.

## 7. Run it

### Quickstart

Python 3.10+, no dependencies, from a checkout:

```sh
python3 -m lc_checker examples/lead-silver-ore                 # check the sample presentation
```

```sh
pip install -e .                                               # or keep using python3 -m lc_checker
lc-checker review examples/lead-silver-ore-draft               # review the draft MT700 (+ contract.txt)
lc-checker examples/lead-silver-ore --amend examples/lead-silver-ore-amendments   # apply MT707s, then check
lc-checker examples/lead-silver-ore --costs my-bank.json       # your own fee, courier, cost of funds, waiver days
lc-checker examples/lead-silver-ore --json                     # machine-readable; exit code 1 when DISCREPANT
lc-checker-web                                                 # the web app on http://127.0.0.1:8700
python -m unittest                                             # 120 tests, no network, no keys
```

![CLI demo](docs/cli-demo.gif)

The samples are synthetic: 125 WMT of lead/silver ore, Durban to Shanghai, on a USD 300,000 CIF credit, with fictional parties. Optional AI extraction of PDFs and scans is described in [docs/ai-extraction.md](docs/ai-extraction.md).

### Claude and other MCP clients

The same three tools, `review_lc_draft`, `apply_amendments` and `check_presentation`, are available in two ways.

**Locally, over stdio** (no auth, nothing leaves the machine):

```sh
claude mcp add lc-checker -- python3 -m lc_checker.mcp
```

**Remotely, over HTTP** (`POST /mcp` on the Worker or the Docker image). Users sign in with the company's identity provider (OAuth 2.1, tested with a local OIDC provider; Microsoft Entra ID setup in [docs/mcp-auth.md](docs/mcp-auth.md)):

| Role | Entra app role | Can |
|---|---|---|
| reader | `LcChecker.Read` | list and call the three tools |
| admin | `LcChecker.Admin` | also call `server_status` (auth config, key cache, bindings; no data) |
| no role | none | `403`: signed in, but not assigned |

In Claude, go to Settings → Connectors → Add custom connector, enter `https://<host>/mcp`, and put the client ID and secret from Entra under Advanced settings. To try it without an IdP, `scripts/dev_idp.py` runs a throwaway OIDC provider that prints reader and admin tokens; see [docs/mcp-auth.md](docs/mcp-auth.md#testing-without-an-idp).

**Status of the live demo:** company sign-in (OAuth with Entra ID) is in the code and tested locally, but OIDC is not configured on the public demo, so its `/mcp` is disabled (503 with an explanation). Until the app is registered in Entra, use the stdio server or deploy your own Worker or Docker image; the demo will switch to Entra sign-in after that.

### Docker and Cloudflare

**Docker** runs the web app, the API and `/mcp` from one stdlib-only process. The image is 78 MB, runs as a non-root user and has a healthcheck.

```sh
docker build -t lc-checker .
docker run --rm -p 8700:8700 lc-checker                         # http://localhost:8700
docker run --rm -p 8700:8700 \
  -e MCP_ISSUER=https://login.microsoftonline.com/<tenant-id>/v2.0 \
  -e MCP_AUDIENCE=<api-client-id> -e MCP_SCOPES=api://lc-checker/mcp.access \
  -e PUBLIC_URL=https://lc-checker.example.com lc-checker      # with the remote MCP enabled
```

Without `MCP_ISSUER` and `MCP_AUDIENCE`, `/mcp` answers 503. The web app and `/api/*` have no login, so inside a company the container belongs behind the existing proxy or SSO.

**Cloudflare Workers.** Use the Deploy to Cloudflare button above, or run `npx wrangler deploy`. Preview locally with `npx wrangler dev`. The engine runs unchanged as a Python Worker, rules only. Details, the manual GitHub Actions deploy and its secrets are in [docs/deploy.md](docs/deploy.md).

**CI** runs on every push and pull request ([`.github/workflows/ci.yml`](.github/workflows/ci.yml)):

- the tests on Python 3.10, 3.12 and 3.14;
- ruff and mypy;
- the UI's oxlint and `tsc`;
- a `wrangler` dry run of the Worker bundle;
- a Docker build that waits for the healthcheck.

Deploying is manual only ([`deploy.yml`](.github/workflows/deploy.yml), `workflow_dispatch`).

## 8. Architecture

```mermaid
flowchart LR
  browser["Browser"] --> api
  claude["Claude or any<br/>MCP client"] -- "bearer token" --> mcp
  claude -. "sign-in, OAuth 2.1 + PKCE" .-> idp
  cli["CLI and<br/>stdio MCP"] --> engine
  subgraph host["Worker or Docker"]
    api["/api/check, /api/review<br/>public demo"] --> engine
    mcp["/mcp<br/>reader or admin"] --> auth["auth.py<br/>verify JWT"]
    auth --> engine["Rules engine<br/>20 presentation checks<br/>30 draft checks, MT707"]
  end
  auth -. "signing keys" .-> idp[("Company IdP<br/>Entra ID")]
  engine -. "optional PDF extraction" .-> gateway["Vercel AI Gateway"]
```

- **One engine, several doors.** The rules engine (`lc_checker/`) is plain Python. The CLI, the web app, the stdio MCP server, the Cloudflare Worker and the Docker image all call the same functions.
- **Deterministic where it matters.** Dates, amounts, quantities and ports are checked in code and cite an article. A model, when one is enabled, only reads PDFs and flags conflicting goods descriptions for review; it never decides a check.
- **The IdP owns identity.** The server verifies tokens and stores nothing: no sessions, no client registry, no KV.
- **Every request is observable.** One JSON log line and one metric per request, with no document data ([Observability](#9-observability)).

## 9. Observability

Every request writes one JSON log line: request id, route, status, latency, outcome, and for MCP the role, the tool, the verdict and a pseudonymous user hash. On Cloudflare it also writes one Analytics Engine data point. Logs and metrics never contain document text, tokens, names or IPs, and a test enforces that.

```json
{"ts":"2026-12-07T18:32:35Z","level":"info","msg":"request","request_id":"d1e53c2855d64e75","method":"POST","route":"/mcp","status":200,"latency_ms":8.0,"outcome":"ok","role":"reader","user":"3aca134be567","rpc":"tools/call","tool":"check_presentation","verdict":"DISCREPANT"}
```

The proposed alerts:

- **Page:** the IdP is unreachable, auth config is lost, or 5xx errors pass 1%.
- **Ticket:** a spike in sign-in failures with one reason, or scripted traffic on the demo.

[docs/observability.md](docs/observability.md) has the queries and the alert thresholds. It also walks through a simulated incident: an Entra token-version change locks every user out, and the logs point to `reason: "wrong audience"` within minutes.

## 10. Honest limits

- **It's a pre-check and gives no legal opinion.** The examiner decides.
- **Text input is semi-structured.** The parser expects `Label: value` lines like the samples. Real scans need the AI path, and extraction can misread a field: the document view shows what was read and from where.
- **MT700 and MT707 only.** Standby credits (ISP98), URR 725 reimbursement and eUCP aren't handled. An LOI for missing documents is a commercial arrangement outside the credit, so it isn't a check.
- **20 presentation rules, not all of UCP 600.** Gaps include signatures and authentication, other transport documents (Art. 19, 21, 23–25), the content of certificates of origin and inspection certificates, instalments, and most 47A conditions.
- **Clauses are recognised by keyword.** A clean B/L is detected by the absence of known clausing words, and a soft clause by its wording. Unusual drafting can slip through (see the hard cases).
- **Cost figures are assumptions.** The fee comes from 47A when stated. The courier cost, cost of funds and waiver days are defaults to replace with your bank's.
- **The samples are synthetic.** They were built to exercise the rules, not taken from real trades.

## 11. Reference: the 20 presentation checks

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
