# Remote MCP: sign-in with the company identity provider

`POST /mcp` on the Worker (and in the Docker image) serves the same three tools as the stdio server:
`review_lc_draft`, `apply_amendments` and `check_presentation`. It uses MCP's Streamable HTTP transport, answering
in plain JSON with no SSE stream and no sessions. Every call needs an OAuth 2.1 access token issued by the company's
identity provider (IdP).

## Design

The server is an OAuth **resource server** (`lc_checker/auth.py`, standard library, about 120 lines). It also
publishes metadata that points MCP clients at the IdP.

- **The IdP is the authorization server.** It handles sign-in, MFA, conditional access and off-boarding. Disable a
  user in Entra ID and they lose access when their token expires.
- **The server stores nothing.** It keeps no client registry, no refresh tokens and no session table, so it needs no
  KV or D1 namespace and holds no secrets beyond config.
- **Each request is checked fully.** The server verifies the RS256 signature against the IdP's JWKS, which is fetched
  from `<issuer>/.well-known/openid-configuration`, cached for an hour, and refetched early when a token names an
  unknown key. It checks `iss`, `aud`, `exp` and `nbf` with 60 s of skew. It accepts only RS256, never `none` or
  HS256.
- **Discovery follows RFC 9728 and RFC 8414.**
  - A request without a valid token gets `401` with
    `WWW-Authenticate: Bearer resource_metadata=".../.well-known/oauth-protected-resource/mcp"`.
  - That document names this host as the authorization server.
  - This host's `/.well-known/oauth-authorization-server` then lists the IdP's own `authorize` and `token` endpoints,
    taken from the IdP's discovery document, plus `code_challenge_methods_supported: ["S256"]`.
  - The reason for this indirection: the MCP spec (2025-11-25) says a client MUST refuse an authorization server
    whose metadata lacks that field. Entra's OpenID configuration doesn't publish it (checked December 2026), even
    though Entra does PKCE with S256.
  - Sign-in still goes straight from the browser to the IdP, and the IdP still signs the tokens. No authorization
    codes, tokens or client secrets pass through this server.
- **It fails closed.** Without `MCP_ISSUER` and `MCP_AUDIENCE`, `/mcp` and its OAuth metadata answer `503` with a message saying the remote
  MCP is disabled. If the IdP's keys can't be fetched, the request gets `401`.
- **Rate limits apply per signed-in user.** The Worker allows 30 calls a minute per user (the hash of issuer and
  subject). Keying by IP would not work here: claude.ai connectors call from Anthropic's servers, so a whole company
  would share one budget. Refused tokens are counted per IP, so random tokens don't buy fresh budgets.

The alternative was `@cloudflare/workers-oauth-provider`, which makes the Worker its own authorization server with
dynamic client registration. That is a JavaScript library, and this Worker is Python. It would also put tokens and
client records in KV that someone has to secure and rotate. A company that already runs Entra ID shouldn't need a
second login system for one tool.

## Roles

| Role | Entra app role (default) | Can |
|---|---|---|
| reader | `LcChecker.Read` | list and call the three tools |
| admin | `LcChecker.Admin` | everything a reader can, plus `server_status`: issuer, audience, role names, JWKS cache, bindings. It returns no documents and no secrets. |
| (none) | none | gets `403 insufficient_scope`: signed in but not assigned |

The server reads roles from the `roles` claim (Entra app roles) or from `scope` / `scp` (other IdPs). It reads the
role names from `MCP_READER_ROLE` and `MCP_ADMIN_ROLE`.

## Configuration

| Variable | Example | |
|---|---|---|
| `MCP_ISSUER` | `https://login.microsoftonline.com/<tenant-id>/v2.0` | required |
| `MCP_AUDIENCE` | `<application (client) id of the API app>` | required; see the Entra note on v2 tokens below |
| `MCP_SCOPES` | `api://lc-checker/mcp.access` | the scope MCP clients request; Entra needs it |
| `MCP_JWKS_URL` | | optional; discovered from the issuer by default |
| `MCP_READER_ROLE` / `MCP_ADMIN_ROLE` | `LcChecker.Read` / `LcChecker.Admin` | optional |

On Cloudflare, set these as secrets so they survive deploys and stay out of the repo:

```sh
npx wrangler secret put MCP_ISSUER
npx wrangler secret put MCP_AUDIENCE
npx wrangler secret put MCP_SCOPES
```

In Docker, pass them as `-e` variables. Behind a proxy, also set `PUBLIC_URL=https://your-host`, so that the
metadata document and the `Origin` check use the public address.

## Microsoft Entra ID, step by step

