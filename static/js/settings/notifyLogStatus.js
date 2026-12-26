const GROUPS = {
  problem: ['error', 'failed', 'partial', 'delivery_failed'],
  attention: ['needs_approval'],
  info: ['recovered', 'audit', 'skipped', 'aborted', 'missed'],
};
const GROUP_OF = Object.fromEntries(Object.entries(GROUPS).flatMap(([g, list]) => list.map(s => [s, g])));

/** "problem" | "attention" | "info" | "success" (anything not listed). */
export function logStatusGroup(status) {
  return GROUP_OF[String(status || '').trim().toLowerCase()] || 'success';
}

/** Badge text: the status itself, readable. */
export function logStatusLabel(status) {
  const s = String(status || '').trim().toLowerCase() || 'success';
  if (s === 'needs_approval') return 'Needs approval';
  const text = s.replace(/_/g, ' ');
  return text[0].toUpperCase() + text.slice(1);
}
