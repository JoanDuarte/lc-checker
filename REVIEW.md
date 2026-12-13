# Review instructions

If the PR links or contains a spec, answer for each numbered requirement: met / not met / could not see.

Review the PR's diff, kit skill files in `.agents/skills/` included, and anything the diff can break outside it: callers, docs, and numbers quoted elsewhere. A kit base update (`KIT.md` moves a skill to a newer base version with no Variant reason, and the skill's text changes to match) is not a finding.

## This repo

lc-checker checks letters of credit against their documents with rules (`lc_checker/`), an optional model extraction, a web UI (`ui/`) and a Cloudflare Worker (`worker/`). CI already runs ruff, mypy, the unit tests, the guard test, UI lint and types, the Worker dry run and the Docker image: do not report what those catch.

Look at:

- **Framing.** Every report, page and doc presents the output as review criteria, never legal or banking advice: the bank's examiner decides. Report any wording that reads as a verdict on the bank's behalf.
- **Loosened rules.** A change to a rule in `lc_checker/` or to an expected result in `eval/` (`traps.json`, `hard.json`, `mutations.py`, `bases.json`) that makes a case pass by accepting more: report it, with the case it unblocked.
- **Eval numbers.** They come from synthetic cases written by the rules' author. Report any text that presents them as accuracy on real presentations, and any change to `eval/results.md` that leaves the numbers in `README.md` or `docs/engineering.md` behind.
- **Production.** Merging deploys nothing; the Deploy workflow is run by hand. A PR that changes `wrangler.toml`, `worker/`, `scripts/build_worker.py` (it builds the Worker bundle on deploy), `.github/workflows/deploy.yml` or secrets: say what will need a person's yes after merge.
- **The public demo and `/mcp`.** A change to `lc_checker/auth.py`, `api.py`, `mcp.py` or `remote.py` must keep `/mcp` refusing without an identity provider and never fall open when the provider can't be reached; see `docs/mcp-auth.md`.
- **Agent guard.** A change to `scripts/hooks/` or `.claude/settings.json` must not weaken a deny (merge, production) or the fail-closed wrapper.

Do not report: style the linters accept, `ui/package-lock.json`, generated media in `docs/`, `eval/results.md` and `eval/results-pdf.md` as such (they are generated).
