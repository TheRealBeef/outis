export const DEFAULT_FONT = 'worksans';
export const DEFAULT_DENSITY = 'comfortable';
export const DENSITIES = ['compact', 'comfortable', 'spacious'];

export const STYLE_DEFAULTS = Object.freeze({
  fontSize: 0,
  lineHeight: 1.5,
  fontWeight: 400,
  radius: 1,
  borderWidth: 1,
  shadow: 'soft',
  motion: 'on',
  headings: 'code',
});

export const LAYOUT_DEFAULTS = Object.freeze({
  chatWidth: 800,
  messages: 'bubbles',
  composer: 'docked',
  chatAlign: 'center',
  header: 'comfortable',
});

const ENUMS = {
  shadow: ['none', 'soft', 'strong'],
  motion: ['on', 'reduced'],
  headings: ['code', 'text'],
  messages: ['bubbles', 'flat', 'compact'],
  composer: ['docked', 'floating', 'compact', 'bar'],
  chatAlign: ['center', 'left', 'right'],
  header: ['comfortable', 'compact'],
};
const RANGES = {
  fontSize: [12, 20],
  lineHeight: [1.2, 1.9],
  fontWeight: [300, 700],
  radius: [0, 2],
  borderWidth: [0, 2],
  chatWidth: [560, 1400],
};

const SHADOWS = {
  none: ['none', 'none', 'none'],
  soft: ['0 1px 2px rgba(0, 0, 0, 0.12)', '0 4px 12px rgba(0, 0, 0, 0.1)', '0 12px 32px rgba(0, 0, 0, 0.22)'],
  strong: ['0 2px 4px rgba(0, 0, 0, 0.3)', '0 8px 20px rgba(0, 0, 0, 0.32)', '0 18px 44px rgba(0, 0, 0, 0.45)'],
};
const SHADOW_STRENGTH = { none: 0, soft: 1, strong: 1.5 };

const PRESET_DIFFS = {
  beef:      { font: 'worksans', style: { radius: 0.75, headings: 'text' } },
  dark:      {},
  light:     { style: { shadow: 'soft' } },
  paper:     { font: 'serif', density: 'spacious', style: { radius: 0.5, lineHeight: 1.7, shadow: 'none' } },
  contrast:  { style: { radius: 0, borderWidth: 2, shadow: 'none', fontWeight: 500 } },
  terminal:  { font: 'mono', density: 'compact', style: { radius: 0, shadow: 'none' } },
  gpt:       { font: 'sans', style: { radius: 1.5, lineHeight: 1.6 } },
  claude:    { font: 'sans', style: { radius: 1.25, lineHeight: 1.65 } },
  cyberpunk: { font: 'mono', style: { radius: 0.25, shadow: 'strong' } },
  blueprint: { style: { radius: 0, shadow: 'none' } },
  cute:      { font: 'sans', density: 'spacious', style: { radius: 2 } },
};

export const THEME_PRESETS = Object.freeze(Object.fromEntries(
  Object.entries(PRESET_DIFFS).map(([name, d]) => [name, Object.freeze({
    font: d.font || DEFAULT_FONT,
    density: d.density || DEFAULT_DENSITY,
    style: Object.freeze({ ...STYLE_DEFAULTS, ...(d.style || {}) }),
    layout: Object.freeze({ ...LAYOUT_DEFAULTS, ...(d.layout || {}) }),
  })]),
));

function _clamp(key, value, fallback) {
  const n = Number(value);
  if (!Number.isFinite(n)) return fallback;
  const [lo, hi] = RANGES[key];
  return Math.min(hi, Math.max(lo, n));
}

function _normalize(obj, defaults) {
  const out = { ...defaults };
  const src = obj && typeof obj === 'object' ? obj : {};
  for (const key of Object.keys(defaults)) {
    if (!(key in src)) continue;
    const v = src[key];
    if (ENUMS[key]) {
      if (ENUMS[key].includes(v)) out[key] = v;
    } else if (key === 'fontSize' && Number(v) === 0) {
      out[key] = 0;
    } else if (RANGES[key]) {
      out[key] = _clamp(key, v, defaults[key]);
    }
  }
  return out;
}

