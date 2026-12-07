# Demo video script (60–90 s)

Audience: trade finance / operations at a physical commodity trader. Format: screen recording with voice-over, 1280×800, terminal + browser. Target length about 85 s.

| Time | On screen | Voice-over |
|---|---|---|
| 0:00–0:10 | Title card: "lc-checker: catch LC discrepancies before the bank does" | "Under a letter of credit we get paid only if the documents match. Many first presentations don't, and each discrepancy costs fees and days." |
| 0:10–0:20 | `examples/lead-silver-ore/` in the file tree: the MT700 plus 7 documents | "A synthetic case: 125 tonnes of lead/silver ore, Durban to Shanghai, CIF. The MT700 plus seven documents." |
| 0:20–0:35 | Terminal: type `lc-checker examples/lead-silver-ore`, output appears (see `docs/cli-demo.gif`) | "One command reads the credit and the documents and runs fourteen UCP 600 checks." |
| 0:35–0:55 | Highlight each of the 4 red findings in turn | "It finds four discrepancies. Presented on day 25 against a 21-day window. The B/L discharges at Tianjin, not Shanghai. The invoice paraphrases the goods description. And insurance only covers the amount drawn, well short of the 110% of CIF value that Article 28 requires. Each one comes with the article and the fix." |
| 0:55–1:05 | Browser: `lc-checker-web` → Load sample case → Check documents → red verdict banner | "The same engine runs behind a small web page, so the ops desk can drop in files without a terminal." |
| 1:05–1:15 | Tick "Show passed checks", scroll | "Passed checks are listed too. Any check it can't run is marked 'not checked', so a missing field never passes silently." |
| 1:15–1:25 | README "Optional: extraction with Claude" section | "With an API key, Claude reads PDFs and flags description conflicts for review. The pass/fail rules on dates, amounts and ports stay deterministic and auditable." |
| 1:25–1:28 | End card: repo name + "Built by Joan Duarte" | (silence or a one-line close) |

## Recording notes

- Record in a dark terminal with `NO_COLOR` unset so the severities show in colour, at a font size of 16 pt or more.
- Pre-recorded assets: `docs/cli-demo.gif` (CLI), `docs/demo.mp4` (web flow), `docs/web-report.png`. Regenerate with `uv run --with playwright python scripts/record_demo.py`.
- Say "synthetic sample" once on camera. Every party in the case is fictional.
- Don't claim it replaces the bank's examiner. Call it a pre-check.
