# Observability

Every request leaves two records:

- **One JSON log line** (`lc_checker/obs.py`). It is the same in the Worker, in `lc-checker-web` and in Docker. On
  Cloudflare it goes to Workers Logs (`[observability]` in `wrangler.toml`); in Docker it goes to stdout, for
  whatever log stack the host runs.
- **One Analytics Engine data point** (Worker only, binding `METRICS`, dataset `lc_checker_requests`). This is for
  counts and rates over time. The binding is optional: without it, the Worker logs and carries on.

## What is recorded

```json
{"ts":"2026-12-07T18:36:39Z","level":"info","msg":"request","request_id":"d1e53c2855d64e75","method":"POST",
 "route":"/mcp","status":200,"latency_ms":8.0,"outcome":"ok","role":"reader","user":"3aca134be567",
 "rpc":"tools/call","tool":"check_presentation","verdict":"DISCREPANT"}
```

| Field | Meaning |
|---|---|
| `request_id` | Cloudflare's `cf-ray` when present, so the line ties to Cloudflare's own logs; otherwise a random id. Also returned as the `X-Request-Id` header, so a user can quote it. |
| `route` | A fixed list (`/api/check`, `/mcp`, `static`, `other`, ...). An arbitrary path never reaches a log or a metric index. |
| `outcome` | `ok`, `client_error`, `unauthorized`, `forbidden`, `rate_limited`, `not_configured`, `rpc_error`, `server_error`. |
| `reason` | Why a token was refused: `expired`, `wrong audience`, `bad signature`, `could not fetch the identity provider's keys`, and so on. |
| `role`, `user` | The MCP role, and a 12-character hash of issuer and subject. The hash is enough to find the person in the IdP's sign-in logs, but it is not a name, an e-mail or an IP. |
| `tool`, `verdict`, `findings` | Which tool ran and its verdict (`DISCREPANT`, `DO NOT ACCEPT AS DRAFTED`, ...), and the number of discrepancies. |

**Never recorded:** request bodies, document text, MT700 fields, amounts, parties, tokens or IP addresses. A test
(`tests/test_remote.py`, `tests/test_hardening.py`) fails if document text or a token shows up in a log line or a
data point.

The Analytics Engine data point stores the same fields. Blobs, in order: route, outcome, status, tool, verdict,
role, reason. Doubles: latency_ms, status. The index is the route.

**Latency caveat.** On Workers, the clock only moves during I/O (a Spectre mitigation). In production, `latency_ms`
therefore measures time spent waiting, such as a JWKS fetch, not CPU spent on the rules. The CPU time per request is
in the Workers dashboard (Metrics → CPU time).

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

In Workers Logs (dashboard → Observability), JSON log lines should be indexed by field; this hasn't been checked yet for lines printed from a Python Worker. Filter on `route` or `outcome`,
then open one `request_id` to see the whole invocation.

## Alerts that would make sense

These are not configured yet. Each one is a scheduled query against the SQL API above, run by a cron Worker or by
the team's existing alerting.

| Alert | Condition | Why | Severity |
|---|---|---|---|
| IdP unreachable | any `reason = could not fetch the identity provider's keys` in 5 min | every MCP user is locked out | page |
| Auth not configured | any `outcome = not_configured` | a deploy lost `MCP_ISSUER` / `MCP_AUDIENCE` | page |
| Server errors | `server_error` above 1% of non-static requests over 10 min | a bug in the engine; each 500 has a traceback in Workers Logs | page |
| Sign-in failures by reason | more than 20 `unauthorized` with the same `reason` in 10 min | config drift or an IdP change (see the incident below), not one user's expired token | ticket |
| Rate limiting | more than 50 `rate_limited` an hour | someone is scripting the public demo | ticket |
| CPU time | p99 above 50 ms (Workers metrics) | a slow input path; one once took 20 s of CPU (see Security) | ticket |

## What an incident looks like (simulated)

This was reproduced locally with `scripts/dev_idp.py`. The lines below are real output from the server, and the
same thing would happen with Entra ID.

**Trigger.** An admin follows the Entra guide and switches the API app to v2 tokens
(`requestedAccessTokenVersion: 2`). From then on, a token's `aud` is the app's client ID (a GUID) instead of
`api://lc-checker`, which is what `MCP_AUDIENCE` still says. Users only see their Claude connector stop working.

**What the logs show.** The last good call is followed by refusals, all with the same reason, from several users:

```json
{"ts":"2026-12-07T18:36:39Z","level":"info","msg":"request","request_id":"1dcb98eb9f204703","method":"POST","route":"/mcp","status":200,"latency_ms":10.1,"outcome":"ok","role":"reader","user":"7f91c1f13eeb","rpc":"tools/list"}
{"ts":"2026-12-07T18:36:39Z","level":"info","msg":"request","request_id":"48df5a902dc0476f","method":"POST","route":"/mcp","status":401,"latency_ms":0.5,"outcome":"unauthorized","reason":"wrong audience"}
{"ts":"2026-12-07T18:36:39Z","level":"info","msg":"request","request_id":"70d6adee6b384875","method":"POST","route":"/mcp","status":401,"latency_ms":0.5,"outcome":"unauthorized","reason":"wrong audience"}
{"ts":"2026-12-07T18:36:39Z","level":"info","msg":"request","request_id":"11e8ad28903849fa","method":"POST","route":"/mcp","status":401,"latency_ms":0.5,"outcome":"unauthorized","reason":"wrong audience"}
```

**How it is caught.**

- The "sign-in failures by reason" alert fires on `reason = wrong audience`.
- The cause is configuration, not one user. With a single reason across many users, an expired token, an attacker or
  an IdP outage is unlikely; those show up as `expired`, `bad signature` or `could not fetch ...`.
- `/api/*` traffic is unaffected, which narrows the problem to MCP auth.

**Fix.** Admins are locked out too, so `server_status` can't help here. Decode one user's token (for example at
jwt.ms) and compare its `aud` with the configured audience. Then set `MCP_AUDIENCE` to the client ID with
`npx wrangler secret put MCP_AUDIENCE`, which rolls out a new version with no code change. The next request succeeds.

**Follow-up.** The Entra guide (`docs/mcp-auth.md`) now warns about the v2 audience before anyone hits it.
