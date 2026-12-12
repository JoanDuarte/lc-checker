#!/usr/bin/env node
// PreToolUse(Bash): local commands that reach production, and merging a PR. wrangler is logged in on the machine, so these
// would deploy, and they have too many spellings for a deny rule. Denies with exit 2 and the reason on stderr.
// Reads the hook JSON on stdin. Unreadable input is denied too. Ported from grain-lineups (PR #11), trimmed to this repo.

const HINT = ' If you only mention this text (a commit message, a PR body, a search), pass it through a file: `git commit -F`, `gh pr create --body-file`.';

// Split a shell line into simple commands; drop quotes, leading env assignments and `sudo`.
export function segments(command) {
  return command
    .replace(/["'`]/g, ' ')
    .split(/&&|\|\||[;|\n&()]/)
    .map((s) => s.trim().replace(/^(?:\w+=\S*\s+)*(?:sudo\s+|command\s+|exec\s+)*/, ''))
    .filter(Boolean);
}

function rule(raw) {
  // A command split over lines with a trailing backslash is one command; a leading backslash skips aliases.
  const command = raw.replace(/\\\r?\n/g, ' ').replace(/(^|[\s;&|(])\\(?=[a-zA-Z])/g, '$1');
  for (const seg of segments(command)) {
    // Covers `versions deploy`, `versions secret put`, `triggers deploy` too. Rollback is this repo's only restore.
    if (/(?:^|[\s/])wrangler(?:@\S*)?\s+(?:.*\s)?(?:deploy|publish|secret|delete|rollback)\b/.test(seg)) {
      return 'Production: `wrangler deploy/publish/secret/delete/rollback` needs a person\'s yes, every time.';
    }
    // The Deploy workflow (workflow_dispatch): starting or re-running it deploys.
    if (/(?:^|[\s/])gh\s+(?:.*\s)?(?:workflow\s+(?:.*\s)?run|run\s+(?:.*\s)?rerun)\b/.test(seg) ||
        /(?:^|[\s/])gh\s+(?:.*\s)?api\b.*\/(?:dispatches|rerun(?:-failed-jobs)?)\b/.test(seg)) {
      return 'Production: starting or re-running a GitHub workflow (Deploy) is a person\'s act in GitHub.';
    }
    // Merging: `gh pr merge`, or the API (REST pulls/<n>/merge, GraphQL mergePullRequest / enablePullRequestAutoMerge).
    // Flags, with or without a value, may sit before or after `pr` (`gh pr -R o/r merge`, `gh --repo=o/r pr merge`).
    if (/(?:^|[\s/])gh\s+(?:-\S+(?:\s+[^-\s]\S*)?\s+)*pr\s+(?:-\S+(?:\s+[^-\s]\S*)?\s+)*merge\b/.test(seg) ||
        /(?:^|[\s/])gh\s+(?:.*\s)?api\b.*(?:pulls\/[^/\s]+\/merge\b|mergePullRequest|enablePullRequestAutoMerge)/i.test(seg) ||
        /(?:^|[\s/])curl\b.*api\.github\.com\/repos\/.*\/pulls\/[^/\s]+\/merge\b/.test(seg)) {
      return 'Agents never merge: a person merges in GitHub.';
    }
  }
  return null;
}

// Any tool that carries a shell command (Bash, Monitor) is checked; the hook matcher decides which tools reach here.
export function decide(input) {
  const command = input.tool_input?.command;
  if (typeof command !== 'string') return null;
  const reason = rule(command);
  return reason && reason + HINT;
}

// Run unless imported. `!== false`, not a path comparison: a path with a space or a symlink must never skip the check.
if (import.meta.main !== false) {
  let raw = '';
  for await (const chunk of process.stdin) raw += chunk;
  let input;
  try {
    input = JSON.parse(raw);
  } catch {
    process.stderr.write('guard.mjs: could not read the hook input, so the tool call is refused.\n');
    process.exit(2);
  }
  const reason = decide(input);
  if (reason) {
    process.stderr.write(`Blocked by scripts/hooks/guard.mjs: ${reason}\n`);
    process.exit(2);
  }
  process.exit(0);
}
