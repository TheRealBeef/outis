import { DENSITIES, normalizeStyle } from './tokens.js';
import { clamp } from '../widgets/placement.js';

export const MAX_PRESETS = 24;
export const PRESET_NAME_MAX = 32;
export const BUNDLE_KIND = 'outis-theme-presets';

const COLOR_KEYS = ['bg', 'fg', 'panel', 'border', 'red'];
const HEX = /^#[0-9a-fA-F]{6}$/;
const OPT_NUMBERS = ['bgEffectIntensity', 'bgEffectSize', 'bgEffectSpeed'];
const RESERVED = ['custom'];
const _has = (map, n) => !!map && Object.prototype.hasOwnProperty.call(map, n);

/** Stable preset id ('p-' + 10 hex); keys Custom CSS + scope class. */
export function newPresetId() {
  const bytes = new Uint8Array(5);
  if (globalThis.crypto && globalThis.crypto.getRandomValues) globalThis.crypto.getRandomValues(bytes);
  else for (let i = 0; i < bytes.length; i++) bytes[i] = Math.floor(Math.random() * 256);
  return 'p-' + Array.from(bytes, b => b.toString(16).padStart(2, '0')).join('');
}

/** Copy of `presets` with ids on all entries; `changed` when one added. */
export function withIds(presets) {
  let changed = false;
  const out = {};
  for (const [k, v] of Object.entries(presets || {})) {
    if (v && typeof v === 'object' && !(typeof v.id === 'string' && /^p-[0-9a-f]{10}$/.test(v.id))) {
      out[k] = { ...v, id: newPresetId() };
      changed = true;
    } else out[k] = v;
  }
  return { presets: out, changed };
}

/** Stored name for typed input ('' when nothing usable). */
export function presetSlug(name) {
  return String(name || '').trim().toLowerCase()
    .replace(/\s+/g, '-').replace(/[^a-z0-9-]/g, '')
    .replace(/-+/g, '-').replace(/^-+|-+$/g, '')
    .slice(0, PRESET_NAME_MAX);
}

/** Why `slug` can't be a new name ('' = can). `except` = own old name. */
export function nameProblem(slug, presets, builtins, { except = '' } = {}) {
  if (!slug) return 'Enter a name.';
  if (_has(builtins, slug) || RESERVED.includes(slug)) return 'That name is taken by a built-in theme.';
  if (slug !== except && _has(presets, slug)) return 'A preset with that name exists.';
  return '';
}

/** `slug`, or `slug-2`, `slug-3`... when taken. */
export function uniqueName(slug, presets, builtins) {
  const base = presetSlug(slug) || 'preset';
  const taken = (n) => _has(presets, n) || _has(builtins, n) || RESERVED.includes(n);
  if (!taken(base)) return base;
  for (let i = 2; ; i++) {
    const tail = '-' + i;
    const n = base.slice(0, PRESET_NAME_MAX - tail.length) + tail;
    if (!taken(n)) return n;
  }
}

/** Copy of `presets` with `from` renamed `to`, order kept. */
export function renamePreset(presets, from, to) {
  const out = {};
  for (const [k, v] of Object.entries(presets || {})) out[k === from ? to : k] = v;
  return out;
}

/** Copy of `presets` with `entry` back at `index` (Undo delete). */
export function insertPreset(presets, name, entry, index) {
  const list = Object.entries(presets || {}).filter(([k]) => k !== name);
  const at = clamp(Number.isInteger(index) ? index : list.length, 0, list.length);
  list.splice(at, 0, [name, entry]);
  return Object.fromEntries(list);
}

/** Stored entry from one exported theme, or error string. */
export function entryFromTheme(raw) {
  if (!raw || typeof raw !== 'object' || Array.isArray(raw)) return 'Not a theme.';
  const colors = raw.colors && typeof raw.colors === 'object' ? raw.colors : raw;
  const missing = COLOR_KEYS.filter(k => !colors[k]);
  if (missing.length) return 'Missing: ' + missing.join(', ');
  for (const k of COLOR_KEYS) if (!HEX.test(colors[k])) return 'Bad hex for ' + k;
  const entry = {};
  for (const k of COLOR_KEYS) entry[k] = colors[k];
  if (colors.advanced && typeof colors.advanced === 'object') {
    const adv = {};
    for (const [k, v] of Object.entries(colors.advanced)) if (HEX.test(v)) adv[k] = v;
    if (Object.keys(adv).length) entry.advanced = adv;
  }
  if (typeof raw.font === 'string' && raw.font) entry.font = raw.font;
  if (DENSITIES.includes(raw.density)) entry.density = raw.density;
  if (typeof raw.bgPattern === 'string' && raw.bgPattern) entry.bgPattern = raw.bgPattern;
  if (typeof raw.bgEffectColor === 'string' && HEX.test(raw.bgEffectColor)) entry.bgEffectColor = raw.bgEffectColor;
  for (const k of OPT_NUMBERS) {
    const n = Number(raw[k]);
    if (raw[k] !== undefined && Number.isFinite(n)) entry[k] = clamp(n, 0, 2);
  }
  if (raw.frosted !== undefined) entry.frosted = !!raw.frosted;
  if (raw.style && typeof raw.style === 'object') entry.style = normalizeStyle(raw.style);
  return entry;
}

/** Stored preset as exported theme ({ name, colors, ...look }). */
export function themeFromEntry(name, entry) {
  const e = entry || {};
  const colors = {};
  for (const k of COLOR_KEYS) colors[k] = e[k];
  if (e.advanced) colors.advanced = { ...e.advanced };
  const out = { name, colors };
  for (const k of ['font', 'density', 'bgPattern', 'bgEffectColor', ...OPT_NUMBERS, 'frosted']) {
    if (e[k] !== undefined) out[k] = e[k];
  }
  if (e.style) out.style = normalizeStyle(e.style);
  return out;
}

/** All (or named) presets as one file. */
export function exportBundle(presets, names) {
  const pick = names ? names.filter(n => presets && presets[n]) : Object.keys(presets || {});
  return { kind: BUNDLE_KIND, version: 1, presets: pick.map(n => themeFromEntry(n, presets[n])) };
}

/**
 * What importing `data` (one theme or bundle) would add; never overwrites.
 * Returns { add: [{name, entry}], skipped: [reason...], error }.
 */
export function planImport(data, presets, builtins, { max = MAX_PRESETS } = {}) {
  const list = data && Array.isArray(data.presets) ? data.presets : (data ? [data] : []);
  if (!list.length) return { add: [], skipped: [], error: 'No themes in that file.' };
  const taken = { ...(presets || {}) };
  const add = [];
  const skipped = [];
  for (const raw of list) {
    const label = (raw && typeof raw.name === 'string' && raw.name) || 'imported';
    const entry = entryFromTheme(raw);
    if (typeof entry === 'string') { skipped.push(`${label}: ${entry}`); continue; }
    if (Object.keys(taken).length >= max) { skipped.push(`${label}: preset limit (${max}) reached`); continue; }
    const name = uniqueName(label, taken, builtins);
    taken[name] = entry;
    add.push({ name, entry });
  }
  return { add, skipped, error: add.length ? '' : (skipped[0] || 'Nothing to import.') };
}
