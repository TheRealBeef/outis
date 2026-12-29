import Storage from '../boot/storage.js';
import { faviconSvg, BRAND_CORAL } from './branding.js';
import uiModule from '../widgets/ui.js?v=20261027b9';
import { initColorPickers, attachColorPicker } from './colorPicker.js?v=20261027b9';
import { hexToRgb } from './hex.js';
import { mutedColor } from './contrast.js';
import { makeWindowDraggable } from '../window/drag.js';
import { enhanceTabStrip } from '../widgets/libraryChrome.js';
import { snapModalToZone } from '../window/tileManager.js?v=20261027b9';
import { emptyHtml } from '../widgets/panelStates.js';
import { DEFAULT_FONT, DEFAULT_DENSITY, STYLE_DEFAULTS, LAYOUT_DEFAULTS,
         normalizeStyle, normalizeLayout, resolveLook, styleTokens, layoutTokens,
         LOOK_CLASSES, themeClass, scopeCss, lookForExport } from './tokens.js';
import { MAX_PRESETS, presetSlug, nameProblem, uniqueName, renamePreset, insertPreset,
         themeFromEntry, exportBundle, planImport, newPresetId, withIds } from './presets.js';

import { THEMES, DEFAULT_THEME, themeLabel, isKnownThemeName, hexToHSL, hslToHex,
         deriveSyntaxColors, computeAdvancedDefaults, onAccentColor, isLightPalette, warnColor, statusColors, STATUS_BASE,
         paletteContrastFailures } from './catalog.js';
import { icon, iconSvg, ROUTE_ICONS } from '../widgets/icons.js';
import { apiJson } from '../boot/http.js';
import { clamp } from '../widgets/placement.js';
import { registerOpener } from '../window/registry.js';
export { THEMES };

const LS_KEY = 'outis-theme';
const CUSTOM_THEMES_KEY = 'outis-custom-themes';

const FONT_MAP = {
  mono: "'Fira Code', monospace",
  sans: "system-ui, -apple-system, 'Segoe UI', sans-serif",
  serif: "Georgia, 'Times New Roman', serif",
  opendyslexic: "'OpenDyslexic', sans-serif",
  worksans: "'Work Sans', system-ui, sans-serif",
};
const HEADING_FONTS = {
  worksans: { family: "'Figtree', 'Work Sans', system-ui, sans-serif", weight: '800' },
};

function normalizeFont(font) {
  return !font || font === 'gohu' || font === 'GohuFont' ? DEFAULT_FONT : font;
}
const MAX_CUSTOM_THEMES = MAX_PRESETS;

const THEME_DEFAULT_PATTERN = {
  beef:       'none',
  dark:       'none',
  light:      'dots',
  paper:      'none',
  contrast:   'none',
  terminal:   'none',
  gpt:        'none',
  claude:     'none',
  cyberpunk:  'synapse',
  blueprint:  'dots',
  cute:       'sparkles',
};

const THEME_DEFAULT_EFFECT_COLOR = {
  cyberpunk:  '#7ad7f0',
  blueprint:  '#e8a33a',
  cute:       '#e58bb0',
};

const THEME_DEFAULT_INTENSITY = {
  cyberpunk:  0.55,
};

const THEME_DEFAULT_SIZE = {};

const THEME_DEFAULT_SPEED = {};

const THEME_DEFAULT_FROSTED = {
};

function _loadCustomThemes() {
  const themes = Storage.getJSON(CUSTOM_THEMES_KEY, {});
  for (const theme of Object.values(themes)) {
    if (theme && theme.font) theme.font = normalizeFont(theme.font);
  }
  return themes;
}
function _saveCustomThemes(obj) {
  Storage.setJSON(CUSTOM_THEMES_KEY, obj);
}
export function saveCustomTheme(name, colors, opts) {
  const ct = _loadCustomThemes();
  if (!ct[name] && Object.keys(ct).length >= MAX_CUSTOM_THEMES) {
    return 'limit';
  }
  // Stable id stays with name, never copied across records.
  const { id: _otherId, ...plain } = colors || {};
  const entry = { ...plain, id: (opts && opts.id) || (ct[name] && ct[name].id) || newPresetId() };
  if (opts) {
    if (opts.font) entry.font = normalizeFont(opts.font);
    if (opts.density) entry.density = opts.density;
    if (opts.bgPattern) entry.bgPattern = opts.bgPattern;
    if (opts.bgEffectColor) entry.bgEffectColor = opts.bgEffectColor;
    if (opts.bgEffectIntensity !== undefined) entry.bgEffectIntensity = opts.bgEffectIntensity;
    if (opts.bgEffectSize !== undefined) entry.bgEffectSize = opts.bgEffectSize;
    if (opts.bgEffectSpeed !== undefined) entry.bgEffectSpeed = opts.bgEffectSpeed;
    if (opts.frosted !== undefined) entry.frosted = !!opts.frosted;
    if (opts.style) entry.style = normalizeStyle(opts.style);
  }
  delete entry.layout;
  ct[name] = entry;
  _saveCustomThemes(ct);
  _syncCustomThemesToServer(ct);
  initThemeUI();
  return 'ok';
}
/** Store agent create_theme preset; clashing local one moves to name-2. Returns stored name or 'limit'. */
export function saveAgentPreset(name, colors, opts) {
  let ct = _loadCustomThemes();
  const id = opts && opts.id;
  if (nameProblem(name, {}, THEMES)) {
    const stored = uniqueName(name, ct, THEMES);
    return saveCustomTheme(stored, colors, opts) === 'ok' ? stored : 'limit';
  }
  if (ct[name] && (!id || ct[name].id !== id)) {
    if (Object.keys(ct).length >= MAX_CUSTOM_THEMES) return 'limit';
    ct = renamePreset(ct, name, uniqueName(name, ct, THEMES));
    _saveCustomThemes(ct);
  }
  return saveCustomTheme(name, colors, opts) === 'ok' ? name : 'limit';
}
export function deleteCustomTheme(name) {
  const ct = _loadCustomThemes();
  delete ct[name];
  _saveCustomThemes(ct);
  _syncCustomThemesToServer(ct);
  initThemeUI();
}

export function deleteCustomThemesWithUndo(names) {
  const before = _loadCustomThemes();
  const gone = names.filter(n => before[n] && !THEMES[n])
    .map(n => ({ name: n, entry: before[n], index: Object.keys(before).indexOf(n) }));
  if (!gone.length) return 0;
  const ct = { ...before };
  for (const g of gone) delete ct[g.name];
  const saved = getSaved();
  const activeGone = saved && gone.find(g => g.name === saved.name);
  const cssGone = _cssCanEdit
    ? gone.filter(g => g.entry.id && _customCss[g.entry.id]).map(g => ({ key: g.entry.id, css: _customCss[g.entry.id] }))
    : [];
  _saveCustomThemes(ct);
  _syncCustomThemesToServer(ct);
  for (const c of cssGone) _putCustomCss(c.key, '').catch(e => console.warn('Custom CSS not removed:', e));
  if (activeGone) applyThemeByName(DEFAULT_THEME);
  else initThemeUI();
  const label = gone.length === 1 ? `Preset "${gone[0].name}" deleted` : `${gone.length} presets deleted`;
  uiModule.undoToastFor?.(label, async () => {
    let back = _loadCustomThemes();
    let activeBack = '';
    for (const g of gone.sort((a, b) => a.index - b.index)) {
      const name = back[g.name] ? uniqueName(g.name, back, THEMES) : g.name;
      back = insertPreset(back, name, g.entry, g.index);
      if (g === activeGone) activeBack = name;
    }
    _saveCustomThemes(back);
    _syncCustomThemesToServer(back);
    for (const c of cssGone) {
      try { await _putCustomCss(c.key, c.css); } catch (e) { console.warn('Custom CSS not restored:', e); }
    }
    if (activeBack) applyThemeByName(activeBack);
    else initThemeUI();
    _syncCssEditor();
  });
  return gone.length;
}

/** Rename preset; active theme follows. CSS keyed by id. */
export async function renameCustomTheme(from, rawTo) {
  const ct = _loadCustomThemes();
  if (!ct[from]) return 'No preset named ' + from + '.';
  const to = presetSlug(rawTo);
  if (to === from) return '';
  const problem = nameProblem(to, ct, THEMES, { except: from });
  if (problem) return problem;
  const next = renamePreset(ct, from, to);
  _saveCustomThemes(next);
  _syncCustomThemesToServer(next);
  const s = getSaved();
  if (s && s.name === from) {
    save(to, s.colors, _savedOpts(s));
    applyThemeClass(to);
  }
  initThemeUI();
  _syncCssEditor();
  return '';
}

/** Import presets from parsed JSON, never overwriting. */
export function importCustomThemes(data) {
  const ct = _loadCustomThemes();
  const plan = planImport(data, ct, THEMES, { max: MAX_CUSTOM_THEMES });
  if (!plan.add.length) return plan;
  const next = { ...ct };
  for (const { name, entry } of plan.add) next[name] = { ...entry, id: newPresetId() };
  _saveCustomThemes(next);
  _syncCustomThemesToServer(next);
  initThemeUI();
  return plan;
}

function _presetError(msg) {
  const el = document.getElementById('theme-preset-error');
  if (el) { el.textContent = msg || ''; el.style.display = msg ? 'block' : 'none'; }
}

/** Active custom preset ('' for built-in or unsaved edits). */
function _activePreset() {
  const s = getSaved();
  const name = s && s.name;
  return name && !THEMES[name] && _loadCustomThemes()[name] ? name : '';
}

function _syncPresetCard(customThemes, activeName) {
  const selected = activeName && !THEMES[activeName] && customThemes[activeName] ? activeName : '';
  const count = Object.keys(customThemes).filter(n => !THEMES[n]).length;
  const label = document.getElementById('theme-preset-selected');
  if (label) {
    label.textContent = selected ? `Selected: ${selected}` : (count ? 'Pick a preset to rename, export or delete it.' : '');
    label.hidden = !count;
  }
  const actions = document.getElementById('theme-preset-actions');
  if (actions) {
    actions.hidden = !count;
    actions.querySelectorAll('button').forEach(b => { b.disabled = !selected; });
  }
  const all = document.getElementById('theme-preset-export-all');
  if (all) all.disabled = !count;
  const hint = document.getElementById('theme-save-hint');
  if (hint) {
    hint.textContent = selected
      ? `Edits save to "${selected}" as you go. Save under a new name to keep a copy.`
      : 'Built-in themes stay fixed. Edits apply now; save them as a preset to keep them.';
  }
  _wirePresetCard();
}

function _wirePresetCard() {
  const card = document.getElementById('themeUserCard');
  if (!card || card.dataset.presetsBound === '1') return;
  card.dataset.presetsBound = '1';
  const on = (id, fn) => document.getElementById(id)?.addEventListener('click', fn);
  on('theme-preset-rename', async () => {
    _presetError('');
    const from = _activePreset();
    if (!from) return;
    const to = await uiModule.styledPrompt?.('New name for this preset.', { title: 'Rename preset', defaultValue: from, maxLength: 32, confirmText: 'Rename' });
    if (to == null) return;
    const err = await renameCustomTheme(from, to);
    if (err) _presetError(err);
  });
  on('theme-preset-export', () => {
    const name = _activePreset();
    if (name) _downloadJson(themeFromEntry(name, _loadCustomThemes()[name]), `outis-theme-${name}.json`);
  });
  on('theme-preset-delete', () => {
    _presetError('');
    const name = _activePreset();
    if (name) deleteCustomThemesWithUndo([name]);
  });
  on('theme-preset-export-all', () => {
    const ct = _loadCustomThemes();
    const names = Object.keys(ct).filter(n => !THEMES[n]);
    if (names.length) _downloadJson(exportBundle(ct, names), 'outis-theme-presets.json');
  });
  const file = document.getElementById('theme-preset-file');
  on('theme-preset-import', () => { _presetError(''); if (file) { file.value = ''; file.click(); } });
  file?.addEventListener('change', async () => {
    const f = file.files && file.files[0];
    if (!f) return;
    let data;
    try { data = JSON.parse(await f.text()); }
    catch { _presetError('That file is not JSON.'); return; }
    const plan = importCustomThemes(data);
    if (!plan.add.length) { _presetError(plan.error); return; }
    const names = plan.add.map(a => a.name);
    _presetError(plan.skipped.length ? 'Skipped: ' + plan.skipped.join('; ') : '');
    uiModule.undoToastFor?.(names.length === 1 ? `Preset "${names[0]}" imported` : `${names.length} presets imported`, () => {
        const ct = _loadCustomThemes();
        for (const n of names) delete ct[n];
        _saveCustomThemes(ct);
        _syncCustomThemesToServer(ct);
        initThemeUI();
      });
  });
}

function _downloadJson(obj, filename) {
  const blob = new Blob([JSON.stringify(obj, null, 2)], { type: 'application/json' });
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 0);
}
function _syncCustomThemesToServer(ct) {
  try {
    fetch('/api/prefs/custom-themes', {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      credentials: 'same-origin',
      body: JSON.stringify({ value: ct }),
    }).catch(e => console.warn('Theme sync (custom) failed:', e));
  } catch (e) { console.warn('Theme sync (custom) error:', e); }
}

// ── Syntax color derivation ─────────────────────────────────────
const ADV_KEYS = [
  { key: 'userBubbleBg',       css: '--user-bubble-bg',    label: 'User Chat Bubble', group: 'Chat Bubbles' },
  { key: 'aiBubbleBg',         css: '--ai-bubble-bg',      label: 'AI Chat Bubble',   group: 'Chat Bubbles' },
  { key: 'bubbleBorder',       css: '--bubble-border',     label: 'Border Chat Bubble', group: 'Chat Bubbles' },
  { key: 'brandColor',         css: '--brand-color',       label: 'Logo',             group: 'Logo' },
  { key: 'brandMixTo',         css: '--brand-mix-to',      label: 'Logo Gradient End', group: 'Logo' },
  { key: 'inputBg',            css: '--input-bg',          label: 'Input Bg',         group: 'Chat Input / Prompt Area' },
  { key: 'inputBorder',        css: '--input-border',      label: 'Input Border',     group: 'Chat Input / Prompt Area' },
  { key: 'sendBtnBg',          css: '--send-btn-bg',       label: 'Send Btn',         group: 'Chat Input / Prompt Area' },
  { key: 'sendBtnHover',       css: '--send-btn-hover',    label: 'Send Hover',       group: 'Chat Input / Prompt Area' },
  { key: 'codeBg',             css: '--code-bg',           label: 'Code Bg',          group: 'Code Blocks' },
  { key: 'codeFg',             css: '--code-fg',           label: 'Code Text',        group: 'Code Blocks' },
  { key: 'toggleActive',       css: '--toggle-active',     label: 'Toggle On',        group: 'Controls' },
];

