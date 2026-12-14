# Remote MCP: sign-in with the company identity provider

`POST /mcp` serves the same three tools as `lc_checker.mcp` over Streamable HTTP (plain JSON, no SSE or sessions) behind OAuth 2.1 RS256 access tokens issued by the company's identity provider (IdP).

## Design

`lc_checker/auth.py` and `lc_checker/remote.py` implement a stateless OAuth resource server:

- **IdP owns identity.** Sign-in, MFA, conditional access, and off-boarding stay in Entra ID or any OIDC IdP; this server stores no sessions, client registry, or KV state.
- **RFC 8414 metadata shim.** The MCP spec (2025-11-25) requires clients to refuse an authorization server whose metadata omits `code_challenge_methods_supported`, and Entra's OpenID configuration does not publish it (checked December 2026) even though Entra supports PKCE `S256`. This host advertises `/.well-known/oauth-authorization-server` copying the IdP's own `authorize` and `token` endpoints plus `S256`, so no codes, tokens, or client secrets pass through here.
- **Per-user rate limit.** Authenticated `/mcp` calls are limited per user hash (`iss|sub`), not per IP, because claude.ai connectors share Anthropic egress IPs. Refused tokens count per IP.
- **Why not `@cloudflare/workers-oauth-provider`:** it is JavaScript (this Worker is Python) and stores tokens/clients in KV, duplicating an existing Entra ID login.

## Roles and configuration

Roles come from `roles` (Entra app roles) or `scope`/`scp`: `LcChecker.Read` calls the three tools, `LcChecker.Admin` also calls `server_status` (config/cache only, no documents or secrets), and unassigned tokens receive `403`.

| Variable | Example | Notes |
|---|---|---|
| `MCP_ISSUER` | `https://login.microsoftonline.com/<tenant-id>/v2.0` | required |
| `MCP_AUDIENCE` | `<API app client id>` | required; Entra v2 `aud` is the client ID, not the App ID URI |
| `MCP_SCOPES` | `api://lc-checker/mcp.access` | scope MCP clients request (required by Entra) |
| `MCP_JWKS_URL` | | optional; discovered from issuer by default |
| `MCP_READER_ROLE` / `MCP_ADMIN_ROLE` | `LcChecker.Read` / `LcChecker.Admin` | optional |

On Cloudflare, set these with `npx wrangler secret put <NAME>`. In Docker, pass `-e` variables and set `PUBLIC_URL=https://your-host` when behind a proxy so metadata URLs and `Origin` checks match.

## Microsoft Entra ID, step by step

1. **Register the API** (Entra admin center → App registrations → New registration → "lc-checker MCP", single tenant):
   - **Expose an API:** set Application ID URI to `api://lc-checker` and add delegated scope `mcp.access`.
   - **App roles:** create `LcChecker.Read` and `LcChecker.Admin` (Users/Groups).
   - **Manifest:** set `"requestedAccessTokenVersion": 2` (v1 tokens emit `sts.windows.net` as `iss` and fail `MCP_ISSUER`).
   - Use the API app's **Application (client) ID** as `MCP_AUDIENCE`.
2. **Assign users:** Enterprise applications → "lc-checker MCP" → Properties → **Assignment required = Yes**, then assign users/groups to Read or Admin.
3. **Register the Claude client** (Entra has no dynamic client registration):
   - Create app registration "lc-checker Claude connector", add Web redirect URI `https://claude.ai/api/mcp/auth_callback`, and create a client secret.
   - Under API permissions, add `lc-checker MCP / mcp.access` and grant admin consent.
4. **Configure the server:** set `MCP_ISSUER`, `MCP_AUDIENCE`, and `MCP_SCOPES`.
5. **Connect Claude:** Settings → Connectors → Add custom connector (`https://<your-worker>/mcp`) with the client ID and secret under **Advanced settings**. For Claude Code, add `http://localhost:8765/callback` as a redirect URI and run `claude mcp add --transport http lc-checker https://<your-worker>/mcp --client-id <id> --client-secret --callback-port 8765`.

**Not yet tested against a real Entra tenant or Claude connector.** Two things to verify on first live connection:

- **Metadata shim:** Entra's discovery document was verified to omit `code_challenge_methods_supported`, but full browser sign-in in Claude has not run.
- **RFC 8707 `resource` parameter:** community reports (not Microsoft docs) say Entra v2 fails with `AADSTS9010010` unless `resource=<server>/mcp` matches the scope's App ID URI (including no trailing slash). If so, set the API's Application ID URI to `https://<custom-domain>/mcp` and `MCP_SCOPES=https://<custom-domain>/mcp/mcp.access` (Entra requires a tenant-verified domain, not `workers.dev`; `MCP_AUDIENCE` stays the client ID).

## Testing without an IdP

- **Throwaway IdP:** run `python3 scripts/dev_idp.py` (`http://127.0.0.1:8790`) to generate an ephemeral RSA key and print reader, admin, and no-role tokens. Put in gitignored `.dev.vars`:

  ```sh
  MCP_ISSUER=http://127.0.0.1:8790
  MCP_AUDIENCE=api://lc-checker
  ```

  Then run `npx wrangler dev` and call `POST http://localhost:8787/mcp` with `Authorization: Bearer <token>`. Tests token verification and roles, not browser login.
- **Static dev token:** add `LC_ENV=dev` and `MCP_DEV_TOKEN=<32+ random chars>` to `.dev.vars` (ignored unless `LC_ENV=dev`; omitted from `wrangler.toml` and `.dev.vars.example`):

  ```sh
  claude mcp add --transport http lc-local http://localhost:8787/mcp --header "Authorization: Bearer <dev token>"
  ```
