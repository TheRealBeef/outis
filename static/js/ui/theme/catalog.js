import { hexToRgb } from './hex.js';
import { contrastRatio, mutedColor } from './contrast.js';
import { clamp } from '../widgets/placement.js';

export const THEMES = {
  beef:      { bg:'#1c2a38', fg:'#d0e4e1', panel:'#111a23', border:'#717981', red:'#ff7449' },
  dark:      { bg:'#282c34', fg:'#9cdef2', panel:'#111111', border:'#62808d', red:'#f28b93' },
  light:     { bg:'#f3f5f7', fg:'#1f2a33', panel:'#ffffff', border:'#7d8995', red:'#a52f42' },
  paper:     { bg:'#f4eee1', fg:'#2f2519', panel:'#fbf7ee', border:'#8c7b60', red:'#953a1b' },
  contrast:  { bg:'#000000', fg:'#ffffff', panel:'#0d0d0d', border:'#9a9a9a', red:'#ff6b5e' },
  terminal:  { bg:'#0b1110', fg:'#b8e6c1', panel:'#060a09', border:'#3f7a55', red:'#2fb35f' },
  gpt:       { bg:'#212121', fg:'#ececec', panel:'#171717', border:'#7a7a7a', red:'#a0a0a0',
               advanced: { sendBtnBg: '#a0a0a0', sendBtnHover: '#8c8c8c',
                           userBubbleBg: '#2f2f2f', aiBubbleBg: '#171717',
                           inputBg: '#2f2f2f', brandColor: '#ffffff', brandMixTo: '#ffffff' } },
  claude:    { bg:'#1f1e1b', fg:'#f5f1e8', panel:'#2b2926', border:'#7a7166', red:'#ea8a6b' },
  cyberpunk: { bg:'#140f22', fg:'#e6dcff', panel:'#1d1530', border:'#7a5fb0', red:'#f2559f' },
  blueprint: { bg:'#10263b', fg:'#e8f1f5', panel:'#0b1d2e', border:'#5f8ba3', red:'#e8a33a' },
  cute:      { bg:'#fff4f7', fg:'#5a2c41', panel:'#fffafc', border:'#b07a91', red:'#a2305a' },
};

export const DEFAULT_THEME = 'beef';

/** Names the Theme window shows where the key is not the label. */
export const THEME_LABELS = { beef: 'Real Beef', dark: 'Original', gpt: 'GPT', contrast: 'High contrast' };

/** Sentence case: label or capitalised key. */
export function themeLabel(name) {
  const label = THEME_LABELS[name] || String(name || '');
  return label.charAt(0).toUpperCase() + label.slice(1);
}

/** Saved name still a theme (built-in, 'custom' or a preset); else DEFAULT_THEME. */
export function isKnownThemeName(name, presets) {
  const own = (o) => !!o && Object.prototype.hasOwnProperty.call(o, name);
  return typeof name === 'string' && (own(THEMES) || name === 'custom' || own(presets));
}

export function hexToHSL(hex) {
  const rgb = hexToRgb(hex) || { r: 0, g: 0, b: 0 };
  const r = rgb.r / 255;
  const g = rgb.g / 255;
  const b = rgb.b / 255;
  const max = Math.max(r, g, b), min = Math.min(r, g, b);
  let h, s, l = (max + min) / 2;
  if (max === min) { h = s = 0; }
  else {
    const d = max - min;
    s = l > 0.5 ? d / (2 - max - min) : d / (max + min);
    if (max === r) h = ((g - b) / d + (g < b ? 6 : 0)) / 6;
    else if (max === g) h = ((b - r) / d + 2) / 6;
    else h = ((r - g) / d + 4) / 6;
  }
  return [h * 360, s * 100, l * 100];
}

export function hslToHex(h, s, l) {
  h = ((h % 360) + 360) % 360;
  s = clamp(s, 0, 100) / 100;
  l = clamp(l, 0, 100) / 100;
  const a = s * Math.min(l, 1 - l);
  const f = n => { const k = (n + h / 30) % 12; return l - a * Math.max(-1, Math.min(k - 3, 9 - k, 1)); };
  const toHex = v => Math.round(v * 255).toString(16).padStart(2, '0');
  return '#' + toHex(f(0)) + toHex(f(8)) + toHex(f(4));
}

/** True when the palette's page background is light. */
export function isLightPalette(colors) {
  return hexToHSL((colors && colors.bg) || '#000000')[2] >= 50;
}