1. **Register the API.** Go to Entra admin center → App registrations → New registration → "lc-checker MCP",
   single tenant.
   - In **Expose an API**, set the Application ID URI to `api://lc-checker` and add a delegated scope named
     `mcp.access`.
   - In **App roles**, create `LcChecker.Read` and `LcChecker.Admin`, with allowed member types Users/Groups.
   - In the **Manifest**, set `"requestedAccessTokenVersion": 2`. Without it, Entra issues v1 tokens, whose issuer
     is `https://sts.windows.net/<tenant-id>/` and would not match `MCP_ISSUER`.
   - Note that the `aud` of a v2 token is the API app's **Application (client) ID**, not `api://lc-checker`. Use the
     client ID as `MCP_AUDIENCE`.
2. **Assign people.** Go to Enterprise applications → "lc-checker MCP" → Properties and set **Assignment required =
   Yes**. Then, under Users and groups, assign groups to Read or Admin. Anyone not assigned can't get a token for the
   API.
3. **Register the client that Claude uses.** Entra has no dynamic client registration, so Claude uses a
   pre-registered client.
   - Create a second app registration, "lc-checker Claude connector".
   - Add a Web redirect URI, `https://claude.ai/api/mcp/auth_callback`, and create a client secret.
   - Under API permissions, add `lc-checker MCP / mcp.access` and grant admin consent.
4. **Configure the server.** Set `MCP_ISSUER=https://login.microsoftonline.com/<tenant-id>/v2.0`,
   `MCP_AUDIENCE=<API app client id>` and `MCP_SCOPES=api://lc-checker/mcp.access`.
5. **Add the connector in Claude.** Go to Settings → Connectors → Add custom connector and enter the URL
   `https://<your-worker>/mcp`. Under **Advanced settings**, enter the client ID and secret from step 3. For Claude
   Code, run:
   `claude mcp add --transport http lc-checker https://<your-worker>/mcp --client-id <id> --client-secret --callback-port 8765`.
   In that case, also register `http://localhost:8765/callback` as a redirect URI on the client app.

**Not yet tested against a real Entra tenant or a real Claude connector.** Two points to check on the first
connection:

- **The metadata indirection.** It follows the spec, and Entra's discovery document was checked: it has
  `authorization_endpoint`, `token_endpoint` and `jwks_uri`, and no `code_challenge_methods_supported`. The full
  sign-in in Claude has not been run.
- **The `resource` parameter.** The spec requires MCP clients to send RFC 8707 `resource=<server>/mcp` on both the
  authorize and token requests.
  - Community reports (not Microsoft docs) say Entra v2 accepts `resource` only when it matches the resource part of
    the requested scope, and otherwise fails with AADSTS9010010. A client that adds a trailing slash fails the same
    way.
  - If that holds, the fix is in step 1, not in a proxy. Set the API's Application ID URI to the server's `/mcp` URL,
    for example `https://lc.example.com/mcp`, and set `MCP_SCOPES=https://lc.example.com/mcp/mcp.access`.
  - Entra only allows an `https://` App ID URI on a domain verified in the tenant, so this needs a custom domain,
    not `workers.dev`.
  - The audience check is unaffected, because v2 tokens still carry the client ID.

## Testing without an IdP

- **Throwaway IdP.** Run `python3 scripts/dev_idp.py` to start a test IdP on `http://127.0.0.1:8790`. It makes a
  fresh RSA key, serves discovery and the JWKS, and prints signed tokens for a reader, an admin and a user with no
  role. Put this in `.dev.vars`, which is gitignored and which `wrangler dev` reads:

  ```sh
  MCP_ISSUER=http://127.0.0.1:8790
  MCP_AUDIENCE=api://lc-checker
  ```

  ```sh
  npx wrangler dev
  curl -X POST localhost:8787/mcp -H "Authorization: Bearer <reader token>" \
       -d '{"jsonrpc":"2.0","id":1,"method":"tools/list"}'
  ```

  The test IdP only issues tokens; it has no login page. It tests what this server does (signature, issuer,
  audience, expiry, roles), not the browser sign-in.
- **Static dev token.** Add `LC_ENV=dev` and `MCP_DEV_TOKEN=<32+ random characters>` to `.dev.vars`. That token
  then acts as an admin. It is ignored unless `LC_ENV=dev` is set, it's never in `wrangler.toml`, and
  `.dev.vars.example` (which the Deploy button turns into secrets) doesn't mention it. Use it with any MCP client:

  ```sh
  claude mcp add --transport http lc-local http://localhost:8787/mcp --header "Authorization: Bearer <dev token>"
  ```

`tests/test_remote.py` covers both paths and a real HTTP session against `lc_checker.web`. It also covers the
rejections: bad signature, a key from another IdP, wrong issuer or audience, expired, `alg: none`, HS256 signed
with the public key, unknown `kid`, the IdP being down, no role, and a cross-site `Origin`.
