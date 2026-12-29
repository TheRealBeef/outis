/** A tool call that waits for a yes, in plain rows: a message as To / Subject / Text, everything else behind Details. */
import { heldCallFields, messageCall } from './callFields.js';
import { el } from './dom.js';

function _line({ label, value }) {
  const row = el('div', 'project-call-line');
  row.append(el('span', 'project-muted', label), el('div', '', String(value)));
  return row;
}

/** `more`: [{label, value}] for Details (empty values are left out). A call that is not plain fields shows as it is. */
export function callBody({ tool = '', content = '' }, { more = [] } = {}) {
  const box = el('div', 'project-call');
  const msg = messageCall(tool, content);
  const fields = msg ? null : heldCallFields(content);
  for (const l of msg?.lines || []) box.appendChild(_line(l));
  const rows = [...(msg ? msg.rest : fields || []), ...more].filter(r => r && r.value != null && String(r.value) !== '');
  const raw = !msg && !fields && String(content || '').trim();
  if (rows.length || raw) {
    const names = msg ? msg.rest.map(r => r.label).join(', ') : '';
    const det = el('details');
    det.appendChild(el('summary', 'project-muted', names ? `Details: ${names}` : 'Details'));
    if (raw) {
      const pre = el('pre', 'helper-approval-code', content);
      pre.tabIndex = 0;
      det.appendChild(pre);
    }
    rows.forEach(r => det.appendChild(_line(r)));
    box.appendChild(det);
  }
  return box;
}

/** An approval's own facts for `more`. `action`: src/tools/approvals.py public_payload. */
export function actionFacts(action, why = '') {
  const a = action || {};
  return [
    { label: 'Why', value: why },
    { label: 'Tool', value: a.tool },
    { label: 'Folder', value: a.workspace },
    { label: 'Document', value: a.document_id && (a.document_version != null ? `${a.document_id}, version ${a.document_version}` : a.document_id) },
  ];
}
