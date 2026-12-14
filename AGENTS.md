North star: show that Joan can check letters of credit with AI, a real problem in physical commodity trading.

Commands (the same as CI): `uvx ruff@0.17.6 check .` · `uvx mypy@2.4.1 lc_checker worker scripts` · `python -m unittest` · `node --test scripts/hooks/guard.check.mjs` · UI: `cd ui && npm ci && npm run lint && npx tsc -b` · Evals (when changing `lc_checker/` or `eval/`): `python eval/run.py`

- The output is review criteria, never legal or banking advice: the bank's examiner decides. Keep that framing in every report, page and doc.
- The eval cases are synthetic and written by the rules' author: never present their numbers as accuracy on real presentations, and never loosen a rule or an expected result to make a case pass.
- `/mcp` fails closed without an identity provider (`MCP_ISSUER` / `MCP_AUDIENCE`); see `docs/mcp-auth.md`.

Workflow:
- Skills live in `.agents/skills/` (`.claude/skills` symlinks there), installed from `JoanDuarte/jdstack` (`skills-lock.json`).
- Route code work through `jdstack` (`/poteto-mode`, `.agents/skills/poteto-mode/SKILL.md`), and end every change in a PR with verification evidence.
- When running inside Orca (`ORCA_CLI_COMMAND`, `ORCA_AGENT_SESSION_ID`, or `ORCA_TERMINAL_HANDLE` set), read `.agents/skills/orca-harness/SKILL.md` (`orca-harness`) once per session on top of the underlying harness adapter.

Production and merge rules:
- Production (`wrangler deploy`, rollback or secrets, the Deploy workflow) needs a person's yes, every time.
- Agents never merge. The person who commissioned the PR (the one the agent works for) merges it in GitHub; no other person reviews or approves.
