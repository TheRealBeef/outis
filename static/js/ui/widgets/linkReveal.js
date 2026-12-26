import { icon as svgIcon } from './icons.js';
import { safeUrl, WEB } from './safeUrl.js';

const SELECTOR = 'a[href], .cm-vlink[data-href]';
const URL_SHOWN_CHARS = 120;

/** Hostname (no `www.`) of an absolute off-origin http(s) URL, else ''. */
export function linkHost(absUrl) {
  let u;
  try { u = new URL(String(absUrl || '')); } catch (_) { return ''; }
  if (u.protocol !== 'http:' && u.protocol !== 'https:') return '';
  let origin = '';
  try { origin = globalThis.location?.origin || ''; } catch (_) { origin = ''; }
  if (origin && u.origin === origin) return '';
  return u.hostname.replace(/^www\./, '');
}

/** Absolute URL a link element points at ('' when none / not web). */
export function linkUrl(el) {
  if (!el || !el.getAttribute) return '';
  const raw = el.matches?.('.cm-vlink') ? (el.dataset.href || '') : (el.getAttribute('href') || '');
  return safeUrl(raw, { allow: ['http', 'https', 'protocol-relative'], resolve: true });
}

/** {host, url} of an external link element, or null (internal, hash, mailto, ...). */
export function externalLink(el) {
  const url = linkUrl(el);
  const host = url ? linkHost(url) : '';
  return host ? { host, url } : null;
}

/** Decoration attributes of a live-preview link: its href, plus the URL as title when external. */
export function linkRevealAttrs(href) {
  const raw = String(href || '');
  const url = safeUrl(raw, { allow: WEB });
  return url && linkHost(url) ? { 'data-href': raw, title: url } : { 'data-href': raw };
}

function _onOver(ev) {
  const el = ev.target instanceof Element ? ev.target.closest(SELECTOR) : null;
  if (!el || el.hasAttribute('title')) return;
  const ext = externalLink(el);
  if (ext) el.setAttribute('title', ext.url);
}

function _menuItems(el) {
  const ext = externalLink(el);
  if (!ext) return [];
  const shown = ext.url.length > URL_SHOWN_CHARS ? ext.url.slice(0, URL_SHOWN_CHARS - 1) + '…' : ext.url;
  return [
    { label: ext.host, hint: true },
    { label: shown, hint: true },
    { separator: true },
    { label: 'Open link', icon: svgIcon('external-link', { size: 14 }), action: () => { try { window.open(ext.url, '_blank', 'noopener'); } catch (_) {} } },
    { label: 'Copy link', icon: svgIcon('copy', { size: 14 }), action: async () => {
      const { copyText } = await import('./clipboard.js');
      await copyText(ext.url);
    } },
  ];
}

let _installed = false;
/** Hover titles + touch long-press menu, once per page. */
export function installLinkReveal() {
  if (_installed || typeof document === 'undefined') return;
  _installed = true;
  document.addEventListener('mouseover', _onOver, { passive: true });
  import('./contextMenu.js').then(({ registerContextMenu }) => {
    registerContextMenu(SELECTOR, _menuItems, {
      overText: true,
      skip: (el, ev) => !ev || ev.type !== 'touchstart' || !externalLink(el),
    });
  }).catch(() => { _installed = false; });
}
