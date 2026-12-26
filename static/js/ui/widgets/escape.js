/** HTML escaping. Dependency-free; `ui.js` re-exports `esc`. */

const _ESC_MAP = { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' };

/** Any value -> HTML text safe in element content and quoted attributes. null/undefined -> ''. */
export function esc(value) {
  if (value === null || value === undefined) return '';
  return String(value).replace(/[&<>"']/g, (c) => _ESC_MAP[c]);
}
