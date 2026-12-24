# lc-checker

Goal: show Joan can check letters of credit with AI for physical commodity trading.

Run the checks in `.github/workflows/ci.yml`. After changing `lc_checker/` or `eval/`, also run `python eval/run.py`.

Code changes follow jdstack's `poteto-mode`. If `~/.agents/skills/poteto-mode/SKILL.md` is missing or has no `orca-harness` beside it, stop and give the person this command: `npx -y skills add JoanDuarte/jdstack -s '*' -a claude-code -a codex -a antigravity -g -y`.

- The output is review criteria, never advice. The bank's examiner decides, so no wording may read as a bank verdict.
- Eval numbers come from synthetic cases. Never present them as real-world accuracy, and never loosen a rule or an expected result to make a case pass.
- `/mcp` fails closed without an identity provider, and when it cannot fetch the provider's signing keys (`docs/mcp-auth.md`).
- Merging deploys nothing. Production is the Cloudflare Worker. `wrangler deploy`, `rollback`, `secret` and `delete` change it, and so does the Deploy workflow (`docs/deploy.md`).
