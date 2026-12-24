# MT707 amendments

MT707 amendments lets a user apply SWIFT MT707 amendments in sequence order (UCP 600 Art. 10) to an MT700 credit, view accepted, pending, and rejected status badges, see Art. 10(f) warnings on deemed-acceptance clauses, preview what accepting a pending amendment would resolve, and spot new soft-clause risks introduced by an amendment.

## Sub-features

- `amend-web-sample` loads the sample credit with three MT707 amendments in the web UI and shows the amendment log, Art. 10(f) warning, pending-impact callout, and new risk.
- `amend-port-shift` verifies that accepted amendment #1 moves Field 44F to Tianjin Xingang (clearing the bill of lading port discrepancy and flagging the insurance certificate port).
- `amend-cli-parity` runs the same presentation and amendments folder from the CLI and matches the web UI counts and warnings.

## How to get to it (user POV)

- On the **Presentation check** tab landing form, click **Sample with amendments**.
- Or drop an MT700 in **1. Letter of credit**, MT707 files in **2. Amendments (optional)**, and documents in **3. Documents**, then click **Check documents**.
- From a terminal, run `python3 -m lc_checker examples/lead-silver-ore --amend examples/lead-silver-ore-amendments --no-llm --json`.

## Driving it with orca browser

Preconditions:

- Local server is running and `verify-server.sh doctor --state-dir "$STATE_DIR"` reports `"ok": true`.
- Browser tab `$PAGE_ID` is on the **Presentation check** landing form (click **Clear** first if a previous report is open).

- **Load sample with amendments.** Take an interactive snapshot with `"$ORCA_CLI_COMMAND" snapshot --page "$PAGE_ID" --interactive --json`, locate button `"Sample with amendments"`, and run `"$ORCA_CLI_COMMAND" click --page "$PAGE_ID" --element <ref> --json`. Wait with `"$ORCA_CLI_COMMAND" wait --page "$PAGE_ID" --text "Amendments (MT707)" --json`.
- **Verify applied credit and amendment log.** Save `"$ORCA_CLI_COMMAND" snapshot --page "$PAGE_ID" --json > "$EVIDENCE_DIR/amendments-web.snapshot.json"` and confirm the snapshot includes:
  - Heading `Durban → Tianjin Xingang` and description `MT700 with the accepted MT707s applied`.
  - Amendment `#1` marked `Accepted` changing `31D` to `261215` and `44F` to `PORT OF TIANJIN XINGANG, CHINA`.
  - Amendment `#2` marked `Pending` changing `48` to `30 DAYS` and adding a buyer-countersigned quality certificate in `47A`.
  - Amendment `#3` marked `Rejected` plus warning `Amendment 3 says it is deemed accepted unless rejected: that provision is disregarded (UCP 600 Art. 10(f)).`.
  - Pending impact box showing `1 discrepancy resolved (Cover letter), 1 introduced (Certificate of quality)`: the pending 47A clause asks for the applicant's signature and the certificate shows none.
  - New risk `A document depends on the buyer` (`pending amendments`, `47A`).
  - Document list showing `02_bill_of_lading.txt` as `ok` and `06_insurance_certificate.txt` with `2` discrepancies.
- **Capture web proof.** Copy `"$ORCA_CLI_COMMAND" screenshot --page "$PAGE_ID" --json` to `"$EVIDENCE_DIR/amendments-web.png"`. Click `"Clear"` to return to the landing form.
- **Verify CLI parity.** Run:
	```sh
	env -u AI_GATEWAY_API_KEY python3 -m lc_checker examples/lead-silver-ore --amend examples/lead-silver-ore-amendments --no-llm --json > "$EVIDENCE_DIR/amendments-cli.json" ; echo "exit=$?" > "$EVIDENCE_DIR/amendments-cli.exit"
	```
	Confirm exit code `1` (`DISCREPANT`), `counts.discrepancy == 4`, `amendments.warnings` length `1`, `amendments.if_pending_accepted.counts.discrepancy == 4`, and `amendments.new_risks[0].id == "A1 applicant-document"`.

## Gotchas

- In the CLI, `--amend` accepts `nargs="+"` (one or more paths). Put the presentation path BEFORE `--amend`, or argparse consumes the presentation path as an amendment file and exits with `the following arguments are required: paths`.
- Accepted amendment #1 moves 44F to Tianjin Xingang, which fixes the bill of lading discrepancy but makes the insurance certificate (`Shanghai, China`) discrepant, so the in-force discrepancy count stays 4. The pending amendment resolves the cover letter and adds the missing signature on the certificate of quality, so its count is 4 too.
