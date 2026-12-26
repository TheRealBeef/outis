import Storage from './storage.js';
const META = 'outis-user-key';
const NO_USER = '-';

/** Signed-in user key ('-' when none). */
export function userKey() {
  try {
    const v = document.querySelector(`meta[name="${META}"]`)?.getAttribute('content') || '';
    return /^[0-9a-f]{8,64}$/.test(v) ? v : NO_USER;
  } catch (_) {
    return NO_USER;
  }
}

export function scopedKey(base) {
  return `${base}:${userKey()}`;
}

/** Remove old browser-wide copies. */
export function dropUnscoped(bases) {
  for (const b of bases) Storage.remove(b);
}
