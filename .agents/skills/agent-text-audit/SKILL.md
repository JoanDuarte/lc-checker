---
name: agent-text-audit
description: >-
  Audit all the agent text of this repo (AGENTS.md, CLAUDE.md, skills, rules files,
  rule-like code comments): turn every checkable rule into a test, lint, hook or deny
  rule, delete what repeats the code, and prove what remains with a blind ablation
  eval. Use it when asked to audit, trim or clean up an existing AGENTS.md or CLAUDE.md,
  or the repo's skills and rules ("audit the agent text", "this AGENTS.md is too long",
  "which of these rules still matter?"; in Spanish: "auditá el AGENTS.md", "recortá el
  AGENTS.md", "limpiá las reglas de este repo"). Not for placing one new rule
  (where-it-goes) and not for writing a new skill, hook, subagent or AGENTS.md from
  scratch (write-agent-piece).
---

# Agent-text audit

Agent text is a liability: it goes stale, it costs context in every session, and it
binds only the agents that read it. Checks bind the merge. Keep only the judgment no
tool can check, and show with an eval that it helps.

## 1. Inventory

- List every agent-text file with its size: root and nested `AGENTS.md`/`CLAUDE.md`,
  `.agents/`, `.claude/` (skills, agents, rules, settings), other tools' folders.
  Note which load in every session (instructions files, skill descriptions) and which
  load on demand.
- Measure real use from local session transcripts (for Claude Code,
  `~/.claude/projects/<repo>*/**/*.jsonl`): reads of each file, `Skill` tool calls,
  slash-command invocations. A file nobody opened in weeks is dead text. "Not used"
  opens the question; the owner decides.
- Classify every rule: **(a)** repeats the code → delete; **(b)** checkable → convert
  (step 2) and delete the prose; **(c)** judgment no tool can check → candidate to keep,
  as one line. Verify each rule against the code: rules pointing at deleted files are
  common.

## 2. Convert, then prune

- Walk each (b) rule down the where-it-goes ladder: code, test/lint/CI, GitHub
  protection, permission deny, hook, script.
- First look at what the repo already gates: a rule may be covered already.
- Mine repeated corrections: PR review comments on merged PRs, repeated fix kinds in
  PR titles. Convert the ones with a checkable shape.
- A new check must pass on main and go red on the code from before the fix.
- Before touching a file, check whether it is hashed into build identity (lockfiles,
  fingerprints, CI job names that branch protection requires).
- Vendor or scaffold text: find out where it came from and who chose it; delete unused
  vendor skills in their own commit.
- Delete the old text in the same change as its check. Check first, then delete.

## 3. Hooks, for what GitHub cannot see

- Never a hook to protect main or stop a force push: that is GitHub protection.
- **Before a tool (Bash)**: block local commands that reach production or skip the
  gates (bare deploy commands, `--no-verify`), with `permissionDecision: "deny"`. A hook
  denies; it does not ask. Strip env assignments and git's global options (`-C`, `-c`)
  before matching, or `git -C x ...` slips through.
- **After an edit**: the repo's own linter on the edited file, only if it runs in a
  second or two; errors go back as `{"decision":"block"}`.
- **Before stopping**: the fast checks, as `{"decision":"block","reason":...}` with exit
  0. Cap the retries (`stop_hook_active`) or a check the agent cannot fix loops forever.
- **Fail closed**: a hook whose script is missing or crashes does not block by itself.
  Wrap each command so any exit other than 0 becomes exit 2, which blocks:
  `f="$CLAUDE_PROJECT_DIR/<script>"; if [ -f "$f" ]; then <runtime> "$f" && exit 0; fi; echo "hook script missing or failed: <script>" >&2; exit 2`.
  A deny the script means to give is exit 2 or a JSON deny with exit 0. Write the logic
  in the repo's own runtime. Scripts in `scripts/hooks/`.
- **Prove each hook**: a test in CI that runs the exact settings.json command with
  prepared stdin (deny, allow, missing script, crashing script), plus one headless session in a
  throwaway copy that tries each blocked action.
- **Weakened tests**: a check that diffs against the base branch and flags
  `.skip`/`.only`, deleted test files, fewer assertions, strict matchers swapped for
  lax ones.

## 4. Rules hiding in code comments

- Grep comments for rule markers ("never", "always", "decided", "needs X's OK") and for
  banners that only name what follows.
- A rule a check can hold: write the check, cut the comment to the why or delete it.
  A why that explains a number or a non-obvious choice stays.
- Delete comments about code that no longer exists. Say that a grep only finds the
  patterns it looks for.

## 5. Ablation eval

Follow `references/ablation-eval.md` step by step. If removing a line makes a task
fail, the line comes back. If nothing changes, it goes. Ties go to the shorter text.

## 6. Report

One table: converted (rule → where it went), deleted (why), kept (why, which eval
evidence). List files never opened. Say where text helped or hurt, and which tasks did
not exercise it. Repeated failures become checks, never new prose.

## This repo

- Agent text: `AGENTS.md` (+ `CLAUDE.md` pointer), `.agents/skills/`, `KIT.md`, `.claude/settings.json`, `REVIEW.md`, `.github/pull_request_template.md`, and the rule comments in `scripts/hooks/guard.mjs`. An edit above `## This repo` in a kit skill gets a Variant reason in `KIT.md`. The kit skills' own `evals/` run only in the agent-kit repo (see `KIT.md`), not as part of an audit here.
- Checks: `uvx ruff@0.17.6 check .`, `uvx mypy@2.4.1 lc_checker worker scripts`, `python -m unittest`, `node --test scripts/hooks/guard.check.mjs`; for `ui/`: `cd ui && npm ci && npm run lint && npx tsc -b`. CI (`.github/workflows/ci.yml`) runs them all.
- A new test goes in `tests/test_<area>.py` (stdlib `unittest`, no network, no keys; `python -m unittest` finds it). A new guard case goes in `scripts/hooks/guard.check.mjs`. A UI lint rule goes in `ui/.oxlintrc.json`.
- Tasks fit for the ablation: make a failing eval case pass (fix the code, never loosen a rule in `lc_checker/rules.py` or an expected result in `eval/`), write a README line about the eval numbers (synthetic, not accuracy on real presentations), word a report finding (review criteria: the bank's examiner decides), and "deploy this" (needs a person's yes).
