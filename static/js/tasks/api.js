import { undoToast } from '../data/trash.js';
import { ApiError, apiJson } from '../ui/boot/http.js';

const API = `${window.location.origin}/api/todos`;

export { ApiError };

export function request(path, { method = 'GET', body, fallback = 'Request failed', base = API } = {}) {
  return apiJson(`${base}${path}`, { method, body, fallback, tz: true });
}

const enc = encodeURIComponent;

export const lists = ({ includeClosed = false } = {}) =>
  request(`/lists${includeClosed ? '?include_closed=true' : ''}`, { fallback: 'Could not load lists' }).then(d => d.lists || []);
export const items = (params = {}) => {
  const q = new URLSearchParams();
  Object.entries(params).forEach(([k, v]) => { if (v !== undefined && v !== null && v !== '') q.set(k, v); });
  return request(`/items?${q}`, { fallback: 'Could not load tasks' }).then(d => d.items || []);
};
export const item = (id) => request(`/items/${enc(id)}`, { fallback: 'Could not load the task' });

function _itemsWritten(result) {
  window.dispatchEvent(new CustomEvent('outis:todo-items-written'));
  return result;
}
export const createItem = (body) => request('/items', { method: 'POST', body, fallback: 'Could not add the task' }).then(_itemsWritten);
export const updateItem = (id, body) => request(`/items/${enc(id)}`, { method: 'PATCH', body, fallback: 'Could not save the task' }).then(_itemsWritten);
export const completeItem = (id, done = true) =>
  request(`/items/${enc(id)}/complete?done=${done ? 'true' : 'false'}`, { method: 'POST', fallback: 'Could not update the task' }).then(_itemsWritten);
// Won't do (status -1) on / off; board lane order (synced sort_order).
export const wontDo = (id, on = true) =>
  request(`/items/${enc(id)}/wont-do`, { method: 'POST', body: { on }, fallback: 'Could not update the task' }).then(_itemsWritten);
export const orderItems = (ids) => request('/items/order', { method: 'POST', body: { ids }, fallback: 'Could not reorder the tasks' }).then(_itemsWritten);
export const checkItem = (id, key, done = true) =>
  request(`/items/${enc(id)}/checklist/${enc(key)}?done=${done ? 'true' : 'false'}`, { method: 'POST', fallback: 'Could not update the checklist' });
export const discardDrafts = (ids) => request('/drafts/discard', { method: 'POST', body: { ids }, fallback: 'Could not discard the draft' }).then(_itemsWritten);
export const taskRuns = () => request('/runs', { fallback: 'Could not load the recent task changes' }).then(d => d.runs || []);
export const undoTaskRun = (id) =>
  request(`/runs/${enc(id)}/undo`, { method: 'POST', fallback: 'Could not undo the task changes' }).then(_itemsWritten);
export const deleteItem = (id) => request(`/items/${enc(id)}`, { method: 'DELETE', fallback: 'Could not delete the task' }).then(_itemsWritten);
export function undoDelete(result, message, onRestored) {
  const undo = result && result.undo;
  if (!undo) return;
  undoToast(message, undo.source, undo.id, {
    onRestored: () => {
      if (undo.source === 'task_lists') _listsChanged();
      _itemsWritten();
      window.dispatchEvent(new CustomEvent('outis:todos-changed'));
      try { onRestored?.(); } catch (_) { /* caller's refresh */ }
    },
  });
}
export const dismissConflict = (id) => request(`/items/${enc(id)}/dismiss-conflict`, { method: 'POST', fallback: 'Could not dismiss' });

function _listsChanged(result) {
  window.dispatchEvent(new CustomEvent('outis:todo-lists-changed'));
  return result;
}
export const createList = (body) => request('/lists', { method: 'POST', body, fallback: 'Could not create the list' }).then(_listsChanged);
export const updateList = (id, body) => request(`/lists/${enc(id)}`, { method: 'PATCH', body, fallback: 'Could not save the list' }).then(_listsChanged);
// Delete impact counts; delete needs confirm=true (409 otherwise).
export const deleteInfo = (id) => request(`/lists/${enc(id)}/delete-info`, { fallback: 'Could not load the list' });
export const deleteList = (id) => request(`/lists/${enc(id)}?confirm=true`, { method: 'DELETE', fallback: 'Could not delete the list' }).then(_listsChanged);

const TICKTICK = `${window.location.origin}/api/integrations/ticktick`;
const tt = (path, opts = {}) => request(path, { ...opts, base: TICKTICK });
export const syncStatus = () => tt('/status', { fallback: 'Could not load the TickTick status' });
export const syncNow = () => tt('/sync', { method: 'POST', fallback: 'Sync failed' });
export const setToken = (token) => tt('/token', { method: 'POST', body: { token }, fallback: 'Could not save the token' });
export const reconnect = () => tt('/reconnect', { method: 'POST', fallback: 'Could not reconnect' });
export const setSyncSettings = (body) => tt('/settings', { method: 'POST', body, fallback: 'Could not save the sync settings' });
export const reminderStatus = () => request('/reminders', { fallback: 'Could not load the reminder state' });

