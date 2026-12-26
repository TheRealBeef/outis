import Storage from '../boot/storage.js';
import { THEMES, DEFAULT_THEME, isLightPalette } from './catalog.js';
import { getSaved, getCustomThemes, applyThemeByName, themeRecord } from './index.js?v=20261027b9';

export const MODES = Object.freeze(['light', 'dark', 'auto']);
const DEFAULT_PICKS = Object.freeze({ light: 'light', dark: DEFAULT_THEME });
export const MODE_KEY = 'outis-theme-mode';
const KEY = MODE_KEY;

function _colors(name) {
  return THEMES[name] || (getCustomThemes() || {})[name] || null;
}

/** 'light' | 'dark' for theme `name` (unknown: dark). */
export function schemeOf(name) {
  const c = _colors(name);
  return c && isLightPalette(c) ? 'light' : 'dark';
}

export function currentTheme() {
  const s = getSaved();
  return (s && s.name) || DEFAULT_THEME;
}

function _load() {
  const v = Storage.getJSON(KEY, null);
  const o = v && typeof v === 'object' ? v : {};
  const rec = o.records && typeof o.records === 'object' ? o.records : {};
  return {
    mode: MODES.includes(o.mode) ? o.mode : null,
    picks: { ...DEFAULT_PICKS, ...(o.picks && typeof o.picks === 'object' ? o.picks : {}) },
    records: { light: rec.light || null, dark: rec.dark || null },
  };
}

function _store(st) { Storage.setJSON(KEY, st); }

/** Records for both schemes with today's layout: the saved one, and what the other pick would save. */
function _withRecords(st) {
  const saved = getSaved();
  const now = saved && saved.colors ? schemeOf(saved.name) : null;
  const records = {};
  for (const sc of ['light', 'dark']) {
    if (sc === now) { records[sc] = saved; continue; }
    let name = st.picks[sc];
    if (!_colors(name) || schemeOf(name) !== sc) name = DEFAULT_PICKS[sc];
    records[sc] = themeRecord(name);
  }
  return { ...st, records };
}

/** System scheme now. */
export function systemScheme() {
  try { return window.matchMedia('(prefers-color-scheme: light)').matches ? 'light' : 'dark'; } catch (_) { return 'dark'; }
}

/** Mode shown: stored one, else the current theme's scheme. */
export function mode() {
  return _load().mode || schemeOf(currentTheme());
}

function _apply(name) {
  const sel = `.theme-swatch[data-theme="${(window.CSS && CSS.escape) ? CSS.escape(name) : name}"]`;
  const sw = document.querySelector(`#themeGrid ${sel}, #themeUserGrid ${sel}`);
  if (sw) { sw.click(); return true; }
  return applyThemeByName(name);
}

/** Bring the theme for `scheme` when the current one differs. */
function _follow(scheme) {
  if (schemeOf(currentTheme()) === scheme) return;
  const st = _load();
  let name = st.picks[scheme];
  if (!_colors(name) || schemeOf(name) !== scheme) name = DEFAULT_PICKS[scheme];
  _apply(name);
}

/** Auto keeps the local theme over a server copy of the other scheme (ui/theme/index.js sync). */
export function keepsLocal(record) {
  if (_load().mode !== 'auto' || !record || !record.colors) return false;
  return (isLightPalette(record.colors) ? 'light' : 'dark') !== systemScheme();
}

/** Set mode; Light / Dark / Auto apply at once. */
export function setMode(m) {
  if (!MODES.includes(m)) return false;
  const st = _load();
  st.mode = m;
  _store(_withRecords(st));
  _follow(m === 'auto' ? systemScheme() : m);
  _announce();
  return true;
}

function _announce() {
  try { window.dispatchEvent(new CustomEvent('outis:theme-mode', { detail: { mode: mode() } })); } catch (_) {}
}

/** A theme was picked: remember it for its scheme; an explicit Light / Dark follows it. */
function _onThemeSaved(e) {
  const name = (e && e.detail && e.detail.name) || currentTheme();
  if (!_colors(name)) return;
  const st = _load();
  const scheme = schemeOf(name);
  st.picks = { ...st.picks, [scheme]: name };
  if (st.mode && st.mode !== 'auto') st.mode = scheme;
  _store(_withRecords(st));
  _announce();
}

function _init() {
  if (window.__outisSignedOut) return;
  window.addEventListener('outis:theme-saved', _onThemeSaved);
  window.addEventListener('outis:theme-synced', () => { if (_load().mode === 'auto') _follow(systemScheme()); });
  try {
    window.matchMedia('(prefers-color-scheme: light)').addEventListener('change', () => {
      if (_load().mode === 'auto') _follow(systemScheme());
    });
  } catch (_) {}
  if (_load().mode === 'auto') _follow(systemScheme());
}

if (typeof window !== 'undefined' && typeof document !== 'undefined') {
  window.odyThemeMode = { mode, setMode, schemeOf, systemScheme, keepsLocal };
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', _init);
  else _init();
}
