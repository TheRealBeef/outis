/** One header per line; a name alone keeps its saved value. */
export function parseHeaderLines(text) {
  const headers = {};
  const keep = [];
  for (const line of String(text || '').split('\n')) {
    const at = line.indexOf(':');
    const name = (at < 0 ? line : line.slice(0, at)).trim();
    const value = at < 0 ? '' : line.slice(at + 1).trim();
    if (!name) continue;
    if (value) headers[name] = value; else keep.push(name);
  }
  return { headers, keep };
}
