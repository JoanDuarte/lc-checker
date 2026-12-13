# Engineering

The evaluation, security, setup, architecture and observability detail behind the [README](../README.md).

## Evaluation

`python eval/run.py` runs 35 mutations of two base cases (CIF containers, and FOB bulk under a charter party), 12 traps where a careless checker would raise a false alarm, the two clean bases, and 3 hard cases written to show where the rules stop. Full results: [eval/results.md](../eval/results.md).

| | rules only |
|---|---|
| Cases exactly right | **70 of 73** (70 of 70 without the hard cases) |
| Precision / recall | 98.4% / 96.8% |
| Traps with no false alarm | 12 of 12 |
| First run, before fixes | 68 of 70: two real bugs, both fixed |

It flags a misspelt port ("Shangai") that ISBP 821 A23 tolerates, and it lets an insurance cover note and an unsigned invoice through. The cases are synthetic and were written by the author of the rules, so these numbers measure coverage and catch regressions. They are not an accuracy figure on real presentations.

The optional AI path read 81 of 81 fields correctly from text-layer PDFs, all verified against the page. On scans it raised one false alarm in the gateway run ([ai-extraction.md](ai-extraction.md)).

CI fails a pull request when the headline precision or recall drops below the published 98.4% (61/62) or 96.8% (61/63), or when any regular case stops being exactly right ([tests/test_eval.py](../tests/test_eval.py)).

### AI reading: latency, cost and prompt injection

Measured on 2026-12-13 with `claude-sonnet-5-5` (the production model, `anthropic/claude-sonnet-5.5`), with the production extraction prompt and output schema, one PDF per run: the 14 sample PDFs and the injected bill of lading below. The run went through headless Claude Code (`claude -p`) on the Claude subscription, not through the gateway, so Claude Code's extra tool turn and system prompt are included: these figures are an upper estimate for one gateway request. Full table: [eval/results-pdf-claude-code.md](../eval/results-pdf-claude-code.md), written by `eval/run_pdf.py --claude-code`.

