import { ApiError, apiJson } from '../ui/boot/http.js';

const API = `${window.location.origin}/api/automations`;

export { ApiError };

export function request(path, { method = 'GET', body, fallback = 'Request failed' } = {}) {
  return apiJson(path.startsWith('/api/') ? path : `${API}${path}`, { method, body, fallback });
}

export const locateEmail = (ref) => request(`/api/email/locate?ref=${encodeURIComponent(ref)}`, { fallback: 'Could not find that email' });
export const listAutomations = () => request('?include_last_run=true', { fallback: 'Could not load automations' });
export const createAutomation = (data) => request('', { method: 'POST', body: data, fallback: 'Could not create automation' });
export const updateAutomation = (id, data) => request(`/${encodeURIComponent(id)}`, { method: 'PUT', body: data, fallback: 'Could not save automation' });
export const deleteAutomation = (id, { forever = false } = {}) => request(`/${encodeURIComponent(id)}${forever ? '?forever=1' : ''}`, { method: 'DELETE', fallback: 'Could not delete automation' });
export const pauseAutomation = (id) => request(`/${encodeURIComponent(id)}/pause`, { method: 'POST', fallback: 'Could not pause automation' });
export const resumeAutomation = (id) => request(`/${encodeURIComponent(id)}/resume`, { method: 'POST', fallback: 'Could not resume automation' });
export const runAutomation = (id, force = false) => request(`/${encodeURIComponent(id)}/run${force ? '?force=true' : ''}`, { method: 'POST', fallback: 'Could not start automation' });
export const dryRunAutomation = (id) => request(`/${encodeURIComponent(id)}/dry-run`, { method: 'POST', fallback: 'Could not start the test' });
export const rerunRun = (runId, dryRun = false) => request(`/runs/${encodeURIComponent(runId)}/rerun`, { method: 'POST', body: { dry_run: !!dryRun }, fallback: 'Could not run it again' });
export const adjustAutomation = (id, runId = '') => request(`/${encodeURIComponent(id)}/adjust`, { method: 'POST', body: runId ? { run_id: runId } : {}, fallback: 'Could not open the Adjust chat' });
export const stopAutomation = (id) => request(`/${encodeURIComponent(id)}/stop`, { method: 'POST', fallback: 'Could not stop automation' });
export const revertAutomation = (id) => request(`/${encodeURIComponent(id)}/revert`, { method: 'POST', fallback: 'Could not revert automation' });
export const setCadence = (id, cadence) => request(`/${encodeURIComponent(id)}/cadence`, { method: 'POST', body: { cadence }, fallback: 'Could not change the schedule' });
export const undoNotebookRun = (runId) => request(`/notebook-runs/${encodeURIComponent(runId)}/undo`, { method: 'POST', fallback: 'Could not undo the run' });
export const undoHousekeepingRun = (runId) => request(`/housekeeping-runs/${encodeURIComponent(runId)}/undo`, { method: 'POST', fallback: 'Could not undo the run' });
export const undoOrganiseOp = (runId, n) => request(`/housekeeping-runs/${encodeURIComponent(runId)}/undo-op/${encodeURIComponent(n)}`, { method: 'POST', fallback: 'Could not undo the change' });
export const undoHousekeepingStep = (runId, step) => request(`/housekeeping-runs/${encodeURIComponent(runId)}/undo/${encodeURIComponent(step)}`, { method: 'POST', fallback: 'Could not undo the change' });
export const getRun = (runId) => request(`/runs/${encodeURIComponent(runId)}/detail`, { fallback: 'Could not load the run' });
export const runChanges = (runId) => request(`/runs/${encodeURIComponent(runId)}/changes`, { fallback: 'Could not load the changes' });
export const undoPromptRun = (runId) => request(`/runs/${encodeURIComponent(runId)}/undo`, { method: 'POST', fallback: 'Could not undo the run' });
export const undoRunItem = (runId, key) => request(`/runs/${encodeURIComponent(runId)}/undo`, { method: 'POST', body: { key }, fallback: 'Could not undo the change' });
export const markRunRead = (runId) => request('/api/seen/activity', { method: 'POST', body: { ids: [`run:${runId}`] }, fallback: 'Could not mark the run seen' });
export const clearAutomationCache = (id) => request(`/${encodeURIComponent(id)}/clear-cache`, { method: 'POST', fallback: 'Could not clear cache' });
export const dismissFailure = (id) => request(`/${encodeURIComponent(id)}/dismiss-failure`, { method: 'POST', fallback: 'Could not dismiss the failure' });
export const muteAlerts = (id, body) => request(`/${encodeURIComponent(id)}/mute`, { method: 'POST', body, fallback: 'Could not change the alert mute' });
export const forgetReported = (id) => request(`/${encodeURIComponent(id)}/forget-reported`, { method: 'POST', fallback: 'Could not forget the reported items' });
export const heldCall = (id, action, body) => request(`/${encodeURIComponent(id)}/${action}`, { method: 'POST', body, fallback: 'Request failed' });
export const deleteApprovalRule = (id, ruleId) => request(`/${encodeURIComponent(id)}/approval-rules/${encodeURIComponent(ruleId)}`, { method: 'DELETE', fallback: 'Could not remove the rule' });
export const regenerateWebhook = (id) => request(`/${encodeURIComponent(id)}/webhook-regenerate`, { method: 'POST', fallback: 'Could not regenerate the webhook' });
export const listRuns = (id, offset = 0, limit = 10) =>
  request(`/${encodeURIComponent(id)}/runs?offset=${offset}&limit=${limit}`, { fallback: 'Could not load runs' });
