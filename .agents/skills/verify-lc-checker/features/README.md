# lc-checker verification map

This directory is the maintained source for verifying the user-facing behavior of lc-checker. Read this index before driving the app, then use the matching feature file as the recipe.

## Baseline preconditions

- Start an isolated local server with `.agents/skills/verify-lc-checker/scripts/verify-server.sh start --state-dir "$STATE_DIR"` so `AI_GATEWAY_API_KEY`, `MCP_ISSUER`, and `MCP_AUDIENCE` are unset.
- Store proof artifacts in `$EVIDENCE_DIR` (separate from `$STATE_DIR`).
- Open a dedicated Orca browser tab with `"$ORCA_CLI_COMMAND" tab create --url "$URL" --json` and pass `--page "$PAGE_ID"` to every browser call.
- Run `.agents/skills/verify-lc-checker/scripts/verify-server.sh doctor --state-dir "$STATE_DIR"` and require `"ok": true`.
- Never drive an instance not started by this verification run and never target production (`lc-checker.joanduarte.workers.dev`).

## Driving conventions

- Start every web UI recipe from the landing state of the target tab unless its preconditions say otherwise.
- Re-run `"$ORCA_CLI_COMMAND" snapshot --page "$PAGE_ID" --interactive --json` after each state transition and pick refs by accessible role and name rather than guessing ref numbers.
- Use `orca wait --page "$PAGE_ID" --text ...` instead of bare sleeps after actions that call `/api/*`.
- Run CLI commands with `env -u AI_GATEWAY_API_KEY` and `--no-llm` so external AI APIs are never called.
- Close the browser tab and run `verify-server.sh stop --state-dir "$STATE_DIR"` on exit without removing `$EVIDENCE_DIR`.

## Proof and skip reporting

- Capture both the user action and the resulting state, not only the final screen.
- Web UI proof includes a full accessibility snapshot, a copied PNG screenshot in `$EVIDENCE_DIR`, and clean `console` and `network` checks.
- CLI, HTTP API, and stdio MCP proof includes the exact command, stdout, stderr, and exit or HTTP status code.
- Record the feature ID and entry point used with every artifact.
- Report any unreachable path with the attempted command and unmet precondition. Never report a skipped entry point as verified through another path.

## Feature entry contract

Each feature file starts with an H1 title and one paragraph describing the user-visible behavior. It then uses four H2 sections in this order.

1. `Sub-features` lists short IDs with one line for each behavior.
2. `How to get to it (user POV)` lists every user entry point.
3. `Driving it with <harness>` starts with `Preconditions:` and pairs each user action with an exact command and observable result.
4. `Gotchas` lists traps that can waste or invalidate a verification run.

## Features

- [Presentation check](./presentation-check.md) covers loading the sample case, cost table, severity filters, document provenance trace modal, custom compliant file upload, and clearing back to the form.
- [MT707 amendments](./amendments-mt707.md) covers applying accepted, pending, and rejected MT707 amendments in sequence across the web UI and CLI.
- [Draft review](./draft-review.md) covers reviewing a draft MT700 against a sales contract in the web UI and CLI, including SWIFT amendment text and review-criteria framing.
- [CLI, HTTP API, and MCP](./cli-and-api.md) covers CLI exit codes, `/api/check` and `/api/review`, malformed/deep-JSON rejection, fail-closed `/mcp` (503), and stdio MCP tools.
