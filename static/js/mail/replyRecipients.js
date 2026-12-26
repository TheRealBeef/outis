export function extractEmail(addr) {
  const m = (addr || '').match(/<([^>]+)>/);
  return (m ? m[1] : (addr || '')).trim().toLowerCase();
}

export function buildReplyAllCc(data, mine) {
  const list = Array.isArray(mine) ? mine : [mine];
  const me = new Set(list.map((a) => (a || '').toLowerCase()).filter(Boolean));
  const split = (s) => (typeof s === 'string' ? s : '').split(',').map((x) => x.trim()).filter(Boolean);
  return [...split(data && data.to), ...split(data && data.cc)]
    .filter((addr) => !me.has(extractEmail(addr)))
    .join(', ');
}
