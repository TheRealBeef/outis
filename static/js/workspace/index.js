import Storage, { KEYS } from '../ui/boot/storage.js';
import uiModule from '../ui/widgets/ui.js?v=20261027b9';
import { smallDialog } from '../ui/window/shell.js';
import { emptyHtml } from '../ui/widgets/panelStates.js';
import { icon } from '../ui/widgets/icons.js';
import { apiJson } from '../ui/boot/http.js';

const API_BASE = window.location.origin;
const _FOLDER_SVG = icon('folder', { size: 15, cls: 'workspace-row-icon' });
const _UP_SVG = icon('arrow-up', { size: 15, cls: 'workspace-row-icon' });
let _modal = null;
let _dlg = null;
let _curPath = '';
let _defaultWorkspaceLoad = null;

export function getWorkspace() {
  return Storage.get(KEYS.WORKSPACE, '') || '';
}

function _basename(p) {
  if (!p) return '';
  const parts = p.replace(/[\\/]+$/, '').split(/[\\/]/);
  return parts[parts.length - 1] || p;
}

function _isChatMode() {
  return typeof window.__outisGetChatMode === 'function' && window.__outisGetChatMode() === 'chat';
}

export function syncWorkspaceIndicator(path) {
  const chat = _isChatMode();
  const pill = document.getElementById('workspace-indicator-btn');
  const name = document.getElementById('workspace-indicator-name');
  const overflow = document.getElementById('overflow-workspace-btn');
  if (pill) {
    pill.style.display = (path && !chat) ? '' : 'none';
    pill.classList.toggle('active', !!path);
    if (path) pill.title = `Agent folder: ${path}\nFile tools are confined here; shell commands start here but are not sandboxed and can reach outside it.\nClick to pick another folder. Click X to clear.`;
  }
  if (name) name.textContent = path ? _basename(path) : '';
  if (overflow) {
    overflow.style.display = chat ? 'none' : '';
    overflow.classList.toggle('active', !!path);
  }
  try { document.dispatchEvent(new CustomEvent('overflow-state-change')); } catch (_) {}
}

export function applyMode(_mode) {
  syncWorkspaceIndicator(getWorkspace());
}

export function setWorkspace(path) {
  if (path) Storage.set(KEYS.WORKSPACE, path);
  else Storage.remove(KEYS.WORKSPACE);
  syncWorkspaceIndicator(path || '');
}

/** Validate typed path server-side, persist canonical form. Returns {ok, path|null}. */
export async function vetAndSetWorkspace(path) {
  try {
    const res = await fetch(`${API_BASE}/api/workspace/vet?path=${encodeURIComponent(path)}`, { credentials: 'same-origin' });
    if (!res.ok) return { ok: false, path: null };
    const data = await res.json();
    if (data.ok && data.path) {
      setWorkspace(data.path);
      return { ok: true, path: data.path };
    }
    return { ok: false, path: null };
  } catch (e) {
    return { ok: false, path: null };
  }
}

export async function loadDefaultWorkspace() {
  if (_defaultWorkspaceLoad) return _defaultWorkspaceLoad;
  _defaultWorkspaceLoad = fetch(`${API_BASE}/api/workspace/default`, { credentials: 'same-origin' })
    .then(async (res) => {
      if (!res.ok) return { ok: false, path: null };
      const data = await res.json();
      if (data.ok && data.path && !getWorkspace()) {
        setWorkspace(data.path);
        return { ok: true, path: data.path };
      }
      return { ok: false, path: null };
    })
    .catch(() => ({ ok: false, path: null }));
  return _defaultWorkspaceLoad;
}

export function clearWorkspace() {
  setWorkspace('');
  if (uiModule && uiModule.showToast) uiModule.showToast('Agent folder cleared');
}

function _load(path, fallback) {
  return apiJson(`${API_BASE}/api/workspace/browse`, { query: { path }, fallback });
}

