// The one URL guard for href / src values built from untrusted text. `allow` entries: scheme names ('http',
// 'https', 'mailto', 'tel', ...), 'data:image' (raster base64) or one 'data:image/<type>', 'relative' (same-origin
// path), 'hash' (#anchor), 'protocol-relative' (//host).

export const WEB = Object.freeze(['http', 'https']);
export const DEFAULT_ALLOW = Object.freeze(['http', 'https', 'mailto']);
export const WEB_RESOLVED = Object.freeze(['http', 'https', 'relative', 'hash', 'protocol-relative']);

export const LINK_OR_PATH = Object.freeze(['http', 'https', 'mailto', 'hash', 'relative']);
export const IMAGE_OR_PATH = Object.freeze(['http', 'https', 'data:image', 'relative']);

const _RASTER = 'png|jpe?g|gif|webp';
const _SCHEME_RE = /^([a-z][a-z0-9+.-]*):/i;

/** Value without whitespace / control chars, lower-cased: how browsers read a scheme. */
export function compactUrl(value) {
  return String(value || '').replace(/[\u0000-\u0020\u007f-\u009f]+/g, '').toLowerCase();
}

function _dataImageOk(v, allow) {
  for (const a of allow) {
    if (a === 'data:image' && new RegExp(`^data:image\\/(?:${_RASTER});base64,[a-z0-9+/=\\s]+$`, 'i').test(v)) return true;
    if (a.startsWith('data:image/')) {
      const type = a.slice('data:image/'.length).replace(/[^a-z0-9+.-]/gi, '');
      if (type && new RegExp(`^data:image\\/${type};base64,[a-z0-9+/=\\s]+$`, 'i').test(v)) return true;
    }
  }
  return false;
}

function _base() {
  try { return globalThis.location?.origin || 'http://localhost'; } catch (_) { return 'http://localhost'; }
}

/**
 * `url` trimmed when its kind is in `allow`, else ''. `resolve` returns the
 * absolute href against the page origin (data: URLs as given).
 */
export function safeUrl(url, { allow = DEFAULT_ALLOW, resolve = false } = {}) {
  const v = String(url ?? '').trim();
  if (!v) return '';
  const probe = compactUrl(v);
  if (!probe) return '';
  let ok;
  let isData = false;
  if (probe.startsWith('#')) ok = allow.includes('hash');
  else if (/^[/\\]{2}/.test(probe)) ok = allow.includes('protocol-relative');
  else {
    const m = _SCHEME_RE.exec(probe);
    if (!m) ok = allow.includes('relative');
    else if (m[1] === 'data') { isData = true; ok = _dataImageOk(v, allow); }
    else ok = allow.includes(m[1]);
  }
  if (!ok) return '';
  if (!resolve || isData) return v;
  try { return new URL(v, _base()).href; } catch (_) { return ''; }
}

/** Blocklist for allowed-HTML sanitisers: javascript:, vbscript:, data:. */
export function isDangerousUrl(value) {
  return /^(?:javascript|vbscript|data):/.test(compactUrl(value));
}

/** True when any srcset candidate is dangerous. */
export function isDangerousSrcset(value) {
  return String(value || '').split(',').some(candidate => isDangerousUrl(candidate));
}

export default safeUrl;
