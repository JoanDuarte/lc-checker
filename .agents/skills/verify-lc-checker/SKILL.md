---
name: verify-lc-checker
description: "Verify lc-checker end to end across its local web UI (via Orca Browser), JSON HTTP API, CLI, and MCP servers without calling external paid AI APIs or touching production. Use after changing lc_checker/, ui/, worker/, or examples/."
---

# Verify lc-checker

This skill launches an isolated local `lc_checker.web` server, checks its health, drives the real web UI through Orca Browser and the CLI, HTTP API, and stdio MCP through shell commands, captures surviving proof artifacts, and tears down only the server and browser tabs it created.

Resolve the Orca CLI binary once per session and substitute it for `ORCA` below: use `$ORCA_CLI_COMMAND` when set, else `orca`.

## Launch

1. Rebuild the static UI first if you changed files under `ui/`:
	```sh
	cd ui && npm run build && cd ..
	```
2. Create separate directories for server state and surviving proof artifacts:
	```sh
	RUN_ID="$(date +%Y%m%d-%H%M%S)-$$"
	STATE_DIR="/tmp/verify-lc-checker-state-${RUN_ID}"
	EVIDENCE_DIR="/tmp/verify-lc-checker-evidence-${RUN_ID}"
	mkdir -p "$EVIDENCE_DIR"
	```
3. Start an isolated local server on a free loopback port with external AI and IdP environment variables unset (`AI_GATEWAY_API_KEY`, `MCP_ISSUER`, `MCP_AUDIENCE`, `PUBLIC_URL`):
	```sh
	SERVER_JSON="$(.agents/skills/verify-lc-checker/scripts/verify-server.sh start --state-dir "$STATE_DIR")"
	URL="$(python3 -c 'import json,sys; print(json.loads(sys.argv[1])["url"])' "$SERVER_JSON")"
	```
	The helper waits until `/healthz` returns `{"ok": true}`, `/api/sample` returns the sample LC and documents, and `/` serves the built React app (`<div id="root">`).
4. Open a dedicated Orca browser tab for this run and record its `browserPageId`:
	```sh
	TAB_JSON="$("$ORCA_CLI_COMMAND" tab create --url "$URL" --json)"
	PAGE_ID="$(python3 -c 'import json,sys; print(json.loads(sys.argv[1])["result"]["browserPageId"])' "$TAB_JSON")"
	"$ORCA_CLI_COMMAND" wait --page "$PAGE_ID" --text "LC Checker" --json
	```
	Two verification runs can execute concurrently without conflict because each uses its own loopback port, `$STATE_DIR`, `$EVIDENCE_DIR`, and `--page "$PAGE_ID"`. Never drive an instance or tab started outside this run.

## Doctor

Run this read-only check before driving features or whenever anything looks wrong:

```sh
.agents/skills/verify-lc-checker/scripts/verify-server.sh doctor --state-dir "$STATE_DIR"
```

Doctor exits `0` and prints JSON with `"ok": true` only when:

- The recorded PID is alive and running `lc_checker.web`.
- `GET /healthz` returns `200` with `{"ok": true}`.
- `GET /api/sample` returns `200` with `lc` and `docs`.
- `GET /` returns `200` with `<div id="root">`.
- `POST /mcp` fails closed with HTTP `503` (no `MCP_ISSUER` or `MCP_AUDIENCE` set).
- `git rev-parse --short HEAD` matches the revision recorded at launch.

## Drive

Read [`features/README.md`](features/README.md) first, then follow each feature recipe in `features/`:

- [`features/presentation-check.md`](features/presentation-check.md): sample presentation check, cost table, severity filters, document provenance modal, custom file upload, and clear flow.
- [`features/amendments-mt707.md`](features/amendments-mt707.md): MT707 amendment order (accepted, pending, rejected), Art. 10(f) warning, pending impact banner, and new risk detection in web UI and CLI.
- [`features/draft-review.md`](features/draft-review.md): Draft review tab, sample draft + sales contract review, SWIFT amendment wording, review-criteria disclaimer, and CLI parity.
- [`features/cli-and-api.md`](features/cli-and-api.md): CLI presentation and review commands, HTTP API `/api/check` and `/api/review`, malformed/deep-JSON rejection, fail-closed `/mcp`, and stdio MCP JSON-RPC tools.

