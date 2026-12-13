# KIT

Which base version each flow skill was copied from, and every change made on purpose to its base text (the text above `## This repo`). No session loads this file; the comparison script in the base repo reads it.

- Base: column holds the base version and the hash that `node scripts/compare.mjs --kit` prints in the base repo at copy time. Update it when you take a new base.
- Variant reason: empty while the text above `## This repo` equals the base. When you change that text on purpose, say why in one line.
- Each skill's `evals/` is the base's copy, kept so the folder matches the base. Its graders match `agent-kit:<skill>`, which exists only in the base repo, where the skills load as the `agent-kit` plugin: do not run them in a copy (every `fires-*` grader would fail and every `quiet-*` grader would pass whatever happened). A skill marked Same inherits the base's result; a Noted variant has none until the base takes the change.

| Skill | Base | Variant reason |
|---|---|---|
| change-flow | 0.2.1 a8f3d52a2417 | |
| where-it-goes | 0.2.1 5cffa1e8aba9 | |
| write-agent-piece | 0.2.1 30a13fd2e17d | |
| agent-text-audit | 0.2.1 befa0a715fe5 | |
