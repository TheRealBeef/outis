/** Shared fetch layer: JSON in / out, readable server errors (FastAPI 422 lists too), tz headers. */

/** Failed request. `status` 0 = network; `data` = parsed error body (or null). */
export class ApiError extends Error {
  constructor(message, status = 0, data = null) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.data = data;
    this.userFacing = true;
  }
}

function _locText(loc) {
  const parts = (Array.isArray(loc) ? loc : [])
    .filter(p => p !== 'body' && p !== 'query' && p !== 'path' && p !== 'header');
  return parts.join('.');
}

function _itemText(item) {
  if (item == null) return '';
  if (typeof item === 'string') return item;
  if (typeof item !== 'object') return String(item);
  const msg = item.msg || item.message || item.detail || item.error || '';
  const where = _locText(item.loc);
  if (typeof msg === 'string' && msg) return where ? `${where}: ${msg}` : msg;
  return '';
}

/**
 * Readable text from an error body: `detail` string, FastAPI 422 list
 * (`[{loc, msg}]` -> "name: Field required; ..."), `{message}` objects,
 * `error` / `message` fields. `fallback` when none of them has text.
 */
export function detailText(data, fallback = '') {
  if (data == null) return fallback;
  if (typeof data === 'string') return data || fallback;
  if (typeof data !== 'object') return String(data);
  for (const value of [data.detail, data.error, data.message]) {
    if (value == null || value === '') continue;
    if (typeof value === 'string') return value;
    if (Array.isArray(value)) {
      const text = value.map(_itemText).filter(Boolean).join('; ');
      if (text) return text;
      continue;
    }
    const text = _itemText(value);
    if (text) return text;
  }
  return fallback;
}

/** Browser zone for routes that read "today": `X-Tz-Offset` (minutes east of UTC) + `X-Tz-Name`. */
export function tzHeaders() {
  const h = { 'X-Tz-Offset': String(-new Date().getTimezoneOffset()) };
  try {
    const name = Intl.DateTimeFormat().resolvedOptions().timeZone || '';
    if (name) h['X-Tz-Name'] = name;
  } catch (_) { /* no Intl zone */ }
  return h;
}

/** Throws ApiError for a non-ok response, message from its body (or `fallback (HTTP n)`). */
export async function throwIfNotOk(res, fallback = 'Request failed') {
  if (res.ok) return res;
  let data = null;
  try { data = await res.json(); } catch (_) { /* not JSON */ }
  throw new ApiError(detailText(data, `${fallback} (HTTP ${res.status})`), res.status, data);
}

/**
 * fetch + JSON. `body` is sent as JSON, `form` (FormData) as is; `query` adds
 * search params (empty values skipped); `tz` adds tzHeaders(). Resolves to the
 * parsed body ({} when empty / not JSON; the Response when `raw`).
 */
export async function apiJson(url, {
  method, body, form, query, headers = {}, tz = false, signal, fallback = 'Request failed', raw = false,
} = {}) {
  let target = url;
  if (query) {
    const q = new URLSearchParams();
    for (const [k, v] of Object.entries(query)) if (v !== undefined && v !== null && v !== '') q.set(k, v);
    const qs = q.toString();
    if (qs) target += (target.includes('?') ? '&' : '?') + qs;
  }
  const opts = { method: method || (body !== undefined || form ? 'POST' : 'GET'), credentials: 'same-origin', headers: { ...(tz ? tzHeaders() : {}), ...headers } };
  if (form) opts.body = form;
  else if (body !== undefined) {
    opts.headers['Content-Type'] = 'application/json';
    opts.body = JSON.stringify(body);
  }
  if (signal) opts.signal = signal;
  let res;
  try {
    res = await fetch(target, opts);
  } catch (e) {
    if (e?.name === 'AbortError') throw e;
    throw new ApiError('Network error — is Outis reachable?', 0);
  }
  await throwIfNotOk(res, fallback);
  if (raw) return res;
  try { return await res.json(); } catch (_) { return {}; }
}
