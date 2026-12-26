import { buildAskForm } from '../../agent/askUserForm.js';
import { esc as _esc } from '../../ui/widgets/escape.js';
import { el } from '../../ui/widgets/dom.js';
import { iconEl, CONCEPT } from '../../ui/widgets/icons.js';
import { apiJson } from '../../ui/boot/http.js';

const ICONS = {
  briefings: 'newspaper', email: CONCEPT.email, knowledge: 'book', monitoring: 'eye', housekeeping: CONCEPT.tasks,
  sync: CONCEPT.refresh, backups: CONCEPT.archive, custom: 'wrench', describe: 'pen-line', back: 'chevron-left',
};

let _catalogue = null;

/** Unavailable tool families a starter needs ([{id, label, reason, group}]). */
export function starterNeeds(starter, families) {
  const byId = new Map((families || []).map((f) => [f.id, f]));
  const p = starter?.prefill || {};
  const ids = new Set(Array.isArray(p.tools) ? p.tools : []);
  if (p.trigger_event === 'email_received' || String(p.action_name || '').startsWith('email_')) ids.add('email_read');
  return [...ids].map((id) => byId.get(id)).filter((f) => f && !f.available);
}

/** Settings tab that sets up a family. */
export function setupTab(f) {
  if (String(f?.id || '').startsWith('email')) return 'email';
  return f?.group === 'builtin' ? 'tools' : 'integrations';
}

async function _families() {
  try {
    return (await apiJson('/api/automations/meta/tool-families')).families || [];
  } catch (_) { return []; }
}

export async function loadStarters() {
  if (_catalogue) return _catalogue;
  _catalogue = await apiJson('/api/wizards/automation-starters', { fallback: 'Starters not loaded' });
  return _catalogue;
}

function _icon(name, size = 16) {
  return iconEl(ICONS[name] || CONCEPT.automations, { size });
}

function _card(icon, title, desc, onClick, data = {}) {
  const b = el('button', 'ask-form-card wizard-gallery-card');
  b.type = 'button';
  Object.entries(data).forEach(([k, v]) => { b.dataset[k] = v; });
  if (icon) b.appendChild(_icon(icon));
  const text = el('span', 'wizard-gallery-text');
  text.appendChild(el('span', 'ask-user-option-label wizard-gallery-title', title));
  if (desc) text.appendChild(el('span', 'ask-user-option-desc', desc));
  b.appendChild(text);
  b.addEventListener('click', onClick);
  return b;
}

/** Readable "question: answer" lines of starter details. */
export function answerLines(questions, answers) {
  return (questions || []).map((q) => {
    const v = (answers || {})[q.id];
    const text = Array.isArray(v) ? v.join(', ') : (v == null || v === '' ? '(default)' : String(v));
    return `- ${q.question} ${text}`;
  });
}

/** Chat kickoff for picked starter. */
export function starterKickoff(starter, answers) {
  const lines = [`Set up the starter "${starter.title}": ${starter.description}`];
  const details = answerLines(starter.questions, answers);
  if (details.length) lines.push('My answers:', ...details);
  return lines.join('\n');
}

/** Automations form draft for resolved prefill. */
export function starterFormDraft(prefill) {
  const p = prefill || {};
  const draft = {
    name: p.name || '', prompt: p.prompt || '', automation_type: p.automation_type || 'llm', trigger_type: p.trigger_type || 'schedule',
    action: p.action_name || '', trigger_event: p.trigger_event || '', schedule_text: p.schedule || '',
    delivery_pref: p.deliver ? [p.deliver] : undefined, use_memory: !!p.use_memory, keep_runs: Number(p.keep_runs) || 0,
  };
  if (Array.isArray(p.tools)) draft.tool_families = p.tools.slice();
  if (p.event_filter) draft.event_filter = { ...p.event_filter };
  if (p.trigger_window) draft.trigger_window = { ...p.trigger_window };
  if (p.trigger_offset != null && p.trigger_offset !== '') {
    const m = /^\s*([-+]?\d+)\s*([mhd]?)\s*$/i.exec(String(p.trigger_offset));
    draft.trigger_offset = m ? Number(m[1]) * ({ m: 1, h: 60, d: 1440 }[(m[2] || 'm').toLowerCase()]) : 0;
  }
  if (p.trigger_expect) {
    const x = { ...p.trigger_expect };
    for (const k of ['day', 'hours']) if (x[k] != null && x[k] !== '') x[k] = Number(x[k]);
    draft.trigger_expect = x;
  }
  if (p.trigger_folder) {
    const f = { ...p.trigger_folder, folders: (p.trigger_folder.folders || []).slice() };
    if (f.settle_seconds != null && f.settle_seconds !== '') f.settle_seconds = Number(f.settle_seconds);
    draft.trigger_folder = f;
  }
  if (p.research_spec) draft.research_spec = { ...p.research_spec };
  if (p.save_to) draft.save_to = p.save_to;
  if (p.reply_note) draft.reply_note = p.reply_note;
  if (p.gather_context) draft.gather_context = true;
  if (p.since_viewed) draft.since_viewed = true;
  if (Array.isArray(p.output_checks)) draft.output_checks = p.output_checks.map((c) => ({ ...c }));
  if (p.no_repeats) draft.no_repeats = true;
  if (Array.isArray(p.tool_names)) draft.tool_names = p.tool_names.slice();
  if (p.outside_tools) draft.outside_tools = p.outside_tools;
  if (p.category) draft.category = p.category;
  if (p.change_check) {
    const c = p.change_check;
    draft.monitor = { ...c, kind: c.script ? 'script' : 'url', mode: c.mode || 'model' };
  }
  return draft;
}

