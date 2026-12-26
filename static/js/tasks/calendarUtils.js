// Calendar constants + pure helpers. No DOM, fetch, or global state.

import { icon } from '../ui/widgets/icons.js';
import { localDay, MONTHS_SHORT, WEEKDAYS_SHORT } from '../ui/widgets/fmtTime.js';
export const WEEKDAYS     = [...WEEKDAYS_SHORT.slice(1), WEEKDAYS_SHORT[0]];
export const WEEKDAYS_SUN = WEEKDAYS_SHORT;
export const MON_SHORT = MONTHS_SHORT;

export const CAL_PALETTE = [
  'var(--accent)', '#5b8abf', '#bf6b5b', '#5bbf7a', '#bf9a5b',
  '#9a5bbf', '#5bbfb8', '#bf8a5b', '#7070c0', '#bf5b8a',
];

export const _trashIcon = icon('trash-2', { size: 14 });
export const _moreIcon  = icon('ellipsis', { size: 14 });


export function _isCalBgImage(c) {
  return typeof c === 'string' && c.startsWith('bg:');
}

export function _calBgImageUrl(c) {
  return _isCalBgImage(c) ? c.slice(3) : '';
}

// Escape for single-quoted CSS url('...'). Backslash first: untrusted URL could break out.
export function _cssUrlEscape(s) {
  return String(s == null ? '' : s)
    .replace(/\\/g, '\\\\')
    .replace(/'/g, "\\'")
    .replace(/"/g, '%22');
}

function _hexToRgb(c) {
  if (typeof c !== 'string') return null;
  const m = c.trim().match(/^#([0-9a-f]{3}|[0-9a-f]{6})$/i);
  if (!m) return null;
  const hex = m[1].length === 3
    ? m[1].split('').map(ch => ch + ch).join('')
    : m[1];
  return {
    r: parseInt(hex.slice(0, 2), 16),
    g: parseInt(hex.slice(2, 4), 16),
    b: parseInt(hex.slice(4, 6), 16),
  };
}

function _relativeLuminance({ r, g, b }) {
  return [r, g, b].map(v => {
    const c = v / 255;
    return c <= 0.03928 ? c / 12.92 : Math.pow((c + 0.055) / 1.055, 2.4);
  }).reduce((sum, c, i) => sum + c * [0.2126, 0.7152, 0.0722][i], 0);
}

function _contrastRatio(a, b) {
  const light = Math.max(a, b);
  const dark = Math.min(a, b);
  return (light + 0.05) / (dark + 0.05);
}

export function _calReadableTextColor(bg) {
  const rgb = _hexToRgb(bg);
  if (!rgb) return 'var(--bg)';
  const lum = _relativeLuminance(rgb);
  const white = _contrastRatio(lum, 1);
  const ink = _contrastRatio(lum, 0.006);
  return ink >= white ? '#111820' : '#ffffff';
}


export const _ds = (d) => localDay(d);

export function _addDays(dateStr, n) {
  if (typeof dateStr !== 'string' || !dateStr) return '';
  const d = new Date(dateStr + 'T00:00:00');
  if (isNaN(d)) return '';
  d.setDate(d.getDate() + n);
  return _ds(d);
}

export function _localDateOf(isoStr) {
  if (typeof isoStr !== 'string' || !isoStr) return '';
  if (isoStr.length === 10) return isoStr;
  if (/[Zz]$|[+\-]\d{2}:?\d{2}$/.test(isoStr)) {
    const d = new Date(isoStr);
    if (!isNaN(d)) {
      return localDay(d);
    }
  }
  return isoStr.slice(0, 10);
}

export function _firstDay(ev) { return ev.all_day ? ev.dtstart : _localDateOf(ev.dtstart); }
export function _lastDay(ev) {
  if (ev.all_day) return (!ev.dtend || ev.dtend <= ev.dtstart) ? ev.dtstart : _addDays(ev.dtend, -1);
  if (!ev.dtend) return _localDateOf(ev.dtstart);
  const start = new Date(ev.dtstart), end = new Date(ev.dtend);
  if (end > start && end.getHours() === 0 && end.getMinutes() === 0) return _ds(new Date(end.getTime() - 60000));
  return _localDateOf(ev.dtend);
}
