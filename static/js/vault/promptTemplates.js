import { styledDialog, styledPrompt, showToast } from '../ui/widgets/ui.js?v=20261027b9';
import { esc as _esc } from '../ui/widgets/escape.js';
import { apiJson } from '../ui/boot/http.js';
import { localDay } from '../ui/widgets/fmtTime.js';

const API = '/api/vault/templates';
let _selection = { text: '', at: 0 };
const SELECTION_TTL_MS = 10 * 60 * 1000;


const _today = () => localDay();

document.addEventListener('selectionchange', () => {
  const sel = window.getSelection?.();
  if (!sel || sel.isCollapsed) return;
  const node = sel.anchorNode && (sel.anchorNode.nodeType === 1 ? sel.anchorNode : sel.anchorNode.parentElement);
  if (!node?.closest?.('#chat-history')) return;
  const text = sel.toString().trim();
  if (text) _selection = { text, at: Date.now() };
});

function _selectedText() {
  return Date.now() - _selection.at < SELECTION_TTL_MS ? _selection.text : '';
}

const _api = (path, opts = {}) => apiJson(API + path, opts);

function _toComposer(text) {
  const input = document.getElementById('message');
  if (!input) return;
  input.value = text;
  input.dispatchEvent(new Event('input', { bubbles: true }));
  input.focus();
  try { input.setSelectionRange(text.length, text.length); } catch (_) { /* textarea only */ }
}

/** Fill template into composer (not sent). */
export async function useTemplate(name, args = '') {
  try {
    const out = await _api('/fill', {
      method: 'POST', body: { name, args, selection: _selectedText(), date: _today() },
    });
    setTimeout(() => _toComposer(out.text || ''), 60);
    const notes = [];
    if (out.by_agent) notes.push('The agent wrote this template last; read it before sending.');
    if (out.missing?.length) notes.push('Fill in: ' + out.missing.map(m => `{{${m}}}`).join(', '));
    if (notes.length) showToast(notes.join(' '));
    return out;
  } catch (e) {
    showToast(e.message);
    return null;
  }
}

/** Template picker (/t alone). */
export async function openTemplatePicker(query = '') {
  let templates = [];
  let folder = 'Templates/Prompts';
  try {
    const data = await _api('');
    templates = data.templates || [];
    folder = data.folder || folder;
  } catch (e) { showToast(e.message); return; }

  const dlg = styledDialog({
    id: 'prompt-template-picker', title: 'Prompt templates', className: 'context-ref-box',
    body: '<input type="text" class="styled-prompt-input context-ref-query prompt-template-query" autocomplete="off" placeholder="Filter…" />'
      + '<div class="context-ref-note prompt-template-note"></div>'
      + '<div class="context-ref-results prompt-template-results" role="listbox"></div>',
    buttons: [{ label: 'Close', value: null, className: 'prompt-template-close' }],
    focus: '.prompt-template-query',
  });
  const { overlay } = dlg;
  const input = overlay.querySelector('.prompt-template-query');
  const list = overlay.querySelector('.prompt-template-results');
  const note = overlay.querySelector('.prompt-template-note');
  let shown = [];
  let sel = 0;

  const draw = () => {
    const q = input.value.trim().toLowerCase();
    shown = templates.filter(t => !q || t.title.toLowerCase().includes(q) || (t.description || '').toLowerCase().includes(q));
    if (sel >= shown.length) sel = 0;
    note.textContent = templates.length
      ? 'Enter puts the filled text in the message box; nothing is sent.'
      : `No templates yet. Add pages to ${folder}/ (type: prompt) or use "Save as template" on a message you sent.`;
    if (!shown.length) {
      list.innerHTML = templates.length ? '<div class="slash-ac-empty">Nothing matches</div>' : '';
      return;
    }
    list.innerHTML = shown.map((t, i) => `<div class="slash-ac-row prompt-template-row${i === sel ? ' slash-ac-row-sel' : ''}" role="option" data-idx="${i}">`
      + `<span class="slash-ac-token">${_esc(t.title)}</span>`
      + `<span class="slash-ac-help">${_esc(t.description || '')}${t.args?.length ? ` <span class="prompt-template-args">(${t.args.map(a => _esc(a.name)).join(', ')})</span>` : ''}</span>`
      + (t.by_agent ? '<span class="prompt-template-agent" title="The latest version of this template was written by the agent, not you">written by the agent</span>' : '')
      + '</div>').join('');
    list.querySelector('.slash-ac-row-sel')?.scrollIntoView({ block: 'nearest' });
  };
  const close = () => dlg.close(null);
  const pick = (t) => {
    if (!t) return;
    close();
    useTemplate(t.name, '');
  };
  const onInput = () => { sel = 0; draw(); };
  const onClick = (e) => {
    const row = e.target.closest('.prompt-template-row');
    if (row) pick(shown[Number(row.dataset.idx)]);
  };
  const onKey = (e) => {
    if (e.key === 'Enter') { e.preventDefault(); pick(shown[sel]); return; }
    if ((e.key === 'ArrowDown' || e.key === 'ArrowUp') && shown.length) {
      e.preventDefault();
      sel = (sel + (e.key === 'ArrowDown' ? 1 : -1) + shown.length) % shown.length;
      draw();
    }
  };
  input.value = query || '';
  sel = 0;
  draw();
  overlay.addEventListener('click', onClick);
  input.addEventListener('input', onInput);
  input.addEventListener('keydown', onKey);
}

/** "Save as template" on own message. */
export async function saveAsTemplate(text) {
  text = String(text || '').trim();
  if (!text) { showToast('Nothing to save.'); return null; }
  const first = text.split('\n')[0].slice(0, 60);
  const title = await styledPrompt('Name for the template (use it with /t <name>):', { title: 'Save as template', defaultValue: first, confirmText: 'Save' });
  if (!title || !String(title).trim()) return null;
  try {
    const out = await _api('', { method: 'POST', body: { title: String(title).trim(), text } });
    showToast(`Saved as /t ${out.template.name}`);
    return out.template;
  } catch (e) {
    showToast(e.message);
    return null;
  }
}

export default { useTemplate, openTemplatePicker, saveAsTemplate };