/** Client-side prefill fill (mirrors src/automations/starters.resolve). */
export function resolveStarter(starter, answers) {
  const values = {};
  (starter.questions || []).forEach((q) => {
    let v = (answers || {})[q.id];
    if (v == null || v === '' || (Array.isArray(v) && !v.length)) v = q.default;
    if (Array.isArray(v)) v = v.join(', ');
    v = v == null ? '' : String(v).trim();
    if (/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}$/.test(v)) v = v.replace('T', ' ');
    values[q.id] = v;
  });
  const fill = (val) => {
    if (typeof val === 'string') {
      return val.replace(/\{\{|\}\}|\{([a-z][a-z0-9_]*)\}/g, (m, name) => (m === '{{' ? '{' : m === '}}' ? '}' : (values[name] ?? '')));
    }
    // An object that lost a key to an unanswered optional answer drops out (filter condition)
    if (Array.isArray(val)) {
      return val.map((v) => [v, fill(v)])
        .filter(([v, f]) => !(v && typeof v === 'object' && !Array.isArray(v) && Object.keys(f).length < Object.keys(v).length))
        .map(([, f]) => f);
    }
    if (val && typeof val === 'object') {
      const out = {};
      Object.entries(val).forEach(([k, v]) => { const f = fill(v); if (f !== '' && f != null) out[k] = f; });
      return out;
    }
    return val;
  };
  const out = fill(starter.prefill || {});
  if (out.params) { out.prompt = JSON.stringify(out.params); delete out.params; }
  if (starter.list_category && out.category == null) out.category = starter.list_category;
  return out;
}

/**
 * Mount gallery in `host`. Calls `onPick(starter, answers, how)` ('primary'|'secondary') or `onDescribe(text)`.
 * Options: `primaryLabel`, `secondaryLabel`, `onStage(stage)` ('categories'|'starters'|'details').
 */
