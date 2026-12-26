/** Export mails: .eml / zip download, or the browser's print dialog ("Save as PDF"). */

import { getAppSpec } from '../ui/boot/appConfig.js';
import { apiJson, throwIfNotOk } from '../ui/boot/http.js';
import { dismissOrRemove } from '../ui/window/escMenuStack.js';
import { esc } from '../ui/widgets/escape.js';
import { fmtDateTime } from '../ui/widgets/fmtTime.js';
import { icon } from '../ui/widgets/icons.js';
import { errorText } from '../ui/widgets/panelStates.js';
import { safeUrl, WEB } from '../ui/widgets/safeUrl.js';
import { showToast } from '../ui/widgets/ui.js?v=20261027b9';
import {
  _downloadBlob,
  _emailExportRow,
  _filenameFromContentDisposition,
  _selectedEmailExportPayload,
  _withBulkExportBusy,
} from './actions.js';
import { _safeRenderEmailBody } from './bodyRender.js';
import { state } from './state.js';

const API_BASE = window.location.origin;
const FRAME_ID = 'email-browser-print-frame';
const READS_AT_ONCE = 4;
const PRINT_LOAD_MS = 15000;

export const EXPORT_ICON = icon('download', { size: 14 });

const _emails = (n) => `${n} email${n === 1 ? '' : 's'}`;

/** "Email files" / "Print or save as PDF" for one mail, or for the selection when `em` is null. */
export function showExportSubmenu(em, parentDropdown) {
  parentDropdown.innerHTML = '';
  const header = document.createElement('div');
  header.className = 'dropdown-item-compact';
  header.style.cssText = 'opacity:0.5;font-size:calc(10px * var(--font-scale));pointer-events:none;text-transform:uppercase;letter-spacing:0.5px;padding-top:6px;';
  header.innerHTML = '<span>Export</span>';
  parentDropdown.appendChild(header);
  for (const [label, run] of [['Email files', _downloadMails], ['Print or save as PDF', _printMails]]) {
    const item = document.createElement('div');
    item.className = 'dropdown-item-compact';
    item.innerHTML = `<span>${label}</span>`;
    item.addEventListener('click', (e) => {
      e.stopPropagation();
      dismissOrRemove(parentDropdown);
      _runExport(em, run);
    });
    parentDropdown.appendChild(item);
  }
}

async function _runExport(em, run) {
  const messages = em ? [_emailExportRow(em)] : _selectedEmailExportPayload();
  if (!messages.length) { showToast('Select emails first'); return; }
  try {
    if (em) await run(messages);
    else await _withBulkExportBusy(`Exporting ${messages.length}…`, () => run(messages));
  } catch (err) {
    console.error('Email export failed:', err);
    showToast(errorText(err, 'Could not export.'), { kind: 'warning', duration: 8000 });
  }
}

async function _downloadMails(messages) {
  const res = await fetch(`${API_BASE}/api/email/messages-download-bulk`, {
    method: 'POST',
    credentials: 'same-origin',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ messages }),
  });
  await throwIfNotOk(res, 'Export failed');
  _downloadBlob(await res.blob(), _filenameFromContentDisposition(res.headers.get('Content-Disposition')));
  const done = Number(res.headers.get('X-Outis-Exported')) || 0;
  const left = Number(res.headers.get('X-Outis-Left-Out')) || 0;
  if (left) showToast(`Exported ${_emails(done)}; ${left} left out, see "Left out.txt" in the zip`, { kind: 'warning', duration: 8000 });
  else showToast(`Exported ${_emails(done)}`);
}

// ── Print ───────────────────────────────────────────────────────

const PRINT_CSS = `
@page { margin: 12mm; }
html, body { margin: 0; background: #fff; color: #111; font: 12px/1.5 Arial, Helvetica, sans-serif; }
article { break-after: page; }
article:last-child { break-after: auto; }
h1 { margin: 0 0 10px; font-size: 18px; line-height: 1.3; overflow-wrap: anywhere; }
.fields { margin: 0 0 16px; padding: 0 0 10px; border-bottom: 1px solid #ccc; }
.fields div { display: flex; gap: 8px; overflow-wrap: anywhere; }
.fields b { flex: 0 0 76px; font-weight: normal; color: #666; }
.body { overflow-wrap: anywhere; }
.body img { max-width: 100%; height: auto; }
.body table { max-width: 100%; }
.body pre { white-space: pre-wrap; }
.body blockquote { margin: 8px 0 8px 8px; padding-left: 10px; border-left: 2px solid #ccc; }
.body summary { list-style: none; margin: 12px 0 4px; color: #666; }
.no-image, .note { color: #666; font-style: italic; }
`;

async function _readMail(message) {
  const params = new URLSearchParams({ folder: message.folder, mark_seen: 'false', full: 'true' });
  if (message.account_id) params.set('account_id', message.account_id);
  const data = await apiJson(`${API_BASE}/api/email/read/${encodeURIComponent(message.uid)}?${params}`);
  if (!data || data.error) throw new Error(data?.error || 'Not found');
  return data;
}

async function _readMails(messages) {
  const out = new Array(messages.length).fill(null);
  let next = 0;
  await Promise.all(Array.from({ length: Math.min(READS_AT_ONCE, messages.length) }, async () => {
    while (next < messages.length) {
      const i = next++;
      try { out[i] = await _readMail(messages[i]); } catch (err) { console.warn('Email not read for printing:', err); }
    }
  }));
  return out;
}

