export const TOKEN_SCOPES = Object.freeze([
  { key: 'chat',              label: 'Chat',              detail: 'Chat with Outis through the OpenAI-compatible API' },
  { key: 'contacts:read',     label: 'Contacts read',     detail: 'Phone contacts: read-only CardDAV of your people (token = password)' },
  { key: 'agent:run',         label: 'Agent run',         detail: 'POST /api/v1/run (one-shot run with documents, OCR, a trusted MCP server) and the model list; nothing else' },
  { key: 'log:write',         label: 'Session log',       detail: 'POST /api/v1/log only: Claude Code or another outside agent posts session summaries to a project Log or a chat, kept as outside (untrusted) text' },
]);

/**
 * Scope list for a PATCH: the token's ``existing`` scopes this editor doesn't show stay,
 * shown ones follow ``checked``. Order: existing first, then newly checked.
 */
export function mergeScopes(existing, shown, checked) {
  const shownSet = new Set(shown || []);
  const checkedSet = new Set(checked || []);
  const out = (existing || []).filter(s => !shownSet.has(s) || checkedSet.has(s));
  for (const s of checked || []) if (!out.includes(s)) out.push(s);
  return out;
}

/**
 * Set scope checkboxes (``data-scope``) from the server's saved list.
 * True when the server kept or added a scope the boxes had off (or the reverse).
 */
export function syncScopeBoxes(boxes, saved) {
  const set = new Set(saved || []);
  let changed = false;
  for (const box of boxes || []) {
    const want = set.has(box.dataset.scope);
    if (box.checked !== want) { box.checked = want; changed = true; }
  }
  return changed;
}
