# Engineering

Evaluation, security, setup, architecture, and observability behind the [README](../README.md).

## Evaluation

`python eval/run.py` runs 35 mutations across two base cases (CIF containers and FOB bulk under a charter party), 12 traps, 2 clean bases, and 3 hard cases written after the first run to show where the rules stopped. Full results: [eval/results.md](../eval/results.md).

| | rules only |
|---|---|
| Cases exactly right | **73 of 73** (70 of 70 without the hard cases) |
| Precision / recall | 100.0% / 100.0% |
| Traps with no false alarm | 12 of 12 |
| First run, before fixes | 68 of 70 (two real bugs fixed) |

The rules handle the 3 hard cases now: a misspelt port, an insurance cover note, and an unsigned invoice. This set therefore no longer shows where the rules stop. The [limits](#honest-limits) do. A misspelt port ("Shangai") goes to review, because ISBP 821 A23 does not treat a typing error that leaves the meaning unchanged as a discrepancy. The cases are synthetic and written by the rules' author, so these numbers measure coverage and catch regressions, not accuracy on real presentations.

CI holds a floor under all cases, hard ones included: precision 63/63 and recall 63/63, stored in [tests/test_eval.py](../tests/test_eval.py). At 100%, one missed error or one false alarm fails CI.

In two recorded runs on the sample documents, the optional AI path read every field right and raised one false alarm each time ([ai-extraction.md](ai-extraction.md)). Through the gateway it read 81 of 81 fields on text-layer PDFs and 81 of 81 on scans, with the false alarm on a scan. Through Claude Code it read 153 of 153 fields on text-layer PDFs, and the readings give 5 discrepancies where the text set gives 4. The extra one is a false alarm on a text-layer PDF.

## Security

The public demo was attacked after launch; every finding has a regression test in [tests/test_hardening.py](../tests/test_hardening.py).

| Found | Effect | Fix |
|---|---|---|
| 10 KB of nested `[` | killed the Python Worker isolate (Cloudflare 1101) | nesting refused past 16 levels before parsing |
| 2 MB MT700 of short lines | 20 s of Worker CPU | linear tag parsing |
| 40 KB unterminated JSON string | 2.5 s of quadratic scanning | linear depth scan |
| Numbers overflowing to `Infinity` | page `JSON.parse` failed | dropped; field 32B must be finite |
| Impossible dates (31 Feb, year 0) | crashed the check | reported as a discrepancy |
| No request limit | one client could flood the API | 30/min per IP on `/api/*` and per user on `/mcp` (exact locally, approximate on Cloudflare) |

Additional controls enforced by `tests/test_hardening.py` and `tests/test_remote.py`: 2 MB body cap, opaque 500s, CSP/`frame-ancestors 'none'`/`nosniff`, MCP schema validation, RS256-only OIDC verification, and fail-closed `503` on `/mcp` when `MCP_ISSUER` and `MCP_AUDIENCE` are unset.

## Run it

### Quickstart

Python 3.10+, stdlib only:

```sh
python3 -m lc_checker examples/lead-silver-ore
pip install -e .
lc-checker review examples/lead-silver-ore-draft
lc-checker examples/lead-silver-ore --amend examples/lead-silver-ore-amendments
lc-checker examples/lead-silver-ore --costs my-bank.json
lc-checker examples/lead-silver-ore --json
lc-checker-web                                                 # http://127.0.0.1:8700
python -m unittest                                             # stdlib unit tests, no network, no keys
```

![CLI demo](cli-demo.gif)

Samples are synthetic (125 WMT lead/silver ore, Durban to Shanghai, USD 300,000 CIF, fictional parties). Optional AI PDF extraction: [ai-extraction.md](ai-extraction.md).

### Claude and other MCP clients

The three tools (`review_lc_draft`, `apply_amendments`, `check_presentation`) run locally over stdio or remotely over HTTP (`POST /mcp`):

```sh
claude mcp add lc-checker -- python3 -m lc_checker.mcp
```

`check_presentation` returns at most `REVIEW`, because the calling AI types the text. The cost falls on genuine text files, which are never `COMPLIANT` over MCP either. Use the CLI or the web app for those. `review_lc_draft` can still return `ACCEPTABLE`.

Remote `/mcp` uses OAuth 2.1 with the company IdP (`LcChecker.Read` / `LcChecker.Admin` roles; Microsoft Entra ID guide and local `scripts/dev_idp.py` setup in [mcp-auth.md](mcp-auth.md#testing-without-an-idp)). The public demo leaves OIDC unconfigured so `/mcp` returns `503` until Entra registration is complete.

### Docker and Cloudflare

Docker runs the web app, API, and `/mcp` as a non-root user with a `/healthz` healthcheck:

```sh
docker build -t lc-checker .
docker run --rm -p 8700:8700 lc-checker
docker run --rm -p 8700:8700 \
  -e MCP_ISSUER=https://login.microsoftonline.com/<tenant-id>/v2.0 \
  -e MCP_AUDIENCE=<api-client-id> -e MCP_SCOPES=api://lc-checker/mcp.access \
  -e PUBLIC_URL=https://lc-checker.example.com lc-checker
```

The web UI and `/api/*` have no login, so inside a company place the container behind your proxy or SSO.

Cloudflare Workers runs the same rules-only engine (`npx wrangler dev` locally, `npx wrangler deploy` or manual [deploy.yml](../.github/workflows/deploy.yml) for production; details in [deploy.md](deploy.md)). CI checks run via [ci.yml](../.github/workflows/ci.yml).

[![Deploy to Cloudflare](https://deploy.workers.cloudflare.com/button)](https://deploy.workers.cloudflare.com/?url=https://github.com/JoanDuarte/lc-checker)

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

- **One engine, several entry points.** CLI, web UI, stdio MCP, Worker, and Docker call the same stdlib Python functions in `lc_checker/`.
- **Deterministic rules.** Dates, amounts, quantities, and ports are checked in code with article citations; optional AI only extracts PDF fields and flags non-invoice description conflicts for review.
- **Stateless auth.** The server verifies IdP tokens and stores no sessions, client registry, or KV state.
- **Structured telemetry.** One JSON log line and optional Analytics Engine data point per request, with no document data ([Observability](#observability)).

## Observability

Every request emits one JSON log line (`lc_checker/obs.py`) and, on Cloudflare, one optional Analytics Engine point (`METRICS`). Document text, tokens, names, and IPs are never recorded. Queries, alert thresholds, and a simulated Entra v2 audience incident: [observability.md](observability.md).

## Honest limits

- **Pre-check, not a legal opinion.** The bank's examiner decides.
- **Semi-structured text.** The text parser expects `Label: value` lines; scans need the optional AI path and human review in the document view.
- **MT700 and MT707 only.** No ISP98, URR 725, eUCP, or LOI checks.
- **20 presentation rules, not all of UCP 600.** Non-ocean transport documents (Art. 19, 21, 23–25), certificate content, instalments, and most 47A clauses are not checked.
- **Signatures.** The check runs when 46A or 47A has a word of the family "sign", in English. A clause that clearly asks, on a document whose text shows no signature, is a discrepancy. Any other mention is `review` for every document it may cover, and one `review` line when it names nothing this tool reads (a certificate of origin, an amendment, a telex). So some clauses that ask for nothing give a `review` that you can dismiss. Only a fixed set of mentions is ignored: a contract signed by the parties, corrections, a courier receipt, a bank's schedule, and a permission to use facsimile or stamped signatures.
  - In the document, "signed" counts when it speaks of the document itself and a name stands with it. A line such as "For [issuer]", or a name of two words or more alone on one of the last eight lines, with no word that says it signed, is `review`. So an unsigned document that ends with a buyer or a vessel name can come out as `review` and not as a discrepancy.
  - A PDF with no signature in its text is `review`, because a signature can be an image.
  - Not covered: the signatures that Art. 20 and Art. 28(a) require on their own, clauses that ask for one in other words ("executed", "authenticated") or in another language, and who signed. The one exception on who signed is a clause that asks for the applicant's signature or a countersignature: a signature line that does not name the applicant is `review`.
  - In "CERTIFICATES OF QUALITY AND WEIGHT", the signature check covers both. The required-documents check looks only for the first one.
- **Insurance document type.** The type comes from the title, in English. A title that names no type, or two that conflict, is `review`. Who issued the document is not checked, so a certificate issued by a broker passes.
- **Port typos.** Only a one-letter difference in a name of 5 or more letters goes to review. The port list (`lc_checker/ports.py`, from the World Port Index) is not complete, so a real port missing from it and one letter away from the credit's port comes out as `review` instead of a discrepancy.
- **Keyword clause matching.** Clean B/Ls and soft clauses rely on wording patterns; unusual drafting can slip through.
- **AI readings.** Hidden text, AI-typed plain text and exit codes have their own limits: [ai-extraction.md](ai-extraction.md#limits).
- **Default cost assumptions.** Fees come from 47A when present; courier, cost of funds, and waiver days are defaults to replace with your bank's.
- **Synthetic samples.** Built to exercise rules, not taken from real trades.
