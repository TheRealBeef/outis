/** A tool call's arguments as labelled fields (automation held calls, Needs you held MCP calls). Dependency-free. */

/** JSON whitespace outside strings removed, for source comparison. */
function _minifyJson(text) {
  let out = '';
  let inStr = false;
  let escaped = false;
  for (const ch of String(text)) {
    if (inStr) {
      out += ch;
      if (escaped) escaped = false;
      else if (ch === '\\') escaped = true;
      else if (ch === '"') inStr = false;
    } else if (ch === '"') {
      inStr = true; out += ch;
    } else if (!/\s/.test(ch)) {
      out += ch;
    }
  }
  return out;
}

const MESSAGE_KEYS = { to: 'To', cc: 'Cc', bcc: 'Bcc', subject: 'Subject', body: 'Text', text: 'Text', message: 'Text', content: 'Text' };

/** A held call for a decision row: { lines: [{label, value}] of a message (To, Subject, Text), rest: the other
 * arguments, same shape }. null = no message, or text that is not one plain JSON object: show the call itself. */
export function messageCall(tool, content) {
  if (!/(^|_)(send|reply|email|message)(_|$)/.test(String(tool || ''))) return null;
  const fields = heldCallFields(content);
  if (!fields) return null;
  const lines = [], rest = [];
  for (const f of fields) {
    const label = MESSAGE_KEYS[f.label.toLowerCase()];
    if (label && f.value) lines.push({ label, value: f.value });
    else if (f.value) rest.push({ label: f.label, value: f.value });
  }
  return lines.length ? { lines, rest } : null;
}

/** Held tool call fields, or null (show raw call). Security: only when whole text is one JSON object
 * re-serializing to its exact source; every key listed, so fields cover the call. */
export function heldCallFields(content) {
  const raw = String(content || '').trim();
  if (!raw || raw[0] !== '{') return null;
  let obj;
  try { obj = JSON.parse(raw); } catch (_) { return null; }
  if (!obj || typeof obj !== 'object' || Array.isArray(obj)) return null;
  if (JSON.stringify(obj) !== _minifyJson(raw)) return null;
  const keys = Object.keys(obj);
  if (keys.length === 1 && keys[0] === 'arguments' && obj.arguments && typeof obj.arguments === 'object'
      && !Array.isArray(obj.arguments)) {
    obj = obj.arguments;
  }
  const entries = Object.entries(obj);
  if (!entries.length) return null;
  const order = ['action', 'to', 'cc', 'bcc', 'subject', 'title', 'url', 'path', 'command', 'body', 'content', 'text', 'message'];
  entries.sort((a, b) => {
    const ia = order.indexOf(a[0]); const ib = order.indexOf(b[0]);
    return (ia < 0 ? 99 : ia) - (ib < 0 ? 99 : ib);
  });
  return entries.map(([k, v]) => ({
    label: (String(k).replace(/_/g, ' ').trim().replace(/^./, c => c.toUpperCase()) || '(no name)'),
    value: v === null || v === undefined ? '' : typeof v === 'string' ? v : JSON.stringify(v, null, 2),
  }));
}