const _ratio = (a, b) => contrastRatio(hexToRgb(a), hexToRgb(b));

/** color-mix(in srgb, a w, b) as hex (w 0..1); `b` when either fails to parse. */
export function mixHex(a, b, w) {
  const x = hexToRgb(a), y = hexToRgb(b);
  if (!x || !y) return b;
  const m = (p, q) => Math.round(p * w + q * (1 - w));
  return '#' + [m(x.r, y.r), m(x.g, y.g), m(x.b, y.b)].map(v => v.toString(16).padStart(2, '0')).join('');
}

/** Chat inline-code tint: 6% text over page or panel. */
export function inlineCodeSurfaces(colors) {
  return [mixHex(colors.fg, colors.bg, 0.06), mixHex(colors.fg, colors.panel, 0.06)];
}

/** `hex` lightened/darkened until `min`:1 on each of `backgrounds`; best step when none does. */
export function readableOn(hex, backgrounds, min, light) {
  const bgs = backgrounds.filter(b => hexToRgb(b));
  const worst = c => Math.min(...bgs.map(b => _ratio(c, b)));
  if (!hexToRgb(hex) || !bgs.length || worst(hex) >= min) return hex;
  const [h, s, l] = hexToHSL(hex);
  let best = hex;
  for (let step = 1; step <= 50; step++) {
    const c = hslToHex(h, s, light ? l - step * 2 : l + step * 2);
    if (worst(c) > worst(best)) best = c;
    if (worst(c) >= min) return c;
  }
  return best;
}

/** Code + link colours reading 4.5:1 on all code backgrounds. */
export function deriveSyntaxColors(colors) {
  const [fgH, fgS, fgL] = hexToHSL(colors.fg);
  const [bgH, bgS, bgL] = hexToHSL(colors.bg);
  const [redH, redS] = hexToHSL(colors.red || '#e06c75');
  const isDark = bgL < 50;
  const codeBgL = isDark ? Math.max(bgL - 4, 0) : Math.min(bgL + 4, 100);
  const codeBg = hslToHex(bgH, bgS, codeBgL);
  const raw = {
    keyword: hslToHex((redH + 280) % 360, Math.min(redS + 10, 80), isDark ? 70 : 45),
    string: hslToHex(40, Math.min(fgS + 20, 70), isDark ? 72 : 42),
    comment: hslToHex(fgH, Math.max(fgS - 20, 5), fgL * 0.5 + bgL * 0.5),
    function: hslToHex(210, Math.min(fgS + 20, 75), isDark ? 70 : 45),
    number: hslToHex(20, Math.min(fgS + 15, 65), isDark ? 68 : 48),
    builtin: hslToHex(180, Math.min(fgS + 15, 60), isDark ? 65 : 40),
    variable: hslToHex((fgH + 30) % 360, Math.min(fgS + 5, 60), fgL),
    params: hslToHex(fgH, Math.max(fgS - 5, 10), isDark ? Math.min(fgL + 8, 85) : Math.max(fgL - 8, 25)),
  };
  const out = { bg: codeBg, fg: colors.fg };
  const on = [codeBg, colors.bg, colors.panel, ...inlineCodeSurfaces(colors)];
  for (const [k, v] of Object.entries(raw)) out[k] = readableOn(v, on, 4.5, !isDark);
  return out;
}

/** Advanced colour defaults; palette `advanced` overrides. */
export function computeAdvancedDefaults(colors) {
  const syn = deriveSyntaxColors(colors);
  const red = colors.red || '#e06c75';
  return {
    userBubbleBg: colors.bg,
    aiBubbleBg: colors.panel,
    bubbleBorder: colors.border,
    brandColor: red,
    brandMixTo: colors.fg,
    inputBg: colors.panel,
    inputBorder: colors.border,
    sendBtnBg: red,
    sendBtnHover: red,
    codeBg: syn.bg,
    codeFg: syn.fg,
    toggleActive: red,
  };
}

/** Advanced colours in effect: overrides over defaults. */
export function advancedColors(colors) {
  return { ...computeAdvancedDefaults(colors), ...((colors && colors.advanced) || {}) };
}

/** Text on accent fill: bg if 4.5:1, else white or black. */
export function onAccentColor(colors) {
  const accent = (colors && colors.red) || '#e06c75';
  if (!hexToRgb(accent)) return '#ffffff';
  if (hexToRgb(colors.bg) && _ratio(colors.bg, accent) >= 4.5) return colors.bg;
  return _ratio('#ffffff', accent) >= _ratio('#000000', accent) ? '#ffffff' : '#000000';
}

