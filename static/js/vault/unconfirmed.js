export const UNCONFIRMED_RE = /\{\?(?!\s)([^\n{}]*?\S)\?\}/g;

/** Rendered HTML: {?claim?} -> marked span + "unconfirmed" label. */
export function markUnconfirmedHtml(html) {
  return String(html).replace(/\{\?(?!\s)([^\n{}<]*?\S)\?\}/g, (_m, claim) =>
    `<span class="cm-vunconfirmed" title="Unconfirmed: inferred, not confirmed yet">${claim}</span><span class="cm-vunconfirmed-tag">unconfirmed</span>`);
}

export default { UNCONFIRMED_RE, markUnconfirmedHtml };