function _render(data) {
  if (!_modal) return;
  _curPath = data.path;
  const body = _modal.querySelector('#workspace-body');
  const pathEl = _modal.querySelector('#workspace-cur-path');
  if (pathEl) {
    pathEl.value = data.path;
    pathEl.title = data.path;
  }
  let rows = '';
  if (data.parent) {
    rows += `<div class="workspace-row workspace-up" data-path="${encodeURIComponent(data.parent)}">${_UP_SVG}<span>Up one folder</span></div>`;
  }
  for (const d of data.dirs) {
    rows += `<div class="workspace-row" data-path="${encodeURIComponent(d.path)}">${_FOLDER_SVG}<span>${uiModule.esc(d.name)}</span></div>`;
  }
  if (data.truncated) {
    rows += emptyHtml({ text: 'Too many folders to list. Type or paste a path above to jump in.', compact: true });
  }
  const noDirs = emptyHtml({ text: 'No subfolders', compact: true });
  if (!data.dirs.length && !data.parent) rows = noDirs;
  body.innerHTML = rows || noDirs;
  body.querySelectorAll('.workspace-row').forEach((row) => {
    row.addEventListener('click', () => _navigate(decodeURIComponent(row.dataset.path)));
  });
  // Roots/sensitive dirs browsable, never bindable; backend rejects too.
  const useBtn = _modal.querySelector('#workspace-use');
  if (useBtn) {
    useBtn.disabled = data.selectable === false;
    useBtn.title = data.selectable === false ? 'This folder cannot be used as the agent folder' : '';
  }
}

async function _navigate(path) {
  try {
    _render(await _load(path, 'Could not open folder'));
  } catch (e) {
    if (uiModule && uiModule.showError) uiModule.showError(e.message);
  }
}

// Picker is a smallDialog (Escape, backdrop, Tab trap, focus).
function _openDialog() {
  const dlg = smallDialog({
    id: 'workspace-modal',
    title: 'Agent folder',
    icon: icon('folder', { size: 14 }),
    className: 'workspace-dialog',
    classes: { foot: 'modal-footer workspace-footer' },
    body: `
      <input type="text" class="styled-prompt-input workspace-cur" id="workspace-cur-path"
             spellcheck="false" autocomplete="off" autocapitalize="off" autocorrect="off"
             aria-label="Folder path"
             placeholder="Type or paste a folder path, then press Enter" />
      <p class="muted workspace-note">File tools are <strong>confined</strong> to this folder. Shell commands start here but are <strong>not sandboxed</strong> and can reach outside it. The agent folder scopes the tools; it is not a security boundary.</p>
      <div class="workspace-body" id="workspace-body"></div>`,
    buttons: [
      { id: 'workspace-cancel', kind: 'secondary', label: 'Cancel', value: null },
      { id: 'workspace-use', kind: 'primary', html: `${_FOLDER_SVG}Use this folder`, onClick: (d) => {
        setWorkspace(_curPath);
        if (uiModule && uiModule.showToast) uiModule.showToast(`Agent folder set: ${_basename(_curPath)}`);
        d.close(true);
      } },
    ],
    focus: '#workspace-cur-path',
    onClose: () => { if (_dlg === dlg) { _dlg = null; _modal = null; } },
  });
  _dlg = dlg;
  _modal = dlg.box;
  _modal.querySelector('#workspace-cur-path').addEventListener('keydown', (e) => {
    if (e.key === 'Enter') {
      e.preventDefault();
      const v = e.target.value.trim();
      if (v) _navigate(v);
    }
  });
  return dlg;
}

export async function openWorkspaceBrowser() {
  if (!_dlg) _openDialog();
  try {
    _render(await _load(getWorkspace() || '', 'Could not browse folders'));
  } catch (e) {
    if (uiModule && uiModule.showError) uiModule.showError(e.message);
  }
}

export function closeWorkspaceBrowser() {
  if (_dlg) _dlg.close(null);
}

export function initWorkspace() {
  const current = getWorkspace();
  syncWorkspaceIndicator(current);
  if (!current) loadDefaultWorkspace();
  const overflow = document.getElementById('overflow-workspace-btn');
  if (overflow) overflow.addEventListener('click', openWorkspaceBrowser);
  const pill = document.getElementById('workspace-indicator-btn');
  if (pill) {
    pill.addEventListener('click', openWorkspaceBrowser);
    const clearBtn = pill.querySelector('.tool-indicator-x');
    if (clearBtn) {
      clearBtn.addEventListener('click', (e) => {
        e.stopPropagation();
        clearWorkspace();
      });
    }
  }
}

export default { initWorkspace, openWorkspaceBrowser, getWorkspace, setWorkspace, vetAndSetWorkspace, loadDefaultWorkspace, clearWorkspace, syncWorkspaceIndicator, applyMode };
