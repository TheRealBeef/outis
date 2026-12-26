import { THEMES, DEFAULT_THEME, themeLabel } from '../ui/theme/catalog.js';
import { getSaved, getCustomThemes, applyThemeByName } from '../ui/theme/index.js?v=20261027b9';
import { esc } from '../ui/widgets/escape.js';
import { toolWindows, layoutKeyFor, windowIcon, openWindow } from '../ui/window/registry.js';
import { windowVisKey, isWindowVisible } from '../ui/window/uiVisibility.js?v=20261027b9';

export const CHAT_WIDTH_FULL = 1420;
const FULL_KEY = 'chat-fullwidth';


function _themeName() {
  const s = getSaved();
  return (s && s.name) || DEFAULT_THEME;
}

function _label(name) {
  if (THEMES[name]) return themeLabel(name);
  return name === 'custom' ? 'Custom' : name;
}

function _swatch(name, c, custom, active) {
  return `<button type="button" class="theme-swatch set-theme-swatch${active ? ' active' : ''}" data-theme="${esc(name)}"`
    + `${custom ? ' data-custom="1"' : ''} aria-pressed="${active}" title="${esc(_label(name))}">`
    + `<span class="theme-swatch-colors"><span style="background:${c.bg}"></span><span style="background:${c.panel}"></span>`
    + `<span style="background:${c.fg}"></span><span style="background:${c.red}"></span></span>`
    + `<span class="theme-swatch-name">${esc(_label(name))}</span></button>`;
}

export function renderThemeCard() {
  const nameEl = document.getElementById('appearance-theme-name');
  const grid = document.getElementById('appearance-theme-swatches');
  const current = _themeName();
  if (nameEl) nameEl.textContent = _label(current);
  if (grid) {
    const custom = Object.entries(getCustomThemes() || {}).filter(([n]) => !THEMES[n]);
    const focus = grid.contains(document.activeElement) ? document.activeElement.dataset.theme : null;
    grid.innerHTML = Object.entries(THEMES).map(([n, c]) => _swatch(n, c, false, n === current)).join('')
      + custom.map(([n, c]) => _swatch(n, c, true, n === current)).join('');
    if (focus) {
      const again = [...grid.querySelectorAll('.set-theme-swatch')].find(b => b.dataset.theme === focus);
      if (again) again.focus({ preventScroll: true });
    }
  }
  const sel = document.getElementById('set-theme-mode');
  if (sel && window.odyThemeMode) sel.value = window.odyThemeMode.mode();
}

function _applyTheme(name) {
  const sel = `.theme-swatch[data-theme="${CSS.escape(name)}"]`;
  const sw = document.querySelector(`#themeGrid ${sel}, #themeUserGrid ${sel}`);
  if (sw) sw.click(); else applyThemeByName(name);
  renderThemeCard();
}

function _wireThemeCard(panel) {
  const grid = panel.querySelector('#appearance-theme-swatches');
  if (grid) grid.addEventListener('click', (e) => {
    const b = e.target.closest('.set-theme-swatch');
    if (b) _applyTheme(b.dataset.theme);
  });
  const sel = panel.querySelector('#set-theme-mode');
  if (sel) sel.addEventListener('change', () => {
    window.odyThemeMode?.setMode(sel.value);
    renderThemeCard();
  });
  window.addEventListener('outis:theme-saved', renderThemeCard);
  window.addEventListener('outis:theme-mode', renderThemeCard);
}


function _vis() { return typeof window.loadUIVis === 'function' ? window.loadUIVis() : {}; }

export function syncChatWidth() {
  const r = document.getElementById('set-chat-width');
  const out = document.getElementById('set-chat-width-value');
  if (!r) return;
  const full = _vis()[FULL_KEY] === true;
  const w = window.odyLook ? window.odyLook.layout().chatWidth : 800;
  r.value = String(full ? CHAT_WIDTH_FULL : w);
  const text = full ? 'Full' : `${w} px`;
  if (out) out.textContent = text;
  r.setAttribute('aria-valuetext', full ? 'Full window width' : text);
}

function _setChatWidth(v) {
  const full = v >= CHAT_WIDTH_FULL;
  const vis = _vis();
  if (full) vis[FULL_KEY] = true; else delete vis[FULL_KEY];
  if (typeof window.saveUIVis === 'function') window.saveUIVis(vis);
  if (typeof window.applyUIVis === 'function') window.applyUIVis(vis);
  if (!full && window.odyLook) window.odyLook.setLayout({ ...window.odyLook.layout(), chatWidth: v });
  syncChatWidth();
}

function _wireChatWidth(panel) {
  const r = panel.querySelector('#set-chat-width');
  if (!r) return;
  r.addEventListener('input', () => _setChatWidth(Number(r.value)));
  window.addEventListener('outis:layout-changed', syncChatWidth);
  window.addEventListener('outis-ui-vis-changed', syncChatWidth);
}


