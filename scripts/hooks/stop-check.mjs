#!/usr/bin/env node
// Stop hook: `make lint` and `make typecheck` must pass before the agent finishes (not the tests or the eval: too slow).
// First stop with a failure: exit 2, the failing check on stderr, so the agent fixes it.
// Second stop in a row (stop_hook_active): checked first, before any check runs, so it can never loop.
import { spawnSync } from 'node:child_process';
import { readFileSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';

let raw = '';
for await (const chunk of process.stdin) raw += chunk;
let input = {};
try { input = JSON.parse(raw); } catch { /* run the checks anyway */ }

// What failed on the first stop, so the second can name it without running the checks again.
const memo = join(tmpdir(), `lc-checker-stop-${String(input.session_id ?? 'unknown').replace(/\W/g, '')}`);
if (input.stop_hook_active) {
  let failed = '';
  try { failed = readFileSync(memo, 'utf8'); rmSync(memo); } catch { /* none recorded */ }
  const what = failed ? `${failed} failed on the last stop` : 'another Stop hook blocked the last stop, or this one could not record which check failed';
  process.stdout.write(JSON.stringify({ systemMessage: `Stop hook: ${what}. Ending without running the checks again; tell the user.` }));
  process.exit(0);
}

const cwd = process.env.CLAUDE_PROJECT_DIR || input.cwd || process.cwd();
const failures = [];
for (const name of ['lint', 'typecheck']) {
  const r = spawnSync('make', ['--silent', name], { cwd, encoding: 'utf8', timeout: 120_000 });
  if (r.status !== 0) {
    const out = `${r.stdout ?? ''}\n${r.stderr ?? ''}${r.error ? `\n${r.error.message}` : ''}`.trim();
    failures.push(`make ${name} fails:\n${out.split('\n').slice(-20).join('\n')}`);
  }
}
if (failures.length === 0) process.exit(0);
writeFileSync(memo, failures.map((f) => f.split(' fails:')[0]).join(' and '));
process.stderr.write(`Fix these before you finish (scripts/hooks/stop-check.mjs):\n\n${failures.join('\n\n')}\n`);
process.exit(2);
