import { icon } from './icons.js';

let _desc = null;
const _valueDesc = () => (_desc ||= Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value'));
const _KIND_OF = { date: 'date', time: 'time', 'datetime-local': 'datetime' };
const _PLACEHOLDER = { date: 'dd/mm/yyyy', time: 'HH:MM', datetime: 'dd/mm/yyyy HH:MM' };
const _LABEL = { date: 'date, day/month/year', time: 'time, 24-hour', datetime: 'date and time, day/month/year 24-hour' };
const _SIZE = { date: 10, time: 5, datetime: 16 };
const _pad = (n) => String(n).padStart(2, '0');

function _validDay(y, m, d) {
  const dt = new Date(y, m - 1, d);
  return y >= 1000 && y <= 9999 && dt.getFullYear() === y && dt.getMonth() === m - 1 && dt.getDate() === d;
}

/** Text shown for a native value; '' when empty or unreadable. */
export function toText(kind, iso) {
  const s = String(iso || '');
  if (kind === 'time') {
    const m = /^(\d{2}):(\d{2})/.exec(s);
    return m ? `${m[1]}:${m[2]}` : '';
  }
  const m = /^(\d{4})-(\d{2})-(\d{2})(?:T(\d{2}):(\d{2}))?/.exec(s);
  if (!m) return '';
  const day = `${m[3]}/${m[2]}/${m[1]}`;
  if (kind === 'datetime') return m[4] ? `${day} ${m[4]}:${m[5]}` : day;
  return day;
}

function _time(text) {
  const m = /^(\d{1,2})(?:[:.h]?(\d{2}))?$/.exec(text.trim());
  if (!m) return null;
  const h = Number(m[1]);
  const mi = Number(m[2] || 0);
  return h < 24 && mi < 60 ? `${_pad(h)}:${_pad(mi)}` : null;
}

function _date(text) {
  const t = text.trim();
  let m = /^(\d{4})-(\d{1,2})-(\d{1,2})$/.exec(t);
  let y; let mo; let d;
  if (m) [y, mo, d] = [Number(m[1]), Number(m[2]), Number(m[3])];
  else {
    m = /^(\d{1,2})[/.-](\d{1,2})[/.-](\d{2}|\d{4})$/.exec(t);
    if (!m) return null;
    [d, mo, y] = [Number(m[1]), Number(m[2]), Number(m[3])];
    if (y < 100) y += 2000;
  }
  return _validDay(y, mo, d) ? `${y}-${_pad(mo)}-${_pad(d)}` : null;
}

/** Native value for typed text: ISO string, '' when blank, null when unreadable. */
export function fromText(kind, text) {
  const t = String(text || '').trim();
  if (!t) return '';
  if (kind === 'time') return _time(t);
  if (kind === 'date') return _date(t);
  const m = /^(\S+)(?:[ ,T]+(\S+))?$/.exec(t);
  if (!m || !m[2]) return null;
  const day = _date(m[1]);
  const clock = _time(m[2]);
  return day && clock ? `${day}T${clock}` : null;
}

/**
 * Upgrade a native date / time / datetime-local `<input>` in place. `.value` stays ISO
 * (setting it repaints the text), `change` / `input` fire on the native input, `hidden` /
 * `disabled` on it follow to the field. Returns the text input. Idempotent.
 */
export function dateField(input, { kind = '' } = {}) {
  if (!input || input.dataset.dateField) return input?._dateFieldText || null;
  const k = kind || _KIND_OF[input.type] || 'date';
  input.dataset.dateField = k;
  const name = input.getAttribute('aria-label') || input.title
    || (input.closest('label')?.textContent || '').trim() || '';
  const wrap = document.createElement('span');
  wrap.className = 'date-field';
  input.replaceWith(wrap);
  input.classList.add('date-field-native');
  input.tabIndex = -1;
  input.setAttribute('aria-hidden', 'true');

  const text = document.createElement('input');
  text.type = 'text';
  text.className = `${input.className.replace('date-field-native', '').trim()} date-field-text`;
  text.placeholder = _PLACEHOLDER[k];
  text.spellcheck = false;
  text.autocomplete = 'off';
  text.size = _SIZE[k];
  if (k === 'time') { text.inputMode = 'numeric'; text.maxLength = 5; }
  text.setAttribute('aria-label', `${name || 'Value'} (${_LABEL[k]})`);
  if (input.title) text.title = input.title;
  wrap.append(input, text);

  let btn = null;
  if (k !== 'time') {
    btn = document.createElement('button');
    btn.type = 'button';
    btn.className = 'btn btn-ghost btn-icon btn-sm date-field-pick';
    btn.title = 'Pick from calendar';
    btn.setAttribute('aria-label', name ? `${name}: pick from calendar` : 'Pick from calendar');
    btn.innerHTML = icon('calendar', { size: 14 });
    btn.addEventListener('click', (e) => {
      e.preventDefault();
      e.stopPropagation();
      try { input.showPicker(); } catch (_) { text.focus(); }
    });
    wrap.appendChild(btn);
  }

  const paint = () => {
    text.value = toText(k, _valueDesc().get.call(input));
    text.removeAttribute('aria-invalid');
  };
  const sync = () => {
    wrap.hidden = input.hidden;
    text.disabled = input.disabled;
    text.required = input.required;
    if (btn) btn.disabled = input.disabled;
  };
  Object.defineProperty(input, 'value', {
    configurable: true,
    get() { return _valueDesc().get.call(input); },
    set(v) { _valueDesc().set.call(input, v); paint(); },
  });
  input.focus = (opts) => text.focus(opts);
  input.addEventListener('focus', () => text.focus());
  input._dateFieldText = text;

  input.addEventListener('change', paint);
  input.addEventListener('input', paint);
  text.addEventListener('input', (e) => {
    e.stopPropagation();
    const v = fromText(k, text.value);
    if (v !== null) _valueDesc().set.call(input, v);
  });
  text.addEventListener('change', (e) => {
    e.stopPropagation();
    const v = fromText(k, text.value);
    if (v === null) { text.setAttribute('aria-invalid', 'true'); return; }
    _valueDesc().set.call(input, v);
    input.dispatchEvent(new Event('input', { bubbles: true }));
    input.dispatchEvent(new Event('change', { bubbles: true }));
  });
  new MutationObserver(sync).observe(input, { attributes: true, attributeFilter: ['hidden', 'disabled', 'required'] });
  paint();
  sync();
  return text;
}

/** Upgrade every native date / time / datetime-local input under `root`. */
export function upgradeDateFields(root) {
  if (!root?.querySelectorAll) return;
  root.querySelectorAll('input[type="date"], input[type="time"], input[type="datetime-local"]')
    .forEach((el) => { if (!el.dataset.dateField) dateField(el); });
}

export default dateField;
