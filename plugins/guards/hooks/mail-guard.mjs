// PreToolUse hook for the browser tools (Claude in Chrome, the in-app browser): blocks (exit 2) a call
// whose input names a mail, calendar or contacts web app. Chrome has the sign-ins of Boss, so an agent
// that reads a hostile page could read or send his mail there (system#1129). Mail goes only through the CRM.
// Any error blocks too (fail closed).
import { readFileSync } from 'node:fs';

export const HOSTS = ['mail.google.com', 'gmail.com', 'calendar.google.com', 'contacts.google.com', 'inbox.google.com',
  'outlook.live.com', 'outlook.office.com', 'outlook.office365.com', 'email.seznam.cz', 'mail.seznam.cz', 'posta.seznam.cz'];
// A host, or a subdomain of it, not preceded by "@" (an e-mail address such as jan@gmail.com in a form is fine).
const RE = new RegExp(`(?<![@\\w.-])(?:[\\w-]+\\.)*(?:${HOSTS.map((h) => h.replace(/\./g, '\\.')).join('|')})(?![\\w-])`, 'i');

export function mailHit(value) {
  if (typeof value === 'string') { const m = value.match(RE); return m ? m[0] : null; }
  if (value && typeof value === 'object') for (const v of Object.values(value)) { const h = mailHit(v); if (h) return h; }
  return null;
}

if (process.argv[1] && import.meta.url.endsWith(process.argv[1].split('/').pop())) {
  try {
    const input = JSON.parse(readFileSync(0, 'utf8') || '{}');
    const hit = mailHit(input.tool_input);
    if (hit) {
      console.error(`Blocked by Boss policy: no agent opens mail, calendar or contacts in the browser (${hit}; system#1129). Safe way: read and send mail only through the CRM tools. Do not retry.`);
      process.exit(2);
    }
  } catch (e) {
    console.error(`Blocked: mail-guard hook error (${e.message}).`);
    process.exit(2);
  }
}