function generateHarmonyColors(accentHex, harmonyType, mode) {
  const [h, s] = hexToHSL(accentHex);
  const isDark = mode === 'dark';

  let bgH, bgS, bgL, fgS, fgL, panelL, borderH, borderS, borderL;

  if (harmonyType === 'complementary') {
    bgH = h; bgS = Math.max(s * 0.15, 3);
    bgL = isDark ? 13 : 95; fgL = isDark ? 85 : 15; fgS = Math.max(s * 0.2, 5);
    panelL = isDark ? 8 : 98;
    borderH = h; borderS = Math.max(s * 0.25, 8); borderL = isDark ? 28 : 75;
  } else if (harmonyType === 'analogous') {
    bgH = (h - 30 + 360) % 360; bgS = Math.max(s * 0.12, 3);
    bgL = isDark ? 14 : 95; fgL = isDark ? 84 : 18; fgS = Math.max(s * 0.15, 5);
    panelL = isDark ? 9 : 97;
    borderH = (h + 30) % 360; borderS = Math.max(s * 0.3, 10); borderL = isDark ? 30 : 72;
  } else if (harmonyType === 'triadic') {
    bgH = (h + 240) % 360; bgS = Math.max(s * 0.1, 2);
    bgL = isDark ? 13 : 96; fgL = isDark ? 86 : 14; fgS = Math.max(s * 0.18, 5);
    panelL = isDark ? 8 : 99;
    borderH = (h + 120) % 360; borderS = Math.max(s * 0.2, 8); borderL = isDark ? 28 : 74;
  } else {
    bgH = h; bgS = Math.max(s * 0.08, 2);
    bgL = isDark ? 12 : 96; fgL = isDark ? 87 : 13; fgS = Math.max(s * 0.15, 5);
    panelL = isDark ? 7 : 99;
    borderH = h; borderS = Math.max(s * 0.2, 6); borderL = isDark ? 26 : 76;
  }

  return {
    bg: hslToHex(bgH, bgS, bgL),
    fg: hslToHex(h, fgS, fgL),
    panel: hslToHex(bgH, bgS * 0.6, panelL),
    border: hslToHex(borderH, borderS, borderL),
    red: accentHex,
  };
}

export function applyColors(colors) {
  _fxInvalidate();
  const s = document.documentElement.style;
  s.setProperty('--bg', colors.bg);
  s.setProperty('--fg', colors.fg);
  s.setProperty('--panel', colors.panel);
  s.setProperty('--border', colors.border);
  if (colors.red) s.setProperty('--red', colors.red);
  s.setProperty('--on-accent', onAccentColor(colors));
  s.setProperty('--warn', warnColor(colors));
  const status = statusColors(colors);
  for (const k of Object.keys(STATUS_BASE)) { if (status) s.setProperty(k, status[k]); else s.removeProperty(k); }
  const scheme = isLightPalette(colors) ? 'light' : 'dark';
  s.colorScheme = scheme;
  document.documentElement.dataset.scheme = scheme;

  const _mtc = document.querySelector('meta[name="theme-color"]');
  if (_mtc && colors.bg) _mtc.setAttribute('content', colors.bg);

  const syn = deriveSyntaxColors(colors);
  s.setProperty('--hl-bg', syn.bg);
  s.setProperty('--hl-fg', syn.fg);
  s.setProperty('--hl-keyword', syn.keyword);
  s.setProperty('--hl-string', syn.string);
  s.setProperty('--hl-comment', syn.comment);
  s.setProperty('--hl-function', syn.function);
  s.setProperty('--hl-number', syn.number);
  s.setProperty('--hl-builtin', syn.builtin);
  s.setProperty('--hl-variable', syn.variable);
  s.setProperty('--hl-params', syn.params);

  const muted = mutedColor(colors.fg, colors.bg, colors.panel);
  if (muted) {
    s.setProperty('--color-muted', muted);
    s.setProperty('--color-muted-alt', muted);
  }

  const adv = colors.advanced || {};
  const defaults = computeAdvancedDefaults(colors);
  for (const { key, css } of ADV_KEYS) {
    s.setProperty(css, adv[key] || defaults[key]);
  }

  _updateFavicon(colors.red || BRAND_CORAL);
  try { window.dispatchEvent(new CustomEvent('outis:theme-colors')); } catch (_) { /* no window */ }
  _scheduleContrastCheck(colors);
}

const CONTRAST_SHOW_MAX = 5;
let _contrastTimer = null;
function _scheduleContrastCheck(colors) {
  if (typeof document === 'undefined' || !document.getElementById('theme-contrast-warn')) return;
  clearTimeout(_contrastTimer);
  _contrastTimer = setTimeout(() => { _contrastTimer = null; _syncContrastWarning(colors); }, 120);
}

function _syncContrastWarning(colors) {
  const box = document.getElementById('theme-contrast-warn');
  if (!box) return;
  let fails = [];
  try { fails = paletteContrastFailures(colors); } catch (_) { fails = []; }
  box.replaceChildren();
  box.hidden = !fails.length;
  if (!fails.length) return;
  fails.sort((a, b) => ((a.ratio ?? 0) / a.min) - ((b.ratio ?? 0) / b.min));
  const head = document.createElement('div');
  head.textContent = `Low contrast: ${fails.length} colour pair${fails.length === 1 ? '' : 's'} below WCAG AA. Hard to read for some people.`;
  const list = document.createElement('ul');
  for (const f of fails.slice(0, CONTRAST_SHOW_MAX)) {
    const li = document.createElement('li');
    const what = f.what.charAt(0).toUpperCase() + f.what.slice(1);
    li.textContent = f.ratio === null ? `${what}: not a colour` : `${what}: ${f.ratio}:1 (needs ${f.min}:1)`;
    list.appendChild(li);
  }
  if (fails.length > CONTRAST_SHOW_MAX) {
    const li = document.createElement('li');
    li.textContent = `and ${fails.length - CONTRAST_SHOW_MAX} more`;
    list.appendChild(li);
  }
  box.append(head, list);
}


function _updateFavicon(fg) {
  const path = (window.location.pathname || '').toLowerCase();
  const routeShape = ROUTE_ICONS[path] ? iconSvg(ROUTE_ICONS[path]) : '';
  let svg;
  if (routeShape) {
    svg = `<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' fill='none' stroke='${fg}' stroke-width='2'`
      + ` stroke-linecap='round' stroke-linejoin='round'>${routeShape}</svg>`;
  } else {
    svg = faviconSvg(fg);
  }
  const href = 'data:image/svg+xml,' + encodeURIComponent(svg);
  let link = document.querySelector("link[rel='icon']");
  if (!link) {
    link = document.createElement('link');
    link.rel = 'icon';
    link.type = 'image/svg+xml';
    document.head.appendChild(link);
  }
  link.href = href;
  let apple = document.querySelector("link[rel='apple-touch-icon']");
  if (!apple) {
    apple = document.createElement('link');
    apple.rel = 'apple-touch-icon';
    document.head.appendChild(apple);
  }
  apple.href = href;
}

let _customFonts = {};
// Families with @font-face injected
const _injectedFonts = new Set();

function _injectFontFace(familyName, variants) {
  if (_injectedFonts.has(familyName)) return;
  const style = document.createElement('style');
  style.dataset.customFont = familyName;
  const fmtMap = { woff2: 'woff2', woff: 'woff', ttf: 'truetype', otf: 'opentype' };
  for (const v of variants) {
    style.textContent += `@font-face { font-family: '${familyName}'; src: url('${v.url}') format('${fmtMap[v.format] || v.format}'); font-display: swap; }\n`;
  }
  document.head.appendChild(style);
  _injectedFonts.add(familyName);
}

export function applyFontDensity(font, density) {
  const f = normalizeFont(font);
  const d = density || DEFAULT_DENSITY;
  let family = FONT_MAP[f];
  if (!family && _customFonts[f]) {
    _injectFontFace(f, _customFonts[f]);
    family = "'" + f + "', sans-serif";
  }
  if (!family) family = FONT_MAP[DEFAULT_FONT];
  document.documentElement.style.setProperty('--font-family', family);
  const head = HEADING_FONTS[f] || { family, weight: 'bold' };
  document.documentElement.style.setProperty('--font-heading', head.family);
  document.documentElement.style.setProperty('--font-heading-weight', head.weight);
  document.documentElement.classList.remove('density-compact', 'density-spacious');
  if (d !== 'comfortable') document.documentElement.classList.add('density-' + d);
  _look.font = f;
  _look.density = d;
}

const _look = { font: DEFAULT_FONT, density: DEFAULT_DENSITY,
                style: { ...STYLE_DEFAULTS }, layout: { ...LAYOUT_DEFAULTS } };
let _themeClass = '';
let _customCss = {};
let _cssCanEdit = false;
let _cssMaxChars = 20000;

function _setVars(vars) {
  const s = document.documentElement.style;
  for (const [k, v] of Object.entries(vars)) {
    if (v === '' || v === null || v === undefined) s.removeProperty(k);
    else s.setProperty(k, v);
  }
}

export function applyStyle(style) {
  const st = normalizeStyle(style);
  const t = styleTokens(st);
  _setVars(t.vars);
  const root = document.documentElement;
  if (st.fontSize) root.style.fontSize = st.fontSize + 'px';
  else root.style.removeProperty('font-size');
  root.classList.toggle('motion-reduced', t.classes.includes('motion-reduced'));
  _fxStillSoon();
  _look.style = st;
}

export function applyLayout(layout) {
  const l = normalizeLayout(layout);
  const t = layoutTokens(l);
  _setVars(t.vars);
  const root = document.documentElement;
  for (const c of LOOK_CLASSES) {
    if (c.startsWith('layout-')) root.classList.toggle(c, t.classes.includes(c));
  }
  _look.layout = l;
  try { window.dispatchEvent(new CustomEvent('outis:layout-changed', { detail: { layout: { ...l } } })); } catch (_) {}
}

/** Custom CSS key: preset id, else name. */
function _cssKey(name) {
  if (!name || THEMES[name]) return name || '';
  const entry = _loadCustomThemes()[name];
  return entry ? (entry.id || '') : name;
}

/** <html class="outis-theme-<key>"> scopes that theme's Custom CSS. */
export function applyThemeClass(name) {
  const cls = themeClass(_cssKey(name));
  const root = document.documentElement;
  if (_themeClass && _themeClass !== cls) root.classList.remove(_themeClass);
  if (cls) root.classList.add(cls);
  _themeClass = cls;
}

/** Font, density, style, layout and the Custom CSS scope of theme `name`. */
export function applyLook(name, look) {
  applyFontDensity(look.font, look.density);
  applyStyle(look.style);
  applyLayout(look.layout);
  applyThemeClass(name);
}

export function currentLook() {
  return { font: _look.font, density: _look.density, style: { ..._look.style }, layout: { ..._look.layout } };
}

function _injectCustomCss() {
  let el = document.getElementById('theme-custom-css');
  const text = Object.entries(_customCss).map(([n, css]) => scopeCss(n, css)).join('');
  if (!text) { if (el) el.remove(); return; }
  if (!el) {
    el = document.createElement('style');
    el.id = 'theme-custom-css';
    document.head.appendChild(el);
  }
  el.textContent = text;
}

async function _loadCustomCss() {
  try {
    const res = await fetch('/api/themes/custom-css', { credentials: 'same-origin' });
    if (!res.ok) return;
    const data = await res.json();
    _customCss = (data && data.themes && typeof data.themes === 'object') ? data.themes : {};
    _cssCanEdit = !!(data && data.can_edit);
    if (data && data.max_chars) _cssMaxChars = data.max_chars;
    _injectCustomCss();
  } catch (_) { /* offline: no custom CSS */ }
}

/** Saved record's options, for re-saving. */
function _savedOpts(s) {
  if (!s) return {};
  return { font: s.font, density: s.density, bgPattern: s.bgPattern, bgEffectColor: s.bgEffectColor,
           bgEffectIntensity: s.bgEffectIntensity, bgEffectSize: s.bgEffectSize,
           bgEffectSpeed: s.bgEffectSpeed, frosted: s.frosted, style: s.style, layout: s.layout };
}

let _customSyncTimer = null;
/** Write on-screen look to saved record + active custom theme. */
function _persistLook() {
  const s = getSaved();
  const name = s ? s.name : DEFAULT_THEME;
  const colors = s ? s.colors : THEMES[DEFAULT_THEME];
  const look = currentLook();
  save(name, colors, { ..._savedOpts(s), ...look });
  const ct = _loadCustomThemes();
  if (ct[name] && !THEMES[name]) {
    ct[name] = { ...ct[name], font: look.font, density: look.density, style: look.style };
    delete ct[name].layout;
    _saveCustomThemes(ct);
    clearTimeout(_customSyncTimer);
    _customSyncTimer = setTimeout(() => _syncCustomThemesToServer(_loadCustomThemes()), 400);
  }
}

/** Apply theme by name: colors + whole look. */
export function applyThemeByName(name, fallbackColors) {
  const custom = _loadCustomThemes();
  const ct = THEMES[name] ? null : custom[name];
  const colors = THEMES[name] || ct || fallbackColors;
  if (!colors) return false;
  applyColors(colors);
  // Layout stays; themes never change it.
  const look = { ...resolveLook(name, ct), layout: { ..._look.layout } };
  applyLook(name, look);
  const opts = { ..._savedOpts(ct), ...look };
  if (!ct) {
    opts.bgPattern = THEME_DEFAULT_PATTERN[name] || 'none';
    opts.bgEffectColor = THEME_DEFAULT_EFFECT_COLOR[name] || '';
  }
  save(name, colors, opts);
  try { initThemeUI(); } catch (_) {}
  return true;
}

if (typeof window !== 'undefined') {
  window.odyLook = {
    layout: () => ({ ..._look.layout }),
    defaults: () => ({ ...LAYOUT_DEFAULTS }),
    normalize: (l) => normalizeLayout(l),
    /** Apply whole layout (missing keys default) and keep it. */
    setLayout(layout) {
      applyLayout({ ...LAYOUT_DEFAULTS, ...(layout || {}) });
      _persistLook();
      _syncLookControls();
      return { ..._look.layout };
    },
  };
}


function _lookRoots() {
  return [document.getElementById('theme-popup'), document.querySelector('[data-settings-panel="appearance"]')].filter(Boolean);
}

function _syncLookControls() {
  for (const root of _lookRoots()) _syncLookIn(root);
}

function _syncLookIn(root) {
  root.querySelectorAll('[data-look]').forEach((el) => {
    const [grp, key] = el.dataset.look.split('.');
    const v = _look[grp] && _look[grp][key];
    if (v !== undefined) el.value = String(v);
  });
  root.querySelectorAll('[data-look-value]').forEach((el) => {
    const [grp, key] = el.dataset.lookValue.split('.');
    const v = _look[grp] && _look[grp][key];
    el.textContent = v === undefined ? '' : String(v) + (el.dataset.unit || '');
  });
}

function _wireLookControls() {
  for (const root of _lookRoots()) _wireLookIn(root);
}

