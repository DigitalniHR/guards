// node --test hooks/tests/output-guard.test.mjs  (system#1067)
import test from 'node:test'; import assert from 'node:assert'; import fs from 'node:fs'; import os from 'node:os'; import path from 'node:path';
import { spawnSync } from 'node:child_process'; import { fileURLToPath } from 'node:url';
const dir = path.join(path.dirname(fileURLToPath(import.meta.url)), '..');
const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'og-'));
const run = (hook, input) => spawnSync('node', [path.join(dir, hook)], { input: JSON.stringify(input), encoding: 'utf8', env: { ...process.env, GUARDS_STATE_DIR: tmp } });
const big = path.join(tmp, 'big.md'); fs.writeFileSync(big, 'x'.repeat(16000));
const small = path.join(tmp, 'small.md'); fs.writeFileSync(small, 'x'.repeat(100));
test('a whole read of a large file is blocked', () => { assert.equal(run('output-guard.mjs', { tool_name: 'Read', tool_input: { file_path: big } }).status, 2); });
test('a part read of a large file passes', () => { assert.equal(run('output-guard.mjs', { tool_name: 'Read', tool_input: { file_path: big, limit: 50 } }).status, 0); });
test('a small file passes', () => { assert.equal(run('output-guard.mjs', { tool_name: 'Read', tool_input: { file_path: small } }).status, 0); });
test('a missing file passes (Read reports it)', () => { assert.equal(run('output-guard.mjs', { tool_name: 'Read', tool_input: { file_path: path.join(tmp, 'none') } }).status, 0); });
test('a long command is blocked at its third run', () => {
  const i = { tool_name: 'Bash', session_id: 's1', tool_input: { command: 'echo ' + 'a'.repeat(400) } };
  assert.equal(run('output-guard.mjs', i).status, 0); assert.equal(run('output-guard.mjs', i).status, 0);
  assert.equal(run('output-guard.mjs', i).status, 2);
});
test('a short command is never counted', () => {
  const i = { tool_name: 'Bash', session_id: 's2', tool_input: { command: 'gh pr checks 1' } };
  for (let n = 0; n < 5; n++) assert.equal(run('output-guard.mjs', i).status, 0);
});
test('a blocked command sent again gets the stop message', () => {
  const i = { tool_name: 'Bash', session_id: 's3', tool_input: { command: 'git push --force origin main' }, cwd: tmp };
  const a = run('forbidden-commands.mjs', i); assert.equal(a.status, 2); assert.doesNotMatch(a.stderr, /STOP/);
  const b = run('forbidden-commands.mjs', i); assert.equal(b.status, 2); assert.match(b.stderr, /STOP/);
});