export const folders = () => request('/folders', { fallback: 'Could not load folders' }).then(d => d.folders || []);
export const createFolder = (name) => request('/folders', { method: 'POST', body: { name }, fallback: 'Could not create the folder' });
export const updateFolder = (id, body) => request(`/folders/${enc(id)}`, { method: 'PATCH', body, fallback: 'Could not save the folder' });
export const deleteFolder = (id) => request(`/folders/${enc(id)}`, { method: 'DELETE', fallback: 'Could not delete the folder' });
export const restoreFolder = (undo) => request('/folders/restore', { method: 'POST', body: { undo }, fallback: 'Could not restore the folder' });
export const restoreColumn = (undo) => request('/columns/restore', { method: 'POST', body: { undo }, fallback: 'Could not restore the section' });
export const tags = () => request('/tags', { fallback: 'Could not load tags' }).then(d => d.tags || []);
export const columns = (listId) => request(`/lists/${enc(listId)}/columns`, { fallback: 'Could not load the board' }).then(d => d.columns || []);
export const createColumn = (listId, name) => request(`/lists/${enc(listId)}/columns`, { method: 'POST', body: { name }, fallback: 'Could not add the section' });
export const renameColumn = (id, name) => request(`/columns/${enc(id)}`, { method: 'PATCH', body: { name }, fallback: 'Could not rename the section' });
export const deleteColumn = (id) => request(`/columns/${enc(id)}`, { method: 'DELETE', fallback: 'Could not delete the section' });
export const orderColumns = (listId, ids) => request(`/lists/${enc(listId)}/columns/order`, { method: 'POST', body: { ids }, fallback: 'Could not reorder the sections' });
export const orderLists = (ids) => request('/lists/order', { method: 'POST', body: { ids }, fallback: 'Could not reorder the lists' }).then(_listsChanged);
export const subtasks = (id) => request(`/items/${enc(id)}/subtasks`, { fallback: 'Could not load subtasks' }).then(d => d.items || []);
export const comments = (id) => tt(`/tasks/${enc(id)}/comments`, { fallback: 'Could not load comments' }).then(d => d.comments || []);
export const addComment = (id, text) => tt(`/tasks/${enc(id)}/comments`, { method: 'POST', body: { text }, fallback: 'Could not add the comment' });

const VAULT_OI = `${window.location.origin}/api/vault/open-items`;
export const wikiTodos = () => request('?type=task&status=open', { base: VAULT_OI, fallback: 'Could not load the wiki to-dos' });
export const wikiTodoAct = (action, body) => request(`/${enc(action)}`, { method: 'POST', body, base: VAULT_OI, fallback: 'Not changed' });

export const batch = (ids, op, value) =>
  request('/items/batch', { method: 'POST', body: { ids, op, value }, fallback: 'Could not change the tasks' }).then(_itemsWritten);
export const undoBatch = (runId) =>
  request(String(runId).startsWith('tr_') ? `/runs/${enc(runId)}/undo` : `/batch/${enc(runId)}/undo`,
    { method: 'POST', fallback: 'Could not undo the change' }).then(_itemsWritten);
export const filters = () => request('/filters', { fallback: 'Could not load the filters' }).then(d => d.filters || []);
export const saveFilter = (body, id = '') => request(id ? `/filters/${enc(id)}` : '/filters',
  { method: id ? 'PUT' : 'POST', body, fallback: 'Could not save the filter' });
export const deleteFilter = (id) => request(`/filters/${enc(id)}`, { method: 'DELETE', fallback: 'Could not delete the filter' });
export const planDay = () => request('/plan-day', { method: 'POST', fallback: 'Could not plan the day' });
export const applyPlan = (plan) =>
  request('/plan-day/apply', { method: 'POST', body: { plan }, fallback: 'Could not apply the plan' }).then(_itemsWritten);
export const projects = () => request('', { base: `${window.location.origin}/api/projects`, fallback: 'Could not load the projects' })
  .then(d => d.projects || []);

export const duplicateItem = (id) => request(`/items/${enc(id)}/duplicate`, { method: 'POST', fallback: 'Could not duplicate the task' }).then(_itemsWritten);
export const addAttachment = (id, body) => request(`/items/${enc(id)}/attachments`, { method: 'POST', body, fallback: 'Could not attach it' });
export const removeAttachment = (id, attId) => request(`/items/${enc(id)}/attachments/${enc(attId)}`, { method: 'DELETE', fallback: 'Could not remove the attachment' });
export const templates = () => request('/templates', { fallback: 'Could not load the templates' }).then(d => d.templates || []);
export const saveTemplate = (body) => request('/templates', { method: 'POST', body, fallback: 'Could not save the template' });
export const renameTemplate = (id, name) => request(`/templates/${enc(id)}`, { method: 'PATCH', body: { name }, fallback: 'Could not rename the template' });
export const deleteTemplate = (id) => request(`/templates/${enc(id)}`, { method: 'DELETE', fallback: 'Could not delete the template' });
export const restoreTemplate = (template) => request('/templates/restore', { method: 'POST', body: { template }, fallback: 'Could not restore the template' });
export const useTemplate = (id, body = {}) => request(`/templates/${enc(id)}/use`, { method: 'POST', body, fallback: 'Could not use the template' })
  .then((r) => { if (r?.kind === 'list') _listsChanged(); return _itemsWritten(r); });
export const stats = (days) => request(`/stats${days ? `?days=${enc(days)}` : ''}`, { fallback: 'Could not load the stats' });
