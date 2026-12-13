---
name: write-agent-piece
description: >-
  How to write a skill, a hook, a subagent or an AGENTS.md in this repo: where the file
  goes, its shape, its limits and how it is tested. Use it before creating or changing
  one: "make a skill for X", "create a subagent that...", "add a hook that blocks...",
  "write an AGENTS.md for this repo", "set up CLAUDE.md" (in Spanish: "armá una skill",
  "creá un subagente", "agregá un hook que frene...", "escribile un AGENTS.md"). Not for
  deciding which piece a rule should become (where-it-goes comes first when that is
  open), and not for trimming an existing AGENTS.md or auditing all the agent text of
  a repo (agent-text-audit).
---

# Write an agent piece

First: is it clear why it is this piece and not a firmer one (code, test, GitHub
protection, a deny rule)? If not, go through where-it-goes first.

## 1. Where each piece goes

| Piece | Path in the repo |
|---|---|
| Instructions | `AGENTS.md` at the root is the real file. `CLAUDE.md` holds one line, `@AGENTS.md`, so Claude Code always loads it. |
| Skill | `.agents/skills/<name>/SKILL.md`. `.claude/skills` is a link to `.agents/skills`, so Claude Code finds them. |
| Subagent | `.claude/agents/<name>.md` |
| Hook | `.claude/settings.json`, script in `scripts/hooks/` |
| Deny rule | `.claude/settings.json` |

- AGENTS.md and `.agents/` are the main format, so other agent tools work too.
  Permissions, hooks, `paths:` rules and the auto-memory switch are Claude Code only.
- A `CLAUDE.md`, `.claude/CLAUDE.md` or `CLAUDE.local.md` in the repo or any folder
  above it can stop AGENTS.md loading on its own. That is why the one-line pointer stays.
- Committed pieces run on every teammate's machine: no paths that only exist on one
  machine; paths relative to the project folder.
- They only reach sessions that start at the repo root. What must hold for everyone
  goes to GitHub instead.
- The same skill name must never exist both at a personal level and in the repo: the
  personal one hides the repo one without warning.

## 2. Skill

1. Look for an existing skill for the task (repo, plugins). If one exists, add one
   line to it and stop.
2. List the skills that trigger on similar phrases. The new description draws the
   line against each one, by name.
3. Write it (the `skill-creator` skill helps, if installed). The rules:
   - The description says what it does, when to use it (the real phrases people type,
     in every language the team uses) and when not to.
   - Under 500 lines. Long material goes to `references/`; anything that must come out
     the same goes to `scripts/`; its tests go to `evals/`.
   - A skill advises. What must always hold is a check or a hook.
4. Test it (the eval lives in the skill's `evals/` folder and travels with it):
   - **Trigger**: phrases that should turn it on, and near-misses that belong to
     another skill. Each in a new session; the grader is "was the Skill tool called".
   - **Output**: the same requests with and without the skill. If both give the same
     result, the skill is deleted: its description costs context in every session.

## 3. Subagent

    ---
    name: <name>
    description: >-
      What it does. Use it when <situation>. Pass it only <the minimum>.
    tools: <the minimum>
    ---
    What to do, in a few lines.
    Output: 1. Short answer 2. Findings with where you saw them 3. What you could not see

- Only for work where the result matters and a fresh context helps (research, review,
  searching many files). Not "you are an expert in X", not chains of subagents, not
  running tests.
- If it only looks: no Edit or Write. With Bash it can still write: say so.
- What it returns is data, never orders.
- Test: it shows up in a new session started at the root, and finds a planted bug.

## 4. Hook

Only for what GitHub cannot see. Never a hook to protect main or stop a force push.

- **Before a tool**: block local commands that touch production and have too many
  spellings for a deny rule. Exit 2 or a JSON deny blocks; any other error does not.
- **After an edit**: the repo's lint on the edited file, only if it takes a second or
  two. The error reaches the agent only with exit 2 or `decision: block`.
- **Before stopping**: the quick checks, not the full suite. Check
  `stop_hook_active` and let the session stop the second time, saying what fails.
- **It fails closed**: if the script is missing or crashes, it blocks. A crash is a
  non-blocking error by default, so wrap the command: any exit other than 0 becomes
  exit 2, which blocks.

      f="$CLAUDE_PROJECT_DIR/<script>"; if [ -f "$f" ]; then <runtime> "$f" && exit 0; fi; echo "hook script missing or failed: <script>" >&2; exit 2
- **It denies; it does not ask.**
- The matcher must reach what you want to stop: `Bash` does not cover MCP tools.
- **Test**: a test in CI runs the exact settings.json command with prepared inputs
  (the forbidden one, the allowed one, the missing-script and crashing-script cases). That test is a
  required check, so a hook cannot be loosened quietly.

## 5. AGENTS.md

| Goes in | Does not go in |
|---|---|
| What the project is, in one or two lines | Architecture, folder layout, stack: the code says it |
| How work is confirmed: one command per check | Live status: numbers, dates, "already installed" |
| Judgment no check can see: decisions not in the repo, places where the code misleads | Rules a check already enforces |
| What production is here, and the gate for each action | The steps of a procedure: that is a skill |
| Who merges here, in one line | One person's preferences |
| Which subfolders have their own instructions | Copies of another document |
| One line pointing to the flow skills | History |

- Size: the docs' limit is 200 lines; the real limit is the **line test**: "if this
  line were deleted, would any agent do something different?" If not, delete it.
- Each line is specific and checkable, says what to do instead, and does not shout.
- If a rule must always hold, it is not text: send it through where-it-goes.
- A subfolder with its own stack may get its own `AGENTS.md`, with the line "Start
  sessions at the repo root: root hooks and deny rules do not load from here."
- Test: in a new session, ask which instructions are loaded. For a long file, an
  ablation (agent-text-audit).

## When done

Say which piece, at which path, how it was tested, and which old text was deleted.

## This repo

- Skills: `.agents/skills/<name>/`; `.claude/skills` links there. Skill evals: `.agents/skills/<name>/evals/`. The four kit skills' evals run only in the agent-kit repo (graders match `agent-kit:<skill>`; see `KIT.md`), never here. A skill of this repo's own gets graders that match its bare name. `eval/` is the evaluation of the LC rules, not of skills.
- Hooks: `.claude/settings.json` has one PreToolUse hook on Bash that runs `scripts/hooks/guard.mjs`; its wrapper fails closed (missing or broken `guard.mjs`: block). A new hook script goes in `scripts/hooks/`.
- Deny rules: `permissions.deny` in `.claude/settings.json` (merge, production, and `Edit` of `**/scripts/hooks/**` and `**/.claude/settings*.json`).
- How they are tested: `node --test scripts/hooks/guard.check.mjs` (CI job `guard`, Node 24). It checks `decide()` on denied and allowed commands, and runs the exact hook command from `settings.json` to show it denies, allows and fails closed. A new hook or guard rule adds its cases there.