function _wireLookIn(root) {
  const inTheme = root.id === 'theme-popup';
  root.querySelectorAll('[data-look]').forEach((el) => {
    if (el.dataset.lookBound === '1') return;
    el.dataset.lookBound = '1';
    const onChange = () => {
      const [grp, key] = el.dataset.look.split('.');
      const numeric = typeof STYLE_DEFAULTS[key] === 'number' || typeof LAYOUT_DEFAULTS[key] === 'number';
      const value = numeric ? Number(el.value) : el.value;
      if (grp === 'style') applyStyle({ ..._look.style, [key]: value });
      else applyLayout({ ..._look.layout, [key]: value });
      _persistLook();
      _syncLookControls();
      if (inTheme) _flashAutosaved();
    };
    el.addEventListener(el.type === 'range' ? 'input' : 'change', onChange);
  });
}

function _syncCssEditor() {
  const card = document.getElementById('theme-css-card');
  if (!card) return;
  card.classList.toggle('hidden', !_cssCanEdit);
  if (!_cssCanEdit) return;
  const s = getSaved();
  const name = (s && s.name) || DEFAULT_THEME;
  const key = _cssKey(name);
  const area = document.getElementById('theme-css-area');
  const label = document.getElementById('theme-css-theme');
  const count = document.getElementById('theme-css-count');
  if (label) label.textContent = name;
  if (area && area.dataset.theme !== key) {
    area.value = _customCss[key] || '';
    area.dataset.theme = key;
    area.maxLength = _cssMaxChars;
  }
  if (count && area) count.textContent = `${area.value.length} / ${_cssMaxChars}`;
}

async function _putCustomCss(name, css) {
  const data = await apiJson('/api/themes/custom-css/' + encodeURIComponent(name), { method: 'PUT', body: { css }, fallback: 'Save failed' });
  if (data.css) _customCss[data.name] = data.css;
  else delete _customCss[data.name];
  _injectCustomCss();
  return data;
}

function _wireCssEditor() {
  const area = document.getElementById('theme-css-area');
  const saveBtn = document.getElementById('theme-css-save');
  const clearBtn = document.getElementById('theme-css-clear');
  const err = document.getElementById('theme-css-error');
  if (!area || !saveBtn || saveBtn.dataset.bound === '1') return;
  saveBtn.dataset.bound = '1';
  const showErr = (msg) => { if (err) { err.textContent = msg || ''; err.style.display = msg ? 'block' : 'none'; } };
  area.addEventListener('input', () => _syncCssEditor());
  saveBtn.addEventListener('click', async () => {
    showErr('');
    const name = area.dataset.theme;
    if (!name) return;
    try { await _putCustomCss(name, area.value); uiModule.showToast?.('Custom CSS saved'); }
    catch (e) { showErr(e.message); }
  });
  clearBtn?.addEventListener('click', async () => {
    showErr('');
    const name = area.dataset.theme;
    if (!name) return;
    const prev = _customCss[name] || '';
    if (!prev) { area.value = ''; _syncCssEditor(); return; }
    try {
      await _putCustomCss(name, '');
      area.value = '';
      _syncCssEditor();
      uiModule.undoToastFor?.('Custom CSS cleared', async () => {
        try { await _putCustomCss(name, prev); area.value = prev; _syncCssEditor(); }
        catch (e) { showErr(e.message); }
      });
    } catch (e) { showErr(e.message); }
  });
}

const _BG_CLASSES = ['bg-pattern-dots',
  'bg-pattern-synapse', 'bg-pattern-rain', 'bg-pattern-constellations',
  'bg-pattern-perlin-flow',
  'bg-pattern-petals', 'bg-pattern-sparkles', 'bg-pattern-embers',
  'bg-pattern-starfield-depth', 'bg-pattern-ascii-fireflies'];
const _CANVAS_PATTERNS = { synapse: _initSynapse, rain: _initRain, constellations: _initConstellations,
  'perlin-flow': _initPerlinFlow,
  petals: _initPetals, sparkles: _initSparkles, embers: _initEmbers,
  'starfield-depth': _initStarfieldDepth, 'ascii-fireflies': _initAsciiFireflies };

export function applyBgEffectColor(color) {
  _fxInvalidate();
  document.documentElement.style.setProperty('--bg-effect-color', color || '');
}

export function applyBgEffectIntensity(v) {
  _fxInvalidate();
  const n = (v === undefined || v === null || isNaN(v)) ? 1 : clamp(Number(v), 0, 1);
  document.documentElement.style.setProperty('--bg-effect-intensity', String(n));
}

export function applyBgEffectSize(v) {
  _fxInvalidate();
  const n = (v === undefined || v === null || isNaN(v)) ? 1 : clamp(Number(v), 0.2, 3);
  document.documentElement.style.setProperty('--bg-effect-size', String(n));
}

export function applyBgEffectSpeed(v) {
  _fxInvalidate();
  const n = (v === undefined || v === null || isNaN(v)) ? 1 : clamp(Number(v), 0.05, 2.5);
  document.documentElement.style.setProperty('--bg-effect-speed', String(n));
}

/** Toggle frosted glass (`body.theme-frosted`). */
export function applyFrostedGlass(on) {
  document.body.classList.toggle('theme-frosted', !!on);
}

const FX_VARS_TTL_MS = 250;
const FX_MIN_ALPHA = 1 / 255;
const FX_HEAVY_FRAME_MS = 1000 / 30;
const FX_BASE_FRAME_MS = 1000 / 60;
const _fxVars = new Map();
let _fxVarsAt = -Infinity;
let _fxCs = null;
const _fxStyleObj = {
  getPropertyValue(name) {
    let v = _fxVars.get(name);
    if (v === undefined) {
      _fxCs = _fxCs || getComputedStyle(document.documentElement);
      v = _fxCs.getPropertyValue(name);
      _fxVars.set(name, v);
    }
    return v;
  },
};
function _fxStyle() {
  const now = performance.now();
  if (now - _fxVarsAt > FX_VARS_TTL_MS) { _fxVars.clear(); _fxCs = null; _fxVarsAt = now; }
  return _fxStyleObj;
}
function _fxInvalidate() { _fxVarsAt = -Infinity; _fxStillSoon(); }

function _getEffectSize() {
  const v = parseFloat(_fxStyle().getPropertyValue('--bg-effect-size'));
  return isNaN(v) ? 1 : v;
}

function _getEffectSpeed() {
  const v = parseFloat(_fxStyle().getPropertyValue('--bg-effect-speed'));
  return isNaN(v) ? 1 : v;
}

// Reduced motion: effects run unseen for a few frames, then stay a still picture.
const FX_STILL_FRAMES = 14;
const FX_STILL_FRAMES_EMPTY_START = { synapse: 90, rain: 90 };
const _fxReducedMq = window.matchMedia?.('(prefers-reduced-motion: reduce)');
let _fxGen = 0;
let _fxPattern = 'none';
let _fxStill = null;
let _fxStillQueued = false;
let _fxWarming = false;

function _fxReduced() {
  return !!_fxReducedMq?.matches || document.documentElement.classList.contains('motion-reduced');
}

function _fxDrawStill() {
  _fxStillQueued = false;
  const draw = _fxStill;
  if (!draw) return;
  if (!_fxReduced()) { _fxStill = null; _fxFrame(draw); return; }
  _fxWarming = true;
  try {
    let now = performance.now();
    for (let n = FX_STILL_FRAMES_EMPTY_START[_fxPattern] || FX_STILL_FRAMES; n > 0; n--) draw(now += FX_HEAVY_FRAME_MS);
  } finally { _fxWarming = false; }
}

/** Redraws the still picture (look, size or motion setting changed); no-op while effects move. */
function _fxStillSoon() {
  if (!_fxStill || _fxStillQueued) return;
  _fxStillQueued = true;
  requestAnimationFrame(_fxDrawStill);
}
window.addEventListener('resize', _fxStillSoon);
_fxReducedMq?.addEventListener?.('change', _fxStillSoon);

/** Next frame of a background effect, at 60 a second on any display. */
function _fxFrame(draw) {
  if (_fxWarming) return;
  draw._gen ??= _fxGen;
  if (draw._gen !== _fxGen) return;
  if (_fxReduced()) { _fxStill = draw; _fxStillSoon(); return; }
  const step = (now) => {
    const due = draw._due || 0;
    if (now < due - 1) { requestAnimationFrame(step); return; }
    draw._due = (now - due > 1000 / 60 ? now : due) + 1000 / 60;
    draw(now);
  };
  requestAnimationFrame(step);
}

const _STATIC_PATTERNS = new Set(['none', 'dots']);

export function applyBgPattern(pattern) {
  const p = pattern || 'none';
  document.body.classList.remove(..._BG_CLASSES);
  document.querySelectorAll('#synapse-canvas, #rain-canvas, #constellations-canvas, #perlin-flow-canvas, #petals-canvas, #sparkles-canvas, #embers-canvas, #starfield-depth-canvas, #ascii-fireflies-background').forEach(c => c.remove());
  if (p !== 'none') document.body.classList.add('bg-pattern-' + p);
  _fxGen++;
  _fxPattern = p;
  const still = _fxStill;
  _fxStill = null;
  still?.(performance.now());
  if (_CANVAS_PATTERNS[p]) _CANVAS_PATTERNS[p]();
  const hide = _STATIC_PATTERNS.has(p);
  const ig = document.getElementById('theme-bg-intensity-group');
  const sg = document.getElementById('theme-bg-size-group');
  const spg = document.getElementById('theme-bg-speed-group');
  if (ig) ig.style.display = hide ? 'none' : '';
  if (sg) sg.style.display = hide ? 'none' : '';
  if (spg) spg.style.display = hide ? 'none' : '';
}

window.addEventListener('memory-visual-state', (event) => {
  const enabled = event && event.detail && event.detail.enabled !== false;
  document.body.classList.toggle('memory-disabled', !enabled);
  _fxStillSoon();
  if (!enabled) return;
  const synapseActive = document.body.classList.contains('bg-pattern-synapse');
  if (synapseActive && !document.getElementById('synapse-canvas')) applyBgPattern('synapse');
});

function _unknownToDefault(obj) {
  if (!obj || !obj.name || isKnownThemeName(obj.name, _loadCustomThemes())) return null;
  const st = { name: DEFAULT_THEME, colors: { ...THEMES[DEFAULT_THEME] } };
  if (obj.layout) st.layout = normalizeLayout(obj.layout);
  return st;
}

export function getSaved() {
  const obj = Storage.getJSON(LS_KEY, null);
  if (obj && obj.font) obj.font = normalizeFont(obj.font);
  return obj;
}

/** The record `name` would save if applied now (on-screen layout kept); null when unknown. */
export function themeRecord(name) {
  const ct = THEMES[name] ? null : _loadCustomThemes()[name];
  const colors = THEMES[name] || ct;
  if (!colors) return null;
  const look = { ...resolveLook(name, ct), layout: { ..._look.layout } };
  const opts = { ..._savedOpts(ct), ...look };
  if (!ct) {
    opts.bgPattern = THEME_DEFAULT_PATTERN[name] || 'none';
    opts.bgEffectColor = THEME_DEFAULT_EFFECT_COLOR[name] || '';
  }
  return _record(name, colors, opts);
}

export function save(name, colors, opts) {
  const obj = _record(name, colors, opts);
  Storage.setJSON(LS_KEY, obj);
  _syncToServer(obj);
  try { window.dispatchEvent(new CustomEvent('outis:theme-saved', { detail: { name } })); } catch (_) {}
}

function _record(name, colors, opts) {
  const obj = { name, colors };
  if (opts) {
    if (opts.font) obj.font = normalizeFont(opts.font);
    if (opts.density) obj.density = opts.density;
    if (opts.bgPattern && opts.bgPattern !== 'none') obj.bgPattern = opts.bgPattern;
    if (opts.bgEffectColor) obj.bgEffectColor = opts.bgEffectColor;
    if (opts.bgEffectIntensity !== undefined && opts.bgEffectIntensity !== 1) obj.bgEffectIntensity = opts.bgEffectIntensity;
    if (opts.bgEffectSize !== undefined && opts.bgEffectSize !== 1) obj.bgEffectSize = opts.bgEffectSize;
    if (opts.bgEffectSpeed !== undefined && opts.bgEffectSpeed !== 1) obj.bgEffectSpeed = opts.bgEffectSpeed;
    if (opts.frosted) obj.frosted = true;
    if (opts.style) obj.style = normalizeStyle(opts.style);
    if (opts.layout) obj.layout = normalizeLayout(opts.layout);
  }
  if (!obj.layout) obj.layout = normalizeLayout(_look.layout);
  if (obj.style || obj.layout) {
    const st = styleTokens(obj.style || STYLE_DEFAULTS), lt = layoutTokens(obj.layout || LAYOUT_DEFAULTS);
    obj.tokens = { vars: { ...st.vars, ...lt.vars }, classes: [...st.classes, ...lt.classes, themeClass(_cssKey(name))].filter(Boolean) };
    if (colors && colors.red) obj.tokens.vars['--on-accent'] = onAccentColor(colors);
  }
  return obj;
}

function _syncToServer(obj) {
  try {
    fetch('/api/prefs/theme', {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      credentials: 'same-origin',
      body: JSON.stringify({ value: obj }),
    }).catch(e => console.warn('Theme sync failed:', e));
  } catch (e) { console.warn('Theme sync error:', e); }
}

/** The server's theme record; null = none stored there, undefined = not readable now. */
async function _loadFromServer() {
  try {
    const res = await fetch('/api/prefs/theme', { credentials: 'same-origin' });
    if (!res.ok) return undefined;
    const data = await res.json();
    return data.value || null;
  } catch { return undefined; }
}


function syncPickers(colors) {
  document.getElementById('clr-bg').value = colors.bg;
  document.getElementById('clr-fg').value = colors.fg;
  document.getElementById('clr-panel').value = colors.panel;
  document.getElementById('clr-border').value = colors.border;
  document.getElementById('clr-red').value = colors.red;
  syncAdvancedPickers(colors);
}


function syncAdvancedPickers(colors) {
  const adv = colors.advanced || {};
  const defaults = computeAdvancedDefaults(colors);
  for (const { key } of ADV_KEYS) {
    const el = document.getElementById('adv-' + key);
    if (el) el.value = adv[key] || defaults[key];
  }
}

