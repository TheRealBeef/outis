export const BRAND_NAME = 'Outis';
export const BRAND_TAGLINE = 'Nobody can help you with that';
export const BRAND_ALIAS = 'outis';
export const BRAND_CHAT_TITLE = `${BRAND_NAME} Chat`;
export const BRAND_CORAL = '#ff7449';
export const UPSTREAM_NAME = 'Odysseus';
export const UPSTREAM_URL = 'https://github.com/odysseus-dev/odysseus';
export const FORK_CREDIT = `${BRAND_NAME}, a fork of ${UPSTREAM_NAME} (github.com/odysseus-dev/odysseus), AGPL-3.0`;
export const LICENSE_NAME = 'AGPL-3.0';
export const LICENSE_URL = 'https://www.gnu.org/licenses/agpl-3.0.html';

const _MASKS = (id) =>
  `<mask id="${id}-body" maskUnits="userSpaceOnUse" x="0" y="0" width="64" height="64">`
  + '<rect width="64" height="64" fill="#fff"/>'
  + '<ellipse cx="23" cy="30" rx="5" ry="3.8" transform="rotate(-15 23 30)" fill="#000"/>'
  + '<ellipse cx="34.5" cy="27.5" rx="3" ry="2.2" fill="#000"/>'
  + '<ellipse cx="31" cy="36" rx="2.6" ry="1.8" fill="#000"/>'
  + '<rect x="46" y="23.5" width="11" height="9" rx="4" fill="#000"/>'
  + '<circle cx="45" cy="21" r="1.3" fill="#000"/>'
  + '<ellipse cx="40" cy="18" rx="5.3" ry="2.7" transform="rotate(-25 40 18)" fill="#000"/>'
  + '</mask>'
  + `<mask id="${id}-muzzle" maskUnits="userSpaceOnUse" x="0" y="0" width="64" height="64">`
  + '<rect width="64" height="64" fill="#fff"/><circle cx="53.5" cy="27" r="0.9" fill="#000"/></mask>';

const _BODY = (id, c, { small = false } = {}) =>
  `<path d="M12 4L12 22L25 22Z" fill="${c}" opacity="0.6"/>`
  + (small ? '' : `<path d="M12 4L12 44" stroke="${c}" stroke-width="1.8" stroke-linecap="round"/>`)
  + `<path d="M20.5 35H23.5V44H20.5ZM25.5 37H28.5V44H25.5ZM35 37H38V44H35ZM40 34H43V44H40Z" fill="${c}"/>`
  + '<g transform="translate(8.2 6.2) scale(0.8)">'
  + (small ? '' : `<path d="M14 30Q8 32 9.5 39" stroke="${c}" stroke-width="2.2" fill="none" stroke-linecap="round"/>`)
  + `<g fill="${c}" mask="url(#${id}-body)"><rect x="13" y="23" width="32" height="18" rx="8"/><rect x="39" y="15" width="13" height="15" rx="5.5"/></g>`
  + `<rect x="46" y="23.5" width="11" height="9" rx="4" fill="${c}" opacity="0.6" mask="url(#${id}-muzzle)"/>`
  + `<ellipse cx="40" cy="18" rx="4.2" ry="1.7" transform="rotate(-25 40 18)" fill="${c}"/>`
  + '</g>'
  + `<path d="M8 44L56 44L50 52L14 52Z" fill="${c}" opacity="0.6"/>`
  + `<path d="M6 57Q19 50 32 57Q45 64 58 57" stroke="${c}" stroke-width="3.5" fill="none" stroke-linecap="round"/>`;

let _seq = 0;

const _PAINT = (id, shapes) =>
  `<mask id="${id}-all" maskUnits="userSpaceOnUse" x="0" y="0" width="64" height="64">`
  + `<rect width="64" height="64" fill="#000"/>${shapes}</mask>`;
const _FILL = (id, color) => `<rect width="64" height="64" fill="${color}" mask="url(#${id}-all)"/>`;

/** Inline logo markup; own mask ids per call. */
export function logoSvg({ cls = '', size = 48, title = '' } = {}) {
  const id = `outis-${++_seq}`;
  const label = title ? ` role="img" aria-label="${title}"` : ' aria-hidden="true" focusable="false"';
  const dim = size ? ` width="${size}" height="${size}"` : '';
  return `<svg${cls ? ` class="${cls}"` : ''} viewBox="0 0 64 64"${dim}${label}>`
    + `<defs>${_MASKS(id)}${_PAINT(id, _BODY(id, '#fff'))}</defs>${_FILL(id, 'currentColor')}</svg>`;
}

/** Standalone favicon SVG in `color`: the cow alone, square crop. */
export function faviconSvg(color = BRAND_CORAL) {
  return "<svg xmlns='http://www.w3.org/2000/svg' viewBox='13 8 42 42'>"
    + `<defs>${_MASKS('f')}${_PAINT('f', _COW('f', '#fff'))}</defs>${_FILL('f', color)}</svg>`;
}

const _COW = (id, c) =>
  `<path d="M20.5 35H23.5V44H20.5ZM25.5 37H28.5V44H25.5ZM35 37H38V44H35ZM40 34H43V44H40Z" fill="${c}"/>`
  + '<g transform="translate(8.2 6.2) scale(0.8)">'
  + `<path d="M14 30Q8 32 9.5 39" stroke="${c}" stroke-width="2.2" fill="none" stroke-linecap="round"/>`
  + `<g fill="${c}" mask="url(#${id}-body)"><rect x="13" y="23" width="32" height="18" rx="8"/><rect x="39" y="15" width="13" height="15" rx="5.5"/></g>`
  + `<rect x="46" y="23.5" width="11" height="9" rx="4" fill="${c}" opacity="0.6" mask="url(#${id}-muzzle)"/>`
  + `<ellipse cx="40" cy="18" rx="4.2" ry="1.7" transform="rotate(-25 40 18)" fill="${c}"/>`
  + '</g>';

/** Inline cow markup; own mask ids per call. */
export function cowSvg({ cls = '', size = 28, title = '' } = {}) {
  const id = `outis-cow-${++_seq}`;
  const label = title ? ` role="img" aria-label="${title}"` : ' aria-hidden="true" focusable="false"';
  const dim = size ? ` width="${size}" height="${size}"` : '';
  return `<svg${cls ? ` class="${cls}"` : ''} viewBox="13 10 42 38"${dim}${label}>`
    + `<defs>${_MASKS(id)}${_PAINT(id, _COW(id, '#fff'))}</defs>${_COW_FILL(id)}</svg>`;
}

const _COW_FILL = (id) => '<g class="cow-x"><g class="cow-y"><g class="cow-scale"><g class="cow-spin">'
  + `<rect x="13" y="10" width="42" height="38" fill="currentColor" mask="url(#${id}-all)"/>`
  + '</g></g></g></g>';

export default { BRAND_NAME, BRAND_TAGLINE, BRAND_CHAT_TITLE, BRAND_CORAL, UPSTREAM_NAME, UPSTREAM_URL, FORK_CREDIT, LICENSE_NAME, LICENSE_URL, logoSvg, faviconSvg, cowSvg };
