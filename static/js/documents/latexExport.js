/** "Export LaTeX (.tex + PDF)" dialog. Theme and variation pickers with first-page thumbnails (static/img/latex,
 * scripts/dev/latex_thumbnails.py); defaults from Settings > Library > Documents (latex_<kind>_theme /
 * _variation), last choice per kind remembered in this browser. POST /api/document/{id}/export-latex -> zip
 * (.tex tree + theme files + PDF when the sandbox runs TeX). */

import uiModule from '../ui/widgets/ui.js?v=20261027b9';
import { apiJson, throwIfNotOk } from '../ui/boot/http.js';
import Storage from '../ui/boot/storage.js';
import { errorHtml, loadingHtml } from '../ui/widgets/panelStates.js';
import { esc } from '../ui/widgets/escape.js';

const STORE_KEY = 'outis.latexExport';

/** App accent + ink for the "App theme" variation (dark theme: its background is the ink on paper). */
export function appColours(root = document.documentElement) {
  const css = getComputedStyle(root);
  const accent = css.getPropertyValue('--red').trim();
  const bg = css.getPropertyValue('--bg').trim();
  const fg = css.getPropertyValue('--fg').trim();
  const lum = (hex) => {
    const m = /^#?([0-9a-f]{6})$/i.exec(hex || '');
    if (!m) return 1;
    const n = parseInt(m[1], 16);
    return (0.2126 * ((n >> 16) & 255) + 0.7152 * ((n >> 8) & 255) + 0.0722 * (n & 255)) / 255;
  };
  return { accent, ink: lum(bg) < 0.5 ? bg : fg };
}

function _radio(group, { value, label, sub, thumb, checked }) {
  const b = document.createElement('button');
  b.type = 'button';
  b.className = 'doc-latex-choice';
  b.setAttribute('role', 'radio');
  b.dataset.value = value;
  b.setAttribute('aria-checked', checked ? 'true' : 'false');
  b.tabIndex = checked ? 0 : -1;
  b.innerHTML = (thumb ? `<img class="doc-latex-thumb" alt="" loading="lazy" src="${esc(thumb)}">`
    : '<span class="doc-latex-thumb doc-latex-thumb-none"></span>')
    + `<span class="doc-latex-label">${esc(label)}</span>`
    + (sub ? `<span class="doc-latex-sub">${esc(sub)}</span>` : '');
  b.title = sub ? `${label}: ${sub}` : label;
  group.appendChild(b);
  return b;
}

function _wireGroup(group, onPick) {
  const items = () => [...group.querySelectorAll('[role="radio"]')];
  group.addEventListener('click', (e) => {
    const b = e.target.closest('[role="radio"]');
    if (b) onPick(b.dataset.value);
  });
  group.addEventListener('keydown', (e) => {
    const list = items();
    const i = list.findIndex(b => b.getAttribute('aria-checked') === 'true');
    const step = { ArrowRight: 1, ArrowDown: 1, ArrowLeft: -1, ArrowUp: -1 }[e.key];
    if (!step || i < 0) return;
    e.preventDefault();
    const next = list[(i + step + list.length) % list.length];
    onPick(next.dataset.value);
    group.querySelector(`[data-value="${CSS.escape(next.dataset.value)}"]`)?.focus();
  });
}