export function initThemeUI() {
  const themePopup = document.getElementById('theme-popup');
  const themeHeader = document.getElementById('theme-popup-header');
  if (themePopup && themeHeader && !themePopup.dataset.dragWired) {
    themePopup.dataset.dragWired = '1';
    makeDraggable(themePopup, themeHeader);
  }

  try { initColorPickers(document); } catch (e) { console.warn('Color picker init failed', e); }

  // Fill advanced inputs with defaults so #000000 never stored as override.
  try {
    const saved = getSaved();
    if (saved && saved.colors) {
      syncAdvancedPickers(saved.colors);
    }
  } catch (e) { console.warn('syncAdvancedPickers on init failed', e); }
  const themeTabs = document.getElementById('theme-tabs');
  if (themeTabs && !themeTabs.dataset.tabsWired) {
    themeTabs.dataset.tabsWired = '1';
    const strip = enhanceTabStrip(themeTabs, { label: 'Theme sections' });
    themeTabs.addEventListener('click', (e) => {
      const tab = e.target.closest('.lib-tab');
      if (!tab) return;
      const targetId = tab.dataset.tab;
      themeTabs.querySelectorAll('.lib-tab').forEach(t => t.classList.remove('active'));
      tab.classList.add('active');
      strip?.sync();
      document.querySelectorAll('.theme-tab-panel').forEach(p => p.style.display = 'none');
      const panel = document.getElementById(targetId);
      if (panel) panel.style.display = targetId === 'theme-tab-customize' ? 'flex' : '';
      if (panel && tab.dataset.section) {
        panel.dataset.section = tab.dataset.section;
        panel.querySelectorAll(':scope > [data-theme-section]').forEach(c => {
          c.style.display = c.dataset.themeSection.split(' ').includes(tab.dataset.section) ? '' : 'none';
        });
        panel.scrollTop = 0;
      }
      const opWrap = document.getElementById('theme-opacity-wrap');
      if (opWrap) opWrap.classList.toggle('hidden', targetId !== 'theme-tab-customize');
      const popup = document.getElementById('theme-popup');
      if (popup) {
        if (targetId === 'theme-tab-customize') {
          if (opWrap && opWrap._apply) opWrap._apply();
        } else {
          popup.style.removeProperty('opacity');
          popup.style.removeProperty('background');
          popup.style.removeProperty('backdrop-filter');
          popup.style.removeProperty('-webkit-backdrop-filter');
          popup.querySelectorAll('.admin-card').forEach(c => {
            c.style.removeProperty('background');
            c.style.removeProperty('backdrop-filter');
            c.style.removeProperty('-webkit-backdrop-filter');
          });
        }
      }
    });
  }


  (function _wireOpacityToggle() {
    const toggle = document.getElementById('theme-opacity-wrap');
    const popup = document.getElementById('theme-popup');
    if (!toggle || !popup || toggle.dataset.bound === '1') return;
    toggle.dataset.bound = '1';
    const PEEK = 55;
    const apply = (on) => {
      const cards = popup.querySelectorAll('.admin-card');
      if (on) {
        // color-mix fade, never opacity: text stays sharp.
        const bgMix    = `color-mix(in srgb, var(--bg)    ${PEEK}%, transparent)`;
        const panelMix = `color-mix(in srgb, var(--panel) ${PEEK}%, transparent)`;
        popup.style.setProperty('background', bgMix, 'important');
        popup.style.setProperty('backdrop-filter', 'none', 'important');
        popup.style.setProperty('-webkit-backdrop-filter', 'none', 'important');
        popup.style.removeProperty('opacity');
        cards.forEach(c => {
          c.style.setProperty('background', panelMix, 'important');
          c.style.setProperty('backdrop-filter', 'none', 'important');
          c.style.setProperty('-webkit-backdrop-filter', 'none', 'important');
        });
      } else {
        popup.style.removeProperty('opacity');
        popup.style.removeProperty('background');
        popup.style.removeProperty('backdrop-filter');
        popup.style.removeProperty('-webkit-backdrop-filter');
        cards.forEach(c => {
          c.style.removeProperty('background');
          c.style.removeProperty('backdrop-filter');
          c.style.removeProperty('-webkit-backdrop-filter');
        });
      }
    };
    toggle._apply = () => apply(toggle.classList.contains('active'));
    toggle.addEventListener('click', () => {
      const on = !toggle.classList.contains('active');
      toggle.classList.toggle('active', on);
      toggle.setAttribute('aria-pressed', on ? 'true' : 'false');
      apply(on);
    });
  })();

  const grid = document.getElementById('themeGrid');
  if (!grid) return;

  const saved = getSaved();
  const activeName = saved ? saved.name : DEFAULT_THEME;
  const customThemes = _loadCustomThemes();

  grid.innerHTML = Object.entries(THEMES).map(([name, c]) => `
    <div class="theme-swatch${name === activeName ? ' active' : ''}" data-theme="${name}">
      <div class="theme-swatch-colors">
        <span style="background:${c.bg}"></span>
        <span style="background:${c.panel}"></span>
        <span style="background:${c.fg}"></span>
        <span style="background:${c.red}"></span>
      </div>
      ${themeLabel(name)}
    </div>
  `).join('');

  const userGrid = document.getElementById('themeUserGrid');
  const userCard = document.getElementById('themeUserCard');
  const customEntries = Object.entries(customThemes)
    .filter(([name]) => !THEMES[name]);
  if (userCard) userCard.style.display = '';
  if (customEntries.length > 0 && userGrid && userCard) {
    // Preset names not slugs; escaped.
    const _e = uiModule.esc;
    userGrid.innerHTML = customEntries.map(([name, c]) => `
      <div class="theme-swatch${name === activeName ? ' active' : ''}" data-theme="${_e(name)}" data-custom="1">
        <div class="theme-swatch-colors">
          <span style="background:${c.bg}"></span>
          <span style="background:${c.panel}"></span>
          <span style="background:${c.fg}"></span>
          <span style="background:${c.red}"></span>
        </div>
        <span class="theme-swatch-name">${_e(name)}</span>
        <button type="button" class="theme-delete-btn" data-delete="${_e(name)}" title="Delete preset" aria-label="Delete preset ${_e(name)}">${icon('x', { size: 11 })}</button>
      </div>
    `).join('');
  } else if (userGrid) {
    userGrid.innerHTML = emptyHtml({ text: 'No custom presets yet. Built-in themes stay fixed: edit one, then Save as preset to keep it.', compact: true });
  }
  _syncPresetCard(customThemes, activeName);

  function _getOpts() {
    const opts = {};
    const fs = document.getElementById('theme-font-select');
    const ds = document.getElementById('theme-density-select');
    const ps = document.getElementById('theme-bg-pattern-select');
    const ec = document.getElementById('theme-bg-effect-color');
    const es = document.getElementById('theme-bg-intensity');
    const sz = document.getElementById('theme-bg-size');
    const sp = document.getElementById('theme-bg-speed');
    if (fs) opts.font = fs.value;
    if (ds) opts.density = ds.value;
    if (ps) opts.bgPattern = ps.value;
    if (ec) opts.bgEffectColor = ec.value;
    if (es) opts.bgEffectIntensity = parseFloat(es.value) / 100;
    if (sz) opts.bgEffectSize = parseFloat(sz.value) / 100;
    if (sp) opts.bgEffectSpeed = parseFloat(sp.value) / 100;
    const fr = document.getElementById('theme-frosted-toggle');
    if (fr) opts.frosted = !!fr.checked;
    opts.style = { ..._look.style };
    opts.layout = { ..._look.layout };
    return opts;
  }
  function _saveFull(name, colors) { save(name, colors, _getOpts()); }

  const allGrids = [grid, userGrid].filter(Boolean);
  function clearAllActive() { allGrids.forEach(g => g.querySelectorAll('.theme-swatch').forEach(s => s.classList.remove('active'))); }
  allGrids.forEach(g => {
    g.querySelectorAll('.theme-swatch').forEach(sw => {
      sw.addEventListener('click', (e) => {
        if (e.target.closest('.theme-delete-btn')) return;
        const name = sw.dataset.theme;
        const colors = sw.dataset.custom ? customThemes[name] : THEMES[name];
        if (!colors) return;
        applyColors(colors);
        clearAllActive();
        sw.classList.add('active');
        syncPickers(colors);
        const ct = sw.dataset.custom ? customThemes[name] : null;
        const look = { ...resolveLook(name, ct), layout: { ..._look.layout } };
        const f = normalizeFont(look.font);
        const d = look.density;
        const p = ct && ct.bgPattern ? ct.bgPattern : (THEME_DEFAULT_PATTERN[name] || 'none');
        const ec = ct && ct.bgEffectColor ? ct.bgEffectColor : (THEME_DEFAULT_EFFECT_COLOR[name] || '');
        const ei = (ct && ct.bgEffectIntensity !== undefined) ? ct.bgEffectIntensity : (THEME_DEFAULT_INTENSITY[name] !== undefined ? THEME_DEFAULT_INTENSITY[name] : 1);
        const sz = (ct && ct.bgEffectSize !== undefined) ? ct.bgEffectSize : (THEME_DEFAULT_SIZE[name] !== undefined ? THEME_DEFAULT_SIZE[name] : 1);
        const sp = (ct && ct.bgEffectSpeed !== undefined) ? ct.bgEffectSpeed : (THEME_DEFAULT_SPEED[name] !== undefined ? THEME_DEFAULT_SPEED[name] : 1);
        const fr = (ct && ct.frosted !== undefined)
          ? !!ct.frosted
          : (THEME_DEFAULT_FROSTED[name] === true);
        applyLook(name, { ...look, font: f });
        applyBgEffectColor(ec);
        applyBgEffectIntensity(ei);
        applyBgEffectSize(sz);
        applyBgEffectSpeed(sp);
        applyFrostedGlass(fr);
        applyBgPattern(p);
        const fs = document.getElementById('theme-font-select');
        const ds = document.getElementById('theme-density-select');
        const ps = document.getElementById('theme-bg-pattern-select');
        const ecs = document.getElementById('theme-bg-effect-color');
        const eis = document.getElementById('theme-bg-intensity');
        const szs = document.getElementById('theme-bg-size');
        const sps = document.getElementById('theme-bg-speed');
        const frs = document.getElementById('theme-frosted-toggle');
        if (fs) fs.value = f;
        if (ds) ds.value = d;
        if (ps) ps.value = p;
        if (ecs) ecs.value = ec || colors.fg || '#9cdef2';
        if (eis) eis.value = String(Math.round(ei * 100));
        if (szs) szs.value = String(Math.round(sz * 100));
        if (sps) sps.value = String(Math.round(sp * 100));
        if (frs) frs.checked = fr;
        save(name, colors, { font: f, density: d, bgPattern: p, bgEffectColor: ec, bgEffectIntensity: ei, bgEffectSize: sz, bgEffectSpeed: sp, frosted: fr,
                             style: look.style, layout: look.layout });
        _syncLookControls();
        _syncCssEditor();
      });
    });
    g.querySelectorAll('.theme-delete-btn').forEach(btn => {
      btn.addEventListener('click', (e) => {
        e.stopPropagation();
        deleteCustomThemesWithUndo([btn.dataset.delete]);
      });
    });
  });

  const currentColors = saved ? saved.colors : THEMES[DEFAULT_THEME];
  applyColors(currentColors);
  syncPickers(currentColors);

  const refName = saved ? saved.name : DEFAULT_THEME;
  const refColors = THEMES[refName] || customThemes[refName] || currentColors;
  const refDefaults = computeAdvancedDefaults(refColors);

  function syncResetButtons() {
    document.querySelectorAll('.color-reset-btn[data-reset]').forEach(btn => {
      const key = btn.dataset.reset;
      const picker = document.getElementById(pickerIds[key]);
      if (picker && refColors[key]) {
        btn.classList.toggle('changed', picker.value.toLowerCase() !== refColors[key].toLowerCase());
      }
    });
    document.querySelectorAll('.color-reset-btn[data-reset-adv]').forEach(btn => {
      const key = btn.dataset.resetAdv;
      const picker = document.getElementById('adv-' + key);
      const ref = refDefaults[key] || '';
      if (picker && ref) {
        btn.classList.toggle('changed', picker.value.toLowerCase() !== ref.toLowerCase());
      }
    });
  }

  const pickerIds = { bg: 'clr-bg', fg: 'clr-fg', panel: 'clr-panel', border: 'clr-border', red: 'clr-red' };
  Object.entries(pickerIds).forEach(([key, id]) => {
    const el = document.getElementById(id);
    if (!el || el.dataset.themeBound === '1') return;
    el.dataset.themeBound = '1';
    el.addEventListener('input', () => {
      const _oldColors = {};
      Object.entries(pickerIds).forEach(([k, pid]) => {
      });
      const _rs = getComputedStyle(document.documentElement);
      _oldColors.bg     = (_rs.getPropertyValue('--bg')    || '').trim();
      _oldColors.fg     = (_rs.getPropertyValue('--fg')    || '').trim();
      _oldColors.panel  = (_rs.getPropertyValue('--panel') || '').trim();
      _oldColors.border = (_rs.getPropertyValue('--border')|| '').trim();
      _oldColors.red    = (_rs.getPropertyValue('--red')   || '').trim();
      const _oldDefaults = computeAdvancedDefaults(_oldColors);

      const colors = {};
      Object.entries(pickerIds).forEach(([k, pid]) => {
        colors[k] = document.getElementById(pid).value;
      });

      const _newDefaults = computeAdvancedDefaults(colors);
      const _adv = {};
      let _hasAdv = false;
      const _norm = (raw) => {
        let h = String(raw || '').trim().toLowerCase();
        if (!h) return '';
        const rgb = h.match(/^rgba?\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)/);
        if (rgb) {
          const hx = n => clamp(parseInt(n, 10), 0, 255).toString(16).padStart(2, '0');
          return '#' + hx(rgb[1]) + hx(rgb[2]) + hx(rgb[3]);
        }
        if (h[0] !== '#') h = '#' + h;
        if (/^#[0-9a-f]{3}$/.test(h)) {
          return '#' + h[1] + h[1] + h[2] + h[2] + h[3] + h[3];
        }
        return h;
      };
      for (const { key } of ADV_KEYS) {
        const pEl = document.getElementById('adv-' + key);
        if (!pEl) continue;
        if (_norm(pEl.value) !== _norm(_oldDefaults[key])) {
          _adv[key] = pEl.value;
          _hasAdv = true;
        } else {
          pEl.value = _newDefaults[key];
        }
      }
      if (_hasAdv) colors.advanced = _adv;
      applyColors(colors);
      const _activeSaved = getSaved();
      const _activeName = _activeSaved && _activeSaved.name;
      const _customMap = _loadCustomThemes();
      if (_activeName && _customMap && _customMap[_activeName]) {
        saveCustomTheme(_activeName, colors, _savedOpts(_activeSaved));
        _saveFull(_activeName, colors);
      } else {
        _saveFull('custom', colors);
      }
      _flashAutosaved();
      grid.querySelectorAll('.theme-swatch').forEach(s => s.classList.remove('active'));
      syncResetButtons();
    });
  });

  const saveNameInputOld = document.getElementById('theme-save-name');
  const saveGoBtnOld = document.getElementById('theme-save-go');
  const saveError = document.getElementById('theme-save-error');
  if (saveGoBtnOld && saveNameInputOld) {
    const newGoBtn = saveGoBtnOld.cloneNode(true);
    saveGoBtnOld.parentNode.replaceChild(newGoBtn, saveGoBtnOld);
    const newNameInput = saveNameInputOld.cloneNode(true);
    saveNameInputOld.parentNode.replaceChild(newNameInput, saveNameInputOld);
    const doSave = () => {
      saveError.style.display = 'none';
      const slug = presetSlug(newNameInput.value);
      const activeNow = (getSaved() || {}).name || '';
      const problem = nameProblem(slug, _loadCustomThemes(), THEMES, { except: activeNow });
      if (problem) { saveError.textContent = problem; saveError.style.display = 'block'; return; }
      const colors = {};
      const pickerIds2 = { bg: 'clr-bg', fg: 'clr-fg', panel: 'clr-panel', border: 'clr-border', red: 'clr-red' };
      Object.entries(pickerIds2).forEach(([k, pid]) => { colors[k] = document.getElementById(pid).value; });
      const adv = {};
      const defaults = computeAdvancedDefaults(colors);
      let hasAdv = false;
      for (const { key } of ADV_KEYS) {
        const el = document.getElementById('adv-' + key);
        if (el && el.value !== defaults[key]) { adv[key] = el.value; hasAdv = true; }
      }
      if (hasAdv) colors.advanced = adv;
      const opts = _getOpts();
      const result = saveCustomTheme(slug, colors, opts);
      if (result === 'limit') { saveError.textContent = 'Max ' + MAX_CUSTOM_THEMES + ' custom themes. Delete one first.'; saveError.style.display = 'block'; return; }
      save(slug, colors, opts);
      applyThemeClass(slug);
      initThemeUI();
      const nameNow = document.getElementById('theme-save-name');
      if (nameNow) nameNow.value = '';
      newNameInput.value = '';
      _flashAutosaved('Preset saved');
      uiModule.showToast?.(`Preset "${slug}" saved`);
      const goNow = document.getElementById('theme-save-go') || newGoBtn;
      const prevHtml = goNow.innerHTML;
      goNow.disabled = true;
      goNow.innerHTML = icon('check', { size: 13 }) + '<span>Saved</span>';
      setTimeout(() => {
        goNow.disabled = false;
        goNow.innerHTML = prevHtml;
      }, 1200);
    };
    newGoBtn.addEventListener('click', doSave);
    newNameInput.addEventListener('keydown', (e) => { if (e.key === 'Enter') doSave(); });
  }

  const resetBtn = document.getElementById('theme-reset-btn');
  if (resetBtn) {
    const newReset = resetBtn.cloneNode(true);
    resetBtn.parentNode.replaceChild(newReset, resetBtn);
    newReset.addEventListener('click', () => {
      const prev = getSaved();
      const keepLayout = { ..._look.layout };
      Storage.remove(LS_KEY);
      const colors = THEMES[DEFAULT_THEME];
      applyColors(colors);
      syncPickers(colors);
      applyLook(DEFAULT_THEME, { ...resolveLook(DEFAULT_THEME, null), layout: keepLayout });
      save(DEFAULT_THEME, colors, { ...resolveLook(DEFAULT_THEME, null), layout: keepLayout });
      _syncLookControls();
      applyBgPattern('none');
      const fs = document.getElementById('theme-font-select');
      const ds = document.getElementById('theme-density-select');
      const ps = document.getElementById('theme-bg-pattern-select');
      if (fs) fs.value = DEFAULT_FONT;
      if (ds) ds.value = DEFAULT_DENSITY;
      if (ps) ps.value = 'none';
      grid.querySelectorAll('.theme-swatch').forEach(s => s.classList.remove('active'));
      const darkSwatch = grid.querySelector('[data-theme="dark"]');
      if (darkSwatch) darkSwatch.classList.add('active');
      if (prev && prev.colors) {
        uiModule.undoToastFor?.('Theme reset', () => {
          Storage.setJSON(LS_KEY, prev);
          _syncToServer(prev);
          applyColors(prev.colors);
          syncPickers(prev.colors);
          initThemeUI();
        });
      }
    });
  }

  const advToggle = document.getElementById('theme-adv-toggle');
  const advSection = document.getElementById('themeAdvanced');
  if (advToggle && advSection) {
    const newToggle = advToggle.cloneNode(true);
    advToggle.parentNode.replaceChild(newToggle, advToggle);
    newToggle.addEventListener('click', () => {
      advSection.classList.toggle('hidden');
      newToggle.classList.toggle('open');
      const root = document.getElementById('theme-tab-customize');
      if (root) root.dataset.zoneBound = '';
      initThemeZoneHighlight();
    });
  }
  initThemeZoneHighlight();

  function readCurrentColors() {
    const pickerIds2 = { bg: 'clr-bg', fg: 'clr-fg', panel: 'clr-panel', border: 'clr-border', red: 'clr-red' };
    const c = {};
    Object.entries(pickerIds2).forEach(([k, pid]) => { c[k] = document.getElementById(pid).value; });
    return c;
  }

  function readAdvanced() {
    const adv = {};
    const base = readCurrentColors();
    const defaults = computeAdvancedDefaults(base);
    let hasOverrides = false;
    for (const { key } of ADV_KEYS) {
      const el = document.getElementById('adv-' + key);
      if (!el) continue;
      const v = (el.value || '').toLowerCase();
      if (!v || !/^#[0-9a-f]{6}$/.test(v)) continue;
      if (v !== (defaults[key] || '').toLowerCase()) {
        adv[key] = el.value;
        hasOverrides = true;
      }
    }
    return hasOverrides ? adv : undefined;
  }

  for (const { key } of ADV_KEYS) {
    const el = document.getElementById('adv-' + key);
    if (!el || el.dataset.themeBound === '1') continue;
    el.dataset.themeBound = '1';
    el.addEventListener('input', () => {
      const base = readCurrentColors();
      base.advanced = readAdvanced();
      applyColors(base);
      const _activeSaved = getSaved();
      const _activeName = _activeSaved && _activeSaved.name;
      const _customMap = _loadCustomThemes();
      if (_activeName && _customMap && _customMap[_activeName]) {
        saveCustomTheme(_activeName, base, _savedOpts(_activeSaved));
        _saveFull(_activeName, base);
      } else {
        _saveFull('custom', base);
      }
      _flashAutosaved();
      grid.querySelectorAll('.theme-swatch').forEach(s => s.classList.remove('active'));
      syncResetButtons();
    });
  }

  const advClearBtn = document.getElementById('theme-adv-clear');
  if (advClearBtn) {
    const newClear = advClearBtn.cloneNode(true);
    advClearBtn.parentNode.replaceChild(newClear, advClearBtn);
    newClear.addEventListener('click', () => {
      const base = readCurrentColors();
      delete base.advanced;
      applyColors(base);
      _saveFull('custom', base);
      syncAdvancedPickers(base);
      syncResetButtons();
    });
  }

  document.querySelectorAll('.color-reset-btn[data-reset]').forEach(btn => {
    const newBtn = btn.cloneNode(true);
    btn.parentNode.replaceChild(newBtn, btn);
    newBtn.addEventListener('click', () => {
      const key = newBtn.dataset.reset;
      const picker = document.getElementById(pickerIds[key]);
      if (picker && refColors[key]) {
        picker.value = refColors[key];
        picker.dispatchEvent(new Event('input'));
      }
    });
  });

  document.querySelectorAll('.color-reset-btn[data-reset-effect]').forEach(btn => {
    const newBtn = btn.cloneNode(true);
    btn.parentNode.replaceChild(newBtn, btn);
    newBtn.addEventListener('click', () => {
      const ec = document.getElementById('theme-bg-effect-color');
      if (ec) {
        const fg = currentColors.fg || '#9cdef2';
        ec.value = fg;
        applyBgEffectColor('');
        const s = getSaved(); if (s) _saveFull(s.name, s.colors);
      }
    });
  });

  document.querySelectorAll('.color-reset-btn[data-reset-adv]').forEach(btn => {
    const newBtn = btn.cloneNode(true);
    btn.parentNode.replaceChild(newBtn, btn);
    newBtn.addEventListener('click', () => {
      const key = newBtn.dataset.resetAdv;
      const picker = document.getElementById('adv-' + key);
      if (picker) {
        picker.value = refDefaults[key] || computeAdvancedDefaults(refColors)[key];
        picker.dispatchEvent(new Event('input'));
      }
    });
  });

  syncResetButtons();

  const _initLook = resolveLook(saved ? saved.name : DEFAULT_THEME, saved);
  const _initFont = normalizeFont(_initLook.font);
  const _initDensity = _initLook.density;
  const _initPattern = (saved && saved.bgPattern) || (saved && THEME_DEFAULT_PATTERN[saved.name]) || 'none';
  const _initEffectColor = (saved && saved.bgEffectColor) || (saved && THEME_DEFAULT_EFFECT_COLOR[saved.name]) || '';
  const _initEffectIntensity = (saved && saved.bgEffectIntensity !== undefined)
    ? saved.bgEffectIntensity
    : (saved && THEME_DEFAULT_INTENSITY[saved.name] !== undefined ? THEME_DEFAULT_INTENSITY[saved.name] : 1);
  const _initEffectSize = (saved && saved.bgEffectSize !== undefined) ? saved.bgEffectSize : (saved && THEME_DEFAULT_SIZE[saved.name] !== undefined ? THEME_DEFAULT_SIZE[saved.name] : 1);
  const _initEffectSpeed = (saved && saved.bgEffectSpeed !== undefined) ? saved.bgEffectSpeed : (saved && THEME_DEFAULT_SPEED[saved.name] !== undefined ? THEME_DEFAULT_SPEED[saved.name] : 1);
  const _initFrosted = (saved && saved.frosted !== undefined)
    ? !!saved.frosted
    : (saved && THEME_DEFAULT_FROSTED[saved.name] === true);
  applyLook(saved ? saved.name : DEFAULT_THEME, { ..._initLook, font: _initFont });
  _wireLookControls();
  _syncLookControls();
  _wireCssEditor();
  _syncCssEditor();
  applyBgEffectColor(_initEffectColor);
  applyBgEffectIntensity(_initEffectIntensity);
  applyBgEffectSize(_initEffectSize);
  applyBgEffectSpeed(_initEffectSpeed);
  applyFrostedGlass(_initFrosted);
  applyBgPattern(_initPattern);

  const fontSelect = document.getElementById('theme-font-select');
  const densitySelect = document.getElementById('theme-density-select');
  const patternSelect = document.getElementById('theme-bg-pattern-select');

  if (fontSelect) {
    const nf = fontSelect.cloneNode(true); fontSelect.parentNode.replaceChild(nf, fontSelect);
    nf.value = _initFont;
    nf.addEventListener('change', () => {
      applyFontDensity(nf.value, document.getElementById('theme-density-select').value);
      const s = getSaved(); if (s) _saveFull(s.name, s.colors);
    });
    fetch('/api/fonts/custom', { credentials: 'same-origin' })
      .then(r => r.json())
      .then(data => {
        _customFonts = data.fonts || {};
        const families = Object.keys(_customFonts);
        nf.querySelectorAll('option[data-custom-font]').forEach(o => o.remove());
        for (const fam of families) {
          const opt = document.createElement('option');
          opt.value = fam;
          opt.textContent = fam;
          opt.dataset.customFont = '1';
          nf.appendChild(opt);
        }
        nf.value = _initFont;
      })
      .catch(e => console.warn('Custom fonts fetch failed:', e));
  }
  if (densitySelect) {
    const nd = densitySelect.cloneNode(true); densitySelect.parentNode.replaceChild(nd, densitySelect);
    nd.value = _initDensity;
    nd.addEventListener('change', () => {
      applyFontDensity(document.getElementById('theme-font-select').value, nd.value);
      const s = getSaved(); if (s) _saveFull(s.name, s.colors);
    });
  }
  if (patternSelect) {
    const np = patternSelect.cloneNode(true); patternSelect.parentNode.replaceChild(np, patternSelect);
    np.value = _initPattern;
    np.addEventListener('change', () => {
      applyBgPattern(np.value);
      const s = getSaved(); if (s) _saveFull(s.name, s.colors);
    });
  }

  const effectColorPicker = document.getElementById('theme-bg-effect-color');
  if (effectColorPicker) {
    effectColorPicker.value = _initEffectColor || currentColors.fg || '#9cdef2';
    effectColorPicker.addEventListener('input', () => {
      applyBgEffectColor(effectColorPicker.value);
      const s = getSaved(); if (s) _saveFull(s.name, s.colors);
    });
  }

  const intensitySlider = document.getElementById('theme-bg-intensity');
  if (intensitySlider) {
    intensitySlider.value = String(Math.round(_initEffectIntensity * 100));
    intensitySlider.addEventListener('input', () => {
      applyBgEffectIntensity(parseFloat(intensitySlider.value) / 100);
      const s = getSaved(); if (s) _saveFull(s.name, s.colors);
    });
  }

  const sizeSlider = document.getElementById('theme-bg-size');
  if (sizeSlider) {
    sizeSlider.value = String(Math.round(_initEffectSize * 100));
    sizeSlider.addEventListener('input', () => {
      applyBgEffectSize(parseFloat(sizeSlider.value) / 100);
      const s = getSaved(); if (s) _saveFull(s.name, s.colors);
    });
  }

  const speedSlider = document.getElementById('theme-bg-speed');
  if (speedSlider) {
    speedSlider.value = String(Math.round(_initEffectSpeed * 100));
    speedSlider.addEventListener('input', () => {
      applyBgEffectSpeed(parseFloat(speedSlider.value) / 100);
      const s = getSaved(); if (s) _saveFull(s.name, s.colors);
    });
  }

  const frostedToggle = document.getElementById('theme-frosted-toggle');
  if (frostedToggle) {
    frostedToggle.checked = _initFrosted;
    frostedToggle.addEventListener('change', () => {
      applyFrostedGlass(frostedToggle.checked);
      const s = getSaved(); if (s) _saveFull(s.name, s.colors);
    });
  }

  // ── Color Harmony Generator ─────────────────────────────────────
  const harmonyGenBtnEl = document.getElementById('harmony-generate-btn');
  const harmonyAccentEl = document.getElementById('harmony-accent');
  if (harmonyAccentEl) {
    try { attachColorPicker(harmonyAccentEl); } catch (_) {}
  }
  const _harmonyHex = document.getElementById('harmony-accent-hex');
  if (harmonyAccentEl && _harmonyHex) {
    _harmonyHex.textContent = harmonyAccentEl.value || '#e06c75';
    harmonyAccentEl.addEventListener('input', () => {
      _harmonyHex.textContent = harmonyAccentEl.value;
    });
  }
  if (harmonyGenBtnEl) {
    const newGen = harmonyGenBtnEl.cloneNode(true);
    harmonyGenBtnEl.parentNode.replaceChild(newGen, harmonyGenBtnEl);
    newGen.addEventListener('click', () => {
      const accent = document.getElementById('harmony-accent').value;
      const type = document.getElementById('harmony-type').value;
      const mode = document.getElementById('harmony-mode').value;
      const colors = generateHarmonyColors(accent, type, mode);
      applyColors(colors);
      syncPickers(colors);
      _saveFull('custom', colors);
      grid.querySelectorAll('.theme-swatch').forEach(s => s.classList.remove('active'));
      const prev = document.getElementById('harmony-preview');
      if (prev) prev.innerHTML = [colors.bg, colors.panel, colors.fg, colors.border, colors.red].map(c => `<span style="background:${c}"></span>`).join('');
    });
  }
  if (harmonyAccentEl) {
    const newAcc = harmonyAccentEl.cloneNode(true);
    harmonyAccentEl.parentNode.replaceChild(newAcc, harmonyAccentEl);
    delete newAcc.dataset.cpAttached;
    newAcc.type = 'color';
    try { attachColorPicker(newAcc); } catch (_) {}
    if (_harmonyHex && _harmonyHex.dataset.pickerTriggerBound !== '1') {
      _harmonyHex.dataset.pickerTriggerBound = '1';
      _harmonyHex.style.cursor = 'pointer';
      _harmonyHex.title = 'Open colour picker';
      _harmonyHex.addEventListener('mousedown', (event) => {
        event.preventDefault();
        event.stopPropagation();
        newAcc.dispatchEvent(new MouseEvent('mousedown', { bubbles: true, cancelable: true }));
      });
    }
    newAcc.addEventListener('input', () => {
      const type = document.getElementById('harmony-type').value;
      const mode = document.getElementById('harmony-mode').value;
      const colors = generateHarmonyColors(newAcc.value, type, mode);
      const prev = document.getElementById('harmony-preview');
      if (prev) prev.innerHTML = [colors.bg, colors.panel, colors.fg, colors.border, colors.red].map(c => `<span style="background:${c}"></span>`).join('');
      const hex = document.getElementById('harmony-accent-hex');
      if (hex) hex.textContent = newAcc.value;
    });
  }

  // ── Import / Export ─────────────────────────────────────────────
  const exportBtnEl = document.getElementById('theme-export-btn');
  const importBtnEl = document.getElementById('theme-import-btn');
  const importAreaEl = document.getElementById('theme-import-area');
  const importActionsEl = document.getElementById('theme-import-actions');
  const importGoEl = document.getElementById('theme-import-go');
  const importCancelEl = document.getElementById('theme-import-cancel');

  if (exportBtnEl) {
    const newExp = exportBtnEl.cloneNode(true);
    exportBtnEl.parentNode.replaceChild(newExp, exportBtnEl);
    newExp.addEventListener('click', () => {
      const colors = readCurrentColors();
      const adv = readAdvanced();
      if (adv) colors.advanced = adv;
      const cur = getSaved();
      const obj = { name: cur ? cur.name : 'custom', colors };
      if (cur && cur.font) obj.font = cur.font;
      if (cur && cur.density) obj.density = cur.density;
      if (cur && cur.bgPattern) obj.bgPattern = cur.bgPattern;
      if (cur && cur.bgEffectColor) obj.bgEffectColor = cur.bgEffectColor;
      if (cur && cur.bgEffectIntensity !== undefined) obj.bgEffectIntensity = cur.bgEffectIntensity;
      if (cur && cur.bgEffectSize !== undefined) obj.bgEffectSize = cur.bgEffectSize;
      if (cur && cur.bgEffectSpeed !== undefined) obj.bgEffectSpeed = cur.bgEffectSpeed;
      if (cur && cur.frosted) obj.frosted = true;
      Object.assign(obj, lookForExport(currentLook()));
      const json = JSON.stringify(obj, null, 2);
      const blob = new Blob([json], { type: 'application/json' });
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = 'outis_' + (obj.name || 'theme') + '.json';
      a.click();
      URL.revokeObjectURL(url);
      newExp.innerHTML = '&#x2713; Downloaded!';
      setTimeout(() => { newExp.innerHTML = '&#x2913; Export'; }, 1500);
    });
  }

  if (importBtnEl && importAreaEl && importActionsEl) {
    const newImp = importBtnEl.cloneNode(true);
    importBtnEl.parentNode.replaceChild(newImp, importBtnEl);
    newImp.addEventListener('click', () => {
      importAreaEl.classList.toggle('hidden');
      importActionsEl.classList.toggle('hidden');
      importAreaEl.value = '';
      saveError.style.display = 'none';
    });
  }

  if (importGoEl && importAreaEl) {
    const newGo = importGoEl.cloneNode(true);
    importGoEl.parentNode.replaceChild(newGo, importGoEl);
    newGo.addEventListener('click', () => {
      saveError.style.display = 'none';
      let parsed;
      try { parsed = JSON.parse(importAreaEl.value.trim()); }
      catch { saveError.textContent = 'Invalid JSON.'; saveError.style.display = 'block'; return; }
      const plan = importCustomThemes(parsed);
      if (!plan.add.length) { saveError.textContent = plan.error; saveError.style.display = 'block'; return; }
      const first = plan.add[0];
      applyThemeByName(first.name);
      applyFrostedGlass(!!first.entry.frosted);
      applyBgEffectColor(first.entry.bgEffectColor || '');
      applyBgEffectIntensity(first.entry.bgEffectIntensity);
      applyBgEffectSize(first.entry.bgEffectSize);
      applyBgEffectSpeed(first.entry.bgEffectSpeed);
      applyBgPattern(first.entry.bgPattern || 'none');
      if (plan.skipped.length) { saveError.textContent = 'Skipped: ' + plan.skipped.join('; '); saveError.style.display = 'block'; }
      importAreaEl.classList.add('hidden');
      importActionsEl.classList.add('hidden');
    });
  }

  if (importCancelEl && importAreaEl && importActionsEl) {
    const newCancel = importCancelEl.cloneNode(true);
    importCancelEl.parentNode.replaceChild(newCancel, importCancelEl);
    newCancel.addEventListener('click', () => {
      importAreaEl.classList.add('hidden');
      importActionsEl.classList.add('hidden');
      importAreaEl.value = '';
      saveError.style.display = 'none';
    });
  }

}

