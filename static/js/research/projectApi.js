import { relTime } from '../ui/widgets/relTime.js';
import { esc as escapeHtml } from '../ui/widgets/escape.js';
import { apiJson } from '../ui/boot/http.js';

const P = '/api/research/projects';

export const PROJECT_STATUSES = ['draft', 'awaiting_answers', 'running', 'writing', 'done', 'error', 'cancelled'];
export const PROJECT_PHASES = ['questions', 'scan', 'questions2', 'review', 'rounds', 'consolidate', 'outline', 'write',
  'check', 'render', 'proposals', 'done'];
export const LIVE_STATUSES = new Set(['running', 'writing']);
export const TIDY_AFTER_DAYS = 7;

let _base = '';
export function setApiBase(base) { _base = base || ''; }

function _req(path, { method = 'GET', body, raw = false } = {}) {
  return apiJson(_base + path, { method, body, raw });
}

/** True for "route not built" replies. */
export function isMissingRoute(err) {
  if (!err) return false;
  return err.status === 405 || err.status === 501 || (err.status === 404 && err.message === 'Not Found');
}

const _id = (id) => encodeURIComponent(String(id || ''));

export const listProjects = (q = {}) => {
  const params = new URLSearchParams();
  Object.entries(q).forEach(([k, v]) => { if (v !== undefined && v !== null && v !== '') params.set(k, String(v)); });
  const qs = params.toString();
  return _req(P + (qs ? '?' + qs : ''));
};
export const createProject = (body) => _req(P, { method: 'POST', body });
export const getProject = (id) => _req(`${P}/${_id(id)}`);
export const deleteProject = (id) => _req(`${P}/${_id(id)}`, { method: 'DELETE' });
export const answerQuestions = (id, body) => _req(`${P}/${_id(id)}/answers`, { method: 'POST', body })
  .then((r) => { window.dispatchEvent(new Event('outis:needs-you-refresh')); return r; });
export const listSources = (id) => _req(`${P}/${_id(id)}/sources`);
export const patchSource = (id, sid, body) => _req(`${P}/${_id(id)}/sources/${_id(sid)}`, { method: 'PATCH', body });
export const listFindings = (id, { includeDropped = false } = {}) => _req(`${P}/${_id(id)}/findings${includeDropped ? '?include_dropped=true' : ''}`);
export const newDraft = (id, body) => _req(`${P}/${_id(id)}/drafts`, { method: 'POST', body });
export const digDeeper = (id, body) => _req(`${P}/${_id(id)}/dig`, { method: 'POST', body });
export const reviseProject = (id, body) => _req(`${P}/${_id(id)}/revise`, { method: 'POST', body });
export const listChanges = (id) => _req(`${P}/${_id(id)}/changes`);
export const revertChange = (id, eventId) => _req(`${P}/${_id(id)}/changes/${_id(eventId)}/revert`, { method: 'POST' });
export const restoreSource = (id, sid) => _req(`${P}/${_id(id)}/sources/${_id(sid)}/restore`, { method: 'POST' });
export const restoreFinding = (id, fid) => _req(`${P}/${_id(id)}/findings/${_id(fid)}/restore`, { method: 'POST' });
export const REVISE_DEFAULT_ROUNDS = 2;
export const setPinned = (id, pinned) => _req(`${P}/${_id(id)}/pin`, { method: 'POST', body: { pinned: !!pinned } });
export const setArchived = (id, archived) => _req(`${P}/${_id(id)}/archive`, { method: 'POST', body: { archived: !!archived } });
export const listProposals = (id) => _req(`${P}/${_id(id)}/proposals`);
export const cancelProject = (id) => _req(`${P}/${_id(id)}/cancel`, { method: 'POST' });
export const listWatches = async (projectId) => ((await _req('/api/automations')).automations || [])
  .filter(t => t.research_watch && t.research_watch.project_id === projectId);
export const createWatch = (body) => _req('/api/automations', { method: 'POST', body });

export const listPresets = () => _req('/api/research/presets');
export const savePreset = (name, spec) => _req(`/api/research/presets/${_id(name)}`, { method: 'PUT', body: { spec } });
export const deletePreset = (name) => _req(`/api/research/presets/${_id(name)}`, { method: 'DELETE' });

