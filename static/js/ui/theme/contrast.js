import { hexToRgb } from './hex.js';

function _lin(c) {
  const v = c / 255;
  return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4);
}

export function luminance(rgb) {
  return 0.2126 * _lin(rgb.r) + 0.7152 * _lin(rgb.g) + 0.0722 * _lin(rgb.b);
}

export function contrastRatio(a, b) {
  const la = luminance(a);
  const lb = luminance(b);
  return (Math.max(la, lb) + 0.05) / (Math.min(la, lb) + 0.05);
}

function _mix(fg, bg, w) {
  const m = (x, y) => Math.round(x * w + y * (1 - w));
  return { r: m(fg.r, bg.r), g: m(fg.g, bg.g), b: m(fg.b, bg.b) };
}

function _hex(rgb) {
  return '#' + [rgb.r, rgb.g, rgb.b].map(v => v.toString(16).padStart(2, '0')).join('');
}

export function mutedColor(fgHex, bgHex, panelHex) {
  const fg = hexToRgb(fgHex);
  const bg = hexToRgb(bgHex);
  const panel = hexToRgb(panelHex) || bg;
  if (!fg || !bg) return null;
  // Light: room for the tinted chips and rows it stands on.
  const min = luminance(bg) > 0.5 ? 5.6 : 4.5;
  for (let pct = 70; pct <= 100; pct += 5) {
    const c = _mix(fg, bg, pct / 100);
    if (contrastRatio(c, bg) >= min && contrastRatio(c, panel) >= min) return _hex(c);
  }
  return _hex(fg);
}
