import { registerView, pushView, replaceView, sameView, isRestoring } from '../ui/window/viewHistory.js';
import vaultEditor from '../vault/editor.js';
import * as libraryFolders from './libraryFolders.js?v=20261027b9';

const KEY = 'library';
const ROOT = { tab: 'wiki' };
const SETTLE_MS = 250;
const OPEN_MS = 1000;
const RESTORE_WAIT_MS = 4000;

let _modal = null;
let _obs = null;
let _timer = 0;
let _openedAt = 0;
let _openDoc = null;

function _el() { return _modal && _modal.isConnected ? _modal : null; }

/** What the Library shows now (plain data). */
export function libraryView() {
  const modal = _el();
  if (!modal) return null;
  const tab = modal.querySelector('.lib-tab.active')?.dataset.doclibTab || 'wiki';
  const v = { tab };
  if (tab === 'documents') {
    if (modal.classList.contains('doclib-editing')) {
      const id = modal.querySelector('#doclib-doc-editor')?.dataset.docId;
      if (id) v.doc = id;
    } else {
      const folder = libraryFolders.currentFolderId();
      if (folder) v.folder = folder;
    }
  } else if (tab === 'wiki') {
    const host = modal.querySelector('.lib-notebook');
    const ctl = vaultEditor.currentEditor();
    if (host && ctl?.el && host.contains(ctl.el) && ctl.page?.path && !ctl.page.draft) {
      v.page = ctl.page.path;
      if (ctl.el.classList.contains('vault-ed-reading')) v.read = true;
      if (ctl.el.querySelector('.vault-ed-history-toggle')?.getAttribute('aria-pressed') === 'true') v.history = true;
    }
  }
  return v;
}

function _note() {
  clearTimeout(_timer);
  _timer = setTimeout(() => {
    const v = libraryView();
    if (!v || isRestoring(KEY)) return;
    if (Date.now() - _openedAt < OPEN_MS) replaceView(KEY, v);
    else pushView(KEY, v);
  }, SETTLE_MS);
}

function _relevant(records) {
  return records.some(r => !(r.target?.closest?.('.cm-editor, .cm-content')));
}

/** library.js: Library window built (each open makes a new element). */
export function watchLibrary(modal, { openDocument = null } = {}) {
  if (openDocument) _openDoc = openDocument;
  if (!modal || modal === _modal) return;
  _obs?.disconnect();
  _modal = modal;
  _openedAt = Date.now();
  _obs = new MutationObserver((recs) => { if (_relevant(recs)) _note(); });
  _obs.observe(modal, { subtree: true, childList: true, attributes: true, attributeFilter: ['class', 'aria-pressed'] });
  _note();
}

function _click(sel) { _el()?.querySelector(sel)?.click(); }

async function _restore(target) {
  const want = target || ROOT;
  const modal = _el();
  if (!modal) return false;
  const lib = window.libraryModule;
  const cur = libraryView() || {};
  if (want.tab === 'documents') {
    if (want.doc) {
      if (cur.doc !== want.doc) {
        if (!_openDoc) return false;
        _openDoc(want.doc);
      }
    } else {
      if (cur.tab !== 'documents' || cur.doc) _click('[data-doclib-tab="documents"]');
      libraryFolders.goFolder?.(want.folder || null);
    }
  } else if (want.tab === 'wiki') {
    if (cur.tab !== 'wiki') _click('[data-doclib-tab="wiki"]');
    if (want.page) {
      if (cur.page !== want.page) lib?.openPage?.(want.page, null, { history: !!want.history });
    } else if (cur.page) lib?.openWiki?.();
  } else if (cur.tab !== want.tab) {
    _click(`[data-doclib-tab="${want.tab}"]`);
  }
  const until = Date.now() + RESTORE_WAIT_MS;
  for (;;) {
    const now = libraryView();
    if (!now) return false;
    if (want.page && now.page === want.page) {
      const ctl = vaultEditor.currentEditor();
      if (!!now.read !== !!want.read) ctl?.setReading?.(!!want.read);
      if (!!now.history !== !!want.history) ctl?.el?.querySelector('.vault-ed-history-toggle')?.click();
    }
    if (sameView(libraryView(), want)) return true;
    if (Date.now() > until) { replaceView(KEY, libraryView()); return true; }
    await new Promise(r => setTimeout(r, 100));
  }
}

registerView(KEY, _restore);
