# CLI, HTTP API, and MCP

CLI, HTTP API, and MCP expose the presentation check, MT707 amendment application, and draft review engines outside the web UI, enforce fail-closed authentication on remote `/mcp`, and reject malformed or deeply nested JSON payloads.

## Sub-features

- `cli-presentation` checks both a discrepant (`examples/lead-silver-ore`, exit `1`) and a compliant (`examples/copper-fob-bulk`, exit `0`) presentation from the terminal.
- `api-check-review` serves `/healthz`, `/api/sample`, `POST /api/check`, and `POST /api/review` on the local server.
- `api-hardening` rejects deeply nested JSON (`> 16` levels) with HTTP `400` and refuses `POST /mcp` with HTTP `503` when `MCP_ISSUER` and `MCP_AUDIENCE` are unset.
- `mcp-stdio` answers `initialize`, `tools/list`, and `tools/call` (`check_presentation`, `review_lc_draft`, `apply_amendments`) over stdin/stdout JSON-RPC.

## How to get to it (user POV)

- Run `python3 -m lc_checker <folder> --no-llm [--json]` or `python3 -m lc_checker review <folder> [--json]`.
- Send HTTP requests to `$URL/healthz`, `$URL/api/sample`, `$URL/api/check`, `$URL/api/review`, and `$URL/mcp`.
- Pipe JSON-RPC 2.0 lines into `python3 -m lc_checker.mcp`.

## Driving it with shell and curl

Preconditions:

- Local server is running at `$URL` and `verify-server.sh doctor --state-dir "$STATE_DIR"` reports `"ok": true`.
- `AI_GATEWAY_API_KEY`, `MCP_ISSUER`, and `MCP_AUDIENCE` are unset in the environment.

- **CLI discrepant and compliant runs.** Run:
	```sh
	env -u AI_GATEWAY_API_KEY python3 -m lc_checker examples/lead-silver-ore --no-llm --json > "$EVIDENCE_DIR/cli-discrepant.json" ; rc_bad=$?
	env -u AI_GATEWAY_API_KEY python3 -m lc_checker examples/copper-fob-bulk --no-llm --json > "$EVIDENCE_DIR/cli-compliant.json" ; rc_ok=$?
	printf "discrepant_exit=%s\ncompliant_exit=%s\n" "$rc_bad" "$rc_ok" > "$EVIDENCE_DIR/cli-exits.txt"
	```
	Confirm `discrepant_exit=1` with `verdict == "DISCREPANT"` (`4` discrepancies) and `compliant_exit=0` with `verdict == "COMPLIANT"` (`0` discrepancies, `19` passed).
- **HTTP API check and review.** Run:
	```sh
	curl -fsS "$URL/api/sample" -o "$EVIDENCE_DIR/api-sample.json"
	python3 -c 'import json,sys; s=json.load(open(sys.argv[1])); json.dump({"lc": s["lc"]["content"], "docs": s["docs"]}, open(sys.argv[2], "w"))' "$EVIDENCE_DIR/api-sample.json" "$EVIDENCE_DIR/api-check-req.json"
	curl -fsS -X POST "$URL/api/check" -H "Content-Type: application/json" --data @"$EVIDENCE_DIR/api-check-req.json" -o "$EVIDENCE_DIR/api-check-resp.json"
	python3 -c 'import json,sys; s=json.load(open(sys.argv[1])); json.dump({"draft": s["draft"]["content"], "contract": s["contract"]["content"]}, open(sys.argv[2], "w"))' "$EVIDENCE_DIR/api-sample.json" "$EVIDENCE_DIR/api-review-req.json"
	curl -fsS -X POST "$URL/api/review" -H "Content-Type: application/json" --data @"$EVIDENCE_DIR/api-review-req.json" -o "$EVIDENCE_DIR/api-review-resp.json"
	```
	Confirm `/api/check` returns `verdict == "DISCREPANT"` (`4` discrepancies) and `/api/review` returns `verdict == "DO NOT ACCEPT AS DRAFTED"` (`6` amend).
- **HTTP hardening and fail-closed `/mcp`.** Run:
	```sh
	deep_status="$(curl -s -o "$EVIDENCE_DIR/api-deep-resp.json" -w '%{http_code}' -X POST "$URL/api/check" -H "Content-Type: application/json" --data "$(python3 -c 'print("["*25 + "]"*25)')")"
	mcp_status="$(curl -s -o "$EVIDENCE_DIR/api-mcp-resp.json" -w '%{http_code}' -X POST "$URL/mcp" -H "Content-Type: application/json" --data '{}')"
	printf "deep_json_http=%s\nmcp_no_idp_http=%s\n" "$deep_status" "$mcp_status" > "$EVIDENCE_DIR/api-hardening.txt"
	```
	Confirm `deep_json_http=400` (with error naming deep nesting) and `mcp_no_idp_http=503`.
- **Stdio MCP JSON-RPC.** Run a Python driver that spawns `python3 -m lc_checker.mcp` with `AI_GATEWAY_API_KEY` unset, sends `initialize`, `tools/list`, and `tools/call` for `review_lc_draft`, `apply_amendments`, and `check_presentation`, and saves responses to `"$EVIDENCE_DIR/mcp-stdio.json"`. Confirm all three tool names appear in `tools/list`, every `tools/call` returns `isError: false`, `review_lc_draft` reports `DO NOT ACCEPT AS DRAFTED`, `apply_amendments` reports `has_pending: true`, and `check_presentation` reports `DISCREPANT`.

## Gotchas

- `python3 -m lc_checker.web` checks `self.path == "/mcp"` before `/api/*`; a query string on `/mcp` is only stripped on `do_GET`, while `do_POST` matches exact `/mcp`. Always POST to `/mcp` with no query string.
- Never pass `MCP_ISSUER` or `MCP_AUDIENCE` pointing to an external IdP during offline verification; use `tests/test_remote.py` or `scripts/dev_idp.py` when testing authenticated OAuth flows locally.