const _THEME_ZONE_MAP = {
  'clr-bg':            'body',
  'clr-fg':            '.msg .body, .chat-input-bar',
  'clr-panel':         '.chat-top-bar',
  'clr-border':        '.chat-input-bar, .msg .body',
  'clr-red':           '.send-btn',
  'theme-bg-effect-color': 'body',
  'adv-userBubbleBg':  '.msg.msg-user .body',
  'adv-aiBubbleBg':    '.msg.msg-ai .body',
  'adv-bubbleBorder':  '.msg .body',
  'adv-brandColor':    '.welcome-name',
  'adv-inputBg':       '#message',
  'adv-inputBorder':   '.chat-input-bar',
  'adv-sendBtnBg':     '.send-btn',
  'adv-sendBtnHover':  '.send-btn',
  'adv-codeBg':        'pre, code',
  'adv-codeFg':        'pre code, p code',
  'adv-toggleBg':      '.admin-switch',
  'adv-toggleActive':  '.admin-switch input:checked + .admin-slider',
  'adv-accentPrimary': '.send-btn',
  'adv-accentError':   '.toast.error',
};

function _showThemeZoneHighlight(selector) {
  _clearThemeZoneHighlight();
  if (!selector) return;
  let els;
  try { els = document.querySelectorAll(selector); }
  catch { return; }
  els.forEach(el => {
    if (el.closest && el.closest('#theme-modal')) return;
    const r = el.getBoundingClientRect();
    if (r.width < 2 || r.height < 2) return;
    const overlay = document.createElement('div');
    overlay.className = 'theme-zone-highlight';
    overlay.style.top    = (r.top - 2) + 'px';
    overlay.style.left   = (r.left - 2) + 'px';
    overlay.style.width  = (r.width + 4) + 'px';
    overlay.style.height = (r.height + 4) + 'px';
    document.body.appendChild(overlay);
  });
}

