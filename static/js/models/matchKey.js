// Longest key contained in `name`, or null. Longest wins so "gpt-4o-mini" beats "gpt-4o".
export function matchModelKey(name, keys) {
  const n = (name || '').toLowerCase();
  let best = null;
  for (const key of keys) {
    if (n.includes(key) && (best === null || key.length > best.length)) {
      best = key;
    }
  }
  return best;
}
