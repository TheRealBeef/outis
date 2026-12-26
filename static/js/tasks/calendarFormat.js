/** Calendar formatting: dates, times, toolbar clock, durations, location links. */

import { _localDateOf } from './calendarUtils.js';
import { fmtTime, fmtDate, localDateTimeInput } from '../ui/widgets/fmtTime.js';
import { esc as _e } from '../ui/widgets/escape.js';
import { calState } from './calendarState.js';


export function _fmtDate(s) { return fmtDate(s, { weekday: 'long', month: 'long' }); }

export function _nowClock() {
  return fmtTime(new Date());
}

export function _updateToolbarClock() {
  const el = document.getElementById('cal-toolbar-clock');
  if (el) el.textContent = _nowClock();
}

export function _startToolbarClock() {
  _updateToolbarClock();
  if (calState._toolbarClockTimer) return;
  calState._toolbarClockTimer = setInterval(() => {
    if (!calState._open) {
      _stopToolbarClock();
      return;
    }
    _updateToolbarClock();
  }, 30000);
}

export function _stopToolbarClock() {
  if (!calState._toolbarClockTimer) return;
  clearInterval(calState._toolbarClockTimer);
  calState._toolbarClockTimer = null;
}

export function _fmtTime(s) {
  if (!s || s.length < 16) return '';
  return fmtTime(s, { wall: true }) || _hhmm(s);
}

export function _hhmm(s) {
  if (!s || s.length < 16) return '';
  if (/[Zz]$|[+\-]\d{2}:?\d{2}$/.test(s)) {
    const d = new Date(s);
    if (!isNaN(d)) {
      return `${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}`;
    }
  }
  return s.slice(11, 16);
}

function _fmtTimeSeconds(s) {
  if (!s || s.length < 16) return '';
  if (/[Zz]$|[+\-]\d{2}:?\d{2}$/.test(s)) {
    const d = new Date(s);
    if (!isNaN(d)) {
      return `${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}:${String(d.getSeconds()).padStart(2, '0')}`;
    }
  }
  const m = String(s).match(/T(\d{2}:\d{2})(?::(\d{2}))?/);
  if (!m) return '';
  return `${m[1]}:${m[2] || '00'}`;
}

export function _timeToMin(iso) {
  const hm = _hhmm(iso);
  if (!hm) return null;
  const m = hm.match(/^(\d{1,2}):(\d{2})$/);
  if (!m) return null;
  const h = parseInt(m[1], 10);
  const min = parseInt(m[2], 10);
  if (h < 0 || h > 23 || min < 0 || min > 59) return null;
  return h * 60 + min;
}

export function _tzOffsetForDate(d) {
  const off = -d.getTimezoneOffset();
  const sign = off >= 0 ? '+' : '-';
  const abs = Math.abs(off);
  const hh = String(Math.floor(abs / 60)).padStart(2, '0');
  const mm = String(abs % 60).padStart(2, '0');
  return `${sign}${hh}:${mm}`;
}

export function _addMinutesToLocalIso(baseIso, addMinutes) {
  const d = new Date(new Date(baseIso).getTime() + addMinutes * 60000);
  return `${localDateTimeInput(d)}:00${_tzOffsetForDate(d)}`;
}

export function _eventDurationMinutes(ev) {
  if (ev?.dtstart && ev?.dtend) {
    const start = new Date(ev.dtstart);
    const end = new Date(ev.dtend);
    if (!isNaN(start) && !isNaN(end) && end > start) {
      return Math.max(15, Math.round((end - start) / 60000));
    }
  }
  const startMin = _timeToMin(ev?.dtstart) ?? 0;
  const endMin = _timeToMin(ev?.dtend) ?? startMin + 60;
  let durationMin = endMin - startMin;
  const startDs = _localDateOf(ev?.dtstart);
  const endDs = ev?.dtend ? _localDateOf(ev.dtend) : startDs;
  if (endDs > startDs && endMin <= startMin) {
    durationMin += 24 * 60;
  }
  return Math.max(15, durationMin);
}

export function _locHTML(loc, description = '') {
  if (!loc) return '';
  const meetingMatch = String(description || '').match(
    /https?:\/\/(?:teams\.microsoft\.com|(?:[a-z0-9-]+\.)?zoom\.us|meet\.google\.com|(?:[a-z0-9-]+\.)?webex\.com|meet\.jit\.si)\/[^\s<>]+/i,
  );
  if (meetingMatch && !/https?:\/\/(?:teams\.microsoft\.com|(?:[a-z0-9-]+\.)?zoom\.us|meet\.google\.com|(?:[a-z0-9-]+\.)?webex\.com|meet\.jit\.si)\//i.test(String(loc))) {
    const meetingUrl = meetingMatch[0].replace(/[.,);\]]+$/, '');
    const safeMeetingUrl = _e(meetingUrl);
    return `<a href="${safeMeetingUrl}" target="_blank" rel="noopener" title="Join meeting">${safeMeetingUrl}</a>`;
  }
  const urlRe = /(https?:\/\/[^\s<>"']+)/gi;
  if (urlRe.test(loc)) {
    // Escape non-link parts; untrusted source.
    urlRe.lastIndex = 0;
    let html = '';
    let offset = 0;
    for (const match of String(loc).matchAll(urlRe)) {
      const url = match[0];
      html += _e(String(loc).slice(offset, match.index));
      const safe = _e(url);
      html += `<a href="${safe}" target="_blank" rel="noopener">${safe}</a>`;
      offset = match.index + url.length;
    }
    return (html + _e(String(loc).slice(offset))).replace(/\n/g, '<br>');
  }
  const mapUrl = 'https://www.openstreetmap.org/search?query=' + encodeURIComponent(loc);
  return `<a href="${mapUrl}" target="_blank" rel="noopener" title="Open in OpenStreetMap">${_e(loc)}</a>`;
}
