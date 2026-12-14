# Observability

Every request emits one JSON log line (`lc_checker/obs.py`) and, on Cloudflare when the optional `METRICS` binding is present, one Analytics Engine data point (`worker/entry.py::record`, dataset `lc_checker_requests`).

## Privacy and platform caveats

- **Never recorded:** request bodies, document text, MT700 fields, amounts, parties, tokens, names, emails, or IP addresses (enforced by `tests/test_remote.py` and `tests/test_hardening.py`). `user` is a 12-char hash of `iss|sub` for correlation with IdP logs; `request_id` echoes `cf-ray` and `X-Request-Id`.
- **Workers clock caveat:** Cloudflare Workers freezes wall-clock time between I/O calls (Spectre mitigation), so `latency_ms` in production reflects I/O wait (such as JWKS fetches), not rule CPU time. Read CPU time in Workers dashboard → Metrics → CPU time.
- **Workers Logs indexing:** automatic JSON field indexing for Python Worker stdout has not been verified in production; filter on `route`/`outcome` and inspect by `request_id`.

## Queries

Analytics Engine SQL API: `POST https://api.cloudflare.com/client/v4/accounts/<account>/analytics_engine/sql`.

```sql
-- outcome mix per route, last hour
SELECT blob1 AS route, blob2 AS outcome, SUM(_sample_interval) AS requests
FROM lc_checker_requests WHERE timestamp > NOW() - INTERVAL '1' HOUR
GROUP BY route, outcome ORDER BY requests DESC

-- why MCP sign-ins fail
SELECT blob7 AS reason, SUM(_sample_interval) AS refused
FROM lc_checker_requests WHERE blob1 = '/mcp' AND blob2 = 'unauthorized' AND timestamp > NOW() - INTERVAL '1' DAY
GROUP BY reason ORDER BY refused DESC
```

## Proposed alerts

Not yet configured; schedule via the SQL API above or your existing alerting stack:

| Alert | Condition | Why | Severity |
|---|---|---|---|
| IdP unreachable | any `reason = could not fetch the identity provider's keys` in 5 min | every MCP user locked out | page |
| Auth not configured | any `outcome = not_configured` | deploy lost `MCP_ISSUER` / `MCP_AUDIENCE` | page |
| Server errors | `server_error` > 1% of non-static requests over 10 min | engine bug (500 traceback in Workers Logs) | page |
| Sign-in failures by reason | > 20 `unauthorized` with same `reason` in 10 min | config drift or IdP change | ticket |
| Rate limiting | > 50 `rate_limited` / hour | scripted traffic on public demo | ticket |
| CPU time | p99 > 50 ms (Workers metrics) | slow parsing path | ticket |

## Simulated incident: Entra v2 audience drift

Reproduced locally with `scripts/dev_idp.py`.

- **Trigger:** an admin switches the Entra API app to `requestedAccessTokenVersion: 2`, changing token `aud` from `api://lc-checker` to the app's client ID while `MCP_AUDIENCE` stays `api://lc-checker`.
- **Signal:** `/api/*` stays healthy while `/mcp` logs bursts of `401` across multiple `user` hashes with `reason: "wrong audience"`:

```json
{"ts":"2026-12-07T18:36:39Z","level":"info","msg":"request","request_id":"1dcb98eb9f204703","method":"POST","route":"/mcp","status":200,"latency_ms":10.1,"outcome":"ok","role":"reader","user":"7f91c1f13eeb","rpc":"tools/list"}
{"ts":"2026-12-07T18:36:39Z","level":"info","msg":"request","request_id":"48df5a902dc0476f","method":"POST","route":"/mcp","status":401,"latency_ms":0.5,"outcome":"unauthorized","reason":"wrong audience"}
```

- **Fix:** decode one failing token to confirm `aud`, then update `npx wrangler secret put MCP_AUDIENCE` to the API app's client ID (rolls out with no code change).