const STRIPE_LABELS = { left: 'Left', right: 'Right', top: 'Top', bottom: 'Bottom', none: 'No icon' };
const MODE_LABELS = { docked: 'Docked', floating: 'Floating', overlay: 'Over the chat' };
const DEFAULT_MODE_LABELS = { floating: 'Floating', docked: 'Docked' };
const CHAT_LABELS = { center: 'Centre (home)', left: 'Left area', right: 'Right area', top: 'Top area', bottom: 'Bottom area' };
const SIZE_LABELS = { small: 'Small', medium: 'Medium', large: 'Large' };

function _dock() { return window.odyDockAreas || null; }

/** Windows the page lists: registry windows with their own frame (no popups, no views). */
export function settingsWindows() {
  return toolWindows().filter(w => w.el && !w.popup && layoutKeyFor(w.el) === w.key);
}

function _sel(attrs, label, opts, cur) {
  return `<select class="settings-select" ${attrs} aria-label="${esc(label)}">`
    + opts.map(([v, t]) => `<option value="${esc(v)}"${v === cur ? ' selected' : ''}>${esc(t)}</option>`).join('')
    + '</select>';
}

function _cell(label, html, cls = '') {
  return `<td${html && label ? ` data-label="${label}"` : ''}${cls ? ` class="${cls}"` : ''}>${html || ''}</td>`;
}

function _row(key, name, cells, title = '') {
  return `<tr data-window-row="${esc(key)}"><td data-label="Window"${title ? ` title="${esc(title)}"` : ''}>${name}</td>`
    + _cell('Stripe', cells.stripe, 'set-window-stripe') + _cell('Opens', cells.mode)
    + _cell('Size', cells.size) + _cell('Shown', cells.shown, 'set-table-check')
    + _cell('', cells.open, 'set-table-check') + '</tr>';
}

export function renderWindowsCard() {
  const host = document.getElementById('appearance-window-list');
  const store = _dock();
  if (!host || !store) return;
  const st = store.layoutState();
  const areas = ['left', 'right'].concat(['top', 'bottom'].filter(a => st.areaOn[a]));
  const vis = _vis();
  const sizes = store.WINDOW_SIZES || ['small', 'medium', 'large'];
  const byKey = new Map(st.windows.map(w => [w.key, w]));
  const wins = settingsWindows();
  const defMode = store.defaultMode ? store.defaultMode() : 'floating';
  const sig = JSON.stringify([areas, st.windows, st.chat || null, defMode,
    wins.map(w => [w.key, store.windowSize ? store.windowSize(w.key) : null, isWindowVisible(w.key, vis)])]);
  if (host.dataset.sig === sig) return;
  host.dataset.sig = sig;
  const focusId = host.contains(document.activeElement) ? document.activeElement.id : '';
  const none = '<span class="admin-toggle-sub">-</span>';
  const rows = [_row('default', 'Default', {
    stripe: none,
    mode: _sel('id="set-window-mode-default" data-window-default="1"', 'New windows open',
      Object.entries(DEFAULT_MODE_LABELS), defMode),
  }, 'A window you have not placed yet opens like this')];
  if (st.chat) {
    rows.push(_row('chat', 'Chat', {
      stripe: none,
      mode: _sel('id="window-chat-place" data-window-chat="1"', 'Chat place',
        ['center', ...areas].map(a => [a, CHAT_LABELS[a] || a]), st.chat.area || 'center'),
    }, 'The chat in an area: a window fills the centre beside it'));
  }
  for (const w of wins) {
    const d = byKey.get(w.key);
    const def = w.size || 'medium';
    const cur = (store.windowSize && store.windowSize(w.key)) || def;
    const shown = isWindowVisible(w.key, vis);
    rows.push(_row(w.key, `<span class="set-window-name">${windowIcon(w, { size: 14 })}<span>${esc(w.label)}</span></span>`, {
      stripe: d && d.stripe !== null
        ? _sel(`id="window-stripe-${w.key}" data-window-stripe="${w.key}"`, `${w.label} stripe`,
          [...areas, 'none'].map(a => [a, STRIPE_LABELS[a]]), d.stripe)
        : none,
      mode: d
        ? _sel(`id="window-mode-${w.key}" data-window-mode="${w.key}"`, `${w.label} opens`,
          ['docked', 'floating', 'overlay'].map(m => [m, MODE_LABELS[m]]), d.mode)
        : '<span class="admin-toggle-sub">Floating</span>',
      size: _sel(`id="window-size-${w.key}" data-window-size-pick="${w.key}"`, `${w.label} size`,
        sizes.map(z => [z, SIZE_LABELS[z] + (z === def ? ' (default)' : '')]), cur),
      shown: `<label class="admin-switch" title="Show ${esc(w.label)} on the stripes, menus and Ctrl+K">`
        + `<input type="checkbox" id="window-vis-${w.key}" data-window-vis="${w.key}"${shown ? ' checked' : ''} aria-label="Show ${esc(w.label)}">`
        + '<span class="admin-slider"></span></label>',
      open: `<button type="button" class="btn" id="window-open-${w.key}" data-window-open="${w.key}" aria-label="Open ${esc(w.label)}">Open</button>`,
    }));
  }
  const doc = byKey.get(store.DOC_KEY);
  if (doc) {
    rows.push(_row(doc.key, esc(doc.label), {
      stripe: '<span class="admin-toggle-sub" title="Shows on the stripe of the area it is docked in, while open">Its area, while open</span>',
      mode: _sel(`id="window-mode-${doc.key}" data-window-mode="${doc.key}"`, `${doc.label} opens`,
        ['docked', 'floating', 'overlay'].map(m => [m, MODE_LABELS[m]]), doc.mode),
    }));
  }
  host.innerHTML = '<table class="set-table set-windows" aria-label="Windows"><thead><tr><th scope="col">Window</th>'
    + '<th scope="col">Stripe</th><th scope="col">Opens</th><th scope="col">Size</th>'
    + '<th scope="col" class="set-table-check">Shown</th><th scope="col"><span class="a11y-visually-hidden">Open</span></th></tr></thead>'
    + `<tbody>${rows.join('')}</tbody></table>`;
  if (focusId) document.getElementById(focusId)?.focus({ preventScroll: true });
}