/** Open the dialog. ``html()`` returns the editor's rendered HTML (diagrams as PNG) or ''. */
export async function openLatexExportDialog({ apiBase = '', docId, research = false, fileName = 'document', html = null } = {}) {
  if (!docId) return;
  const kind = research ? 'report' : 'document';
  const saved = (Storage.getJSON(STORE_KEY, {}) || {})[kind] || {};
  const state = { theme: '', variation: '', page_size: saved.page_size || 'A4' };
  let cat = null;
  const download = async (dlg) => {
    const btn = dlg.box.querySelector('[data-act="download"]');
    btn.disabled = true;
    btn.textContent = 'Typesetting…';
    try {
      const all = Storage.getJSON(STORE_KEY, {}) || {};
      all[kind] = { theme: state.theme, variation: state.variation, page_size: state.page_size };
      Storage.setJSON(STORE_KEY, all);
      const body = { theme: state.theme, variation: state.variation, page_size: state.page_size, ...appColours() };
      if (typeof html === 'function') {
        try { body.html = await html(); } catch (_) { /* stored content then */ }
      }
      const r = await fetch(`${apiBase}/api/document/${encodeURIComponent(docId)}/export-latex`, {
        method: 'POST', headers: { 'Content-Type': 'application/json' }, credentials: 'same-origin',
        body: JSON.stringify(body),
      });
      await throwIfNotOk(r, 'Export failed');
      const pdf = r.headers.get('X-Outis-Latex-Pdf') || '';
      const blob = await r.blob();
      const a = document.createElement('a');
      a.href = URL.createObjectURL(blob);
      a.download = `${fileName}-latex.zip`;
      document.body.appendChild(a);
      a.click();
      a.remove();
      setTimeout(() => URL.revokeObjectURL(a.href), 5000);
      dlg.close();
      const note = pdf === 'ok' ? 'LaTeX export downloaded (.tex files and the typeset PDF)'
        : pdf === 'failed' ? 'LaTeX export downloaded; TeX stopped with an error, see build-errors.txt in the zip'
          : 'LaTeX export downloaded (.tex files only: no sandbox to typeset the PDF)';
      if (pdf === 'failed') uiModule?.showError?.(note); else uiModule?.showToast?.(note);
    } catch (err) {
      btn.disabled = false;
      btn.textContent = 'Download';
      uiModule?.showError?.(`LaTeX export failed: ${err.message || err}`);
    }
  };
  const dlg = uiModule.styledDialog({
    id: 'doc-latex-overlay', title: research ? 'Export research report as LaTeX' : 'Export as LaTeX',
    titleId: 'doc-latex-title', closeButton: true, portal: true,
    classes: { overlay: 'modal doc-conflict-overlay', box: 'modal-content doc-conflict-box doc-latex-box' },
    body: `<div class="doc-latex-body">${loadingHtml('Loading themes…')}</div>`,
    buttons: [
      { label: 'Cancel', attrs: { 'data-act': 'cancel' }, onClick: (d) => d.close() },
      { label: 'Download', kind: 'primary', attrs: { 'data-act': 'download' }, disabled: true, onClick: download },
    ],
  });
  dlg.box.style.width = 'min(760px,calc(100vw - 32px))';
  const bodyEl = dlg.box.querySelector('.doc-latex-body');
  try {
    cat = await apiJson(`${apiBase}/api/latex/themes`);
  } catch (err) {
    bodyEl.innerHTML = errorHtml({ text: 'Could not load the LaTeX themes.' });
    return dlg;
  }
  const themes = (cat.kinds || {})[kind] || [];
  const def = (cat.defaults || {})[kind] || {};
  const pick = (list, want, fallback) => (list.some(x => x.id === want) ? want : fallback);
  state.theme = pick(themes, saved.theme, pick(themes, def.theme, themes[0]?.id));
  const themeOf = () => themes.find(t => t.id === state.theme) || themes[0];
  state.variation = pick(themeOf().variations, saved.variation, pick(themeOf().variations, def.variation, 'neutral'));
  bodyEl.innerHTML = `
    ${cat.sandbox ? '' : '<p class="doc-conflict-msg doc-latex-note">No sandbox container is set up, so the zip holds the .tex files without a typeset PDF.</p>'}
    <div class="doc-latex-section"><div class="doc-latex-heading" id="doc-latex-theme-h">Theme</div>
      <div class="doc-latex-grid" role="radiogroup" aria-labelledby="doc-latex-theme-h" data-group="theme"></div></div>
    <div class="doc-latex-section"><div class="doc-latex-heading" id="doc-latex-var-h">Variation</div>
      <div class="doc-latex-grid" role="radiogroup" aria-labelledby="doc-latex-var-h" data-group="variation"></div></div>
    <div class="doc-pdf-options doc-latex-paper"><label for="doc-latex-paper">Paper</label>
      <select id="doc-latex-paper"><option>A4</option><option>Letter</option></select></div>`;
  const tGroup = bodyEl.querySelector('[data-group="theme"]');
  const vGroup = bodyEl.querySelector('[data-group="variation"]');
  const paint = () => {
    tGroup.innerHTML = '';
    for (const t of themes) {
      const v = t.variations.find(x => x.id === state.variation) || t.variations[0];
      _radio(tGroup, { value: t.id, label: t.label, sub: t.blurb, thumb: v?.thumb, checked: t.id === state.theme });
    }
    vGroup.innerHTML = '';
    for (const v of themeOf().variations) {
      _radio(vGroup, { value: v.id, label: v.label, sub: `${v.fonts}, ${v.density === 'twocolumn' ? 'two columns' : v.density}`,
        thumb: v.thumb, checked: v.id === state.variation });
    }
  };
  _wireGroup(tGroup, (id) => { state.theme = id; paint(); });
  _wireGroup(vGroup, (id) => { state.variation = id; paint(); });
  const paper = bodyEl.querySelector('#doc-latex-paper');
  paper.value = state.page_size === 'Letter' ? 'Letter' : 'A4';
  paper.addEventListener('change', () => { state.page_size = paper.value; });
  paint();
  const dl = dlg.box.querySelector('[data-act="download"]');
  dl.disabled = false;
  tGroup.querySelector('[aria-checked="true"]')?.focus();
  return dlg;
}
