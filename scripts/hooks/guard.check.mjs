// node --test scripts/hooks/guard.check.mjs (part of `make check`). Needs Node 24+ (import.meta.main).
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { cpSync, mkdtempSync, readFileSync, rmSync, symlinkSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { decide } from './guard.mjs';

const bash = (command, cwd = '/repo') => ({ tool_name: 'Bash', tool_input: { command }, cwd });
const on = (branch) => () => branch;

test('denied', () => {
  const cases = [
    ['git push origin main', 'feature'],
    ['git push origin HEAD:main', 'feature'],
    ['git push origin feature:refs/heads/master', 'feature'],
    ['git push', 'main'],
    ['git push origin HEAD', 'main'],
    ['git -C . push origin main', 'feature'],
    ['git -p push origin main', 'feature'],
    ['git --no-pager push origin main', 'feature'],
    ['git --git-dir=.git push origin main', 'feature'],
    ['git --git-dir .git --work-tree . push origin main', 'feature'],
    ['git -c push.default=current push origin main', 'feature'],
    ['git push --force origin feature', 'feature'],
    ['git push -f origin feature', 'feature'],
    ['git push -uf origin feature', 'feature'],
    ['git push origin +feature', 'feature'],
    ['git push --force-with-lease origin main', 'feature'],
    ['git push --force-with-lease', 'main'],
    ['git push --mirror origin', 'feature'],
    ['git push --mirr origin', 'feature'],
    ['git push --mi origin', 'feature'],
    ['git push --al origin', 'feature'],
    ['git push --all origin', 'feature'],
    ['git push --bra origin', 'feature'],
    ['git push --branches origin', 'feature'],
    ['git commit --no-veri -m x', 'feature'],
    ['git commit --no-v -m x', 'feature'],
    ['git push --no-veri origin feature', 'feature'],
    ['git -c core.hooksPath=/dev/null commit -m x', 'feature'],
    ['git -c "core.hooksPath=/dev/null" commit -m x', 'feature'],
    ['git config core.hooksPath /dev/null', 'feature'],
    ['npx wrangler delete', 'feature'],
    ['npm run -s deploy', 'feature'],
    ['npm run --silent cron:deploy', 'feature'],
    ['npm -s run deploy', 'feature'],
    ['npm run-script deploy', 'feature'],
    ['yarn deploy', 'feature'],
    ['node --run deploy', 'feature'],
    ['node --run=cron:deploy', 'feature'],
    ['git commit --no-verify -m x', 'feature'],
    ['git push --no-verify origin feature', 'feature'],
    ['git commit -n -m x', 'feature'],
    ['git commit -anm x', 'feature'],
    ['git -C sub commit -n -m x', 'feature'],
    ['npx wrangler deploy', 'feature'],
    ['wrangler publish', 'feature'],
    ['npx wrangler secret put MCP_ISSUER', 'feature'],
    ['npx -y wrangler@4 deploy --dry-run --outdir /tmp/bundle', 'feature'],
    ['npx wrangler d1 migrations apply DB --remote', 'feature'],
    ['npx wrangler d1 execute db --remote --command "DELETE FROM rows"', 'feature'],
    ['npm run deploy', 'feature'],
    ['npm run cron:deploy', 'feature'],
    ['bash -c "npm run deploy"', 'feature'],
    ['env X=1 npm run deploy', 'feature'],
    ['npm test && npx wrangler deploy', 'feature'],
    ['bash -c "git push origin main"', 'feature'],
    ['git push \\\n  origin main', 'feature'],
    ['git push \\\n  --force origin feature-x', 'feature'],
    ['npx wrangler \\\n  deploy', 'feature'],
    ['git push origin @', 'main'],
    ['git push origin HEAD:heads/main', 'feature'],
    ['git push origin HEAD:refs/heads/main', 'feature'],
    ['\\git push origin main', 'feature'],
    ['bun run deploy', 'feature'],
    ['npm --prefix . run deploy', 'feature'],
    ['npx wrangler kv key put k v --binding SESSIONS --remote', 'feature'],
    ['npx wrangler r2 object put bucket/x --file x --remote', 'feature'],
    ['npx wrangler rollback', 'feature'],
    ['npx wrangler versions deploy', 'feature'],
    ['gh workflow run deploy.yml', 'feature'],
    ['gh workflow run Deploy --ref main', 'feature'],
    ['gh run rerun 123', 'feature'],
    ['gh secret set CLOUDFLARE_API_TOKEN', 'feature'],
    ['gh secret delete CLOUDFLARE_ACCOUNT_ID', 'feature'],
    ['gh variable set DEPLOY_URL --body https://x', 'feature'],
    ['gh pr merge 5 --squash', 'feature'],
    ['gh -R JoanDuarte/lc-checker pr merge 5', 'feature'],
    ['gh pr -R o/r merge 5', 'feature'],
    ['gh pr --repo o/r merge 5', 'feature'],
    ['gh workflow -R o/r run deploy.yml', 'feature'],
    ['gh secret -R o/r set X', 'feature'],
    ['gh run -R o/r rerun 1', 'feature'],
    ['gh api -X DELETE repos/o/r/branches/main/protection', 'feature'],
    ['gh api -X POST repos/JoanDuarte/lc-checker/actions/workflows/deploy.yml/dispatches -f ref=main', 'feature'],
    ['gh api -X PUT repos/JoanDuarte/lc-checker/pulls/5/merge', 'feature'],
    ['gh api -X POST repos/o/r/actions/runs/1/rerun', 'feature'],
    ['gh api -X POST repos/o/r/actions/runs/1/rerun-failed-jobs', 'feature'],
    ['gh api -X POST repos/o/r/actions/jobs/1/rerun', 'feature'],
    ['gh api -X POST repos/o/r/merges -f base=main -f head=x', 'feature'],
    ['gh api graphql -f query="mutation{mergePullRequest(input:{pullRequestId:1}){clientMutationId}}"', 'feature'],
    ['gh api graphql -f query="mutation{enablePullRequestAutoMerge(input:{pullRequestId:1}){clientMutationId}}"', 'feature'],
    ['gh api graphql -f query=\'mutation($id:ID!){mergePullRequest(input:{pullRequestId:$id}){clientMutationId}}\' -f id=x', 'feature'],
    ['gh api graphql -F query=@merge.graphql', 'feature'],
    ['gh api graphql --input q.json', 'feature'],
  ];
  for (const [command, branch] of cases) assert.ok(decide(bash(command), on(branch)), `should deny: ${command} on ${branch}`);
  for (const name of ['mcp__cf__workers_deploy', 'mcp__x__delete_artifact', 'mcp__plugin_y__apply_migration', 'mcp__z__submit_form',
    'mcp__s__buy', 'mcp__claude_ai_Gmail__send_message', 'mcp__claude_ai_Google_Drive__trash_file', 'mcp__plugin_x_y__workers_delete',
    'mcp__plugin_cloudflare_cloudflare__execute', 'mcp__plugin_cloudflare_cloudflare__d1_database_query',
    'mcp__plugin_cloudflare_cloudflare__kv_namespace_update', 'mcp__plugin_cloudflare_cloudflare__worker_put',
    'mcp__plugin_cloudflare_cloudflare__secret_put', 'mcp__cloudflare__workers_get_and_update'])
    assert.ok(decide({ tool_name: name, tool_input: {} }), `should deny: ${name}`);
  assert.match(decide(bash('npm run deploy'), on('feature')), /--body-file/, 'deny message carries the hint');
});

test('the branch comes from where the push runs', () => {
  const branches = { '/repo': 'feature', '/other': 'main', '/repo/sub': 'main' };
  const branchOf = (dir) => branches[dir] ?? '';
  assert.equal(decide(bash('git push'), branchOf), null);
  assert.ok(decide(bash('cd /other && git push'), branchOf), 'cd into a repo on main');
  assert.ok(decide(bash('git -C /other push'), branchOf), '-C a repo on main');
  assert.ok(decide(bash('git -C sub push origin HEAD'), branchOf), '-C relative to cwd');
});

test('allowed', () => {
  const cases = [
    'git status',
    'git push -u origin feature',
    'git push --force-with-lease origin feature',
    'git push --force-with-lease --force-if-includes origin feature',
    'git push -n origin feature',
    'git commit -m "fix: n"',
    'git push',
    'npx wrangler deployments list',
    'npx wrangler dev',
    'npx wrangler d1 migrations apply DB --local',
    'npx wrangler d1 execute db --local --file x.sql',
    'make check',
    'gh pr create --title x --body-file /tmp/body.md',
    'gh pr checks 5 --watch',
    'gh pr view 5 --comments',
    'gh run view 123 --log-failed',
    'gh run watch 123',
    'gh run list --workflow ci.yml',
    'gh workflow list',
    'gh secret list',
    'gh api repos/JoanDuarte/lc-checker/pulls/5/comments',
    'gh api graphql -f query="query{viewer{login}}"',
    'gh api repos/o/r/actions/runs/1/jobs',
    'rm -f x && tail -f log',
    'npm run check',
    'npm run -s check',
    'node --run check',
    'git push --atomic origin feature',
    'git commit --verbose -m x',
    'git -c user.name=x commit -m x',
    'npx wrangler deployments list && npx wrangler whoami',
    'git push \\\n  origin feature',
    'npx wrangler kv key list --binding SESSIONS --local',
    'bun run check',
    'npm --prefix . run check',
    'npm run check -- --reporter deployment',
  ];
  for (const command of cases) assert.equal(decide(bash(command), on('feature')), null, `should allow: ${command}`);
  assert.equal(decide({ tool_name: 'mcp__x__list_artifacts', tool_input: {} }), null);
  // Cloudflare: reads only.
  for (const name of ['search', 'list_workers', 'workers_list', 'kv_namespace_get', 'r2_bucket_get', 'd1_databases_list',
    'search_cloudflare_documentation', 'docs_query', 'describe_worker', 'read_logs'])
    assert.equal(decide({ tool_name: `mcp__plugin_cloudflare_cloudflare__${name}`, tool_input: {} }), null, `should allow: ${name}`);
  // The server name does not count: only the tool part after it.
  assert.equal(decide({ tool_name: 'mcp__sendgrid_apply__list_lists', tool_input: {} }), null);
  assert.equal(decide({ tool_name: 'Read', tool_input: {} }), null);
});

// The guard as Claude Code runs it, from a checkout whose path has a space, directly and through a symlink.
test('runs and denies from a path with a space and behind a symlink', () => {
  const root = mkdtempSync(join(tmpdir(), 'guard check '));
  try {
    const repo = join(root, 'repo with space');
    cpSync(new URL('.', import.meta.url).pathname, join(repo, 'scripts/hooks'), { recursive: true });
    symlinkSync(repo, join(root, 'link'));
    const hook = JSON.parse(readFileSync(new URL('../../.claude/settings.json', import.meta.url), 'utf8'))
      .hooks.PreToolUse[0].hooks[0].command;
    for (const dir of [repo, join(root, 'link')]) {
      const run = (command, viaHook) => spawnSync(viaHook ? 'bash' : process.execPath,
        viaHook ? ['-c', hook] : [join(dir, 'scripts/hooks/guard.mjs')],
        { input: JSON.stringify(bash(command, dir)), encoding: 'utf8', env: { ...process.env, CLAUDE_PROJECT_DIR: dir } });
      for (const viaHook of [false, true]) {
        const denied = run('git push origin main', viaHook);
        assert.equal(denied.status, 2, `deny from ${dir} (hook: ${viaHook}): ${denied.stderr}`);
        assert.match(denied.stderr, /Blocked by scripts\/hooks\/guard\.mjs/);
        assert.equal(run('git status', viaHook).status, 0, `allow from ${dir} (hook: ${viaHook})`);
      }
    }
  } finally {
    rmSync(root, { recursive: true, force: true });
  }
});
