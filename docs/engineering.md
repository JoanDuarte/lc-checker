# Engineering

Evaluation, security, setup, architecture, and observability behind the [README](../README.md).

## Evaluation

`python eval/run.py` runs 35 mutations across two base cases (CIF containers and FOB bulk under a charter party), 12 traps, 2 clean bases, and 3 hard cases written to show where the rules stop. Full results: [eval/results.md](../eval/results.md).

| | rules only |
|---|---|
| Cases exactly right | **72 of 73** (70 of 70 without the hard cases) |
| Precision / recall | 100.0% / 98.4% |
| Traps with no false alarm | 12 of 12 |
| First run, before fixes | 68 of 70 (two real bugs fixed) |

It does not flag an unsigned invoice: it shows the clause that asks for the signature and leaves the decision to a person. A misspelt port ("Shangai") goes to review, because ISBP 821 A23 does not treat a typing error that leaves the meaning unchanged as a discrepancy. The cases are synthetic and written by the rules' author, so these numbers measure coverage and catch regressions, not accuracy on real presentations.

CI holds a floor under all cases, hard ones included: precision 62/62 and recall 62/63, stored in [tests/test_eval.py](../tests/test_eval.py). The floor is a ratio, so adding enough passing cases can hide one worse hard case.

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
- **Signatures are never judged.** When 46A or 47A has one of the [signature words](#signature-words), the result is at least `REVIEW`, also when the clause asks for nothing ("signatures may be stamped"). The report shows the clause and the lines of the document that have a signature word. It does not say whether a signature is asked for, is there, or is missing.
  - A 46A clause points to the first of the documents this tool reads that it names, a 47A clause to all of them. A clause is shown as "Document not clear" when it names none, speaks of documents in general, or names another paper first (a statement, a certificate of origin).
  - A signature that is an image, and the signatures Art. 20 and Art. 28(a) require when the credit mentions none, are not reported.
- **Insurance document type.** Only "cover note" is looked for, in English. In the title it is a discrepancy, or `review` when the credit itself mentions cover notes without excluding them. Elsewhere in the insurance document it is `review`. Other types, and who issued the document, are not checked.
- **Port typos.** Only a one-letter difference in a name of 5 or more letters goes to review. The port list (`lc_checker/ports.py`, from the World Port Index) is not complete, so a real port missing from it and one letter away from the credit's port comes out as `review` instead of a discrepancy.
- **Keyword clause matching.** Clean B/Ls and soft clauses rely on wording patterns; unusual drafting can slip through.
- **AI readings.** Hidden text, AI-typed plain text and exit codes have their own limits: [ai-extraction.md](ai-extraction.md#limits).
- **Default cost assumptions.** Fees come from 47A when present; courier, cost of funds, and waiver days are defaults to replace with your bank's.
- **Synthetic samples.** Built to exercise rules, not taken from real trades.

### Signature words

This closed list ([`signature_words.py`](../lc_checker/signature_words.py)) is the limit of the signature review. A clause that asks for a signature in other words goes through without one.

| | Found |
|---|---|
| Words | sign, signs, signer, signing, signed, signature, signatory, signatories, and any longer word that contains "signed", "signing", "signat" or "autograph" (unsigned, countersigned, undersigned, "dulysigned"), apart from the known gap below; countersign, co-sign, e-sign, DocuSign |
| Abbreviations | sgd (alone or joined to a number: SGD80, 150SGD, SGD15DEC2026, SGD50K), sig, sigs, sigd, signd, sgnd, sgned, signat. |
| Typing and scanning errors | one wrong, missing, extra or swapped letter in signed, signing or unsigned; two in signature(s), signatory, signatories or countersigned. A digit or symbol that looks like a letter counts as that letter (S1GNED, 5IGNATURE) |
| Broken words | a space, a hyphen or a line end inside signed, signature or signatory (SIGNA TURE, S I G N E D) |

**Not found:** executed, authenticated, stamped, sealed, initialled, certified, "ink", "specimen", and any other language. Consigned, assigned, designed, designated, resigned and ligature are other words. "SGD" joined to other letters (SGDBY, INVOICESGD) or split (S.G.D.) is not recognised.

**Known gap: joined words.** Sign, signs, signer, signers, countersign, co-sign, e-sign, DocuSign, the abbreviations except signat, and some misspellings may not be recognised when one of these symbols joins them to another word or number (SIGN!STAMP, COPIES|SIGN|DATE, SGD$150). If nothing else in 46A or 47A mentions a signature, the credit can come out `COMPLIANT`. Words that contain "signed", "signing", "signat" or "autograph" are usually still found (SIGNED!STAMPED), but not after a word like consignee, assigned, design, resigned or reassigned. There they are missed when joined by one of these symbols (CONSIGNEE|SIGNED) and also when run together without any (CONSIGNEESIGNED). After "con" as a separate word, CON SIGNED is read as a broken "consigned".

**SGD counts as "signed".** It is also the code for Singapore dollars, and a text rule cannot tell the two apart. So a 46A or 47A clause that writes Singapore dollars as "SGD" gets a review it may not need. "S$150" and "Singapore dollars" in words do not.

**A cap on typing errors.** One request compares at most 5,000 different misspelled words with this list, over the credit, the amendments and the documents together. Past that, a word with nearly the same letters counts as found unless it was already compared and ruled out. When 46A or 47A has such a word, the result is at least `REVIEW`.