export function normalizeStyle(style) { return _normalize(style, STYLE_DEFAULTS); }
export function normalizeLayout(layout) { return _normalize(layout, LAYOUT_DEFAULTS); }

/** Full look for theme `name` from saved / custom record (may be null). Layout from record only. */
export function resolveLook(name, record) {
  const p = THEME_PRESETS[name] || { font: DEFAULT_FONT, density: DEFAULT_DENSITY,
    style: STYLE_DEFAULTS, layout: LAYOUT_DEFAULTS };
  const r = record && typeof record === 'object' ? record : {};
  return {
    font: r.font || p.font,
    density: DENSITIES.includes(r.density) ? r.density : p.density,
    style: normalizeStyle({ ...p.style, ...(r.style || {}) }),
    layout: normalizeLayout(r.layout || {}),
  };
}

/** CSS props + <html> classes for a style. `fontSize` 0 sets none. */
export function styleTokens(style) {
  const s = normalizeStyle(style);
  const [sm, md, lg] = SHADOWS[s.shadow];
  const vars = {
    '--line-height-base': String(s.lineHeight),
    '--font-weight-base': String(s.fontWeight),
    '--font-weight-strong': String(Math.min(700, s.fontWeight + 200)),
    '--radius-scale': String(s.radius),
    '--border-width': s.borderWidth + 'px',
    '--shadow-sm': sm, '--shadow-md': md, '--shadow-lg': lg,
    '--shadow-strength': String(SHADOW_STRENGTH[s.shadow]),
    '--font-scale': s.fontSize ? String(+(s.fontSize / 16).toFixed(4)) : '1',
    '--font-size-base': s.fontSize ? s.fontSize + 'px' : '',
    '--heading-color': s.headings === 'text' ? 'var(--fg)' : '',
  };
  return { vars, classes: s.motion === 'reduced' ? ['motion-reduced'] : [] };
}

/** CSS props + <html> classes for a layout. */
export function layoutTokens(layout) {
  const l = normalizeLayout(layout);
  const classes = [];
  if (l.messages === 'flat') classes.push('layout-messages-flat');
  if (l.composer === 'floating') classes.push('layout-composer-floating');
  if (l.messages === 'compact') classes.push('layout-messages-compact');
  if (l.composer === 'compact') classes.push('layout-composer-compact');
  if (l.composer === 'bar') classes.push('layout-composer-bar');
  if (l.chatAlign !== 'center') classes.push('layout-chat-' + l.chatAlign);
  if (l.header === 'compact') classes.push('layout-header-compact');
  return {
    vars: { '--layout-chat-width': l.chatWidth + 'px' },
    classes,
  };
}

/** All classes styleTokens / layoutTokens set (cleared first). */
export const LOOK_CLASSES = ['motion-reduced', 'layout-messages-flat',
  'layout-composer-floating', 'layout-messages-compact', 'layout-composer-compact',
  'layout-composer-bar', 'layout-chat-left', 'layout-chat-right', 'layout-header-compact'];

/** Custom CSS scope class: <html class="outis-theme-<name>">.  own prefix avoids Appearance editor theme-* clash. */
export function themeClass(name) {
  const slug = String(name || '').toLowerCase().replace(/[^a-z0-9-]/g, '');
  return slug ? 'outis-theme-' + slug : '';
}

/** Stored Custom CSS wrapped under the theme class. */
export function scopeCss(name, css) {
  const cls = themeClass(name);
  const body = String(css || '').trim();
  if (!cls || !body) return '';
  return `:root.${cls} {\n${body}\n}\n`;
}

/** Theme export parts beyond colors; import reads them back. No layout. */
export function lookForExport(look) {
  return { font: look.font, density: look.density, style: normalizeStyle(look.style) };
}
