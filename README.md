# lc-checker

**Catch letter-of-credit discrepancies before the bank does.** lc-checker checks shipping documents against an MT700
under UCP 600 / ISBP 821, and it reviews the draft credit before you accept it.

[![CI](https://github.com/JoanDuarte/lc-checker/actions/workflows/ci.yml/badge.svg)](https://github.com/JoanDuarte/lc-checker/actions/workflows/ci.yml)
[![Live demo](https://img.shields.io/badge/demo-live-2ea44f)](https://lc-checker.joanduarte.workers.dev)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-3776ab)](pyproject.toml)
[![Dependencies](https://img.shields.io/badge/dependencies-stdlib%20only-informational)](pyproject.toml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue)](LICENSE)

[![Deploy to Cloudflare](https://deploy.workers.cloudflare.com/button)](https://deploy.workers.cloudflare.com/?url=https://github.com/JoanDuarte/lc-checker)

[![Demo: loading the sample case gives a discrepant verdict with 4 problems and the cost of presenting as-is vs fixing first](docs/demo.gif)](docs/demo.mp4)

**[Watch the 1-minute demo](docs/demo.mp4)** (silent, captioned).

**[Try the live demo](https://lc-checker.joanduarte.workers.dev)**: click "Load sample case", or open the "Draft review" tab. The demo runs the rules only; AI extraction of PDFs is off there.

> **Review criteria, not legal or banking advice.** The issuing bank's examiner and your own counsel decide. Check every finding against the original documents.

## Why this exists

A trader ships USD 300,000 of lead/silver ore under a letter of credit. The bank pays only if every document matches the credit.

Here, four small things don't match. The B/L names Tianjin instead of Shanghai, the invoice words the goods differently, the insurance is USD 62,629 short of 110% of CIF, and the documents arrive 4 days late. Each one is a discrepancy, a fee and days of waiting. Together they give the buyer the right to refuse the documents, and on a falling market buyers do.

lc-checker finds all four in a fraction of a second, cites the UCP 600 article for each, says who re-issues what, and prices presenting as-is (about USD 737) against fixing first (about USD 1,211, and one still needs a waiver).

## Contents

- [What it does](#what-it-does)
- [Quickstart](#quickstart)
- [Architecture](#architecture)
- [Claude and other MCP clients](#claude-and-other-mcp-clients)
- [Run it anywhere: Docker and Cloudflare](#run-it-anywhere-docker-and-cloudflare)
- [Evaluation](#evaluation)
- [Security](#security)
- [Observability](#observability)
- [Honest limits](#honest-limits)
- [Reference: the 20 presentation checks](#the-20-presentation-checks)

## What it does

It covers three jobs on the seller's side of a documentary credit, for trade finance and operations teams at commodity traders.

| Job | Input | Output |
|---|---|---|
| **Review the draft** before accepting it | draft MT700 (+ sales contract) | `DO NOT ACCEPT AS DRAFTED` / `NEGOTIATE` / `ACCEPTABLE`, each risk with the SWIFT-style amendment text to request |
| **Apply amendments** in order (Art. 10) | MT700 + MT707s | the credit in force, what a pending amendment would change, warnings (partial or "deemed" acceptance) |
| **Check the presentation** | MT700 + invoice, B/L, certificates, insurance, cover letter | `COMPLIANT` / `REVIEW` / `DISCREPANT`, per discrepancy: field, article, fix, who re-issues and how long, and the cost of each option |

The four discrepancies in the sample presentation:

| # | Document | Problem | Rule | Remedy |
|---|---|---|---|---|
| 1 | Cover letter | Presented 25 days after shipment; the credit allows 21 | Art. 14(c); 48 | Not curable: waiver |
| 2 | Bill of lading | Discharge port Tianjin Xingang; the credit says Shanghai | Art. 20(a)(iii); 44F | Carrier, ~5 days |
| 3 | Commercial invoice | "Lead concentrate with silver content" ≠ 45A "High grade lead/silver ore" | Art. 18(c); ISBP 821 C | Beneficiary, ~1 day |
| 4 | Insurance certificate | Insured USD 281,830.68; minimum is 110% of CIF = USD 344,459.72 | Art. 28(f)(ii) | Insurer, ~2 days |

In the web app, open any document to see each value the checks used and the line it came from ([screenshot](docs/web-document.png)). The draft review of the same deal returns 6 risks to amend, 5 to negotiate and 3 notes. Among them are an applicant-countersigned quality certificate, a vessel "to be nominated by amendment", a 7-day presentation period and an expiry in China. See [docs/soft-clauses.md](docs/soft-clauses.md).

## Quickstart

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
python -m unittest                                             # 119 tests, no network, no keys
```

![CLI demo](docs/cli-demo.gif)

The samples are synthetic: 125 WMT of lead/silver ore, Durban to Shanghai, on a USD 300,000 CIF credit, with fictional parties. Optional AI extraction of PDFs and scans is described in [docs/ai-extraction.md](docs/ai-extraction.md).

## Architecture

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
- **Every request is observable.** One JSON log line and one metric per request, with no document data ([Observability](#observability)).

## Claude and other MCP clients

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

**Status of the live demo:** company sign-in (OAuth with Entra ID) is in the code and tested locally, but the public demo still runs the previous version and does not serve `/mcp` yet. Until the app is registered in Entra, use the stdio server or deploy your own Worker or Docker image; the demo will switch to Entra sign-in after that.

## Run it anywhere: Docker and Cloudflare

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

## Evaluation

`python eval/run.py` runs 35 mutations of two base cases (CIF containers, and FOB bulk under a charter party), 12 traps where a careless checker would raise a false alarm, the two clean bases, and 3 hard cases written to show where the rules stop. Full results: [eval/results.md](eval/results.md).

| | rules only |
|---|---|
| Cases exactly right | **70 of 73** (70 of 70 without the hard cases) |
| Precision / recall | 98.4% / 96.8% |
| Traps with no false alarm | 12 of 12 |
| First run, before fixes | 68 of 70: two real bugs, both fixed |

It flags a misspelt port ("Shangai") that ISBP 821 A23 tolerates, and it lets an insurance cover note and an unsigned invoice through. The cases are synthetic and were written by the author of the rules, so these numbers measure coverage and catch regressions. They are not an accuracy figure on real presentations.

The optional AI path read 81 of 81 fields correctly from text-layer PDFs, all verified against the page. On scans it raised one false alarm ([docs/ai-extraction.md](docs/ai-extraction.md)).

## Security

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

The remote MCP accepts only RS256 tokens from the configured issuer and audience. [tests/test_remote.py](tests/test_remote.py) covers the rejections: forged signature, `alg: none`, HS256 signed with the public key, expired, wrong audience, IdP down, no role, and a cross-site `Origin`. When it isn't configured, it fails closed.

## Observability

Every request writes one JSON log line: request id, route, status, latency, outcome, and for MCP the role, the tool, the verdict and a pseudonymous user hash. On Cloudflare it also writes one Analytics Engine data point. Logs and metrics never contain document text, tokens, names or IPs, and a test enforces that.

```json
{"ts":"2026-12-07T18:32:35Z","level":"info","msg":"request","request_id":"d1e53c2855d64e75","method":"POST","route":"/mcp","status":200,"latency_ms":8.0,"outcome":"ok","role":"reader","user":"3aca134be567","rpc":"tools/call","tool":"check_presentation","verdict":"DISCREPANT"}
```

The proposed alerts:

- **Page:** the IdP is unreachable, auth config is lost, or 5xx errors pass 1%.
- **Ticket:** a spike in sign-in failures with one reason, or scripted traffic on the demo.

[docs/observability.md](docs/observability.md) has the queries and the alert thresholds. It also walks through a simulated incident: an Entra token-version change locks every user out, and the logs point to `reason: "wrong audience"` within minutes.

## Honest limits

- **It's a pre-check and gives no legal opinion.** The examiner decides.
- **Text input is semi-structured.** The parser expects `Label: value` lines like the samples. Real scans need the AI path, and extraction can misread a field: the document view shows what was read and from where.
- **MT700 and MT707 only.** Standby credits (ISP98), URR 725 reimbursement and eUCP aren't handled. An LOI for missing documents is a commercial arrangement outside the credit, so it isn't a check.
- **20 presentation rules, not all of UCP 600.** Gaps include signatures and authentication, other transport documents (Art. 19, 21, 23–25), the content of certificates of origin and inspection certificates, instalments, and most 47A conditions.
- **Clauses are recognised by keyword.** A clean B/L is detected by the absence of known clausing words, and a soft clause by its wording. Unusual drafting can slip through (see the hard cases).
- **Cost figures are assumptions.** The fee comes from 47A when stated. The courier cost, cost of funds and waiver days are defaults to replace with your bank's.
- **The samples are synthetic.** They were built to exercise the rules, not taken from real trades.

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