/** Warning amber adjusted to 4.5:1 on bg + panel. */
export const WARN_BASE = '#f0ad4e';
export function warnColor(colors) {
  return isLightPalette(colors) ? _darkerLabel(WARN_BASE, colors) : readableOn(WARN_BASE, [colors.bg, colors.panel], 4.5, false);
}

/** Status colours made for dark pages (00-tokens.css); a light palette gets darker ones. */
export const STATUS_BASE = {
  '--green': '#50fa7b', '--color-success': '#4caf50', '--color-warning': WARN_BASE, '--color-blind-orange': '#ff9800',
  '--accent-warm': '#d19a66', '--color-agent-active': '#00c000', '--color-error': '#ff4444', '--color-error-light': '#ff6666',
  '--color-accent': '#00aaff', '--color-brand-blue': '#3b82f6', '--color-link-hover': '#66c7ff', '--color-subheader': '#6b8a94',
};
const LABEL_TINT = 0.18;

/** `hex` dark enough for small text on page, panel and its own tint on them. */
function _darkerLabel(hex, colors) {
  let out = hex;
  for (let i = 0; i < 4; i++) {
    const on = [colors.bg, colors.panel];
    out = readableOn(hex, [...on, ...on.map(b => mixHex(out, b, LABEL_TINT))], 4.6, true);
  }
  return out;
}

/** {css variable: colour} for a light palette, null for a dark one (the tokens stay). */
export function statusColors(colors) {
  if (!isLightPalette(colors)) return null;
  return Object.fromEntries(Object.entries(STATUS_BASE).map(([k, hex]) => [k, _darkerLabel(hex, colors)]));
}

/** Muted text of a palette (>= 4.5:1 on bg and panel where fg allows). */
export function paletteMuted(colors) {
  return mutedColor(colors.fg, colors.bg, colors.panel);
}

/** Rows: { what, fg, bg, min, ratio } (ratio 2 decimals; null when unparsable). */
export function auditPalette(t) {
  const syn = deriveSyntaxColors(t), adv = advancedColors(t), muted = paletteMuted(t);
  const onAccent = onAccentColor(t), warn = warnColor(t), rows = [];
  const need = (what, fg, bg, min) => {
    const ok = hexToRgb(fg) && hexToRgb(bg);
    rows.push({ what, fg, bg, min, ratio: ok ? +_ratio(fg, bg).toFixed(2) : null });
  };
  const surfaces = { bg: t.bg, panel: t.panel, 'user bubble': adv.userBubbleBg, 'AI bubble': adv.aiBubbleBg,
                     input: adv.inputBg, 'code block': syn.bg };
  for (const [k, s] of Object.entries(surfaces)) need('text on ' + k, t.fg, s, 7);
  for (const [k, s] of [['bg', t.bg], ['panel', t.panel]]) {
    need('muted text on ' + k, muted, s, 4.5);
    need('warning text on ' + k, warn, s, 4.5);
    need('link on ' + k, syn.function, s, 4.5);
    need('red accent text on ' + k, t.red, s, 4.5);
    need('border on ' + k, t.border, s, 3);
    const chip = mixHex(t.red, s, 0.14);
    need('chip label (red) on ' + k, t.red, chip, 4.5);
    need('chip label (text) on ' + k, t.fg, chip, 4.5);
  }
  need('input border', adv.inputBorder, adv.inputBg, 3);
  need('toggle on', adv.toggleActive, t.panel, 3);
  need('selected option', t.fg, mixHex(t.red, t.panel, 0.24), 4.5);
  need('text on accent fill', onAccent, t.red, 4.5);
  need('icon on send button', onAccent, adv.sendBtnBg, 4.5);
  for (const k of ['keyword', 'string', 'comment', 'function', 'number', 'builtin', 'variable', 'params']) {
    for (const [n, s] of [['code', syn.bg], ['bg', t.bg], ['panel', t.panel],
                          ['inline code on bg', mixHex(t.fg, t.bg, 0.06)], ['inline code on panel', mixHex(t.fg, t.panel, 0.06)]]) {
      need('code ' + k + ' on ' + n, syn[k], s, 4.5);
    }
  }
  return rows;
}

/** auditPalette rows below minimum (unparsable fails). */
export function paletteContrastFailures(t) {
  return auditPalette(t).filter(r => r.ratio === null || r.ratio < r.min);
}
