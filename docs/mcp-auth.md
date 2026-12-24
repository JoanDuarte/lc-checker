# Remote MCP: sign-in with the company identity provider

`POST /mcp` serves the same three tools as `lc_checker.mcp` over Streamable HTTP (plain JSON, no SSE or sessions) behind OAuth 2.1 RS256 access tokens issued by the company's identity provider (IdP).

## Design

`lc_checker/auth.py` and `lc_checker/remote.py` implement a stateless OAuth resource server:

- **IdP owns identity.** Sign-in, MFA, conditional access, and off-boarding stay in Entra ID or any OIDC IdP; this server stores no sessions, client registry, or KV state.
- **RFC 8414 metadata shim.** The MCP spec (2025-11-25) requires clients to refuse an authorization server whose metadata omits `code_challenge_methods_supported`, and Entra's OpenID configuration does not publish it (checked December 2026) even though Entra supports PKCE `S256`. This host advertises `/.well-known/oauth-authorization-server` copying the IdP's own `authorize` and `token` endpoints plus `S256`, so no codes, tokens, or client secrets pass through here.
- **Fails closed.** Without `MCP_ISSUER` and `MCP_AUDIENCE`, `/mcp` answers `503`, unless the [local dev token](#testing-without-an-idp) is on. When the server needs the IdP's signing keys and cannot fetch them, it refuses the token. It caches the keys for up to an hour, so tokens signed with a cached key can keep working that long during an IdP outage.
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
   - **Manifest first:** set `"requestedAccessTokenVersion": 2`. Until then Entra refuses the `api://lc-checker` URI below, and v1 tokens emit `sts.windows.net` as `iss` and fail `MCP_ISSUER`.
   - **Expose an API:** set Application ID URI to `api://lc-checker` and add delegated scope `mcp.access`.
   - **Second Application ID URI:** add the exact MCP URL, `https://<your-worker>/mcp`, with no trailing slash (Manifest → `identifierUris`). MCP clients send it as the RFC 8707 `resource`; without it sign-in fails with `AADSTS9010010`.
   - **App roles:** create `LcChecker.Read` and `LcChecker.Admin` (Users/Groups).
   - Use the API app's **Application (client) ID** as `MCP_AUDIENCE`.
2. **Assign users:** Enterprise applications → "lc-checker MCP" → Properties → **Assignment required = Yes**, then assign users/groups to Read or Admin.
3. **Register the Claude client** (Entra has no dynamic client registration):
   - Create app registration "lc-checker Claude connector", add Web redirect URI `https://claude.ai/api/mcp/auth_callback`, and create a client secret.
   - Under API permissions, add `lc-checker MCP / mcp.access` and Microsoft Graph / `offline_access`, then grant admin consent.
4. **Configure the server:** set `MCP_ISSUER`, `MCP_AUDIENCE`, and `MCP_SCOPES`.
5. **Connect Claude:** Settings → Connectors → Add custom connector (`https://<your-worker>/mcp`) with the client ID and secret under **Advanced settings**. For Claude Code, add `http://localhost:8765/callback` as a redirect URI and run `claude mcp add --transport http lc-checker https://<your-worker>/mcp --client-id <id> --client-secret --callback-port 8765`.

The port in a `http://localhost` redirect URI does not have to match: with 8765 registered, sign-in on 8766 worked.

### What was tested

On 2026-12-21, with a real Entra ID Free tenant (one user, no custom domain), the local server (`python3 -m lc_checker.web`), and app registrations created through Microsoft Graph:

| Case | Three tools | `server_status` |
|---|---|---|
| No token | 401 | 401 |
| Signed in, no role | 403 | 403 |
| `LcChecker.Read` | 200 | 403 |
| `LcChecker.Read` + `LcChecker.Admin` | 200 | 200 |

These calls came from a script using browser sign-in with PKCE. Claude Code 2.1.354 also signed in through the browser, connected, and listed the tools.

- **`resource` parameter:** Claude Code sends `resource=<server>/mcp`. Entra accepts it when that exact URL is an Application ID URI of the API app, even if the scope uses `api://lc-checker`. An unregistered URL or an added trailing slash gives `AADSTS9010010`. With v2 tokens set, Graph accepted `http://localhost:8700/mcp` and unverified `https://` hosts, including a `workers.dev` name, as Application ID URIs. Sign-in was run only with the localhost one. A tenant with a stricter URI policy may refuse them.
- **Metadata shim:** Claude Code signs in through it. Pointed straight at Entra's metadata, this version also built a normal PKCE sign-in URL instead of refusing; that sign-in was not completed. The shim stays for clients that follow the spec.
- **Refresh tokens:** clients ask for `offline_access` only if the metadata lists it. The shim used to drop it and now passes it on when the IdP publishes it. Claude Code then requests it; its token refresh was not run.
- **Assignment required:** after it was turned on, Entra kept refreshing the token of a user with no role for the 105 seconds watched. The server's 403 is what kept that user out.

Consent was given by the user on the sign-in page, for that user only.

**Not tested:** the claude.ai connector, tenant-wide admin consent, a public HTTPS host or the Cloudflare Worker with Entra, a tool call made by Claude inside Claude Code, group assignment, a new sign-in by an unassigned user, and the admin center screens.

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
