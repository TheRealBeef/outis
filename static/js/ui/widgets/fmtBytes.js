/** Byte sizes, 1024 units: "512 B", "1.5 KB", "12 MB", "2.0 GB". Missing / not a number -> ''. */

const _UNITS = ['KB', 'MB', 'GB', 'TB'];

export function fmtBytes(n) {
  if (n === null || n === undefined || n === '') return '';
  const v = Number(n);
  if (!Number.isFinite(v) || v < 0) return '';
  if (v < 1024) return `${Math.round(v)} B`;
  let x = v / 1024;
  let i = 0;
  while (x >= 1024 && i < _UNITS.length - 1) { x /= 1024; i += 1; }
  return `${x < 10 ? x.toFixed(1) : Math.round(x)} ${_UNITS[i]}`;
}

export default fmtBytes;
