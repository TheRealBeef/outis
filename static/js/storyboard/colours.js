export const TOKEN_VAR = { accent: 'var(--accent)', accent2: 'var(--hl-keyword)', text: 'var(--fg)', text2: 'var(--fg)',
  muted: 'var(--color-muted)', surface: 'var(--card)', surface_alt: 'var(--card)', bg: 'var(--bg)', border: 'var(--border)',
  grid: 'var(--border)', good: 'var(--green)', bad: 'var(--red)', warn: 'var(--warn)', s1: 'var(--accent)',
  s2: 'var(--hl-string)', s3: 'var(--hl-number)', s4: 'var(--green)', s5: 'var(--hl-builtin)', s6: 'var(--hl-keyword)',
  s7: 'var(--red)', s8: 'var(--color-muted)' };
export const KIND_VAR = { text: 'var(--fg)', image: 'var(--hl-string)', logo: 'var(--hl-number)', shape: 'var(--accent)',
  arrow: 'var(--color-muted)', line: 'var(--color-muted)', note: 'var(--warn)', group: 'var(--border)', element: 'var(--hl-builtin)' };

/** CSS colour of a block (style colour token / #hex, else the kind's). */
export function blockColour(b) {
  const c = b?.style?.colour || '';
  if (/^#[0-9a-f]{6}$/i.test(c)) return c;
  return TOKEN_VAR[c] || KIND_VAR[b?.kind] || 'var(--accent)';
}