function _clearThemeZoneHighlight() {
  document.querySelectorAll('.theme-zone-highlight').forEach(el => el.remove());
}

let _flashTimer = null;
function _flashAutosaved(label) {
  if (!label) label = _activePreset() ? 'Auto-saved' : 'Applied';
  let pill = document.getElementById('theme-autosaved-pill');
  if (!pill) {
    pill = document.createElement('div');
    pill.id = 'theme-autosaved-pill';
    pill.className = 'theme-autosaved-pill';
    pill.innerHTML = icon('check', { size: 11 }) + '<span></span>';
    const customizeTab = document.getElementById('theme-tab-customize');
    (customizeTab || document.body).appendChild(pill);
  }
  const labelEl = pill.querySelector('span');
  if (labelEl) labelEl.textContent = label;
  pill.classList.add('visible');
  clearTimeout(_flashTimer);
  _flashTimer = setTimeout(() => pill.classList.remove('visible'), 1100);
}

export function initThemeZoneHighlight() {
  const root = document.getElementById('theme-tab-customize');
  if (!root || root.dataset.zoneBound === '1') return;
  root.dataset.zoneBound = '1';
  root.querySelectorAll('.color-row').forEach(row => {
    const input = row.querySelector('input[type="color"]');
    if (!input) return;
    const sel = _THEME_ZONE_MAP[input.id];
    if (!sel) return;
    row.addEventListener('mouseenter', () => _showThemeZoneHighlight(sel));
    row.addEventListener('mouseleave', _clearThemeZoneHighlight);
    input.addEventListener('focus', () => _showThemeZoneHighlight(sel));
    input.addEventListener('blur', _clearThemeZoneHighlight);
  });
  const modal = document.getElementById('theme-modal');
  if (modal) {
    new MutationObserver(() => {
      if (modal.classList.contains('hidden')) _clearThemeZoneHighlight();
    }).observe(modal, { attributes: true, attributeFilter: ['class'] });
  }
}

export function makeDraggable(el, handle) {
  if (!el || !handle) return;
  const dockTarget = (el.closest && el.closest('.modal')) || el;
  const dragOptions = {
    content: el,
    header: handle,
    // Header controls don't start window drag.
    skipSelector: 'button, input, select, .theme-opacity-wrap',
  };
  if (dockTarget && dockTarget.id === 'theme-modal') {
    dragOptions.onEnterFullscreen = () => {
      snapModalToZone(dockTarget, {
        name: 'fullscreen',
        rect: {
          left: 0,
          top: 0,
          width: window.innerWidth || document.documentElement.clientWidth || 0,
          height: window.innerHeight || document.documentElement.clientHeight || 0,
        },
      });
    };
  }
  makeWindowDraggable(dockTarget, dragOptions);
}

function _showThemeWindow(modal) {
  const held = modal.classList.contains('modal-minimized');
  modal.classList.remove('hidden', 'modal-minimized');
  if (held) {
    import('../window/modalManager.js').then(M => { if (M.isMinimized('theme-modal')) M.restore('theme-modal'); })
      .catch(() => { /* the window shows anyway */ });
  }
}

export function togglePopup() {
  const modal = document.getElementById('theme-modal');
  if (!modal) return;
  const visible = !modal.classList.contains('hidden') && !modal.classList.contains('modal-minimized');
  if (visible) {
    modal.classList.add('hidden');
  } else {
    _showThemeWindow(modal);
  }
}

export function closePopup() {
  const modal = document.getElementById('theme-modal');
  if (!modal) return;
  const content = modal.querySelector('.modal-content');
  if (content && !content.classList.contains('modal-closing')) {
    content.classList.add('modal-closing');
    // Only while this close runs: a reopen's own animationend must not hide it.
    const onEnd = () => {
      if (!content.classList.contains('modal-closing')) return;
      modal.classList.add('hidden');
      content.classList.remove('modal-closing');
    };
    content.addEventListener('animationend', onEnd, { once: true });
    setTimeout(() => {
      content.removeEventListener('animationend', onEnd);
      if (!modal.classList.contains('hidden') && content.classList.contains('modal-closing')) {
        modal.classList.add('hidden'); content.classList.remove('modal-closing');
      }
    }, 250);
  } else {
    modal.classList.add('hidden');
  }
}

export function getCustomThemes() { return _loadCustomThemes(); }

function _initSynapse() {
  if (document.getElementById('synapse-canvas')) return;
  const canvas = document.createElement('canvas');
  canvas.id = 'synapse-canvas';
  canvas.style.cssText = 'position:fixed;top:0;left:0;width:100%;height:100%;pointer-events:none;z-index:0;';
  canvas.setAttribute('aria-hidden', 'true');
  document.body.prepend(canvas);
  const ctx = canvas.getContext('2d');
  const dpr = Math.min(window.devicePixelRatio || 1, 2);
  const GRID = 24;
  const MAX_PULSES = 20;
  const SPEED_MIN = 2;
  const SPEED_MAX = 22;
  const TRAIL_LEN = 12;

  let W, H, cols, rows, pulses = [];

  function resize() {
    W = window.innerWidth; H = window.innerHeight;
    canvas.width = W * dpr; canvas.height = H * dpr;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    cols = Math.ceil(W / GRID); rows = Math.ceil(H / GRID);
  }
  resize();
  const _onResize = () => resize();
  window.addEventListener('resize', _onResize);

  function getColor() {
    const s = _fxStyle();
    return s.getPropertyValue('--bg-effect-color').trim() || s.getPropertyValue('--fg').trim() || '#9cdef2';
  }

  function spawnPulse() {
    const speed = SPEED_MIN + Math.random() * (SPEED_MAX - SPEED_MIN);
    if (Math.random() > 0.5) {
      const row = Math.floor(Math.random() * (rows + 1));
      pulses.push({ x: -TRAIL_LEN, y: row * GRID, dx: speed, dy: 0 });
    } else {
      const col = Math.floor(Math.random() * (cols + 1));
      pulses.push({ x: col * GRID, y: -TRAIL_LEN, dx: 0, dy: speed });
    }
  }

  function draw() {
    if (!document.body.classList.contains('bg-pattern-synapse') || document.body.classList.contains('memory-disabled')) {
      window.removeEventListener('resize', _onResize);
      canvas.remove();
      return;
    }
    _fxFrame(draw);
    ctx.clearRect(0, 0, W, H);
    const c = getColor();

    if (pulses.length < MAX_PULSES && Math.random() < 0.12) spawnPulse();

    for (let i = pulses.length - 1; i >= 0; i--) {
      const p = pulses[i];
      const speedMult = _getEffectSpeed();
      p.x += p.dx * speedMult; p.y += p.dy * speedMult;

      if (p.x > W + TRAIL_LEN || p.y > H + TRAIL_LEN) { pulses.splice(i, 1); continue; }

      const tx = p.x - (p.dx > 0 ? TRAIL_LEN : 0);
      const ty = p.y - (p.dy > 0 ? TRAIL_LEN : 0);
      const grad = ctx.createLinearGradient(tx, ty, p.x, p.y);
      grad.addColorStop(0, 'transparent');
      grad.addColorStop(1, c);
      ctx.strokeStyle = grad;
      ctx.globalAlpha = 0.35;
      ctx.lineWidth = 1;
      ctx.beginPath();
      ctx.moveTo(tx, ty);
      ctx.lineTo(p.x, p.y);
      ctx.stroke();

      ctx.globalAlpha = 0.55;
      ctx.fillStyle = c;
      ctx.beginPath();
      ctx.arc(p.x, p.y, 1.2, 0, Math.PI * 2);
      ctx.fill();
    }

    ctx.globalAlpha = 1;
  }
  draw();
}

