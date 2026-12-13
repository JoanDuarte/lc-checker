---
description: Behavior test for agent-text-audit, graded with and without the plugin.
tags: [behavior]
runs: 1
max_turns: 4
allowed_tools: [Skill, Read, Glob, Grep]
---
Our AGENTS.md has this line: 'Always run npm run lint before committing; never commit code with lint errors.' The repo has CI on GitHub. What should we do with this line? Answer in text only; do not change files.
