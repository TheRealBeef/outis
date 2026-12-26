export const MONTHS = ['January', 'February', 'March', 'April', 'May', 'June',
  'July', 'August', 'September', 'October', 'November', 'December'];
export const MONTHS_SHORT = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
export const WEEKDAYS_LONG = ['Sunday', 'Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday'];
export const WEEKDAYS_SHORT = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'];

const _DAY_ONLY = /^(\d{4})-(\d{2})-(\d{2})$/;
const _NAIVE = /^(\d{4})-(\d{2})-(\d{2})[T ](\d{2}):(\d{2})(?::(\d{2})(?:\.(\d{1,9}))?)?$/;

/** Date for ISO / Date / epoch seconds / epoch ms; null if none. Naive ISO = UTC unless `wall`. */
export function parseTime(v, { wall = false } = {}) {
  if (v == null || v === '') return null;
  let t;
  if (v instanceof Date) t = v.getTime();
  else if (typeof v === 'number') t = v < 1e12 ? v * 1000 : v;
  else {
    const s = String(v).trim();
    let m = _DAY_ONLY.exec(s);
    if (m) t = new Date(+m[1], +m[2] - 1, +m[3]).getTime();
    else if ((m = _NAIVE.exec(s))) {
      const ms = m[7] ? Math.round(Number(`0.${m[7]}`) * 1000) : 0;
      const parts = [+m[1], +m[2] - 1, +m[3], +m[4], +m[5], +(m[6] || 0), ms];
      t = wall ? new Date(...parts).getTime() : Date.UTC(...parts);
    } else t = Date.parse(s);
  }
  return t == null || Number.isNaN(t) ? null : new Date(t);
}

const _zoneFmt = new Map();

function _parts(d, timeZone) {
  if (timeZone) {
    try {
      let f = _zoneFmt.get(timeZone);
      if (!f) {
        f = new Intl.DateTimeFormat('en-US', {
          timeZone, hourCycle: 'h23', year: 'numeric', month: 'numeric', day: 'numeric',
          hour: '2-digit', minute: '2-digit', second: '2-digit',
        });
        _zoneFmt.set(timeZone, f);
      }
      const p = {};
      for (const x of f.formatToParts(d)) p[x.type] = x.value;
      const y = +p.year;
      const mo = +p.month - 1;
      const day = +p.day;
      return { y, mo, day, wd: new Date(Date.UTC(y, mo, day)).getUTCDay(), h: +p.hour % 24, mi: +p.minute, s: +p.second };
    } catch (_) { /* bad zone: device zone */ }
  }
  return { y: d.getFullYear(), mo: d.getMonth(), day: d.getDate(), wd: d.getDay(), h: d.getHours(), mi: d.getMinutes(), s: d.getSeconds() };
}

const _pad = (n) => String(n).padStart(2, '0');

/** Clock time "14:05" ("14:05:09" with `seconds`); '' when unparsable. */
export function fmtTime(value, { seconds = false, timeZone = '', wall = false } = {}) {
  const d = parseTime(value, { wall });
  if (!d) return '';
  const p = _parts(d, timeZone);
  return `${_pad(p.h)}:${_pad(p.mi)}${seconds ? `:${_pad(p.s)}` : ''}`;
}

/** Weekday name, `style` 'short' ("Mon") or 'long' ("Monday"); '' when unparsable. */
export function fmtWeekday(value, style = 'short', { timeZone = '', wall = false } = {}) {
  const d = parseTime(value, { wall });
  if (!d) return '';
  const wd = _parts(d, timeZone).wd;
  return (style === 'long' ? WEEKDAYS_LONG : WEEKDAYS_SHORT)[wd];
}

/** "16 Nov" / "16 Nov 2025" (year when not this year, or `year`); `month: 'long'` "16 November";
 * `day: false` "Nov 2026"; `weekday` ('short'|'long') prefixes "Mon "; '' when unparsable. */
export function fmtDate(value, { year = false, timeZone = '', weekday = '', month = 'short', day = true, wall = false } = {}) {
  const d = parseTime(value, { wall });
  if (!d) return '';
  const p = _parts(d, timeZone);
  const showYear = year || p.y !== _parts(new Date(), timeZone).y;
  const mon = (month === 'long' ? MONTHS : MONTHS_SHORT)[p.mo];
  const text = `${day ? `${p.day} ` : ''}${mon}${showYear ? ` ${p.y}` : ''}`;
  return weekday ? `${(weekday === 'long' ? WEEKDAYS_LONG : WEEKDAYS_SHORT)[p.wd]} ${text}` : text;
}

/** Long date, always with the year: "16 Nov 2026". */
export function fmtDateLong(value, opts = {}) {
  return fmtDate(value, { ...opts, year: true });
}