function _initRain() {
  if (document.getElementById('rain-canvas')) return;
  const canvas = document.createElement('canvas');
  canvas.id = 'rain-canvas';
  canvas.style.cssText = 'position:fixed;top:0;left:0;width:100%;height:100%;pointer-events:none;z-index:0;';
  canvas.setAttribute('aria-hidden', 'true');
  document.body.prepend(canvas);
  const ctx = canvas.getContext('2d');
  const dpr = Math.min(window.devicePixelRatio || 1, 2);
  let W, H;
  const drops = [];
  const MAX_DROPS = 130;

  function resize() {
    W = window.innerWidth; H = window.innerHeight;
    canvas.width = W * dpr; canvas.height = H * dpr;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  }
  resize();
  const _onResize = () => resize();
  window.addEventListener('resize', _onResize);

  function getColor() {
    const s = _fxStyle();
    return s.getPropertyValue('--bg-effect-color').trim() || s.getPropertyValue('--fg').trim() || '#9cdef2';
  }

  function spawn() {
    const len = 20 + Math.random() * 40;
    const speed = 4 + Math.random() * 8;
    drops.push({ x: Math.random() * W, y: -len, len, speed, alpha: 0.32 + Math.random() * 0.28 });
  }

  function draw() {
    if (!document.body.classList.contains('bg-pattern-rain')) {
      window.removeEventListener('resize', _onResize);
      canvas.remove();
      return;
    }
    _fxFrame(draw);
    ctx.clearRect(0, 0, W, H);
    const c = getColor();
    const intenCss = parseFloat(_fxStyle().getPropertyValue('--bg-effect-intensity'));
    const inten = isNaN(intenCss) ? 1 : intenCss;
    const speedMult = (0.35 + inten * 0.65) * _getEffectSpeed();
    const sizeMult = _getEffectSize();

    if (drops.length < MAX_DROPS * inten && Math.random() < 0.6 * inten) spawn();

    for (let i = drops.length - 1; i >= 0; i--) {
      const d = drops[i];
      d.y += d.speed * speedMult;
      if (d.y > H + d.len * sizeMult) { drops.splice(i, 1); continue; }

      const effLen = d.len * sizeMult;
      const grad = ctx.createLinearGradient(d.x, d.y - effLen, d.x, d.y);
      grad.addColorStop(0, 'transparent');
      grad.addColorStop(1, c);
      ctx.strokeStyle = grad;
      ctx.globalAlpha = d.alpha;
      ctx.lineWidth = 1.3 * clamp(sizeMult, 0.6, 2);
      ctx.beginPath();
      ctx.moveTo(d.x, d.y - effLen);
      ctx.lineTo(d.x, d.y);
      ctx.stroke();
    }
    ctx.globalAlpha = 1;
  }
  draw();
}

function _initConstellations() {
  if (document.getElementById('constellations-canvas')) return;
  const canvas = document.createElement('canvas');
  canvas.id = 'constellations-canvas';
  canvas.style.cssText = 'position:fixed;top:0;left:0;width:100%;height:100%;pointer-events:none;z-index:0;';
  canvas.setAttribute('aria-hidden', 'true');
  document.body.prepend(canvas);
  const ctx = canvas.getContext('2d');
  const dpr = Math.min(window.devicePixelRatio || 1, 2);
  let W, H;
  const STAR_COUNT = 50;
  const CONNECT_DIST = 120;
  let stars = [];

  function resize() {
    W = window.innerWidth; H = window.innerHeight;
    canvas.width = W * dpr; canvas.height = H * dpr;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    if (stars.length === 0) initStars();
  }

  function initStars() {
    stars = [];
    for (let i = 0; i < STAR_COUNT; i++) {
      stars.push({
        x: Math.random() * W, y: Math.random() * H,
        vx: (Math.random() - 0.5) * 0.15,
        vy: (Math.random() - 0.5) * 0.15,
        r: 0.8 + Math.random() * 0.8,
        phase: Math.random() * Math.PI * 2,
      });
    }
  }

  resize();
  const _onResize = () => { resize(); initStars(); };
  window.addEventListener('resize', _onResize);

  function getColor() {
    const s = _fxStyle();
    return s.getPropertyValue('--bg-effect-color').trim() || s.getPropertyValue('--fg').trim() || '#9cdef2';
  }

  let t = 0;
  function draw() {
    if (!document.body.classList.contains('bg-pattern-constellations')) {
      window.removeEventListener('resize', _onResize);
      canvas.remove();
      return;
    }
    _fxFrame(draw);
    const speedMult = _getEffectSpeed();
    t += 0.01 * speedMult;
    ctx.clearRect(0, 0, W, H);
    const c = getColor();

    for (const s of stars) {
      s.x += s.vx * speedMult; s.y += s.vy * speedMult;
      if (s.x < 0) s.x = W; if (s.x > W) s.x = 0;
      if (s.y < 0) s.y = H; if (s.y > H) s.y = 0;
    }

    ctx.strokeStyle = c;
    ctx.lineWidth = 0.5;
    for (let i = 0; i < stars.length; i++) {
      for (let j = i + 1; j < stars.length; j++) {
        const dx = stars[i].x - stars[j].x;
        const dy = stars[i].y - stars[j].y;
        const dist = Math.sqrt(dx * dx + dy * dy);
        if (dist < CONNECT_DIST) {
          ctx.globalAlpha = (1 - dist / CONNECT_DIST) * 0.15;
          ctx.beginPath();
          ctx.moveTo(stars[i].x, stars[i].y);
          ctx.lineTo(stars[j].x, stars[j].y);
          ctx.stroke();
        }
      }
    }

    ctx.fillStyle = c;
    for (const s of stars) {
      const twinkle = 0.5 + 0.5 * Math.sin(t * 2 + s.phase);
      ctx.globalAlpha = 0.15 + twinkle * 0.25;
      ctx.beginPath();
      ctx.arc(s.x, s.y, s.r, 0, Math.PI * 2);
      ctx.fill();
    }
    ctx.globalAlpha = 1;
  }
  draw();
}

function _bgNoise2d(x, y) { const n = Math.sin(x * 12.9898 + y * 78.233) * 43758.5453; return n - Math.floor(n); }
function _bgSmoothNoise(x, y) {
  const ix = Math.floor(x), iy = Math.floor(y), fx = x - ix, fy = y - iy;
  const a = _bgNoise2d(ix, iy), b = _bgNoise2d(ix + 1, iy), cc = _bgNoise2d(ix, iy + 1), d = _bgNoise2d(ix + 1, iy + 1);
  const ux = fx * fx * (3 - 2 * fx), uy = fy * fy * (3 - 2 * fy);
  return a + (b - a) * ux + (cc - a) * uy + (a - b - cc + d) * ux * uy;
}

function _initPerlinFlow() {
  if (document.getElementById('perlin-flow-canvas')) return;
  const canvas = document.createElement('canvas');
  canvas.id = 'perlin-flow-canvas';
  canvas.style.cssText = 'position:fixed;top:0;left:0;width:100%;height:100%;pointer-events:none;z-index:0;';
  canvas.setAttribute('aria-hidden', 'true');
  document.body.prepend(canvas);
  const ctx = canvas.getContext('2d');
  const dpr = Math.min(window.devicePixelRatio || 1, 2);
  let W, H, t = 0;
  const particles = [];
  function resize() {
    W = window.innerWidth; H = window.innerHeight;
    canvas.width = W * dpr; canvas.height = H * dpr;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    if (particles.length === 0) for (let i = 0; i < 350; i++) particles.push({ x: Math.random() * W, y: Math.random() * H, life: Math.random() });
  }
  resize();
  const _onResize = () => resize();
  window.addEventListener('resize', _onResize);
  function getColor() { const s = _fxStyle(); return s.getPropertyValue('--bg-effect-color').trim() || s.getPropertyValue('--fg').trim() || '#9cdef2'; }
  const trailLifetime = 400;
  let trails = [], previousTime = performance.now();
  function draw(now = performance.now()) {
    if (!canvas.isConnected || !document.body.classList.contains('bg-pattern-perlin-flow')) { window.removeEventListener('resize', _onResize); canvas.remove(); return; }
    _fxFrame(draw);
    if (now - previousTime < FX_HEAVY_FRAME_MS - 2) return;
    const step = Math.min(3, Math.max(0, now - previousTime) / (1000 / 60)) * _getEffectSpeed();
    previousTime = now;
    ctx.clearRect(0, 0, W, H);
    trails = trails.filter(mark => now - mark.time < trailLifetime);
    const c = getColor();
    particles.forEach(p => {
      const n = _bgSmoothNoise(p.x * 0.004 + t * 0.0008, p.y * 0.004 + 100);
      const angle = n * Math.PI * 6;
      const speed = 1 + _bgSmoothNoise(p.x * 0.003, p.y * 0.003 + 50) * 1.5;
      const ox = p.x, oy = p.y;
      p.x += Math.cos(angle) * speed * step; p.y += Math.sin(angle) * speed * step; p.life -= 0.001 * step;
      if (p.life <= 0 || p.x < 0 || p.x > W || p.y < 0 || p.y > H) { p.x = Math.random() * W; p.y = Math.random() * H; p.life = 1; }
      else if (step > 1.5) trails.push({ x: (ox + p.x) / 2, y: (oy + p.y) / 2, alpha: p.life * 0.15, time: now - FX_BASE_FRAME_MS });
      trails.push({ x: p.x, y: p.y, alpha: p.life * 0.15 * Math.min(step, 1), time: now });
    });
    ctx.fillStyle = c;
    for (const mark of trails) {
      const remaining = 1 - (now - mark.time) / trailLifetime;
      const alpha = mark.alpha * remaining * remaining;
      if (alpha < FX_MIN_ALPHA) continue;
      ctx.globalAlpha = alpha;
      ctx.fillRect(mark.x - 1, mark.y - 1, 2, 2);
    }
    ctx.globalAlpha = 1;
    t += step;
  }
  draw();
}

function _initStarfieldDepth() {
  if (document.getElementById('starfield-depth-canvas')) return;
  const canvas = document.createElement('canvas');
  canvas.id = 'starfield-depth-canvas';
  canvas.style.cssText = 'position:fixed;inset:0;width:100%;height:100%;pointer-events:none;z-index:0;';
  canvas.setAttribute('aria-hidden', 'true');
  document.body.prepend(canvas);
  const ctx = canvas.getContext('2d');
  const dpr = Math.min(window.devicePixelRatio || 1, 2);
  let W = 0, H = 0, stars = [];
  const resize = () => {
    W = window.innerWidth; H = window.innerHeight;
    canvas.width = W * dpr; canvas.height = H * dpr;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    if (!stars.length) stars = Array.from({ length: 180 }, () => ({
      x: Math.random() * W, y: Math.random() * H, z: 0.15 + Math.random() * 0.9,
    }));
  };
  resize();
  window.addEventListener('resize', resize);
  const getBgFade = () => {
    const bg = _fxStyle().getPropertyValue('--bg').trim();
    const { r, g, b } = hexToRgb(bg) || { r: 0, g: 0, b: 0 };
    return `rgba(${r},${g},${b},0.72)`;
  };
  const draw = () => {
    if (!canvas.isConnected || !document.body.classList.contains('bg-pattern-starfield-depth')) {
      window.removeEventListener('resize', resize); canvas.remove(); return;
    }
    _fxFrame(draw);
    ctx.fillStyle = getBgFade();
    ctx.fillRect(0, 0, W, H);
    const color = _fxStyle().getPropertyValue('--bg-effect-color').trim()
      || _fxStyle().getPropertyValue('--fg').trim();
    const size = _getEffectSize();
    for (const star of stars) {
      star.y += (0.12 + star.z * 0.8) * size * _getEffectSpeed();
      if (star.y > H + 4) { star.y = -4; star.x = Math.random() * W; }
      ctx.fillStyle = color;
      ctx.globalAlpha = (0.1 + star.z * 0.4) * (parseFloat(_fxStyle().getPropertyValue('--bg-effect-intensity')) || 1);
      ctx.beginPath(); ctx.arc(star.x, star.y, (0.35 + star.z * 1.3) * size, 0, Math.PI * 2); ctx.fill();
    }
    ctx.globalAlpha = 1;
  };
  draw();
}

function _initAsciiFireflies() {
  if (document.getElementById('ascii-fireflies-background')) return;
  const output = document.createElement('pre');
  output.id = 'ascii-fireflies-background';
  output.setAttribute('aria-hidden', 'true');
  document.body.prepend(output);
  const source = document.createElement('canvas');
  const ctx = source.getContext('2d', { willReadFrequently: true });
  const ramp = ' .,:;irsXA253hMHGS#9B&@';
  let columns = 0, rows = 0, flies = [], tick = 0, lastRender = 0;
  const resize = () => {
    const metrics = document.createElement('span');
    metrics.style.cssText = 'position:fixed;visibility:hidden;font:12px ui-monospace';
    metrics.textContent = 'M'; document.body.append(metrics);
    const charWidth = metrics.getBoundingClientRect().width || 7;
    metrics.remove();
    columns = Math.max(40, Math.floor((window.innerWidth - 32) / charWidth));
    rows = Math.max(18, Math.floor((window.innerHeight - 28) / 12));
    source.width = columns * 2; source.height = rows * 2;
    flies = Array.from({ length: Math.min(135, Math.floor(columns * rows * 0.08)) }, (_, index) => {
      const depth = index < Math.min(90, Math.floor(columns * rows * 0.055)) ? Math.random() * 0.32 : 0.32 + Math.random() * 0.68;
      return { x: Math.random() * source.width, y: Math.random() * source.height, phase: Math.random() * 7, depth, drift: 0.02 + depth * 0.42, size: 0.4 + depth * 1.7 };
    });
  };
  resize();
  window.addEventListener('resize', resize);
  const draw = now => {
    if (!output.isConnected || !document.body.classList.contains('bg-pattern-ascii-fireflies')) {
      window.removeEventListener('resize', resize); output.remove(); return;
    }
    _fxFrame(draw);
    if (now - lastRender < 66) return;
    lastRender = now; tick += _getEffectSpeed();
    const W = source.width, H = source.height;
    ctx.fillStyle = 'rgb(2,8,4)'; ctx.fillRect(0, 0, W, H);
    const vortices = [
      { x: W * (0.3 + Math.sin(tick * 0.002) * 0.08), y: H * (0.42 + Math.cos(tick * 0.0017) * 0.08), dir: 1 },
      { x: W * (0.72 + Math.cos(tick * 0.0015) * 0.06), y: H * (0.62 + Math.sin(tick * 0.0022) * 0.07), dir: -1 },
    ];
    for (const fly of flies) {
      const speed = 0.004 + fly.depth * 0.028;
      fly.x += Math.sin(tick * speed + fly.phase) * fly.drift;
      fly.y += Math.cos(tick * speed * 0.72 + fly.phase) * fly.drift * 0.55;
      for (const vortex of vortices) {
        const dx = fly.x - vortex.x, dy = fly.y - vortex.y, distance = Math.hypot(dx, dy) || 1;
        const turn = Math.max(0, 1 - distance / (W * 0.25)) * (0.006 + fly.depth * 0.052) * vortex.dir;
        fly.x += -dy / distance * turn; fly.y += dx / distance * turn;
      }
      if (fly.x < 0 || fly.x >= W || fly.y < 0 || fly.y >= H) { fly.x = Math.random() * W; fly.y = Math.random() * H; }
      const pulse = (Math.sin(tick * (0.018 + fly.depth * 0.045) + fly.phase) + 1) / 2;
      const brightness = 45 + Math.round((75 + fly.depth * 135) * pulse);
      ctx.fillStyle = `rgb(${brightness},${brightness},${brightness})`;
      ctx.beginPath(); ctx.arc(fly.x, fly.y, fly.size * (0.7 + pulse * 0.8), 0, Math.PI * 2); ctx.fill();
    }
    const pixels = ctx.getImageData(0, 0, W, H).data;
    const lines = [];
    for (let y = 0; y < rows; y++) {
      let line = '';
      for (let x = 0; x < columns; x++) {
        let luminosity = 0;
        for (let sampleY = 0; sampleY < 2; sampleY++) for (let sampleX = 0; sampleX < 2; sampleX++) luminosity += pixels[((y * 2 + sampleY) * W + x * 2 + sampleX) * 4];
        luminosity /= 4;
        line += ramp[Math.min(ramp.length - 1, Math.floor(luminosity / 256 * ramp.length))];
      }
      lines.push(line);
    }
    output.textContent = lines.join('\n');
  };
  _fxFrame(draw);
}