export async function mountStarterGallery(host, opts = {}) {
  const { onPick, onDescribe, primaryLabel = 'Continue', secondaryLabel = '', onStage, onSetup, start = '' } = opts;
  host.innerHTML = '';
  host.classList.add('wizard-gallery');
  let data;
  let families = [];
  try {
    [data, families] = await Promise.all([loadStarters(), _families()]);
  } catch (_) {
    host.appendChild(el('div', 'wizard-note', 'The starters could not be loaded.'));
    return;
  }
  const html = (v) => _esc(v);

  function head(text, back) {
    const row = el('div', 'wizard-gallery-head');
    if (back) {
      const b = el('button', 'memory-toolbar-btn wizard-gallery-back');
      b.type = 'button';
      b.appendChild(_icon('back', 11));
      b.appendChild(el('span', '', 'Back'));
      b.addEventListener('click', back);
      row.appendChild(b);
    }
    row.appendChild(el('div', 'wizard-gallery-heading', text));
    return row;
  }

  function showCategories() {
    onStage?.('categories');
    host.innerHTML = '';
    host.appendChild(head('What should it help with?'));
    const grid = el('div', 'ask-form-cards wizard-gallery-grid');
    data.categories.forEach((c) => {
      const list = data.starters.filter((s) => s.category === c.id);
      const blocked = list.filter((s) => starterNeeds(s, families).length).length;
      const count = blocked ? `${list.length}, ${blocked === list.length ? 'all' : blocked} need setup` : `${list.length}`;
      grid.appendChild(_card(c.id, c.title, `${c.description} (${count})`, () => showStarters(c), { category: c.id }));
    });
    if (onDescribe) {
      grid.appendChild(_card('describe', 'Describe it yourself', 'Say what it should do; the assistant asks the rest.',
        () => showDescribe(), { category: 'describe' }));
    }
    host.appendChild(grid);
  }

  function showStarters(cat) {
    onStage?.('starters');
    host.innerHTML = '';
    host.appendChild(head(cat.title, showCategories));
    const grid = el('div', 'ask-form-cards wizard-gallery-grid');
    data.starters.filter((s) => s.category === cat.id).forEach((s) => {
      const card = _card('', s.title, s.description, () => showDetails(cat, s), { starter: s.id });
      const needs = starterNeeds(s, families);
      if (needs.length) {
        const badge = el('span', 'wizard-gallery-needs', `Needs ${needs.map((f) => f.label).join(', ')}`);
        badge.title = needs[0].reason || 'Not connected';
        card.querySelector('.wizard-gallery-text')?.appendChild(badge);
        card.dataset.needs = needs.map((f) => f.id).join(',');
      }
      grid.appendChild(card);
    });
    host.appendChild(grid);
  }

  function finishButtons(card, starter) {
    if (!secondaryLabel) return;
    const nav = card.querySelector('.ask-form-nav');
    const b = el('button', 'confirm-btn wizard-gallery-secondary', secondaryLabel);
    b.type = 'button';
    b.addEventListener('click', () => onPick?.(starter, card._askFormValues?.() || {}, 'secondary'));
    nav?.insertBefore(b, nav.querySelector('.ask-form-primary'));
  }

  function needsNote(starter) {
    const needs = starterNeeds(starter, families);
    if (!needs.length) return null;
    const row = el('div', 'wizard-gallery-needs-note');
    row.setAttribute('role', 'note');
    const reason = String(needs[0].reason || 'not connected').replace(/\.$/, '');
    row.appendChild(el('span', '', `Needs ${needs.map((f) => f.label).join(', ')}: ${reason}. Its runs fail until that is set up.`));
    if (onSetup) {
      const b = el('button', 'memory-toolbar-btn wizard-gallery-setup', 'Set it up');
      b.type = 'button';
      b.addEventListener('click', () => onSetup(setupTab(needs[0])));
      row.appendChild(b);
    }
    return row;
  }

  function showDetails(cat, starter) {
    onStage?.('details', starter);
    host.innerHTML = '';
    host.appendChild(head(starter.title, () => showStarters(cat)));
    host.appendChild(el('div', 'wizard-note', starter.description));
    const note = needsNote(starter);
    if (note) host.appendChild(note);
    const questions = starter.questions || [];
    if (!questions.length) {
      host.appendChild(el('div', 'wizard-note', 'Nothing else to ask: everything has a sensible default.'));
      const nav = el('div', 'ask-form-nav');
      if (secondaryLabel) {
        const b2 = el('button', 'confirm-btn wizard-gallery-secondary', secondaryLabel);
        b2.type = 'button';
        b2.addEventListener('click', () => onPick?.(starter, {}, 'secondary'));
        nav.appendChild(b2);
      }
      const b = el('button', 'confirm-btn confirm-btn-primary ask-form-primary', primaryLabel);
      b.type = 'button';
      b.addEventListener('click', () => onPick?.(starter, {}, 'primary'));
      nav.appendChild(b);
      host.appendChild(nav);
      return;
    }
    const card = el('div', 'wizard-step-card');
    card.dataset.starter = starter.id;
    buildAskForm(card, { questions, layout: 'stack' }, {
      html, review: false, submitLabel: primaryLabel,
      send: () => onPick?.(starter, card._askFormValues?.() || {}, 'primary'),
    });
    host.appendChild(card);
    finishButtons(card, starter);
  }

  function showDescribe(direct = false) {
    onStage?.('describe');
    host.innerHTML = '';
    host.appendChild(head('Describe it yourself', showCategories));
    if (direct) host.querySelector('.wizard-gallery-back span')?.replaceChildren(document.createTextNode('Templates'));
    const card = el('div', 'wizard-step-card');
    buildAskForm(card, { questions: [{ id: 'goal', question: 'What should the automation do?', kind: 'text',
      placeholder: 'e.g. every morning tell me the weather and my first meeting', allow_note: false }], layout: 'stack' }, {
      html, review: false, submitLabel: primaryLabel,
      send: () => onDescribe?.(String((card._askFormValues?.() || {}).goal || '').trim()),
    });
    host.appendChild(card);
  }

  if (start === 'describe' && onDescribe) showDescribe(true);
  else showCategories();
}

export default { mountStarterGallery, loadStarters, starterFormDraft, resolveStarter, starterKickoff, starterNeeds };
