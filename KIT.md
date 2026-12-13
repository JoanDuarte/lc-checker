# KIT

Which base version each flow skill was copied from, and every change made on purpose to its base text (the text above `## This repo`). No session loads this file; the comparison script in the base repo reads it.

- The Base column holds the base version and the hash that `node scripts/compare.mjs --kit` prints in the base repo at copy time. Update it when you take a new base.
- The Variant reason column is empty while the text above `## This repo` equals the base. When you change that text on purpose, say why in one line.

The kit skills' `evals/` (`.agents/skills/{change-flow,where-it-goes,write-agent-piece,agent-text-audit}/evals/`) are copies kept for the drift check: their graders match `agent-kit:<skill>`, which only exists in the agent-kit base repo, where the skills load as a plugin. Do not run them here: every `fires-*` grader would fail and every `quiet-*` grader would pass whatever the agent does. They run in agent-kit; a copy marked Same in `compare.mjs` inherits the base's result.

| Skill | Base | Variant reason |
|---|---|---|
| change-flow | 0.1.0 cd3af2216f86 | Sections 6 and 7: `/code-review --comment` posts nothing on a clean PR, so a clean review is one PR comment `Clean review: no findings on <sha>` by the reviewer itself. |
| where-it-goes | 0.1.0 5cffa1e8aba9 | |
| write-agent-piece | 0.1.0 30a13fd2e17d | |
| agent-text-audit | 0.1.0 befa0a715fe5 | |
