#!/usr/bin/env node
// PreToolUse(Bash|mcp__.*): what an agent must never do here. Denies with exit 2 and the reason on stderr.
// Reads the hook JSON on stdin. Unreadable input is denied too.
import { execFileSync } from 'node:child_process';
import { resolve } from 'node:path';

const MAIN = /^(?:main|master)$/;
const MCP_DENY = /deploy|delete|apply|submit|buy|send|trash/i;
// Cloudflare's MCP server (mcp__plugin_cloudflare_cloudflare__*, or mcp__cloudflare__*) can write production through
// tools whose names avoid those words (execute, d1_database_query, worker_put...). There only reads are allowed.
const CLOUDFLARE_SERVER = /cloudflare/i;
const READ_WORDS = new Set(['list', 'get', 'search', 'read', 'describe']);
const WRITE_WORDS = /^(?:put|post|patch|update|create|add|set|write|upload|edit|execute|exec|run|delete|remove|purge|deploy|apply|migrate|rollback|send|trash|submit|buy)$/;
function cloudflareReads(tool) {
  const words = tool.toLowerCase().split(/[^a-z0-9]+/).filter(Boolean);
  const reads = words.some((w) => READ_WORDS.has(w)) || (words.includes('docs') && words.includes('query'));
  return reads && !words.some((w) => WRITE_WORDS.test(w));
}
// git's global options, which come before the subcommand: -C dir, -c k=v, --git-dir x, -p, --no-pager...
const GIT = String.raw`(?:^|[\s/])git((?:\s+(?:-[Cc]\s+\S+|--(?:git-dir|work-tree|namespace|exec-path|config-env)(?:=\S+|\s+\S+)|-[a-zA-Z]+|--[\w-]+(?:=\S+)?))*)\s+`;
// git accepts any unambiguous prefix of a long option: `--no-veri`, `--al`, `--mirr`, `--bra`.
const prefixOf = (full, min) => (t) => t.length >= min && full.startsWith(t);
const SKIPS_HOOKS = prefixOf('--no-verify', 6);
const PUSHES_ALL = [prefixOf('--all', 4), prefixOf('--mirror', 3), prefixOf('--branches', 3)];
const HINT = ' If you only mention this text (a commit message, a PR body, a search), pass it through a file: `git commit -F`, `gh pr create --body-file`.';

