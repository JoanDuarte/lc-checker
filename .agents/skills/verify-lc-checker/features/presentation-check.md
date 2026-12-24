# Presentation check

Presentation check lets a user load an MT700 letter of credit and shipping documents in the web UI, inspect discrepancies, review the as-is vs fix-first cost table, trace any value back to its source line in a document modal, filter findings by severity, upload a custom presentation, and clear back to the form.

## Sub-features

- `pres-sample` loads the preloaded lead/silver ore presentation and displays the `DISCREPANT` verdict with 4 discrepancies and the cost table.
- `pres-filters` switches between `Discrepancies`, `To review`, and `Passed` findings lists. `Not checked` appears only when a finding has that severity (load the sample without the cover letter to see it).
- `pres-provenance` opens a document modal and highlights the flagged source line with its UCP 600 reference.
- `pres-rerun-clear` re-runs the active presentation and clears back to the upload form.
- `pres-custom-upload` uploads a custom presentation with no discrepancy (`examples/copper-fob-bulk/`) and displays the `REVIEW` verdict, because its 46A asks for a signed invoice.

## How to get to it (user POV)

- Open the app root URL (defaults to the **Presentation check** tab) and click **Load sample case**.
- Drop or pick files in **1. Letter of credit** and **3. Documents**, then click **Check documents**.
- In the report view, click a document row under **Documents** to open the provenance modal, click **Discrepancies** / **To review** / **Passed** to filter findings, click **Check again** to re-run, or click **Clear** to reset.

## Driving it with orca browser

Preconditions:

- Local server is running and `verify-server.sh doctor --state-dir "$STATE_DIR"` reports `"ok": true`.
- Browser tab `$PAGE_ID` is open at `$URL` on the **Presentation check** tab showing **Load sample case**.

- **Load sample case.** Take an interactive snapshot with `"$ORCA_CLI_COMMAND" snapshot --page "$PAGE_ID" --interactive --json`, find the ref for button `"Load sample case"`, and run `"$ORCA_CLI_COMMAND" click --page "$PAGE_ID" --element <ref> --json` followed by `"$ORCA_CLI_COMMAND" wait --page "$PAGE_ID" --text "This presentation has discrepancies a bank could refuse" --json`. Heading reads `Durban → Shanghai`, verdict shows `4 discrepancies · 1 to review · 16 checks passed`, cost table shows `Present as-is` (`USD 737.15`) and `Fix first` (`USD 1,210.72`), and the disclaimer reads `Review criteria, not legal or banking advice`.
- **Capture sample report proof.** Save `"$ORCA_CLI_COMMAND" snapshot --page "$PAGE_ID" --json > "$EVIDENCE_DIR/presentation-sample.snapshot.json"` and copy `"$ORCA_CLI_COMMAND" screenshot --page "$PAGE_ID" --json` to `"$EVIDENCE_DIR/presentation-sample.png"`.
- **Switch severity filters.** Snapshot interactively, click button `"Passed 16"`, and snapshot the page. Confirm 16 `Passed` article cards appear (`- StaticText "Passed"`). Click `"To review 0"` and wait for `"Nothing here."`. Click `"Discrepancies 4"` to return to discrepancies.
- **Inspect document provenance modal.** Snapshot interactively, find button `"B/L 02_bill_of_lading.txt 1"`, and click it. Run `"$ORCA_CLI_COMMAND" wait --page "$PAGE_ID" --text "every value the checks used, and where it came from" --json`. Verify the dialog shows `Bill of lading`, `port_of_discharge`, `UCP 600 Art. 20(a)(iii); 44F`, and line `Port of discharge: Tianjin Xingang, China`. Save snapshot to `"$EVIDENCE_DIR/presentation-provenance.snapshot.json"` and copy screenshot to `"$EVIDENCE_DIR/presentation-provenance.png"`. Close the modal with `"$ORCA_CLI_COMMAND" keypress --page "$PAGE_ID" --key Escape --json`.
- **Re-run and clear.** Snapshot interactively, click `"Check again"`, and verify the report stays `This presentation has discrepancies a bank could refuse`. Click `"Clear"` and run `"$ORCA_CLI_COMMAND" wait --page "$PAGE_ID" --text "Load sample case" --json`. The landing form returns with `"Check documents"` disabled.
- **Upload a custom case with no discrepancy.** Snapshot interactively and locate the two drop-zone buttons `"Drop the MT700 .txt from SWIFT, or choose a file"` and `"Drop the presentation Invoice, B/L, certificates, packing list, insurance, cover letter (.txt, .pdf)"`. Upload `examples/copper-fob-bulk/00_mt700.txt` to the MT700 drop-zone button using `"$ORCA_CLI_COMMAND" upload --page "$PAGE_ID" --element <mt700-ref> --files "$PWD/examples/copper-fob-bulk/00_mt700.txt" --json`, and upload the five documents (`01_commercial_invoice.txt` through `05_cover_letter.txt`, comma-separated absolute paths) to the presentation drop-zone button. Snapshot interactively, verify `"Check documents"` is enabled, click it, and run `"$ORCA_CLI_COMMAND" wait --page "$PAGE_ID" --text "To review: wording the rules could not settle" --json`. Verify `0 discrepancies · 1 to review · 19 checks passed` and save screenshot to `"$EVIDENCE_DIR/presentation-review.png"`. Click `"Clear"` to return to baseline.
- **Check console and network.** Run `"$ORCA_CLI_COMMAND" console --page "$PAGE_ID" --limit 50 --json > "$EVIDENCE_DIR/presentation-console.json"` and `"$ORCA_CLI_COMMAND" network --page "$PAGE_ID" --limit 50 --json > "$EVIDENCE_DIR/presentation-network.json"`. Confirm zero console errors and HTTP `200` on `/api/sample` and `/api/check`.

## Gotchas

- `FileDrop` renders a hidden `<input type="file">` behind a visible `<button type="button">`. Target the drop-zone button ref (or the hidden file input via CSS selector) with `orca upload`, and pass absolute file paths.
- PDFs in `examples/lead-silver-ore-pdf/` require `AI_GATEWAY_API_KEY`; in rules-only verification mode they are skipped with a note rather than extracted. Use `.txt` fixtures so no external AI calls occur.
- Always re-snapshot after clicking **Load sample case** or **Clear** because every DOM ref (`@eN`) changes across views.
