# Demo video script (~60 s)

Record the screen first, then Joan records the voice over it. The voice-over is about 140 words, which fits 60 s at a steady pace. Format: 1280×800, browser plus one terminal shot. Say "synthetic sample" once. Call it a pre-check and review criteria, not advice; don't claim it replaces the bank's examiner.

Open https://lc-checker.joanduarte.workers.dev (the live demo) at 1280×800, plus a terminal in the repo for the optional CLI shot.

| Time | Screen (record this) | Voice-over (read this) |
|---|---|---|
| 0:00–0:08 | App open on **Draft review**, click **Load sample draft**; the red banner appears | "Before a trader accepts a letter of credit, the draft decides whether they can ever get paid." |
| 0:08–0:18 | Slow scroll through the first Amend cards (countersigned certificate, vessel by amendment, 7-day window) | "This synthetic draft makes payment depend on the buyer's signature and on a vessel the buyer nominates later. Each risk comes with the amendment to ask for." |
| 0:18–0:24 | Switch to **Presentation check**, click **Load sample case**; the red banner appears | "After shipment, it checks the documents against the credit: twenty UCP 600 rules." |
| 0:24–0:38 | Pause on the cost table, then scroll the 4 red cards | "Four discrepancies: stale documents, the wrong port, a paraphrased invoice, insurance under 110%. Presenting as-is costs about seven hundred dollars and gives the buyer an option to refuse. Each card says who re-issues the document and how long it takes." |
| 0:38–0:46 | Click **02_bill_of_lading.txt**; the document opens with the port line in red | "Every value is traced to the line it came from. With PDFs, the AI quotes the page, and anything it can't verify is marked." |
| 0:46–0:54 | **Clear**, then **Sample with amendments**; scroll the MT707 log in the left card | "Amendments apply in order. A pending one is shown with what accepting it would change." |
| 0:54–1:00 | Back to the verdict, or an end card: "lc-checker · Joan Duarte" | "Fix the credit before you accept it, and the documents before the bank sees them." |

## Recording tips

- Ready-made footage: `docs/demo.mp4` is the 70-second narrated walkthrough (voice: Joan Duarte's AI voice clone), `docs/gif-*.gif` are the per-feature clips in the README, and `docs/cli-demo.gif` is the terminal. Regenerate the CLI GIF and the screenshots with `uv run --with playwright python scripts/record_demo.py`.
- Zoom the browser to 110–125% so the cards read on a phone.
- Record the screen with no sound, then time the voice to the table above. Cut the pauses rather than speeding up the speech.
