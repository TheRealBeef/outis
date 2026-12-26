/** Phone breakpoint: the one JS mirror of CSS `@media (max-width: 768px)`. */

export const PHONE_MAX_PX = 768;
export const PHONE_MQ = `(max-width: ${PHONE_MAX_PX}px)`;

/** True at phone width (768px included), exactly where the CSS phone rules apply. */
export function isPhone() {
  try { return window.matchMedia(PHONE_MQ).matches; } catch (_) { return window.innerWidth <= PHONE_MAX_PX; }
}