// Split a shell line into simple commands; drop quotes, leading env assignments and `sudo`.
export function segments(command) {
  return command
    .replace(/["'`]/g, ' ')
    .split(/&&|\|\||[;|\n&()]/)
    .map((s) => s.trim().replace(/^(?:\w+=\S*\s+)*(?:sudo\s+|command\s+|exec\s+)*/, ''))
    .filter(Boolean);
}

// `git push` arguments: is it forced, and does it land on main/master?
function checkPush(args, branch) {
  const flags = args.filter((a) => a.startsWith('-'));
  const [, ...refspecs] = args.filter((a) => !a.startsWith('-'));
  const forced = refspecs.some((r) => r.startsWith('+')) ||
    flags.some((f) => f === '--force' || /^-[a-zA-Z]*f/.test(f));
  if (forced) return 'No force push from an agent (--force-with-lease is allowed on a non-main branch).';
  if (flags.some((f) => PUSHES_ALL.some((is) => is(f)))) return 'No `git push --all/--mirror/--branches`: it pushes main.';
  const targets = refspecs.length ? refspecs.map((r) => r.replace(/^\+/, '').split(':').pop().replace(/^(?:refs\/)?heads\//, ''))
    : [branch];
  if (targets.some((t) => MAIN.test(t) || ((t === 'HEAD' || t === '@') && MAIN.test(branch)))) {
    return 'Never push to main/master: open a pull request from a branch.';
  }
  return null;
}

function rule(raw, cwd, branchOf) {
  // A command split over lines with a trailing backslash is one command; `\git` runs git without aliases.
  const command = raw.replace(/\\\r?\n/g, ' ').replace(/(^|[\s;&|(])\\(?=[a-zA-Z])/g, '$1');
  if (command.replace(/["'`=]/g, ' ').split(/\s+/).some(SKIPS_HOOKS)) return 'Do not skip git hooks (--no-verify).';
  // `git -c core.hooksPath=...` or `git config core.hooksPath ...` points git at other hooks (or none).
  if (/\bcore\.hookspath\b/i.test(command)) return 'Do not skip git hooks (core.hooksPath).';
  // GraphQL merges, on the whole line: segments() would cut the query at its first `(`. A query read from a file is unseen.
  if (/(?:^|[\s/])gh\s[\s\S]*\bapi\s[\s\S]*\bgraphql\b/.test(command) &&
      /mergePullRequest|AutoMerge|mergeBranch|=@|--input\b/i.test(command)) {
    return 'Production: merging through `gh api graphql` (or a query read from a file) needs a person\'s yes, every time.';
  }
  let dir = cwd;
  for (const seg of segments(command)) {
    // Follow `cd <dir>` so a later push is judged in the repo it runs in.
    const cd = seg.match(/^cd\s+(\S+)/);
    if (cd) dir = resolve(dir, cd[1].replace(/^~(?=\/|$)/, process.env.HOME ?? '~'));
    // `git commit -n` is the short form of the flag above (on push, -n means dry run).
    if (new RegExp(`${GIT}(?:.*\\s)?commit\\s+(?:.*\\s)?-[a-zA-Z]*n[a-zA-Z]*(?:\\s|$)`).test(seg)) return 'Do not skip git hooks (git commit -n).';
    if (/(?:^|[\s/])wrangler(?:@\S*)?\s+(?:.*\s)?(?:deploy|publish|secret|delete|rollback)\b/.test(seg)) {
      return 'Production: `wrangler deploy/publish/secret/delete/rollback` needs a person\'s yes, every time.';
    }
    // GitHub: the Deploy workflow (workflow_dispatch), its secrets and variables, branch protection, and merging into main.
    // `(?:.*\s)?` lets flags such as `-R o/r` sit between the two words.
    if (/(?:^|[\s/])gh\s+(?:.*\s)?(?:workflow\s+(?:.*\s)?run|run\s+(?:.*\s)?rerun|(?:secret|variable)\s+(?:.*\s)?(?:set|delete|remove)|pr\s+(?:.*\s)?merge)\b/.test(seg) ||
        /(?:^|[\s/])gh\s+(?:.*\s)?api\s(?=.*\/(?:dispatches|merges?|rerun(?:-failed-jobs)?|secrets|variables|protection)\b)/.test(seg)) {
      return 'Production: running the Deploy workflow, changing GitHub secrets or variables, or merging a pull request needs a person\'s yes, every time.';
    }
    if (/(?:^|[\s/])wrangler(?:@\S*)?\s+(?:.*\s)?d1\s+(?:migrations\s+apply|execute)\b(?=.*\s--remote\b)/.test(seg)) {
      return 'Production: `wrangler d1 ... --remote` writes the production database and needs a person\'s yes, every time.';
    }
    if (/(?:^|[\s/])wrangler(?:@\S*)?\s+(?:.*\s)?(?:kv(?::\w+)?|r2)\s(?=.*\s--remote\b)/.test(seg)) {
      return 'Production: `wrangler kv/r2 ... --remote` touches production storage and needs a person\'s yes, every time.';
    }
    if (/(?:^|[\s/])(?:(?:npm|pnpm|yarn|bun)(?:\s+-\S+)*(?:\s+(?:run|run-script|rum|urn))?|node(?:\s+-\S+)*\s+--run(?==))(?:\s+-\S+)*[\s=]+(?:deploy|cron:deploy)\b/.test(seg) ||
        /(?:^|[\s/])(?:npm|pnpm|yarn|bun)\s(?:.*\s)?(?:run|run-script|rum|urn)\s+(?:.*\s)?(?:deploy|cron:deploy)(?:\s|$)/.test(seg) ||
        /(?:^|[\s/])node(?:\s+-\S+)*\s+--run\s+(?:-\S+\s+)*(?:deploy|cron:deploy)\b/.test(seg)) {
      return 'Production: `npm run deploy` / `cron:deploy` runs wrangler deploy and needs a person\'s yes, every time.';
    }
    const push = seg.match(new RegExp(`${GIT}push\\b(.*)$`));
    if (push) {
      const target = push[1].match(/-C\s+(\S+)/);
      const reason = checkPush(push[2].split(/\s+/).filter(Boolean), branchOf(target ? resolve(dir, target[1]) : dir));
      if (reason) return reason;
    }
  }
  return null;
}

// branchOf(dir) gives the branch checked out in dir (tests pass a fake one).
export function decide(input, branchOf = currentBranch) {
  const tool = input.tool_name ?? '';
  if (tool.startsWith('mcp__')) {
    const [, server = '', ...rest] = tool.split('__');
    const name = rest.join('__');
    if (CLOUDFLARE_SERVER.test(server)) {
      return cloudflareReads(name) ? null : `Cloudflare MCP tool ${tool} is not a read (list, get, search, read, describe, docs): writes to Cloudflare need a person's yes.`;
    }
    return MCP_DENY.test(name) ? `MCP tool ${tool} can deploy, delete, apply, submit, buy, send or trash: that needs a person's yes.` : null;
  }
  if (tool !== 'Bash') return null;
  const reason = rule(input.tool_input?.command ?? '', input.cwd || process.cwd(), branchOf);
  return reason && reason + HINT;
}

function currentBranch(cwd) {
  try {
    return execFileSync('git', ['symbolic-ref', '--short', 'HEAD'], { cwd, encoding: 'utf8' }).trim();
  } catch {
    return '';
  }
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
