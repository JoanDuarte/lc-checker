---
description: Behavior test for where-it-goes, graded with and without the plugin.
tags: [behavior]
runs: 1
max_turns: 4
allowed_tools: [Skill, Read, Glob, Grep]
---
This repo has a database connector whose tool mcp__db__execute_sql can write to production. Agents must never run writes through it. Give the one piece that enforces this, with the exact text to add. Answer in text only; do not change files.
