---
description: Behavior test for write-agent-piece, graded with and without the plugin.
tags: [behavior]
runs: 1
max_turns: 4
allowed_tools: [Skill, Read, Glob, Grep]
---
Set up the agent instruction files for this new repo so Claude Code and other agent tools read the same instructions, and say where the repo's skills go. Give the exact file paths and the content of any file that is only a pointer. Answer in text only; do not create files.