/** Remote images the user already loaded in an open reader of this mail. */
function _allowedImages(message) {
  const urls = new Set();
  document.querySelectorAll('[data-email-uid]').forEach(reader => {
    const d = reader.dataset;
    if (d.emailUid !== message.uid || d.emailFolder !== message.folder) return;
    // Either may be '' for the default account.
    if (d.emailAccount && message.account_id && d.emailAccount !== message.account_id) return;
    reader.querySelectorAll('img.email-inline-image-loaded').forEach(img => urls.add(img.getAttribute('src')));
  });
  return urls;
}

function _inlineImageUrl(message, cid) {
  const params = new URLSearchParams({ cid, folder: message.folder });
  if (message.account_id) params.set('account_id', message.account_id);
  return `${API_BASE}/api/email/inline-image/${encodeURIComponent(message.uid)}?${params}`;
}

function _noImage(doc, label) {
  const note = doc.createElement('span');
  note.className = 'no-image';
  note.textContent = `[Image not shown: ${label || 'image'}]`;
  return note;
}

/** Sanitised body for paper: folds open, no controls, only images the reader may show. */
function _printBody(message, data) {
  const doc = new DOMParser().parseFromString(_safeRenderEmailBody(data), 'text/html');
  const allowed = _allowedImages(message);
  let remote = false;
  doc.querySelectorAll('.email-inline-image-placeholder').forEach(ph => {
    const src = ph.dataset.emailImgSrc || '';
    const cid = ph.dataset.emailImgCid || '';
    const isRemote = !!safeUrl(src, { allow: WEB }) && allowed.has(src);
    const label = ph.getAttribute('aria-label') || '';
    const url = isRemote ? src : (cid && state._libViewInlineImages !== false ? _inlineImageUrl(message, cid) : '');
    if (!url) { ph.replaceWith(_noImage(doc, label)); return; }
    remote = remote || isRemote;
    const img = doc.createElement('img');
    img.src = url;
    img.alt = label;
    ph.replaceWith(img);
  });
  doc.querySelectorAll('button, input, select, textarea, video, audio, source, svg').forEach(el => el.remove());
  doc.querySelectorAll('details').forEach(el => { el.open = true; });
  doc.querySelectorAll('[background]').forEach(el => el.removeAttribute('background'));
  doc.querySelectorAll('[style]').forEach(el => {
    for (const prop of Array.from(el.style)) {
      if (prop.startsWith('--') || /url\(|image-set\(/i.test(el.style.getPropertyValue(prop))) el.style.removeProperty(prop);
    }
  });
  return { html: doc.body.innerHTML, remote };
}

function _article(message, data, body) {
  const from = data.from_name && data.from_address && data.from_name !== data.from_address
    ? `${data.from_name} <${data.from_address}>` : (data.from_address || data.from_name);
  const files = (data.attachments || []).map(a => a.filename).filter(Boolean).join(', ');
  const fields = [['From', from], ['To', data.to], ['Cc', data.cc],
    ['Date', fmtDateTime(data.date, { weekday: 'short', year: true })], ['Attached', files]]
    .filter(([, value]) => value)
    .map(([label, value]) => `<div><b>${label}</b><span>${esc(value)}</span></div>`).join('');
  return `<article><h1>${esc(data.subject || message.subject || '(no subject)')}</h1>`
    + `<div class="fields">${fields}</div><div class="body">${body}</div></article>`;
}

async function _printMails(messages) {
  const max = (await getAppSpec()).email.print_max;
  const chosen = messages.slice(0, max);
  const mails = await _readMails(chosen);
  const unread = mails.filter(m => !m).length;
  if (unread === chosen.length) throw new Error('None of the emails could be read.');

  const left = [];
  if (messages.length > max) left.push(`${_emails(messages.length - max)} over the limit of ${max} per print`);
  if (unread) left.push(`${_emails(unread)} that could not be read`);
  const note = left.length ? `Left out: ${left.join(', ')}.` : '';

  let remote = false;
  const articles = chosen.map((message, i) => {
    if (!mails[i]) return '';
    const body = _printBody(message, mails[i]);
    remote = remote || body.remote;
    return _article(message, mails[i], body.html);
  });
  const title = articles.length === 1 ? (mails[0].subject || 'Email') : 'Emails';
  const csp = `default-src 'none'; style-src 'unsafe-inline'; img-src ${API_BASE}${remote ? ' https: http:' : ''}`;

  document.getElementById(FRAME_ID)?.remove();
  const frame = document.createElement('iframe');
  frame.id = FRAME_ID;
  frame.title = 'Email print view';
  // No allow-scripts: nothing in the mail can run.
  frame.setAttribute('sandbox', 'allow-same-origin allow-modals');
  frame.referrerPolicy = 'no-referrer';
  frame.style.cssText = 'position:fixed;left:-10000px;top:0;width:800px;height:600px;border:0;';
  frame.srcdoc = '<!DOCTYPE html><html><head><meta charset="utf-8">'
    + `<meta http-equiv="Content-Security-Policy" content="${csp}"><meta name="referrer" content="no-referrer">`
    + `<title>${esc(title)}</title><style>${PRINT_CSS}</style></head><body>`
    + `${note ? `<p class="note">${esc(note)}</p>` : ''}${articles.join('')}</body></html>`;
  const loaded = new Promise(resolve => {
    frame.addEventListener('load', resolve, { once: true });
    setTimeout(resolve, PRINT_LOAD_MS);
  });
  document.body.appendChild(frame);
  await loaded;
  try {
    const doc = frame.contentDocument;
    Array.from(doc.images).filter(img => !img.naturalWidth).forEach(img => img.replaceWith(_noImage(doc, img.alt)));
    frame.contentWindow.addEventListener('afterprint', () => frame.remove(), { once: true });
    frame.contentWindow.focus();
    frame.contentWindow.print();
  } catch (err) {
    frame.remove();
    throw err;
  }
  if (note) showToast(note, { kind: 'warning', duration: 8000 });
}
