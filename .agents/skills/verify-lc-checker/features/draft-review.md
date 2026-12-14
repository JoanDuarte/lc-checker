# Draft review

Draft review lets a seller check a draft MT700 letter of credit (optionally paired with a sales contract) before accepting it, returning a verdict (`DO NOT ACCEPT AS DRAFTED`, `NEGOTIATE`, or `ACCEPTABLE`), categorized risks (`amend`, `negotiate`, `note`), SWIFT amendment wording to request, and the review-criteria disclaimer.

## Sub-features

- `draft-web-sample` opens the **Draft review** tab, loads the sample draft and sales contract, and renders `Do not accept as drafted` with 6 amend, 5 negotiate, and 3 notes.
- `draft-amendment-text` displays concrete `Ask for:` SWIFT amendment text on actionable risks and the review-criteria disclaimer.
- `draft-cli-parity` runs `python3 -m lc_checker review examples/lead-silver-ore-draft --json` and matches the web UI verdict and counts.

## How to get to it (user POV)

- Click the **Draft review** tab in the top header, then click **Load sample draft**.
- Or drop a draft MT700 in **1. Draft MT700** (and optionally a contract in **2. Sales contract (optional)**), then click **Review draft**.
- From a terminal, run `python3 -m lc_checker review examples/lead-silver-ore-draft [--json]`.

## Driving it with orca browser

Preconditions:

- Local server is running and `verify-server.sh doctor --state-dir "$STATE_DIR"` reports `"ok": true`.
- Browser tab `$PAGE_ID` is open at `$URL`.

- **Switch to Draft review tab.** Snapshot interactively with `"$ORCA_CLI_COMMAND" snapshot --page "$PAGE_ID" --interactive --json`, locate tab `"Draft review"`, and run `"$ORCA_CLI_COMMAND" click --page "$PAGE_ID" --element <ref> --json`. Run `"$ORCA_CLI_COMMAND" wait --page "$PAGE_ID" --text "Load sample draft" --json`.
- **Load sample draft.** Snapshot interactively, find button `"Load sample draft"`, and run `"$ORCA_CLI_COMMAND" click --page "$PAGE_ID" --element <ref> --json`. Wait with `"$ORCA_CLI_COMMAND" wait --page "$PAGE_ID" --text "Do not accept as drafted: ask for these amendments" --json`.
- **Verify risks and framing.** Save `"$ORCA_CLI_COMMAND" snapshot --page "$PAGE_ID" --json > "$EVIDENCE_DIR/draft-review.snapshot.json"` and confirm:
  - Summary reads `6 to amend · 5 to negotiate · 3 notes · checked against the sales contract`.
  - Soft-clause risk `A document depends on the buyer` (`46A · A1 applicant-document`) appears with an `Ask for:` SWIFT amendment block.
  - Disclaimer states the output is review criteria, not legal or banking advice.
- **Capture web proof.** Copy `"$ORCA_CLI_COMMAND" screenshot --page "$PAGE_ID" --json` to `"$EVIDENCE_DIR/draft-review.png"`.
- **Verify CLI parity.** Run:
	```sh
	env -u AI_GATEWAY_API_KEY python3 -m lc_checker review examples/lead-silver-ore-draft --json > "$EVIDENCE_DIR/draft-review-cli.json" ; echo "exit=$?" > "$EVIDENCE_DIR/draft-review-cli.exit"
	```
	Confirm exit code `1`, `verdict == "DO NOT ACCEPT AS DRAFTED"`, `counts == {"amend": 6, "negotiate": 5, "note": 3}`, and `contract is True`.

## Gotchas

- `lc-checker review` returns exit code `1` for both `DO NOT ACCEPT AS DRAFTED` and `NEGOTIATE`, and exit code `0` only for `ACCEPTABLE`. Do not treat exit code `1` on the sample draft as a crash.
- Keep `AI_GATEWAY_API_KEY` unset; draft review is purely rules-based and never needs a model key.
