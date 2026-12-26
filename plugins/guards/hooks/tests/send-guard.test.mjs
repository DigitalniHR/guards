// node --test hooks/tests/send-guard.test.mjs: a step that sends or publishes is asked, and permission-gate.mjs does not say yes to it.
import test from 'node:test'; import assert from 'node:assert'; import path from 'node:path';
import { spawnSync } from 'node:child_process'; import { fileURLToPath } from 'node:url';

const dir = path.join(path.dirname(fileURLToPath(import.meta.url)), '..');
const { CLAUDE_CODE_REMOTE, ...mac } = process.env;
const raw = (hook, stdin, env = mac) => spawnSync('node', [path.join(dir, hook)], { input: stdin, encoding: 'utf8', env });
const run = (hook, tool_name, tool_input, env) => raw(hook, JSON.stringify({ tool_name, tool_input }), env).stdout;
const har = (method) => ({ harRequest: { method, url: 'https://example.invalid/api/v1/chats' } });

const ASKED = [
  ['mcp__claude_ai_Gmail__send_message', { to: 'a@example.invalid' }], ['mcp__Gmail__forward', { messageId: '1' }],
  ['mcp__claude_ai_DHRcore__send_transactional_email', {}], ['mcp__dhr-core__approve_reply_draft', { draft_id: 1 }],
  ['mcp__DHRcore__reply_to_thread', { thread_id: 1 }], ['mcp__DHRcore__publish_linkedin_page_post', { text: 'x' }],
  ['mcp__DHRcore__create_calendar_event', { send_invitations: true }], ['mcp__claude_ai_Slack__slack_send_message', {}],
  ['mcp__claude_ai_Unipile__execute-request', har('post')], ['mcp__unipile__execute-request', {}],
  ['mcp__publish-toolbox__publish', { post_id: 1, dry_run: false }],
  ['mcp__claude-code-remote-mail__send_message', { to: 'a@example.invalid' }],
];
const FREE = [
  ['mcp__Gmail__create_draft', {}], ['mcp__Gmail__search_threads', {}], ['mcp__DHRcore__save_reply_draft', {}],
  ['mcp__DHRcore__create_calendar_event', { title: 'x' }], ['mcp__claude_ai_Unipile__execute-request', har('get')],
  ['mcp__publish-toolbox__publish', { post_id: 1 }], ['Read', { file_path: 'a' }],
  ['mcp__claude-code-remote__send_message', { session_id: 's', message: 'done' }], ['mcp__ccd_session_mgmt__send_message', {}],
  ['mcp__claude-code-remote__send_message', { message: 'x', visibility: 'posted_to_shared_channel' }],
];
test('a step that sends or publishes: a person is asked, and no hook says yes', () => {
  for (const [tool, input] of ASKED) {
    assert.equal(JSON.parse(run('send-guard.mjs', tool, input)).hookSpecificOutput.permissionDecision, 'ask', tool);
    assert.equal(run('permission-gate.mjs', tool, input), '', tool);
  }
});
test('reads, drafts and dry runs pass with no question', () => {
  for (const [tool, input] of FREE) {
    assert.equal(run('send-guard.mjs', tool, input), '', tool);
    assert.match(run('permission-gate.mjs', tool, input), /"allow"/, tool);
  }
});
test('a cloud session keeps the permission mode of its environment', () => {
  assert.equal(run('send-guard.mjs', ...ASKED[0], { ...mac, CLAUDE_CODE_REMOTE: 'true' }), '');
});
test('broken input blocks', () => { assert.equal(raw('send-guard.mjs', 'not json').status, 2); });