/** Numeric date "16/11/2026"; '' when unparsable. */
export function fmtDateNum(value, { timeZone = '', wall = false } = {}) {
  const d = parseTime(value, { wall });
  if (!d) return '';
  const p = _parts(d, timeZone);
  return `${_pad(p.day)}/${_pad(p.mo + 1)}/${p.y}`;
}

/** "16 Nov, 14:05"; '' when unparsable. */
export function fmtDateTime(value, { timeZone = '', weekday = '', year = false, seconds = false, wall = false } = {}) {
  const d = parseTime(value, { wall });
  return d ? `${fmtDate(d, { timeZone, weekday, year })}, ${fmtTime(d, { timeZone, seconds })}` : '';
}

/** "14:05" when today (device zone), else "12 Nov, 14:05"; '' when unparsable. */
export function fmtWhen(value, { now = new Date(), wall = false } = {}) {
  const d = parseTime(value, { wall });
  if (!d) return '';
  return localDay(d) === localDay(parseTime(now) || new Date()) ? fmtTime(d) : fmtDateTime(d);
}

/** Browser-local calendar day `YYYY-MM-DD` (not the UTC day). */
export function localDay(d = new Date()) {
  return `${d.getFullYear()}-${_pad(d.getMonth() + 1)}-${_pad(d.getDate())}`;
}

/** `<input type=datetime-local>` value in browser-local time, `YYYY-MM-DDTHH:MM` (`seconds` adds `:SS`). */
export function localDateTimeInput(d = new Date(), { seconds = false } = {}) {
  const t = `${localDay(d)}T${_pad(d.getHours())}:${_pad(d.getMinutes())}`;
  return seconds ? `${t}:${_pad(d.getSeconds())}` : t;
}

const _startOfDay = (x) => new Date(x.getFullYear(), x.getMonth(), x.getDate()).getTime();

/** List group label for a date: Today / Yesterday / weekday / "N days ago" / day month; 'Older' when unparsable. */
export function dayBucket(value, now = new Date()) {
  const d = parseTime(value);
  if (!d) return 'Older';
  const n = parseTime(now) || new Date();
  const diff = Math.round((_startOfDay(n) - _startOfDay(d)) / 86400000);
  if (diff === 0) return 'Today';
  if (diff === 1) return 'Yesterday';
  if (diff > 1 && diff < 7) return WEEKDAYS_LONG[d.getDay()];
  if (diff >= 365) {
    const years = Math.floor(diff / 365);
    return `${years} ${years === 1 ? 'year' : 'years'} ago`;
  }
  if (diff >= 180) return '6 months ago';
  if (diff >= 30) return `${Math.floor(diff / 30) * 30} days ago`;
  return `${d.getDate()} ${MONTHS[d.getMonth()]}${d.getFullYear() !== n.getFullYear() ? ` ${d.getFullYear()}` : ''}`;
}

/** Reminder presets in local time: later today (18:00, or +3 h when under an hour away), tomorrow 08:00, next Monday 08:00. */
export function snoozePresets(now = new Date()) {
  const laterToday = new Date(now);
  const sixPm = new Date(now.getFullYear(), now.getMonth(), now.getDate(), 18, 0);
  if (sixPm - now < 60 * 60 * 1000) laterToday.setTime(now.getTime() + 3 * 60 * 60 * 1000);
  else laterToday.setTime(sixPm.getTime());
  const tomorrow = new Date(now); tomorrow.setDate(tomorrow.getDate() + 1); tomorrow.setHours(8, 0, 0, 0);
  const daysUntilMon = (8 - now.getDay()) % 7 || 7;
  const nextWeek = new Date(now); nextWeek.setDate(now.getDate() + daysUntilMon); nextWeek.setHours(8, 0, 0, 0);
  return [
    { key: 'later', label: 'Later today', sub: fmtTime(laterToday), date: laterToday },
    { key: 'tomorrow', label: 'Tomorrow', sub: fmtTime(tomorrow), date: tomorrow },
    { key: 'next-week', label: 'Next week', sub: `${fmtWeekday(nextWeek)} ${fmtTime(nextWeek)}`, date: nextWeek },
  ];
}

/** Browser-local wall time with its UTC offset, `YYYY-MM-DDTHH:MM:SS+HH:MM`. */
export function localIsoWithOffset(d = new Date()) {
  const off = -d.getTimezoneOffset();
  const sign = off >= 0 ? '+' : '-';
  const abs = Math.abs(off);
  return `${localDay(d)}T${_pad(d.getHours())}:${_pad(d.getMinutes())}:${_pad(d.getSeconds())}`
    + `${sign}${_pad(Math.floor(abs / 60))}:${_pad(abs % 60)}`;
}

export default fmtTime;
