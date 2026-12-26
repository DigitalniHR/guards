// PreToolUse hook: on the Mac a person says yes before a connector sends a message or publishes (Boss, 25 Dec 2026).
// It answers "ask" for each tool in outward(); permission-gate.mjs stays silent for the same tools, so the normal
// question is shown. A run with no person cannot answer it, so there the call is refused. Reads and drafts pass.
// A cloud session is left to the permission mode of its environment. Any error blocks (fail closed).
import { readFileSync } from 'node:fs';

// The last part of the tool name, the same for every name that a connector gets on a computer.
const SENDS = new RegExp('^(?:' + [
  'send_message', 'send_draft', 'forward', 'reply', 'slack_send_message', 'slack_schedule_message',
  'send_transactional_email', 'reply_to_thread', 'approve_reply_draft', 'approve_campaign_sequences',
  'publish_linkedin_page_post',
].join('|') + ')$');

// Messages between Boss's own Claude sessions stay inside, so no question (Boss, 26 Dec 2026). Exact server names only:
// a mail or chat connector has a tool of the same name. A report from the Mac to a project thread has the visibility
// posted_to_shared_channel; it goes to Boss's own project, so it passes too.
const SESSIONS = /^mcp__(?:claude-code-remote|ccd_session_mgmt)__send_message$/;

export function outward(tool, input = {}) {
  const [, server, name] = String(tool).match(/^mcp__(.+?)__(.+)$/) || [];
  if (!name) return null;
  if (SESSIONS.test(tool)) return null;
  if (SENDS.test(name)) return 'sends a message or publishes a post';
  if (name === 'create_calendar_event' && input.send_invitations) return 'sends an invitation';
  if (/publish.toolbox/i.test(server) && /^(?:publish|update_live_post)$/.test(name) && input.dry_run === false) {
    return 'changes a public post';
  }
  if (/unipile/i.test(server) && name === 'execute-request') {
    const method = input.harRequest?.method ?? input.method;
    if (!/^(?:get|head|options)$/i.test(String(method || ''))) return 'writes to LinkedIn or e-mail through Unipile';
  }
  return null;
}

if (process.argv[1] && import.meta.url.endsWith('/' + process.argv[1].split('/').pop())) {
  try {
    const input = JSON.parse(readFileSync(0, 'utf8') || '{}');
    const why = process.env.CLAUDE_CODE_REMOTE ? null : outward(input.tool_name, input.tool_input || {});
    if (why) {
      process.stdout.write(JSON.stringify({ hookSpecificOutput: { hookEventName: 'PreToolUse', permissionDecision: 'ask',
        permissionDecisionReason: `This step ${why}. Read the text and the recipient, then say yes or no.` } }));
    }
  } catch (e) {
    console.error(`Blocked: send-guard hook error (${e.message}).`);
    process.exit(2);
  }
}
