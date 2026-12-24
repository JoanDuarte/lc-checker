# Deploying the web demo to Cloudflare Workers

`wrangler.toml` runs `scripts/build_worker.py` before every `dev` and `deploy`, bundling static assets (`dist/site/` from `lc_checker/static/` plus `/api/sample`) and the Python Worker (`dist/worker/`). The hosted Worker runs rules only (no AI key; uploaded PDFs return skipped notes), with `MCP_ISSUER` and `MCP_AUDIENCE` as its only secrets ([mcp-auth.md](mcp-auth.md)).

Requirements: Node.js 18+ (`npx wrangler`), `python3` on PATH, and a Cloudflare account. The free plan should cover a demo (~15 ms local CPU per check), unverified in production.

## Preview locally

```sh
npx wrangler dev                 # http://localhost:8787 -> click "Load sample case"
```

Tested with wrangler 4.171.1. Expect `DISCREPANT` with 4 discrepancies.

## Deploy

```sh
npx wrangler login               # authorize Cloudflare once
npx wrangler deploy              # builds dist/ and uploads; prints workers.dev URL
```

After deploying, open the printed URL, click **Load sample case**, and confirm the red Discrepant banner. Live URL: https://lc-checker.joanduarte.workers.dev.

Other commands:

```sh
npx wrangler deploy --dry-run --outdir /tmp/lc-bundle   # inspect bundle (~70 KB gzipped)
npx wrangler tail                                       # live Worker logs
npx wrangler rollback                                   # go back to an earlier deployed version
npx wrangler delete                                     # tear down demo
```

## Notes

- **`disable_python_external_sdk`:** uses the runtime's built-in `workers` module so plain `wrangler` works without `pywrangler`. Tested only in local `wrangler dev`. If production rejects it, switch to `uv tool run --from workers-py pywrangler deploy` (untested here; may need layout changes).
- **Public demo exposure:** web pages and `/api/*` have no auth; do not paste real client documents. `/mcp` fails closed (`503`) until `MCP_ISSUER` and `MCP_AUDIENCE` are set.
- **Rate limits:** `[[ratelimits]]` in `wrangler.toml` cuts exactly at 30/min in local `wrangler dev`, but in production Cloudflare's count is approximate (~250 requests from one IP in December 2026 saw no `429`). A strict limit requires a custom domain with a WAF rate-limiting rule.
- **AI extraction:** not wired or tested on Workers; enabling it would require bundling `ai` and setting `AI_GATEWAY_API_KEY`.

## Other ways to deploy

- **Deploy to Cloudflare button** ([engineering.md](engineering.md#docker-and-cloudflare)): forks the repo into Workers Builds and prompts for secrets listed in `.dev.vars.example`. Untested on a fresh account and with Cloudflare's default Python 3.14 build image.
- **Manual GitHub Actions** (`.github/workflows/deploy.yml`, `workflow_dispatch`): runs tests, `wrangler deploy`, and a live smoke test. Requires repository secrets `CLOUDFLARE_API_TOKEN` ("Edit Cloudflare Workers" template) and `CLOUDFLARE_ACCOUNT_ID`.
- **Docker:** see [engineering.md](engineering.md#docker-and-cloudflare).
