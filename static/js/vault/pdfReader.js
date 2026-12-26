import { wikiDialog } from './wikiGallery.js';
import { loadingHtml, errorHtml, emptyHtml } from '../ui/widgets/panelStates.js';
import { icon } from '../ui/widgets/icons.js';
import { esc as _esc } from '../ui/widgets/escape.js';
import { apiJson } from '../ui/boot/http.js';

export const COLOURS = ['yellow', 'green', 'blue', 'red'];
const COLOUR_LABELS = { yellow: 'Yellow', green: 'Green', blue: 'Blue', red: 'Red' };
const _i = (name) => icon(name, { size: 14 });

/** ``x.pdf#page=3`` / heading ``page=3`` -> 3, else 0. */
export function pageFromRef(ref) {
  const m = /(?:^|[#&])page=(\d+)/.exec(String(ref || ''));
  return m ? Number(m[1]) : 0;
}

/** Client rects (DOMRect-like) inside page box ``box`` -> merged [x, y, w, h] page fractions. */
export function rectsToFractions(rects, box) {
  const out = [];
  for (const r of rects) {
    const x0 = Math.max(r.left, box.left), x1 = Math.min(r.right, box.right);
    const y0 = Math.max(r.top, box.top), y1 = Math.min(r.bottom, box.bottom);
    if (x1 - x0 < 1 || y1 - y0 < 1) continue;
    out.push([(x0 - box.left) / box.width, (y0 - box.top) / box.height, (x1 - x0) / box.width, (y1 - y0) / box.height]);
  }
  out.sort((a, b) => a[1] - b[1] || a[0] - b[0]);
  const merged = [];
  for (const r of out) {
    const last = merged[merged.length - 1];
    if (last && Math.abs(last[1] - r[1]) < 0.004 && Math.abs(last[3] - r[3]) < 0.006 && r[0] <= last[0] + last[2] + 0.01) {
      const right = Math.max(last[0] + last[2], r[0] + r[2]);
      last[2] = right - last[0];
    } else merged.push([...r]);
  }
  return merged.map(r => r.map(v => Math.round(v * 100000) / 100000));
}

class PdfReader {
  constructor(root, path, opts = {}) {
    this.root = root;
    this.path = path;
    this.opts = opts;
    this.info = null;
    this.colour = COLOURS[0];
    this.loaded = new Set();
  }

  async load() {
    this.root.innerHTML = loadingHtml('Opening the PDF…');
    try {
      this.info = await apiJson('/api/vault/pdf?' + new URLSearchParams({ path: this.path }));
    } catch (err) {
      this.root.innerHTML = errorHtml({ text: err.message || "Couldn't open the PDF." });
      return false;
    }
    this.path = this.info.path;
    this._build();
    return true;
  }

  _build() {
    const n = this.info.pages.length;
    this.root.innerHTML = `
      <div class="wiki-pdf-bar" role="toolbar" aria-label="PDF tools">
        <span class="wiki-pdf-count">${n} page${n === 1 ? '' : 's'}</span>
        <span class="wiki-canvas-sep"></span>
        <label class="wiki-pdf-colour">${_i('highlighter')}<select aria-label="Highlight colour">${COLOURS.map(c => `<option value="${c}">${COLOUR_LABELS[c]}</option>`).join('')}</select></label>
        <button type="button" class="memory-toolbar-btn" data-act="list" title="Highlights of this PDF" aria-pressed="false">${_i('list')}<span>Highlights</span> <span class="wiki-pdf-hl-count"></span></button>
        <button type="button" class="memory-toolbar-btn" data-act="card" title="Put the highlights on a wiki page, each linking back to its page">${_i('file-plus')}<span>Make a card</span></button>
        <a class="memory-toolbar-btn" href="/api/vault/file?${new URLSearchParams({ path: this.path })}" target="_blank" rel="noopener" title="Open in the browser's own viewer">${_i('external-link')}<span>Open</span></a>
      </div>
      <div class="wiki-pdf-main">
        <div class="wiki-pdf-pages" tabindex="0" aria-label="Pages">${this.info.pages.map(p => `
          <div class="wiki-pdf-page" data-page="${p.page}" style="aspect-ratio:${p.width} / ${p.height}">
            <img alt="Page ${p.page}" draggable="false">
            <div class="wiki-pdf-marks"></div>
            <div class="wiki-pdf-text"></div>
            <span class="wiki-pdf-num">${p.page}</span>
          </div>`).join('')}
        </div>
        <aside class="wiki-pdf-list" hidden aria-label="Highlights"></aside>
      </div>
      <button type="button" class="confirm-btn confirm-btn-primary wiki-pdf-hl-btn" hidden>${_i('highlighter')} Highlight</button>`;
    this.pagesEl = this.root.querySelector('.wiki-pdf-pages');
    this.listEl = this.root.querySelector('.wiki-pdf-list');
    this.hlBtn = this.root.querySelector('.wiki-pdf-hl-btn');
    this.root.querySelector('.wiki-pdf-colour select').addEventListener('change', (e) => { this.colour = e.target.value; });
    this.root.querySelector('.wiki-pdf-bar').addEventListener('click', (e) => {
      const b = e.target.closest('button[data-act]');
      if (!b) return;
      if (b.dataset.act === 'list') this.toggleList();
      if (b.dataset.act === 'card') this.makeCard();
    });
    this.observer = new IntersectionObserver((entries) => {
      for (const en of entries) if (en.isIntersecting) this._loadPage(en.target);
    }, { root: this.pagesEl, rootMargin: '600px 0px' });
    for (const el of this.pagesEl.querySelectorAll('.wiki-pdf-page')) this.observer.observe(el);
    this.resize = new ResizeObserver(() => { for (const el of this.pagesEl.querySelectorAll('.wiki-pdf-page.is-loaded')) this._fitText(el); });
    this.resize.observe(this.pagesEl);
    this.pagesEl.addEventListener('pointerup', () => setTimeout(() => this._selectionButton(), 0));
    this.pagesEl.addEventListener('keyup', (e) => { if (e.shiftKey) this._selectionButton(); });
    this.pagesEl.addEventListener('scroll', () => { this.hlBtn.hidden = true; }, { passive: true });
    this.hlBtn.addEventListener('pointerdown', (e) => e.preventDefault());
    this.hlBtn.addEventListener('click', () => this.highlightSelection());
    this.pagesEl.addEventListener('click', (e) => {
      if (!window.getSelection()?.isCollapsed) return;
      const mark = document.elementsFromPoint(e.clientX, e.clientY).find(el => el.classList?.contains('wiki-pdf-mark'));
      if (mark) this._markMenu(mark.dataset.id, e);
    });
    this._drawAllMarks();
    if (this.opts.page) this.goTo(this.opts.page);
  }

  goTo(page) {
    const el = this.pagesEl.querySelector(`.wiki-pdf-page[data-page="${Number(page)}"]`);
    if (!el) return;
    this._loadPage(el);
    requestAnimationFrame(() => el.scrollIntoView({ block: 'start' }));
  }

  async _loadPage(el) {
    const page = Number(el.dataset.page);
    if (this.loaded.has(page)) return;
    this.loaded.add(page);
    const width = Math.min(2400, Math.round((el.clientWidth || 800) * (window.devicePixelRatio || 1)));
    el.querySelector('img').src = '/api/vault/pdf/page?' + new URLSearchParams({ path: this.path, page, width });
    try {
      const data = await apiJson('/api/vault/pdf/text?' + new URLSearchParams({ path: this.path, page }));
      const layer = el.querySelector('.wiki-pdf-text');
      layer.innerHTML = (data.runs || []).map(r => `<span style="left:${r.x * 100}%;top:${r.y * 100}%" data-h="${r.h}" data-w="${r.w}">${_esc(r.text)}</span>`).join(' ');
      el.classList.add('is-loaded');
      this._fitText(el);
    } catch (_) { /* image still shows; no selection on this page */ }
  }

  _fitText(el) {
    const h = el.clientHeight, w = el.clientWidth;
    if (!h) return;
    for (const s of el.querySelectorAll('.wiki-pdf-text span')) {
      s.style.fontSize = `${Math.max(1, Number(s.dataset.h) * h)}px`;
      s.style.transform = '';
      const natural = s.scrollWidth;
      const want = Number(s.dataset.w) * w;
      if (natural > 0 && want > 0) s.style.transform = `scaleX(${want / natural})`;
    }
  }

  // ── highlights ──────────────────────────────────────────────────

  _drawAllMarks() {
    for (const el of this.pagesEl.querySelectorAll('.wiki-pdf-page')) {
      const page = Number(el.dataset.page);
      el.querySelector('.wiki-pdf-marks').innerHTML = this.info.highlights.filter(h => h.page === page).map(h =>
        h.rects.map(r => `<span class="wiki-pdf-mark wiki-pdf-mark-${_esc(h.colour)}" data-id="${_esc(h.id)}" title="${_esc(h.text)}" style="left:${r[0] * 100}%;top:${r[1] * 100}%;width:${r[2] * 100}%;height:${r[3] * 100}%"></span>`).join('')).join('');
    }
    const n = this.info.highlights.length;
    this.root.querySelector('.wiki-pdf-hl-count').textContent = n ? `(${n})` : '';
    if (!this.listEl.hidden) this._renderList();
  }

  _selectionPages() {
    const sel = window.getSelection();
    if (!sel || sel.isCollapsed || !sel.rangeCount) return [];
    const range = sel.getRangeAt(0);
    if (!this.pagesEl.contains(range.commonAncestorContainer)) return [];
    const rects = [...range.getClientRects()];
    const out = [];
    for (const el of this.pagesEl.querySelectorAll('.wiki-pdf-page.is-loaded')) {
      if (!range.intersectsNode(el)) continue;
      const box = el.getBoundingClientRect();
      const fr = rectsToFractions(rects, box);
      if (!fr.length) continue;
      const part = document.createRange();
      const layer = el.querySelector('.wiki-pdf-text');
      part.selectNodeContents(layer);
      if (range.compareBoundaryPoints(window.Range.START_TO_START, part) > 0) part.setStart(range.startContainer, range.startOffset);
      if (range.compareBoundaryPoints(window.Range.END_TO_END, part) < 0) part.setEnd(range.endContainer, range.endOffset);
      out.push({ page: Number(el.dataset.page), rects: fr, text: part.toString().replace(/\s+/g, ' ').trim() });
    }
    return out;
  }

  _selectionButton() {
    const parts = this._selectionPages();
    if (!parts.length) { this.hlBtn.hidden = true; return; }
    const range = window.getSelection().getRangeAt(0);
    const r = range.getBoundingClientRect();
    const host = this.root.getBoundingClientRect();
    this.hlBtn.hidden = false;
    this.hlBtn.style.left = `${Math.max(8, r.left - host.left)}px`;
    this.hlBtn.style.top = `${Math.max(8, r.bottom - host.top + 6)}px`;
  }

  async highlightSelection() {
    const parts = this._selectionPages();
    this.hlBtn.hidden = true;
    if (!parts.length) return;
    try {
      for (const p of parts) {
        const made = await apiJson('/api/vault/pdf/highlights', { body: { path: this.path, colour: this.colour, ...p } });
        this.info.highlights.push(made);
      }
      window.getSelection()?.removeAllRanges();
      this.info.highlights.sort((a, b) => a.page - b.page || a.rects[0][1] - b.rects[0][1]);
      this._drawAllMarks();
    } catch (err) { window.uiModule?.showToast?.(err.message || 'Highlight not saved'); }
  }

  async _markMenu(id, ev) {
    const h = this.info.highlights.find(x => x.id === id);
    if (!h) return;
    const { openContextMenu } = await import('../ui/widgets/contextMenu.js');
    openContextMenu([
      ...COLOURS.filter(c => c !== h.colour).map(c => ({ label: COLOUR_LABELS[c], action: () => this._recolour(h, c) })),
      { label: 'Remove highlight', action: () => this._remove(h) },
    ], { x: ev.clientX, y: ev.clientY });
  }

  async _recolour(h, colour) {
    try {
      Object.assign(h, await apiJson('/api/vault/pdf/highlights', { method: 'PATCH', body: { path: this.path, id: h.id, colour } }));
      this._drawAllMarks();
    } catch (err) { window.uiModule?.showToast?.(err.message || 'Not changed'); }
  }

  async _remove(h) {
    try {
      await apiJson('/api/vault/pdf/highlights?' + new URLSearchParams({ path: this.path, id: h.id }), { method: 'DELETE' });
      this.info.highlights = this.info.highlights.filter(x => x.id !== h.id);
      this._drawAllMarks();
    } catch (err) { window.uiModule?.showToast?.(err.message || 'Not removed'); }
  }

  toggleList() {
    this.listEl.hidden = !this.listEl.hidden;
    this.root.querySelector('[data-act="list"]').setAttribute('aria-pressed', String(!this.listEl.hidden));
    if (!this.listEl.hidden) this._renderList();
  }

  _renderList() {
    const items = this.info.highlights;
    this.listEl.innerHTML = items.length ? `<ul class="wiki-pdf-hl-list">${items.map(h => `
      <li class="wiki-pdf-hl-item wiki-pdf-hl-${_esc(h.colour)}" data-id="${_esc(h.id)}">
        <button type="button" class="wiki-pdf-hl-go" data-page="${h.page}"><span class="wiki-pdf-hl-page">p. ${h.page}</span> ${_esc(h.text || '(no text)')}</button>
        <button type="button" class="doc-action-icon-btn wiki-pdf-hl-del" title="Remove highlight" aria-label="Remove highlight">${_i('trash-2')}</button>
      </li>`).join('')}</ul>` : emptyHtml({ text: 'No highlights yet: select text on a page, then Highlight.' });
    this.listEl.onclick = (e) => {
      const go = e.target.closest('.wiki-pdf-hl-go');
      if (go) { this.goTo(Number(go.dataset.page)); return; }
      const del = e.target.closest('.wiki-pdf-hl-del');
      if (del) { const h = items.find(x => x.id === del.closest('li').dataset.id); if (h) this._remove(h); }
    };
  }

  async makeCard() {
    if (!this.info.highlights.length) { window.uiModule?.showToast?.('No highlights yet: select text on a page, then Highlight'); return; }
    const stem = this.path.replace(/\.pdf$/i, '');
    const page = await window.uiModule?.styledPrompt?.('Wiki page for the highlights (made if missing; its Highlights section is replaced)',
      { title: 'Make a card', defaultValue: `${stem} notes`, maxLength: 300, confirmText: 'Make card' });
    if (page == null || !page.trim()) return;
    let out;
    try {
      out = await apiJson('/api/vault/pdf/card', { body: { path: this.path, page_path: page.trim() } });
    } catch (err) { window.uiModule?.showToast?.(err.message || 'Card not made'); return; }
    const ui = window.uiModule;
    const msg = `${out.count} highlight${out.count === 1 ? '' : 's'} on ${out.path.replace(/\.md$/i, '')}`;
    this.lastCard = out;
    ui?.undoToastFor?.(msg, async () => {
      try { await apiJson('/api/vault/undo', { body: { job: out.job }, fallback: 'Undo failed' }); ui.showToast('Card undone'); } catch (err) { ui.showError?.(`Could not undo the card: ${err.message || err}`); }
    }, { replay: { kind: 'vault-undo', args: { job: out.job } } });
  }

  close() {
    this.observer?.disconnect();
    this.resize?.disconnect();
  }
}

/** Open wiki PDF ``path`` in the reader (``opts.page`` = first page shown, ``opts.onOpenPage``). */
export async function openPdfReader(path, opts = {}) {
  const dlg = wikiDialog({ title: String(path || '').split('/').pop(), className: 'wiki-pdf-dialog' });
  dlg.box.dataset.pdfPath = path;
  const reader = new PdfReader(dlg.body, path, {
    ...opts, onOpenPage: opts.onOpenPage ? (p) => { dlg.close(null); opts.onOpenPage(p); } : null,
  });
  dlg.box._pdfReader = reader;
  dlg.done.then(() => reader.close());
  await reader.load();
  return reader;
}

const pdfReaderModule = { openPdfReader, pageFromRef, rectsToFractions };
export default pdfReaderModule;
