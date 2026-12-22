Goal: show Joan can check letters of credit with AI for physical commodity trading.

Run `.github/workflows/ci.yml` checks locally. After changing `lc_checker/` or `eval/`, run `python eval/run.py`.

## Guardrails

- **Review criteria, not advice.** The bank's examiner decides; avoid wording that reads as a bank verdict.
- **Synthetic evals.** Never present eval numbers as real-world accuracy or loosen rules or expected results to pass.
- **Workflow.** Route code work through `.agents/skills/poteto-mode/SKILL.md`, read `.agents/skills/orca-harness/SKILL.md` in Orca, and end changes in a verified PR.
- **Production and merge.** Production (`wrangler deploy`, rollback, secrets, Deploy workflow) needs a person's yes. Agents never merge; the commissioning person merges in GitHub.

## Enforced rules

| Rule | Enforcer |
|---|---|
| Lint, types, unit tests, UI, Worker, Docker | `.github/workflows/ci.yml` |
| Rule count (`20`) sync | `tests/test_hardening.py::RuleCount` |
| Eval sync, live doc numbers, no hardcoded test counts | `tests/test_eval.py::Evaluation` |
| Eval floor: all-case precision and recall, case count | `tests/test_eval.py` |
| AI-read values: at most `REVIEW` | `tests/test_ai_read.py`, `tests/test_ai_traps.py` |
| `DISCLAIMER`, framing, no false attribution | `tests/test_invariants.py::FramingInvariants` |
| Doc links, anchors, no HTML comments | `tests/test_invariants.py::DocLinkInvariants` |
| Fail-closed `/mcp` and OIDC checks | `tests/test_remote.py`, `tests/test_hardening.py` |
| Merge/deploy/hook deny rules | `.claude/settings.json`, `scripts/hooks/guard.mjs` |