export const getDocument = (docId) => _req(`/api/document/${_id(docId)}`);
export const exportDocx = (docId) => _req(`/api/document/${_id(docId)}/export-docx`, { method: 'POST', body: {}, raw: true });

export const listFolders = (area = 'library') => _req(`/api/document/folders?area=${encodeURIComponent(area)}`);
export const createFolder = (body) => _req('/api/document/folders', { method: 'POST', body });
export const patchFolder = (id, body) => _req(`/api/document/folders/${_id(id)}`, { method: 'PATCH', body });
export const deleteFolder = (id) => _req(`/api/document/folders/${_id(id)}`, { method: 'DELETE' });
export const moveDocs = (docIds, folderId) => _req('/api/document/folders/move', {
  method: 'POST', body: { doc_ids: docIds, folder_id: folderId || null },
});


export function ageText(iso) {
  return relTime(iso);
}

/** "Tidies in 3d" for unpinned finished project; '' if never. */
export function tidyCountdown(p, afterDays = TIDY_AFTER_DAYS) {
  if (!p || p.pinned || p.archived || p.tidied_at || !afterDays) return '';
  if (p.status !== 'done' && p.status !== 'error' && p.status !== 'cancelled') return '';
  const from = new Date(p.finished_at || p.updated_at || p.created_at || '').getTime();
  if (!Number.isFinite(from)) return '';
  const left = from + afterDays * 86400000 - Date.now();
  if (left <= 0) return 'Tidy due';
  const days = Math.ceil(left / 86400000);
  return days <= 1 ? 'Tidies within a day' : `Tidies in ${days}d`;
}

export const STATUS_LABELS = {
  draft: 'Draft', awaiting_answers: 'Needs answers', running: 'Researching', writing: 'Writing',
  done: 'Done', error: 'Failed', cancelled: 'Cancelled',
};

export const PHASE_LABELS = {
  questions: 'Questions', scan: 'First scan', questions2: 'Follow-up questions', review: 'Review', rounds: 'Research rounds',
  consolidate: 'Consolidate', outline: 'Outline', write: 'Write', check: 'Check', render: 'Render',
  proposals: 'Proposals', done: 'Done',
};

export const FORMAT_LABELS = {
  full_report: 'Full report', classic: 'Classic report', literature_review: 'Literature review', brief: 'Brief', decision_memo: 'Decision memo', comparison_table: 'Comparison table',
  checklist: 'Checklist', faq: 'FAQ', digest: 'Digest', slide_outline: 'Slide outline',
  auto: 'Agent decides',
};
export const STYLE_LABELS = {
  analytical: 'Analytical', narrative: 'Narrative', argument: 'Argument', comparative: 'Comparative',
  technical: 'Technical', briefing: 'Briefing', auto: 'Agent decides',
};

/** agent_choice line, "Agent chose: ..." ("" for none). */
export function choiceLine(choice) {
  const c = (choice && choice.chosen) || {};
  const parts = [];
  if (c.format) parts.push(FORMAT_LABELS[c.format] || c.format);
  if (c.style) parts.push(STYLE_LABELS[c.style] || c.style);
  if (c.length) parts.push(String(c.length));
  if (c.sections) parts.push(`${c.sections} sections`);
  if (!parts.length) return '';
  const why = String((choice && choice.reason) || '').trim();
  return `Agent chose: ${parts.join(', ')}${why ? ` - because ${why.charAt(0).toLowerCase()}${why.slice(1)}` : ''}`;
}

export const SOURCE_CLASS_LABELS = {
  primary: 'Primary', academic: 'Academic', secondary: 'Secondary', news: 'News',
  commercial_vendor: 'Vendor', forum: 'Forum', ai_slop: 'AI slop', own_document: 'Own document', unknown: 'Unknown',
};
export const SOURCE_CLASS_WEIGHTS = {
  primary: 90, academic: 90, own_document: 80, news: 70, secondary: 60,
  forum: 45, commercial_vendor: 35, ai_slop: 10, unknown: 40,
};

export const DOC_KIND_LABELS = {
  brief: 'Brief', sources: 'Sources', findings: 'Findings', outline: 'Outline', log: 'Log',
  draft: 'Draft', final: 'Final', summary: 'Summary',
};

export { escapeHtml };