export const recentRuns = (limit = 40, maxChars = 8000, skipped = true) =>
  request(`/runs/recent?limit=${limit}&max_result_chars=${maxChars}${skipped ? '' : '&skipped=false'}`, { fallback: 'Could not load activity' });
export const deleteRun = (runId) => request(`/runs/${encodeURIComponent(runId)}`, { method: 'DELETE', fallback: 'Could not delete the run' });
export const deleteRuns = (ids) => request('/runs/delete', { method: 'POST', body: { ids }, fallback: 'Could not delete the runs' });
export const clearRuns = (body) => request('/runs/clear', { method: 'POST', body, fallback: 'Could not clear the runs' });
export const clearOldRuns = (id, body) => request(`/${encodeURIComponent(id)}/runs/clear-old`, { method: 'POST', body, fallback: 'Could not clear the runs' });
export const previewSchedule = (schedule, timezone) =>
  request('/preview-schedule', { method: 'POST', body: { schedule, timezone: timezone || undefined }, fallback: 'Could not check the schedule' });
export const idleState = () => request('/idle-state', { fallback: 'Could not load idle state' });
export const pauseAllState = () => request('/pause-all', { fallback: 'Could not load the pause state' });
export const setPauseAll = (paused) => request('/pause-all', { method: 'POST', body: { paused }, fallback: 'Could not change the pause state' });
export const parseDraft = (description) => request('/parse', { method: 'POST', body: { description }, fallback: 'AI draft failed' });
export const toolFamilies = (prompt, target) =>
  request(`/meta/tool-families${prompt != null ? `?prompt=${encodeURIComponent(prompt)}${target ? `&target=${encodeURIComponent(target)}` : ''}` : ''}`, { fallback: 'Could not load tool families' });
export const formInfo = () => request('/meta/form-info', { fallback: 'Could not load automation defaults' });
export const testRun = (data, { alsoDeliver = false } = {}) => request(`/test-run${alsoDeliver ? '?also_deliver=1' : ''}`, { method: 'POST', body: data, fallback: 'Could not start the test run' });
export const testPayload = (id, body) => request(`/${encodeURIComponent(id)}/test-payload`, { method: 'POST', body: { body }, fallback: 'Could not send the test payload' });
export const allowTool = (id, tool) => request(`/${encodeURIComponent(id)}/allow-tool`, { method: 'POST', body: { tool }, fallback: 'Could not allow the tool' });
export const getAutomation = (id) => request(`/${encodeURIComponent(id)}`, { fallback: 'Could not load the automation' });
export const notificationFeed = (after) => request(
  after == null ? '/api/notifications/feed?limit=20' : `/api/notifications/feed?after=${encodeURIComponent(after)}`,
  { fallback: 'Could not load notifications' });
export const runAudit = () => request('/audit', { method: 'POST', fallback: 'Could not run the audit' });
export const ackAudit = (body) => request('/audit/ack', { method: 'POST', body, fallback: 'Could not acknowledge' });
export const activityLog = (limit = 200) => request(`/api/activity/log?limit=${limit}`, { fallback: 'Could not load activity' });

const _meta = {};
async function _cached(key, path, pick, fallbackValue) {
  if (_meta[key]) return _meta[key];
  try {
    const data = await request(path);
    _meta[key] = pick(data) || fallbackValue;
  } catch (_) {
    return fallbackValue;
  }
  return _meta[key];
}
export function resetMeta() { for (const k of Object.keys(_meta)) delete _meta[k]; }
const outputMeta = () => _cached('outputs', '/meta/output-targets',
  d => ({ targets: d.targets || [], choices: Array.isArray(d.choices) ? d.choices : null }),
  { targets: [{ value: 'inbox', label: 'Results' }], choices: null });
export const outputTargets = async () => (await outputMeta()).targets;
export const outputChoices = async () => (await outputMeta()).choices;
export const builtinActions = () => _cached('actions', '/meta/actions', d => d.actions, []);
export const triggerEvents = () => _cached('events', '/meta/events', d => d.events, []);
export const familyCatalog = () => _cached('families', '/meta/tool-families', d => d.families, []);
export const personas = () => _cached('personas', '/meta/personas', d => d.personas, []);
export const emailAccounts = () => _cached('accounts', '/api/email/accounts',
  d => (Array.isArray(d.accounts) ? d.accounts : []).filter(a => a && a.enabled !== false), []);
export const models = () => _cached('models', '/api/models', d => (d.items || []).filter(it => (it.model_type || 'llm') === 'llm'), []);
export const replyToRun = (runId, text) => request(`/runs/${encodeURIComponent(runId)}/reply`, { method: 'POST', body: { text }, fallback: 'Could not send the reply' });