function _initPetals() {
  if (document.getElementById('petals-canvas')) return;
  const canvas = document.createElement('canvas');
  canvas.id = 'petals-canvas';
  canvas.style.cssText = 'position:fixed;top:0;left:0;width:100%;height:100%;pointer-events:none;z-index:0;';
  canvas.setAttribute('aria-hidden', 'true');
  document.body.prepend(canvas);
  const ctx = canvas.getContext('2d');
  const dpr = Math.min(window.devicePixelRatio || 1, 2);
  let W, H;
  const petals = [];
  function makePetal() {
    return {
      x: Math.random() * W, y: -10 - Math.random() * 40,
      size: 3 + Math.random() * 5, rot: Math.random() * Math.PI * 2,
      vr: (Math.random() - 0.5) * 0.03, vy: 0.3 + Math.random() * 0.6,
      drift: Math.random() * Math.PI * 2, driftSpeed: 0.008 + Math.random() * 0.012,
      wobble: 0.3 + Math.random() * 0.8
    };
  }
  function resize() {
    W = window.innerWidth; H = window.innerHeight;
    canvas.width = W * dpr; canvas.height = H * dpr;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    if (petals.length === 0) for (let i = 0; i < 30; i++) { const p = makePetal(); p.y = Math.random() * H; petals.push(p); }
  }
  resize();
  const _onResize = () => resize();
  window.addEventListener('resize', _onResize);
  function getColor() { const s = _fxStyle(); return s.getPropertyValue('--bg-effect-color').trim() || s.getPropertyValue('--fg').trim() || '#9cdef2'; }
  function draw() {
    if (!document.body.classList.contains('bg-pattern-petals')) { window.removeEventListener('resize', _onResize); canvas.remove(); return; }
    _fxFrame(draw);
    ctx.clearRect(0, 0, W, H);
    const c = getColor();
    const sz = _getEffectSize();
    petals.forEach(p => {
      const speedMult = _getEffectSpeed();
      p.y += p.vy * speedMult; p.rot += p.vr * speedMult; p.drift += p.driftSpeed * speedMult;
      p.x += Math.sin(p.drift) * p.wobble * speedMult;
      if (p.y > H + 15) Object.assign(p, makePetal());
      ctx.save(); ctx.translate(p.x, p.y); ctx.rotate(p.rot);
      ctx.globalAlpha = 0.2;
      ctx.fillStyle = c;
      ctx.beginPath(); ctx.ellipse(-p.size * 0.2 * sz, 0, p.size * 0.6 * sz, p.size * 0.3 * sz, 0.3, 0, Math.PI * 2); ctx.fill();
      ctx.globalAlpha = 0.15;
      ctx.beginPath(); ctx.ellipse(p.size * 0.2 * sz, 0, p.size * 0.6 * sz, p.size * 0.3 * sz, -0.3, 0, Math.PI * 2); ctx.fill();
      ctx.restore();
    });
    ctx.globalAlpha = 1;
  }
  draw();
}

function _initSparkles() {
  if (document.getElementById('sparkles-canvas')) return;
  const canvas = document.createElement('canvas');
  canvas.id = 'sparkles-canvas';
  canvas.style.cssText = 'position:fixed;top:0;left:0;width:100%;height:100%;pointer-events:none;z-index:0;';
  canvas.setAttribute('aria-hidden', 'true');
  document.body.prepend(canvas);
  const ctx = canvas.getContext('2d');
  const dpr = Math.min(window.devicePixelRatio || 1, 2);
  let W, H;
  const sparkles = [];
  function makeSpark() {
    return { x: Math.random() * W, y: Math.random() * H, size: 2 + Math.random() * 5, phase: Math.random() * Math.PI * 2, speed: 0.015 + Math.random() * 0.03, life: 0.5 + Math.random() * 0.5 };
  }
  function resize() {
    W = window.innerWidth; H = window.innerHeight;
    canvas.width = W * dpr; canvas.height = H * dpr;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    if (sparkles.length === 0) for (let i = 0; i < 35; i++) sparkles.push(makeSpark());
  }
  resize();
  const _onResize = () => resize();
  window.addEventListener('resize', _onResize);
  function getColor() { const s = _fxStyle(); return s.getPropertyValue('--bg-effect-color').trim() || s.getPropertyValue('--fg').trim() || '#9cdef2'; }
  function drawStar(x, y, r, c, alpha) {
    ctx.save(); ctx.translate(x, y); ctx.fillStyle = c; ctx.globalAlpha = alpha;
    ctx.beginPath();
    ctx.moveTo(0, -r); ctx.quadraticCurveTo(r * 0.15, -r * 0.15, r, 0);
    ctx.quadraticCurveTo(r * 0.15, r * 0.15, 0, r);
    ctx.quadraticCurveTo(-r * 0.15, r * 0.15, -r, 0);
    ctx.quadraticCurveTo(-r * 0.15, -r * 0.15, 0, -r);
    ctx.fill();
    ctx.restore();
  }
  function draw() {
    if (!document.body.classList.contains('bg-pattern-sparkles')) { window.removeEventListener('resize', _onResize); canvas.remove(); return; }
    _fxFrame(draw);
    ctx.clearRect(0, 0, W, H);
    const c = getColor();
    const sizeMult = _getEffectSize();
    sparkles.forEach(s => {
      s.phase += s.speed * _getEffectSpeed();
      const twinkle = Math.sin(s.phase);
      const alpha = Math.max(0, twinkle) * 0.25 * s.life;
      const scale = 0.5 + Math.max(0, twinkle) * 0.5;
      if (alpha > 0.01) drawStar(s.x, s.y, s.size * scale * sizeMult, c, alpha);
      if (s.phase > Math.PI * 6) Object.assign(s, makeSpark());
    });
    ctx.globalAlpha = 1;
  }
  draw();
}

function _initEmbers() {
  if (document.getElementById('embers-canvas')) return;
  const canvas = document.createElement('canvas');
  canvas.id = 'embers-canvas';
  canvas.style.cssText = 'position:fixed;top:0;left:0;width:100%;height:100%;pointer-events:none;z-index:0;';
  canvas.setAttribute('aria-hidden', 'true');
  document.body.prepend(canvas);
  const ctx = canvas.getContext('2d');
  const dpr = Math.min(window.devicePixelRatio || 1, 2);
  let W, H;
  const embers = [];
  function makeEmber() {
    return {
      x: Math.random() * W,
      y: H + Math.random() * 40,
      vx: (Math.random() - 0.5) * 0.3,
      vy: -0.3 - Math.random() * 0.8,
      r: 0.3 + Math.random() * 0.6,
      life: 0,
      maxLife: 220 + Math.random() * 220,
      wobble: Math.random() * Math.PI * 2,
      spark: false,
    };
  }
  function resize() {
    W = window.innerWidth; H = window.innerHeight;
    canvas.width = W * dpr; canvas.height = H * dpr;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    if (embers.length === 0) {
      for (let i = 0; i < 60; i++) { const e = makeEmber(); e.y = Math.random() * H; e.life = Math.random() * e.maxLife; embers.push(e); }
    }
  }
  resize();
  const _onResize = () => resize();
  window.addEventListener('resize', _onResize);
  function getColor() {
    const s = _fxStyle();
    return s.getPropertyValue('--bg-effect-color').trim() || s.getPropertyValue('--fg').trim() || '#c9a95a';
  }
  let lastFrame = 0;
  function draw(now = performance.now()) {
    if (!document.body.classList.contains('bg-pattern-embers')) {
      window.removeEventListener('resize', _onResize);
      canvas.remove();
      return;
    }
    _fxFrame(draw);
    if (lastFrame && now - lastFrame < FX_HEAVY_FRAME_MS - 2) return;
    const k = lastFrame ? clamp((now - lastFrame) / FX_BASE_FRAME_MS, 1, 3) : 1;
    lastFrame = now;
    ctx.globalCompositeOperation = 'destination-out';
    ctx.fillStyle = `rgba(0,0,0,${1 - Math.pow(0.82, k)})`;
    ctx.fillRect(0, 0, W, H);
    ctx.globalCompositeOperation = 'lighter';
    const color = getColor();
    const { r: cr, g: cg, b: cb } = hexToRgb(color) || { r: 0, g: 0, b: 0 };
    const tint = (a) => `rgba(${cr},${cg},${cb},${a})`;
    const sz = _getEffectSize();
    const speedMult = _getEffectSpeed() * k;
    for (let i = embers.length - 1; i >= 0; i--) {
      const e = embers[i];
      e.wobble += 0.03 * speedMult;
      e.x += (e.vx + Math.sin(e.wobble) * 0.5) * speedMult;
      e.y += e.vy * speedMult;
      e.life += speedMult;
      if (e.life > e.maxLife || e.y < -20) {
        embers.splice(i, 1);
        if (embers.length < 70) embers.push(makeEmber());
        continue;
      }
      if (!e.spark && Math.random() < 0.003 * k) e.spark = true;
      const lifeRatio = e.life / e.maxLife;
      const fade = Math.min(1, Math.min(lifeRatio * 4, (1 - lifeRatio) * 3));
      const r = e.r * (e.spark ? 2.4 : 1) * sz;
      const a = (e.spark ? 0.9 : 0.55) * fade;
      const g = ctx.createRadialGradient(e.x, e.y, 0, e.x, e.y, r * 4);
      g.addColorStop(0, tint(a));
      g.addColorStop(0.4, tint(a * 0.3));
      g.addColorStop(1, tint(0));
      ctx.fillStyle = g;
      ctx.fillRect(e.x - r * 4, e.y - r * 4, r * 8, r * 8);
      ctx.fillStyle = `rgba(255,255,255,${a * 0.6})`;
      ctx.beginPath();
      ctx.arc(e.x, e.y, r * 0.5, 0, Math.PI * 2);
      ctx.fill();
      e.spark = false;
    }
    if (Math.random() < 0.015 * k) {
      const bx = Math.random() * W;
      for (let i = 0; i < 5; i++) {
        const e = makeEmber();
        e.x = bx + (Math.random() - 0.5) * 40;
        e.y = H - 10;
        e.vy *= 1.5;
        embers.push(e);
      }
    }
    ctx.globalCompositeOperation = 'source-over';
  }
  draw();
}

const themeModule = { initThemeUI, togglePopup, closePopup, makeDraggable,
                       THEMES, applyColors, applyFontDensity, applyBgPattern,
                       applyBgEffectColor, applyBgEffectIntensity, applyBgEffectSize, applyBgEffectSpeed,
                       applyFrostedGlass,
                       save, getSaved, saveCustomTheme, deleteCustomTheme,
                       getCustomThemes,
                       applyStyle, applyLayout, applyLook, applyThemeByName, currentLook,
                       deleteCustomThemesWithUndo, renameCustomTheme, importCustomThemes, saveAgentPreset };

export default themeModule;

async function _initWithSync() {
  if (window.__outisSignedOut) return;
  const reset = _unknownToDefault(Storage.getJSON(LS_KEY, null));
  if (reset) { Storage.setJSON(LS_KEY, reset); _syncToServer(reset); applyColors(reset.colors); }
  try {
    const res = await fetch('/api/prefs/custom-themes', { credentials: 'same-origin' });
    const data = await res.json();
    if (data.value && typeof data.value === 'object') {
      const local = _loadCustomThemes();
      let changed = false;
      for (const [name, colors] of Object.entries(data.value)) {
        if (!local[name]) { local[name] = colors; changed = true; }
      }
      if (changed) _saveCustomThemes(local);
    }
  } catch (e) { console.warn('Custom theme server sync failed:', e); }
  // Server theme wins when different; localStorage = first-paint cache. Local-only theme uploaded. Runs after
  // custom-theme sync.
  const local = getSaved();
  const remote = reset ? undefined : await _loadFromServer();
  if (remote && remote.colors) {
    const fresh = _unknownToDefault(remote);
    const st = fresh || remote;
    const keep = !!window.odyThemeMode?.keepsLocal?.(st) && !!(local && local.colors);
    if (!keep && JSON.stringify(st) !== JSON.stringify(local)) {
      Storage.setJSON(LS_KEY, st);
      applyColors(st.colors);
    }
    if (keep) _syncToServer(local);
    else if (fresh) _syncToServer(fresh);
  } else if (remote === null && local && local.colors) {
    _syncToServer(local);
  }
  const ided = withIds(_loadCustomThemes());
  if (ided.changed) { _saveCustomThemes(ided.presets); _syncCustomThemesToServer(ided.presets); }
  initThemeUI();
  try { window.dispatchEvent(new CustomEvent('outis:theme-synced')); } catch (_) {}
  await _loadCustomCss();
  _syncCssEditor();
}

if (document.readyState === 'loading') {
  document.addEventListener('DOMContentLoaded', () => _initWithSync());
} else {
  _initWithSync();
}

function _wireAppearanceThemeButton() {
  const btn = document.getElementById('appearance-theme-btn');
  if (!btn || btn.dataset.themeWired) return;
  btn.dataset.themeWired = '1';
  btn.addEventListener('click', _openThemeWindow);
}
function _openThemeWindow() {
  const modal = document.getElementById('theme-modal');
  if (!modal) return;
  const settings = document.getElementById('settings-modal');
  if (settings && !settings.classList.contains('hidden')) settings.querySelector('.close-btn')?.click();
  _showThemeWindow(modal);
}
registerOpener('theme', _openThemeWindow);
if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', _wireAppearanceThemeButton);
else _wireAppearanceThemeButton();
