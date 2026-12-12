// node --test scripts/hooks/guard.check.mjs (CI job "Agent guard (hook test)"). Needs Node 24+ (import.meta.main).
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { cpSync, mkdtempSync, readFileSync, rmSync, symlinkSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { decide } from './guard.mjs';

const bash = (command, cwd = '/repo') => ({ tool_name: 'Bash', tool_input: { command }, cwd });

test('denied', () => {
  const cases = [
    'npx wrangler deploy',
    'npx -y wrangler@4 deploy',
    'wrangler deploy --dry-run --outdir /tmp/bundle',
    'npx wrangler versions deploy 1a2b@100% -y',
    'npx wrangler triggers deploy',
    'wrangler publish',
    'npx wrangler delete',
    'npx wrangler secret put MCP_ISSUER',
    'npx wrangler versions secret put MCP_AUDIENCE',
    'npx wrangler rollback',
    'npx wrangler rollback 1a2b3c --message x',
    'bash -c "npx wrangler deploy"',
    'env X=1 npx wrangler deploy',
    'python -m unittest && npx wrangler deploy',
    'npx wrangler \\\n  deploy',
    '\\wrangler deploy',
    'gh workflow run deploy.yml',
    'gh workflow run Deploy --ref main',
    'gh -R JoanDuarte/lc-checker workflow run deploy.yml',
    'gh run rerun 123',
    'gh api -X POST repos/JoanDuarte/lc-checker/actions/workflows/deploy.yml/dispatches -f ref=main',
    'gh api -X POST repos/JoanDuarte/lc-checker/actions/runs/1/rerun',
    'gh pr merge 6 --squash',
    'gh pr merge',
    'cd sub && gh pr merge 6',
    'gh -R JoanDuarte/lc-checker pr merge 6',
    'gh pr -R JoanDuarte/lc-checker merge 6',
    'gh pr --repo JoanDuarte/lc-checker merge 6 --squash',
    'gh pr --repo=JoanDuarte/lc-checker merge 6',
    'gh --repo=JoanDuarte/lc-checker pr merge 6',
    'gh --repo JoanDuarte/lc-checker pr merge 6',
    // Any call to the merge endpoint, whatever the method spelling.
    'gh api -X PUT repos/JoanDuarte/lc-checker/pulls/6/merge',
    'gh api --method=PUT /repos/JoanDuarte/lc-checker/pulls/6/merge -f merge_method=squash',
    'gh api repos/{owner}/{repo}/pulls/6/merge -X PUT',
    'gh api graphql -f query="mutation { mergePullRequest(input: {pullRequestId: \\"x\\"}) { clientMutationId } }"',
    'gh api graphql -f query=@q.graphql -F x=enablePullRequestAutoMerge',
    'curl -X PUT -H "Authorization: token $T" https://api.github.com/repos/JoanDuarte/lc-checker/pulls/6/merge',
  ];
  for (const command of cases) assert.ok(decide(bash(command)), `should deny: ${command}`);
  // Monitor runs shell commands too, and the Bash matcher reaches it.
  assert.ok(decide({ tool_name: 'Monitor', tool_input: { command: 'npx wrangler deploy' } }), 'should deny through Monitor');
  assert.match(decide(bash('npx wrangler deploy')), /--body-file/, 'deny message carries the hint');
});

test('allowed', () => {
  const cases = [
    'git status',
    'git push -u origin feature',
    'npx wrangler deployments list',
    'npx wrangler versions list',
    'npx wrangler dev',
    'npx wrangler whoami',
    'python -m unittest',
    'uvx ruff@0.17.6 check .',
    'gh workflow list',
    'gh run list --workflow Deploy',
    'gh run view 123 --log',
    'gh pr view 6 --json mergeable,mergeStateStatus',
    'gh pr list --state merged',
    'gh pr -R JoanDuarte/lc-checker view 6 --json mergeable',
    'gh pr create --title "Fix the merge of clauses" --body-file body.md',
    'gh api repos/JoanDuarte/lc-checker/pulls/6',
  ];
  for (const command of cases) assert.equal(decide(bash(command)), null, `should allow: ${command}`);
  assert.equal(decide({ tool_name: 'Read', tool_input: {} }), null);
});

// The exact hook command from .claude/settings.json, from a checkout whose path has a space, directly and through a
// symlink; and it fails closed when the script is missing or broken.
test('the hook command denies, allows, and fails closed', () => {
  const root = mkdtempSync(join(tmpdir(), 'guard check '));
  const hook = JSON.parse(readFileSync(new URL('../../.claude/settings.json', import.meta.url), 'utf8'))
    .hooks.PreToolUse[0].hooks[0].command;
  const run = (dir, command) => spawnSync('bash', ['-c', hook],
    { input: JSON.stringify(bash(command, dir)), encoding: 'utf8', env: { ...process.env, CLAUDE_PROJECT_DIR: dir } });
  try {
    const repo = join(root, 'repo with space');
    cpSync(new URL('.', import.meta.url).pathname, join(repo, 'scripts/hooks'), { recursive: true });
    symlinkSync(repo, join(root, 'link'));
    for (const dir of [repo, join(root, 'link')]) {
      const denied = run(dir, 'npx wrangler rollback');
      assert.equal(denied.status, 2, `deny from ${dir}: ${denied.stderr}`);
      assert.match(denied.stderr, /Blocked by scripts\/hooks\/guard\.mjs/);
      assert.equal(run(dir, 'git status').status, 0, `allow from ${dir}`);
    }
    assert.equal(run(join(root, 'missing'), 'git status').status, 2, 'blocks when guard.mjs is missing');
    writeFileSync(join(repo, 'scripts/hooks/guard.mjs'), 'process.exit(1)');
    assert.equal(run(repo, 'git status').status, 2, 'blocks when guard.mjs is broken');
  } finally {
    rmSync(root, { recursive: true, force: true });
  }
});
