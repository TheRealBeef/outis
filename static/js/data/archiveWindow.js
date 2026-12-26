import { registerOpener } from '../ui/window/registry.js';
import { buildToolWindow, focusIntoWindow } from '../ui/window/shell.js';
import { enhanceTabStrip } from '../ui/widgets/libraryChrome.js';
import { isWindowShown } from '../ui/window/toolWindowZOrder.js';
import { liveWindow } from '../ui/window/liveWindow.js';
import { isPhone } from '../ui/boot/viewport.js';
import { icon, CONCEPT } from '../ui/widgets/icons.js';

const ID = 'archive-window';
const KEY = 'archive';
const TABS = ['archive', 'trash'];

let _win = null;
let _view = 'archive';
let _tabStrip = null;
let _live = null;

function _open() { return !!(_win?.isOpen() && isWindowShown(document.getElementById(ID))); }

function _setTab(view) {
  const modal = document.getElementById(ID);
  if (!modal) return;
  modal.querySelectorAll('.archive-tab').forEach((b) => {
    const on = b.dataset.tab === view;
    b.classList.toggle('active', on);
    b.setAttribute('aria-selected', String(on));
    b.tabIndex = on ? 0 : -1;
  });
  modal.querySelectorAll('[data-archive-panel]').forEach((p) => { p.style.display = p.dataset.archivePanel === view ? 'flex' : 'none'; });
  _tabStrip?.sync?.();
}

async function _show(view, { kind, source } = {}) {
  _view = TABS.includes(view) ? view : 'archive';
  _setTab(_view);
  const panel = document.querySelector(`#${ID} [data-archive-panel="${_view}"]`);
  if (!panel) return;
  if (_view === 'trash') {
    const m = await import('./trash.js');
    if (source !== undefined) m.setTrashFilter(source);
    m.mountTrash(panel);
  } else {
    const m = await import('./archive.js');
    m.mountArchive(panel, { kind, onOpen: () => { if (isPhone()) closeArchive(); } });
  }
  _live?.sync();
}

/** Open (or raise) the window on `view` ('archive' | 'trash'); `kind` = Archive chip, `source` = Trash filter. */
export function openArchive({ view, kind, source } = {}) {
  const modal = document.getElementById(ID);
  if (_win?.isOpen() && modal) {
    modal.classList.remove('hidden', 'modal-minimized');
    if (view || kind !== undefined || source !== undefined) _show(view || (source !== undefined ? 'trash' : 'archive'), { kind, source });
    focusIntoWindow(modal);
    return;
  }
  _win = buildToolWindow({
    id: ID, titleId: 'archive-window-title', closeId: 'archive-window-close',
    title: 'Archive & Trash', icon: icon(CONCEPT.archive, { size: 14 }),
    contentClass: 'automations-modal-content archive-window-content',
    onClose: () => closeArchive(),
    body: `
      <div class="lib-tabs automations-tabs archive-tabs" role="tablist" aria-label="Archive and Trash">
        <button type="button" class="lib-tab automations-tab archive-tab" role="tab" data-tab="archive" id="archive-tab-archive" aria-controls="archive-panel-archive">
          ${icon(CONCEPT.archive, { size: 12 })}<span>Archive</span>
        </button>
        <button type="button" class="lib-tab automations-tab archive-tab" role="tab" data-tab="trash" id="archive-tab-trash" aria-controls="archive-panel-trash">
          ${icon(CONCEPT.trash, { size: 12 })}<span>Trash</span>
        </button>
      </div>
      <div class="modal-body automations-body archive-body">
        <div class="admin-card archive-panel" id="archive-panel-archive" data-archive-panel="archive" role="tabpanel" aria-labelledby="archive-tab-archive" style="flex:1;display:flex;flex-direction:column;overflow:hidden;"></div>
        <div class="admin-card archive-panel" id="archive-panel-trash" data-archive-panel="trash" role="tabpanel" aria-labelledby="archive-tab-trash" style="flex:1;display:none;flex-direction:column;overflow:hidden;"></div>
      </div>`,
  });
  const tabs = _win.modal.querySelector('.archive-tabs');
  tabs.querySelectorAll('.archive-tab').forEach(b => b.addEventListener('click', () => { if (b.dataset.tab !== _view) _show(b.dataset.tab); }));
  _tabStrip = enhanceTabStrip(tabs, { label: 'Archive and Trash' });
  _show(view || (source !== undefined ? 'trash' : _view), { kind, source });
  requestAnimationFrame(() => focusIntoWindow(_win?.modal));
}

export function closeArchive() {
  const win = _win;
  _win = null;
  if (win) win.close();
  _live?.sync();
}

export function isArchiveOpen() { return _open(); }

_live = liveWindow(KEY, ['chats', 'wiki', 'memory', 'entities', 'research'], async () => {
  if (_view === 'trash') (await import('./trash.js')).mountTrash(document.getElementById('archive-panel-trash'));
  else (await import('./archive.js')).refreshArchive();
}, { root: ID, isOpen: () => _open() });

registerOpener(KEY, ({ toggle, view, kind, source } = {}) => {
  if (toggle && _open()) { closeArchive(); return; }
  openArchive({ view, kind, source });
});

if (typeof document !== 'undefined') {
  document.addEventListener('outis:settings-panel-activated', (e) => {
    if (e.detail?.tab !== 'archive') return;
    const settings = document.getElementById('settings-modal');
    if (settings && !settings.classList.contains('hidden')) settings.querySelector('.close-btn')?.click();
    openArchive({ view: 'archive' });
  });
  document.addEventListener('click', (e) => {
    if (e.target?.closest?.('#archive-window-open-btn')) openArchive({ view: 'archive' });
  });
}

const archiveWindowModule = { openArchive, closeArchive, isArchiveOpen };
if (typeof window !== 'undefined') window.archiveWindowModule = archiveWindowModule;
export default archiveWindowModule;
