# Review instructions

If the PR links or contains a spec, answer for each numbered requirement: met / not met / could not see.

Review the diff and anything it can break outside it (callers, docs, quoted numbers). Skip findings CI already checks (`.github/workflows/ci.yml`), upstream skill syncs in `.agents/skills/` and `skills-lock.json` from `JoanDuarte/jdstack`, `ui/package-lock.json`, generated media in `docs/`, and generated `eval/results*.md`.

## Focus areas

- **Framing.** Report wording that reads as a bank verdict or as legal or banking advice.
- **Loosened rules.** Report any change to a rule in `lc_checker/` or expected result in `eval/` (`traps.json`, `hard.json`, `mutations.py`, `bases.json`) that makes a case pass by accepting more, naming the case it unblocked.
- **Eval claims.** Report text that presents synthetic eval numbers as accuracy on real presentations.
- **Production.** Merging deploys nothing; `.github/workflows/deploy.yml` is manual. If a PR changes `wrangler.toml`, `worker/`, `scripts/build_worker.py`, `.github/workflows/deploy.yml`, or secrets, state what needs a person's yes after merge.
- **Remote `/mcp` auth.** Changes to `lc_checker/auth.py`, `api.py`, `mcp.py`, or `remote.py` must keep `/mcp` failing closed without an IdP and when the IdP is unreachable (`docs/mcp-auth.md`).
- **Agent guard.** Changes to `scripts/hooks/` or `.claude/settings.json` must not weaken any merge/production deny rule or the fail-closed wrapper.
