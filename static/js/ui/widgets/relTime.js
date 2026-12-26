import { fmtDate, parseTime } from './fmtTime.js';

const _DAY = 86400;

/** ms since epoch for ISO (naive = UTC) / Date / epoch seconds / epoch ms; NaN if none. */
function _ms(v) {
  const d = parseTime(v);
  return d ? d.getTime() : NaN;
}

/** Relative time of `value` against `now`; '' when unparsable. */
export function relTime(value, now = Date.now(), { absolute = null, maxDays = 30 } = {}) {
  const t = _ms(value);
  if (Number.isNaN(t)) return '';
  const base = typeof now === 'number' ? now : _ms(now);
  const diff = ((Number.isNaN(base) ? Date.now() : base) - t) / 1000;
  const s = Math.abs(diff);
  const past = diff >= 0;
  if (s < 60) return past ? 'just now' : 'in under a minute';
  if (s >= maxDays * _DAY) {
    const d = new Date(t);
    return absolute ? absolute(d) : fmtDate(d);
  }
  let n;
  let unit;
  if (s < 3600) { n = Math.round(s / 60); unit = 'min'; }
  else if (s < _DAY) { n = Math.round(s / 3600); unit = 'h'; }
  else { n = Math.round(s / _DAY); unit = 'day'; }
  if (unit === 'min' && n >= 60) { n = 1; unit = 'h'; }
  if (unit === 'h' && n >= 24) { n = 1; unit = 'day'; }
  if (unit === 'day' && n !== 1) unit = 'days';
  return past ? `${n} ${unit} ago` : `in ${n} ${unit}`;
}

export default relTime;
