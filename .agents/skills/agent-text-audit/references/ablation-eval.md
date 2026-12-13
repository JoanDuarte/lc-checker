# Ablation eval (blind)

The same real tasks, run with the agent text and without it (or without one section),
several runs each, graded blind.

1. **Tasks**: 1-2 real merged PRs with tests. Build each run's repo as the commit before
   the fix, with the PR's test held out, so code and text match. Pick at least one task
   the text addresses (copy, i18n, a cross-file rule); a task no text addresses is a
   control, and a null result there means "not tested".
2. **Conditions**: A = all current text; B = domain text only (no process sections);
   C = candidate minimal text. The commits differ only in agent text. 3 runs each,
   interleaved.
3. **Isolation**: fresh single-commit repo with no remote; no provider keys in the
   environment; headless agent with project settings only, no MCP servers, no session
   persistence; deny network, deploy and commit commands; the same prompt footer for
   all. Do not use a run mode that skips hooks, skills and instructions: it skips
   exactly what is being tested. Check the first run's init event to confirm what
   loaded. Run a pilot first and estimate cost; agree a call cap with the owner before
   the full run.
4. **Pre-register** the pass criteria and the pruning rule in a file before the first
   run. With 3 runs, only a 2-of-3 gap or a gap of at least 1 point in the blind grade
   counts; ties go to the shorter text.
5. **Grade**: objective first (held-out test, the repo's checks, task-specific greps),
   then a judge of a different model scores anonymized diffs (agent-text paths
   stripped) on correctness, completeness, scope and conventions, with "unknown" as an
   allowed verdict.
6. **Measure**: pass rate, blind grade, which agent-text files were actually opened
   (auto-loaded files count as loaded, not opened), turns, tokens, cost, wall time.
