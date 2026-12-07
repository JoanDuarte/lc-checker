# Demo video script (~60 s)

Record the screen first, then Joan records the voice over it. The voice-over is about 125 words, which fits 60 s at a calm pace (about 2.3 words per second). Format: 1280×800, browser plus one terminal shot. Say "synthetic sample" once. Call it a pre-check; don't claim it replaces the bank's examiner.

| Time | Screen (record this) | Voice-over (read this) |
|---|---|---|
| 0:00–0:10 | Demo page open, empty (`npx wrangler dev` or the deployed link) | "Under a letter of credit, the bank pays only if every document matches. Many first presentations don't." |
| 0:10–0:18 | Click **Load sample case**; the MT700 and 7 documents appear in the left column | "Here's a synthetic sample: lead/silver ore, Durban to Shanghai, CIF. The MT700 and seven shipping documents." |
| 0:18–0:22 | Click **Check documents**; the red banner appears | "One click runs fourteen UCP 600 checks." |
| 0:22–0:41 | Slow scroll through the 4 red cards, pausing on each | "Four discrepancies. Presented on day 25 of a 21-day window. The bill of lading discharges at Tianjin, not Shanghai. The invoice paraphrases the goods description. And insurance falls short of the 110% Article 28 requires. Each one comes with the article and the fix." |
| 0:41–0:48 | Tick **Show passed checks**; green cards appear | "Passed checks are shown too. Anything it can't verify is marked 'not checked', never silently passed." |
| 0:48–0:54 | Cut to a terminal: `python3 -m lc_checker examples/lead-silver-ore` (or play `docs/cli-demo.gif`) | "The same engine runs from the command line, so it can sit inside an ops workflow." |
| 0:54–1:00 | Back to the red banner, or an end card: "lc-checker · Joan Duarte" | "Fix the documents before the bank sees them. Not after." |

## Recording tips

- Ready-made footage: `docs/demo.mp4` covers the web flow and `docs/cli-demo.gif` the terminal. Regenerate both with `uv run --with playwright python scripts/record_demo.py`.
- Zoom the browser to 110–125% so the cards read on a phone.
- Record the screen with no sound, then time the voice to the table above. Cut the pauses rather than speeding up the speech.