function _setWindowShown(key, on) {
  const vis = _vis();
  if (on) delete vis[windowVisKey(key)]; else vis[windowVisKey(key)] = false;
  if (typeof window.saveUIVis === 'function') window.saveUIVis(vis);
  if (typeof window.applyUIVis === 'function') window.applyUIVis(vis);
}

function _resetWindows() {
  const store = _dock();
  const wins = settingsWindows();
  const vis = _vis();
  const before = wins.map(w => ({ key: w.key, size: store?.windowSize ? store.windowSize(w.key) : null,
    hidden: vis[windowVisKey(w.key)] === false }));
  for (const w of wins) {
    if (store?.setWindowSize) store.setWindowSize(w.key, null);
    delete vis[windowVisKey(w.key)];
  }
  if (typeof window.saveUIVis === 'function') window.saveUIVis(vis);
  if (typeof window.applyUIVis === 'function') window.applyUIVis(vis);
  renderWindowsCard();
  window.uiModule?.undoToastFor?.('Window sizes and visibility reset to defaults', () => {
    const now = _vis();
    for (const b of before) {
      if (store?.setWindowSize) store.setWindowSize(b.key, b.size);
      if (b.hidden) now[windowVisKey(b.key)] = false;
    }
    if (typeof window.saveUIVis === 'function') window.saveUIVis(now);
    if (typeof window.applyUIVis === 'function') window.applyUIVis(now);
    renderWindowsCard();
  });
}

function _wireWindowsCard(panel) {
  const host = panel.querySelector('#appearance-window-list');
  if (!host) return;
  host.addEventListener('change', (e) => {
    const t = e.target;
    const store = _dock();
    if (!store || !t.dataset) return;
    const d = t.dataset;
    if (d.windowStripe) store.setStripe(d.windowStripe, t.value);
    else if (d.windowMode) store.setMode(d.windowMode, t.value);
    else if (d.windowSizePick && store.setWindowSize) store.setWindowSize(d.windowSizePick, t.value);
    else if (d.windowVis) _setWindowShown(d.windowVis, t.checked);
    else if (d.windowChat) { if (t.value === 'center') store.chatToCenter(); else store.dockChat(t.value, 99); }
    else if (d.windowDefault && store.setDefaultMode) store.setDefaultMode(t.value);
    renderWindowsCard();
  });
  host.addEventListener('click', (e) => {
    const b = e.target.closest('[data-window-open]');
    if (b) openWindow(b.dataset.windowOpen);
  });
  panel.querySelector('[data-windows-reset]')?.addEventListener('click', _resetWindows);
  for (const ev of ['outis:dock-layout', 'outis:window-layout-prefs', 'outis:window-size', 'outis-ui-vis-changed']) {
    window.addEventListener(ev, renderWindowsCard);
  }
}

/** Once per page (accountPages convertAppearance). */
export function initAppearanceCards(panel) {
  if (!panel) return;
  _wireThemeCard(panel);
  _wireChatWidth(panel);
  _wireWindowsCard(panel);
  refreshAppearanceCards();
}

/** Every time the page shows. */
export function refreshAppearanceCards() {
  renderThemeCard();
  syncChatWidth();
  renderWindowsCard();
}

export default { initAppearanceCards, refreshAppearanceCards };
