import { icon, CONCEPT } from './icons.js';

export function closeIcon({ cls = '', attrs = '' } = {}) {
  return icon(CONCEPT.close, { size: 10, stroke: 3, cls, attrs });
}

export const CLOSE_ICON = closeIcon();