Core Orca Browser driving commands (always pass `--page "$PAGE_ID"`):

- Inspect interactive controls and refs: `"$ORCA_CLI_COMMAND" snapshot --page "$PAGE_ID" --interactive --json`
- Inspect full accessibility tree and page text: `"$ORCA_CLI_COMMAND" snapshot --page "$PAGE_ID" --json`
- Click a button, tab, or document row by ref: `"$ORCA_CLI_COMMAND" click --page "$PAGE_ID" --element @eN --json`
- Upload local `.txt` files via a drop-zone button or file input: `"$ORCA_CLI_COMMAND" upload --page "$PAGE_ID" --element @eN --files /abs/path/file1.txt,/abs/path/file2.txt --json`
- Wait for UI state changes: `"$ORCA_CLI_COMMAND" wait --page "$PAGE_ID" --text "<expected text>" --json`
- Check for browser errors and failed HTTP calls: `"$ORCA_CLI_COMMAND" console --page "$PAGE_ID" --limit 50 --json` and `"$ORCA_CLI_COMMAND" network --page "$PAGE_ID" --limit 50 --json`

## Evidence

Save every proof artifact under `$EVIDENCE_DIR` (never inside `$STATE_DIR`, so cleanup never removes proof):

- **Web UI features:** save the Orca screenshot path copied into `$EVIDENCE_DIR/<feature>.png`, the full accessibility snapshot in `$EVIDENCE_DIR/<feature>.snapshot.json`, and console/network captures confirming zero uncaught console errors and `200` responses on `/api/*`.
- **CLI, HTTP API, and stdio MCP features:** save the exact command, stdout, stderr, HTTP status or exit code in `$EVIDENCE_DIR/<feature>.txt` or `.json`.
- **Proof standards:** exercise the real user controls (buttons, tabs, file upload, CLI flags, HTTP endpoints, JSON-RPC stdin/stdout), never internal setters or test-only hooks. Capture both the action and the resulting state. Never call external paid AI providers (`AI_GATEWAY_API_KEY` stays unset and CLI runs pass `--no-llm`). Never send requests to `lc-checker.joanduarte.workers.dev` or run `wrangler deploy`.

Copy an Orca screenshot into `$EVIDENCE_DIR`:

```sh
SHOT_PATH="$("$ORCA_CLI_COMMAND" screenshot --page "$PAGE_ID" --json | python3 -c 'import json,sys; d=json.load(sys.stdin)["result"]; print(d.get("path") or d.get("filePath") or d["screenshotPath"])')"
cp "$SHOT_PATH" "$EVIDENCE_DIR/<name>.png"
```

## Cleanup

Run cleanup at the end of every run, including failed runs, so no server process or browser tab is stranded:

```sh
"$ORCA_CLI_COMMAND" tab close --page "$PAGE_ID" --json || true
.agents/skills/verify-lc-checker/scripts/verify-server.sh stop --state-dir "$STATE_DIR"
```

`verify-server.sh stop` kills only the exact PID recorded in `$STATE_DIR/server.json` after verifying its command line contains `lc_checker.web`, and deletes only `$STATE_DIR`. Never kill Python processes by name.

After cleanup, verify that proof files still exist:

```sh
ls -la "$EVIDENCE_DIR"
```

## Helpers

- `.agents/skills/verify-lc-checker/scripts/verify-server.sh`: executable bash script with three subcommands:
  - `start [--state-dir <dir>] [--port <port>]` launches an isolated rules-only `lc_checker.web` server, waits for `/healthz`, `/api/sample`, and `/`, and prints server metadata JSON.
  - `doctor --state-dir <dir>` runs the read-only health, UI, `/mcp` 503, PID, and git-revision checks.
  - `stop --state-dir <dir>` terminates only the tracked server PID and removes `$STATE_DIR`.