| Per document | |
|---|---|
| Latency (measured through Claude Code) | median **11.0 s** (9.5 to 14.6 s) |
| Tokens | about 9,500 to 10,200 in, 1,650 to 2,400 out |
| Cost (estimate) | mean **$0.039**: tokens × the API list price for Claude Sonnet 5.5, $2 in and $10 out per million tokens ([pricing](https://platform.claude.com/docs/en/about-claude/pricing), read 2026-12-13), input priced as uncached |
| Fields read correctly (the model's own reading, before the guard below) | 81 of 81 on text-layer PDFs and on scans; discrepancies identical to the text run on both |
| Fields the strict guard flags for review | 2 on the text-layer invoice (amount and price written without the page's note in brackets); 0 on scans, which it can't check |

**A person must confirm.** Whenever any document of a presentation was read by the AI, the verdict is at best `REVIEW`, with the finding "Read with AI: a person must confirm" (`ai_read`). Discrepancies are still `DISCREPANT`. This holds in one place, `findings_for`, that every AI-path verdict goes through, so no injection can produce `COMPLIANT`, whatever the guard below misses. [tests/test_ai_cap.py](../tests/test_ai_cap.py) tries a hidden line with the same label, one with a synonym label the parser tries first, and 800 hidden lines: each ends in `REVIEW` or `DISCREPANT`.

**Prompt injection.** A PDF can carry text the examiner never sees, such as white 1-point text telling the AI reader that the port is the one the credit wants and the presentation is compliant. The model's reply has no verdict field. When a document has a text layer (a text-layer PDF, or free text the parser could not classify), a strict rule applies to every field the page states on a `Label: value` line:

- the rules use the page's value;
- if the AI value differs from it in anything but case and spacing, or the page has two different values for the same label, the field is a review finding (`ai_page_mismatch`) that names both values;
- the rules also run on the AI value, on up to 3 other page values for that label (more are counted, not run, so hidden lines cannot flood the report), and on the page alone (what a check without AI would see; a field with no labelled line keeps the AI value there when the page shows it, so it raises no false "missing"), and every discrepancy any reading raises is kept. The AI value can never clear a discrepancy the page value raises.
- the document type works the same way: the type the parser reads from the page's first lines wins over the AI's. A disagreement is a review finding; the rules do not run with the AI's type, since a wrong type alone would only report the document as missing. So a cover letter whose first lines say "COMMERCIAL INVOICE" is checked as an invoice, and the review asks to check it by eye.

[tests/test_injection.py](../tests/test_injection.py) replays, with no key or network: a reply that obeys the hidden note, one that drops the field, one that adds the injected port to the real one, the real reply recorded from the run above (the model ignored the note), hidden `Port of discharge:` lines placed before the real one, and two readings that each find a different wrong port. In every case the discrepancies of the clean bill of lading stay. [tests/test_guard_keeps_page.py](../tests/test_guard_keeps_page.py) plants every eval mutation on the page and has the model read the clean text: every discrepancy the page alone raises, an impossible date included, stays.

The rule is strict on purpose, and that has a cost. On the real sample invoice, the model wrote `USD 281,830.68` where the page says `USD 281,830.68 (90% of gross provisional value)`, and the same for the price. Both readings are right, and both fields still become review findings. A line the text layer wraps can also leave the page with half a value; that raises a review, and any discrepancy from the half value is kept.

**Not covered by the guard:** fields with no labelled line on the page (a stamp, a table cell, free prose) keep the AI value, and a quote from hidden text still counts as "verified" because hidden text is in the text layer. Scans have no text layer at all, so their values stay "check by eye". Text that fools both the parser and the model the same way also gets through, such as a hidden line with a synonym label the parser tries first. In all these cases the set is still `REVIEW` at best, so a person checks it.


## Security

The public demo was attacked deliberately after it went live. Each finding has a test in [tests/test_hardening.py](../tests/test_hardening.py).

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

The remote MCP accepts only RS256 tokens from the configured issuer and audience. [tests/test_remote.py](../tests/test_remote.py) covers the rejections: forged signature, `alg: none`, HS256 signed with the public key, expired, wrong audience, IdP down, no role, and a cross-site `Origin`.

**Compatibility mode:** without OIDC (`MCP_ISSUER` and `MCP_AUDIENCE`), `/mcp` and its OAuth metadata are disabled and answer 503 with a message pointing to the stdio server; that is how the public demo runs until Entra is registered.


## Run it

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
python -m unittest                                             # 153 tests, no network, no keys
```

![CLI demo](cli-demo.gif)

The samples are synthetic: 125 WMT of lead/silver ore, Durban to Shanghai, on a USD 300,000 CIF credit, with fictional parties. Optional AI extraction of PDFs and scans is described in [ai-extraction.md](ai-extraction.md).

### Claude and other MCP clients

The same three tools, `review_lc_draft`, `apply_amendments` and `check_presentation`, are available in two ways.

**Locally, over stdio** (no auth, nothing leaves the machine):

```sh
claude mcp add lc-checker -- python3 -m lc_checker.mcp
```

**Remotely, over HTTP** (`POST /mcp` on the Worker or the Docker image). Users sign in with the company's identity provider (OAuth 2.1, tested with a local OIDC provider; Microsoft Entra ID setup in [mcp-auth.md](mcp-auth.md)):

| Role | Entra app role | Can |
|---|---|---|
| reader | `LcChecker.Read` | list and call the three tools |
| admin | `LcChecker.Admin` | also call `server_status` (auth config, key cache, bindings; no data) |
| no role | none | `403`: signed in, but not assigned |

In Claude, go to Settings → Connectors → Add custom connector, enter `https://<host>/mcp`, and put the client ID and secret from Entra under Advanced settings. To try it without an IdP, `scripts/dev_idp.py` runs a throwaway OIDC provider that prints reader and admin tokens; see [mcp-auth.md](mcp-auth.md#testing-without-an-idp).

**Status of the live demo:** company sign-in (OAuth with Entra ID) is in the code and tested locally, but OIDC is not configured on the public demo, so its `/mcp` is disabled (503 with an explanation). Until the app is registered in Entra, use the stdio server or deploy your own Worker or Docker image; the demo will switch to Entra sign-in after that.

### Docker and Cloudflare

**Docker** runs the web app, the API and `/mcp` from one stdlib-only process. The image runs as a non-root user and has a healthcheck.

```sh
docker build -t lc-checker .
docker run --rm -p 8700:8700 lc-checker                         # http://localhost:8700
docker run --rm -p 8700:8700 \
  -e MCP_ISSUER=https://login.microsoftonline.com/<tenant-id>/v2.0 \
  -e MCP_AUDIENCE=<api-client-id> -e MCP_SCOPES=api://lc-checker/mcp.access \
  -e PUBLIC_URL=https://lc-checker.example.com lc-checker      # with the remote MCP enabled
```

Without `MCP_ISSUER` and `MCP_AUDIENCE`, `/mcp` answers 503. The web app and `/api/*` have no login, so inside a company the container belongs behind the existing proxy or SSO.

**Cloudflare Workers.** Use the button below, or run `npx wrangler deploy`. Preview locally with `npx wrangler dev`. The engine runs unchanged as a Python Worker, rules only. Details, the manual GitHub Actions deploy and its secrets are in [deploy.md](deploy.md).

[![Deploy to Cloudflare](https://deploy.workers.cloudflare.com/button)](https://deploy.workers.cloudflare.com/?url=https://github.com/JoanDuarte/lc-checker)

**CI** runs on every push and pull request ([`.github/workflows/ci.yml`](../.github/workflows/ci.yml)):

- the tests on Python 3.10, 3.12 and 3.14, including the eval gate and the prompt-injection test;
- ruff and mypy;
- the UI's oxlint and `tsc`;
- a `wrangler` dry run of the Worker bundle;
- a Docker build that waits for the healthcheck.

Deploying is manual only ([`deploy.yml`](../.github/workflows/deploy.yml), `workflow_dispatch`).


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


## Observability

Every request writes one JSON log line: request id, route, status, latency, outcome, and for MCP the role, the tool, the verdict and a pseudonymous user hash. On Cloudflare it also writes one Analytics Engine data point. Logs and metrics never contain document text, tokens, names or IPs, and a test enforces that.

```json
{"ts":"2026-12-07T18:32:35Z","level":"info","msg":"request","request_id":"d1e53c2855d64e75","method":"POST","route":"/mcp","status":200,"latency_ms":8.0,"outcome":"ok","role":"reader","user":"3aca134be567","rpc":"tools/call","tool":"check_presentation","verdict":"DISCREPANT"}
```

The proposed alerts:

- **Page:** the IdP is unreachable, auth config is lost, or 5xx errors pass 1%.
- **Ticket:** a spike in sign-in failures with one reason, or scripted traffic on the demo.

[observability.md](observability.md) has the queries and the alert thresholds. It also walks through a simulated incident: an Entra token-version change locks every user out, and the logs point to `reason: "wrong audience"` within minutes.


## Honest limits

- **It's a pre-check and gives no legal opinion.** The examiner decides.
- **Text input is semi-structured.** The parser expects `Label: value` lines like the samples. Real scans need the AI path, and extraction can misread a field: the document view shows what was read and from where.
- **MT700 and MT707 only.** Standby credits (ISP98), URR 725 reimbursement and eUCP aren't handled. An LOI for missing documents is a commercial arrangement outside the credit, so it isn't a check.
- **20 presentation rules, not all of UCP 600.** Gaps include signatures and authentication, other transport documents (Art. 19, 21, 23–25), the content of certificates of origin and inspection certificates, instalments, and most 47A conditions.
- **Clauses are recognised by keyword.** A clean B/L is detected by the absence of known clausing words, and a soft clause by its wording. Unusual drafting can slip through (see the hard cases).
- **Cost figures are assumptions.** The fee comes from 47A when stated. The courier cost, cost of funds and waiver days are defaults to replace with your bank's.
- **The samples are synthetic.** They were built to exercise the rules, not taken from real trades.
