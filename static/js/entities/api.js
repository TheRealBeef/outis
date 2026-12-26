import { ApiError, apiJson, throwIfNotOk } from '../ui/boot/http.js';

const API = `${window.location.origin}/api/entities`;

export { ApiError };

export function request(path, { method = 'GET', body, fallback = 'Request failed' } = {}) {
  return apiJson(`${API}${path}`, { method, body, fallback });
}

const enc = encodeURIComponent;

export const list = (params = {}) => {
  const q = new URLSearchParams();
  Object.entries(params).forEach(([k, v]) => { if (v !== undefined && v !== null && v !== '' && v !== false) q.set(k, v); });
  return request(`?${q}`, { fallback: 'Could not load entities' }).then(d => d.entities || []);
};
export const counts = () => request('/counts', { fallback: 'Could not load counts' });
export const relationTypes = () => request('/relation-types', { fallback: 'Could not load relation types' })
  .then(d => ({ types: d.types || ['related_to'], labels: d.labels || {} }));
let _relTypesP = null;
export const relationTypesOnce = () => (_relTypesP ||= relationTypes().catch((e) => { _relTypesP = null; throw e; }));
export const get = (id) => request(`/${enc(id)}`, { fallback: 'Could not load the entity' });
export const create = (body) => request('', { method: 'POST', body, fallback: 'Could not create the entity' });
export const update = (id, body) => request(`/${enc(id)}`, { method: 'PATCH', body, fallback: 'Could not save the entity' });
export const archive = (id) => request(`/${enc(id)}/archive`, { method: 'POST', fallback: 'Could not archive' });
export const restore = (id) => request(`/${enc(id)}/restore`, { method: 'POST', fallback: 'Could not restore' });
export const remove = (id) => request(`/${enc(id)}`, { method: 'DELETE', fallback: 'Could not delete' });
export const merge = (keepId, dropId) => request('/merge', { method: 'POST', body: { keep_id: keepId, drop_id: dropId }, fallback: 'Could not merge' });
export const addFact = (id, text) => request(`/${enc(id)}/facts`, { method: 'POST', body: { text }, fallback: 'Could not add the fact' });
export const removeFact = (id, index, text) => request(`/${enc(id)}/facts/${index}` + (text != null ? `?text=${encodeURIComponent(text)}` : ''), { method: 'DELETE', fallback: 'Could not remove the fact' });
export const editFact = (id, index, text, next) => request(`/${enc(id)}/facts/${index}`, { method: 'PATCH', body: { text, new: next }, fallback: 'Could not change the fact' });
export const dateFact = (id, index, text, date) => request(`/${enc(id)}/facts/${index}/date`, { method: 'PUT', body: { text, ...date }, fallback: 'Could not save the date' });
export const undoRun = (runId) => apiJson(`${window.location.origin}/api/bulk-tidy/undo`, { method: 'POST', body: { run_id: runId }, fallback: 'Could not undo' });
export const relate = (id, toId, type, dates = {}) => request(`/${enc(id)}/relations`, { method: 'POST', body: { to_id: toId, type, ...dates }, fallback: 'Could not add the relation' });
export const unrelate = (relId) => request(`/relations/${enc(relId)}`, { method: 'DELETE', fallback: 'Could not remove the relation' });
export const links = (id) => request(`/${enc(id)}/links`, { fallback: 'Could not load links' }).then(d => d.links || []);
export const link = (id, targetType, targetId) => request(`/${enc(id)}/links`, { method: 'POST', body: { target_type: targetType, target_id: targetId }, fallback: 'Could not link' });
export const unlink = (linkId) => request(`/links/${enc(linkId)}`, { method: 'DELETE', fallback: 'Could not remove the link' });
export const forTarget = (targetType, targetId) =>
  request(`/links?target_type=${enc(targetType)}&target_id=${enc(targetId)}`, { fallback: 'Could not load entities' }).then(d => d.entities || []);

export const forgetPreview = (id) => request(`/${enc(id)}/forget`, { fallback: 'Could not load what would be forgotten' });
export const forget = (id, alsoMemories) => request(`/${enc(id)}/forget`, { method: 'POST', body: { also_memories: !!alsoMemories }, fallback: 'Could not forget the entity' });
export const exportUrl = (fmt, id) => `${API}/export.${fmt === 'vcf' ? 'vcf' : 'json'}${id ? `?id=${enc(id)}` : ''}`;
export const carddavUrl = () => `${window.location.origin}/carddav/`;
export const phonePasswords = () => request('/phone-passwords', { fallback: 'Could not load phone passwords' }).then(d => d.tokens || []);
export const newPhonePassword = (name) => request('/phone-passwords', { method: 'POST', body: { name }, fallback: 'Could not make a phone password' });
export const phonePasswordState = (id, state) => request(`/phone-passwords/${enc(id)}/${['restore', 'delete'].includes(state) ? state : 'revoke'}`, { method: 'POST', fallback: 'Could not change the phone password' });
export async function importFile(file) {
  const text = await file.text();
  const vcard = /\.vcf$/i.test(file.name) || /BEGIN:VCARD/i.test(text.slice(0, 200));
  let res;
  try {
    res = await fetch(`${API}/import`, {
      method: 'POST', credentials: 'same-origin',
      headers: { 'Content-Type': vcard ? 'text/vcard' : 'application/json' }, body: text,
    });
  } catch (_) {
    throw new ApiError('Network error — is Outis reachable?', 0);
  }
  await throwIfNotOk(res, 'Could not import');
  return res.json();
}

export const toWiki = (id) => request(`/${enc(id)}/to-wiki`, { method: 'POST', fallback: 'Could not move it to the wiki' });

export const KINDS = [];
export const LEGACY_KINDS = [];  // old rows' kinds; shown, never offered
let _kindsLoad = null;
export function loadKinds() {
  if (!_kindsLoad) {
    _kindsLoad = request('/kinds', { fallback: 'Could not load entity kinds' }).then(d => {
      KINDS.splice(0, KINDS.length, ...(d.kinds || []));
      LEGACY_KINDS.splice(0, LEGACY_KINDS.length, ...(d.legacy || []));
      window.dispatchEvent(new CustomEvent('outis:entity-kinds'));
      return KINDS;
    }).catch(e => { _kindsLoad = null; throw e; });
  }
  return _kindsLoad;
}

export function kindSpec(kind) {
  return KINDS.find(k => k.id === kind) || LEGACY_KINDS.find(k => k.id === kind) || null;
}

export function kindLabel(kind) {
  const k = String(kind || '');
  return kindSpec(k)?.one || (k ? k.charAt(0).toUpperCase() + k.slice(1) : '');
}

export function kindIcon(kind) {
  return kindSpec(kind)?.icon || 'contact';
}
